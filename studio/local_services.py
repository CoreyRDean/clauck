"""Workspace switches. Only the authenticated window can change them."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat

if __package__:
    from . import graph, retention
else:
    import graph
    import retention

HOME = Path.home() / 'Library/Application Support/Clauck Studio'
_STORE = graph.digest(['studio-services', 1])
_INVALID = 'Check private Studio service settings before continuing.'
_STALE = 'Services or schedules changed. Review them again.'


def _open(path, flags=os.O_RDONLY):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        kind = stat.S_ISDIR(info.st_mode) if flags & os.O_DIRECTORY else (
            stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
        graph.require(kind and info.st_uid == os.getuid() and not info.st_mode & 0o077, _INVALID)
        return fd
    except BaseException:
        os.close(fd)
        raise


def _read(home, reconcile):
    path = home / 'services.json'
    lock = path.with_suffix('.lock')
    try:
        fd = _open(path)
    except FileNotFoundError:
        # Older workspaces allow stdio and the window timer. Each automatic
        # schedule still needs its own grant. A missing saved switch is an error.
        graph.require(not any(os.path.lexists(p) for p in (lock, path.with_suffix('.head'))), _INVALID)
        return dict(mcp=True, scheduler=True, revision=0, generation=0)
    with os.fdopen(fd, 'rb') as stream:
        state = graph.loads(stream.read(513))
        graph.require(stream.tell() <= 512, _INVALID)
    graph.shape(state, 'mcp scheduler revision generation', 'Service settings')
    graph.require(type(state['mcp']) is bool and type(state['scheduler']) is bool and
                  type(state['revision']) is int and type(state['generation']) is int and
                  0 <= state['generation'] <= state['revision'] and state['revision'] > 0, _INVALID)
    retention.verify(lock, _STORE, graph.digest(state), reconcile=reconcile)
    return state


@contextmanager
def access(home, *, exclusive=False, reconcile=False):
    """Lock the home before the schedule journal. Reads never create a workspace."""
    home = HOME if home is None else Path(home)
    try:
        fd = _open(home, os.O_RDONLY | os.O_DIRECTORY)
    except FileNotFoundError:
        if exclusive:
            raise
        yield dict(mcp=True, scheduler=True, revision=0, generation=0)
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        graph.require(os.path.samestat(os.fstat(fd), home.lstat()), _INVALID)
        yield _read(home, reconcile)
    finally:
        os.close(fd)


def _save(home, state):
    path = home / 'services.json'
    lock = path.with_suffix('.lock')
    new = state['revision'] == 1
    if new:
        os.close(_open(lock, os.O_RDWR | os.O_CREAT | os.O_EXCL))
    retention.commit(lock, _STORE, graph.digest(state),
                     lambda: retention.atomic(path, graph.encode(state)), new=new)


def connect(home):
    """Hold a shared lease for this stdio stream. The kernel releases it on exit."""
    home = HOME if home is None else Path(home)
    try:
        fd = _open(home / 'mcp.clients', os.O_RDWR | os.O_CREAT)
    except FileNotFoundError:
        return None  # Discovery and rehearsal can run without creating a home.
    try:
        fcntl.flock(fd, fcntl.LOCK_SH)
        return fd
    except BaseException:
        os.close(fd)
        raise


def _connected(home):
    # Only one observer at a time. A stale, unlocked file is never a connection.
    try:
        fd = _open(home / 'mcp.clients', os.O_RDWR)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


def request(workspace, op, data):
    home = workspace.studio.home
    change = op == 'set-service'
    if change:
        graph.shape(data, 'service enabled confirmed expected', 'Change service')
        key, enabled = data['service'], data['enabled']
        graph.require(key in ('mcp', 'scheduler') and type(enabled) is bool and data['confirmed'] is True,
                      'Review and confirm the service change.')
    else:
        graph.shape(data, '', 'Services')
    with access(home, exclusive=True, reconcile=change) as state:
        timer = workspace.schedules
        try:
            counts, review = timer.review()
        except (ValueError, OSError, KeyError, TypeError, RecursionError):
            counts = review = None
        if change:
            graph.require(data['expected'] == graph.digest([state, review]) and state[key] != enabled, _STALE)
            if key == 'scheduler':
                if enabled:
                    graph.require(review is not None, 'Inspect the schedule journal before enabling the scheduler.')
                    timer.reset_triggers(review)
                state['generation'] += 1
            state[key] = enabled
            state['revision'] += 1
            _save(home, state)
        try:
            connected = _connected(home)
        except (OSError, ValueError):
            connected = None
        return dict(revision=graph.digest([state, review]), mcp=state['mcp'], scheduler=state['scheduler'],
                    connected=connected, counts=counts, worker=workspace.running(),
                    warning=workspace.warning)
