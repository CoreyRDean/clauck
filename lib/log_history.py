"""One log layout for the scheduler, DAG runner, job writer and CLI.

Only rotate files created in the current directory. Legacy history is read-only.
"""
import argparse
import errno
import fcntl
import os
import re
import stat
from contextlib import contextmanager, suppress
from datetime import datetime
from pathlib import Path


_STAMP = r'[0-9]{8}T[0-9]{6}Z'
_LOG = re.compile(rf'([^/\x00-\x1f]+)-({_STAMP})-([0-9]+)\.log')
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_KEEP = 100
_MAX_TAIL = 1 << 20


def valid_name(name):
    return isinstance(name, str) and name not in ('', '.', '..') and not re.search(r'[/\x00-\x1f]', name)


def parse(leaf):
    match = _LOG.fullmatch(leaf)
    if not match or not valid_name(match[1]):
        return None
    try:
        datetime.strptime(match[2], '%Y%m%dT%H%M%SZ')
    except ValueError:
        return None
    return match


@contextmanager
def _directory(path, make=False, private=0):
    """Walk without following log symlinks, including the legacy root."""
    path = Path(path)
    parts = path.parts[1:] if path.is_absolute() else path.parts
    if '..' in parts:
        raise ValueError('Invalid log directory')
    # macOS maps /tmp and /var into /private.
    if path.is_absolute() and parts[:1] in (('tmp',), ('var',)) and os.path.islink('/' + parts[0]):
        parts = ('private',) + parts
    fd = os.open(path.anchor or '.', _DIR)
    try:
        for index, part in enumerate(parts):
            if make:
                with suppress(FileExistsError):
                    os.mkdir(part, 0o700, dir_fd=fd)
            child = os.open(part, _DIR, dir_fd=fd)
            os.close(fd)
            fd = child
            if index >= len(parts) - private:
                if os.fstat(fd).st_uid != os.geteuid():
                    raise PermissionError('Unexpected log directory owner')
                os.fchmod(fd, 0o700)
        yield fd
    finally:
        os.close(fd)


def _owned(info):
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.geteuid()


def _entries(fd, name):
    for leaf in os.listdir(fd):
        if name and not leaf.startswith(name + '-'):
            continue
        match = parse(leaf)
        if not match or (name is not None and match[1] != name):
            continue
        try:
            info = os.stat(leaf, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        if _owned(info):
            yield info.st_mtime_ns, match[2], int(match[3]), leaf


def _alive(pid):
    if not 0 < pid <= 2147483647:
        return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except ProcessLookupError:
        return False


def create(folder, name, timestamp, pid, *, dag=False):
    """Reserve a unique file before any preflight. Never rotate another job."""
    if not valid_name(name) or type(pid) is not int or pid <= 0:
        raise ValueError('Invalid job name or PID')
    leaf = f'{name}-{timestamp}-{pid}.log'
    parsed = parse(leaf)
    if not parsed or parsed[1] != name:
        raise ValueError('Expected a UTC timestamp')
    with _directory(folder, make=True, private=2 if dag else 1) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        previous = sorted(_entries(fd, name), reverse=True)
        out = os.open(leaf, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        try:
            os.fchmod(out, 0o600)
        finally:
            os.close(out)
        for _, _, owner, old in previous[_KEEP - 1:]:
            if _alive(owner):
                continue
            with suppress(FileNotFoundError):
                os.unlink(old, dir_fd=fd)
    return folder / leaf, len(previous)


def _flat_dag(fd, leaf, stamp):
    """Before dedicated DAG directories a job named x-dag had the same pattern."""
    job = leaf.rsplit('-', 2)[0]
    if not job.endswith('-dag'):
        return False
    expected = f'=== dag-runner start: {job[:-4]} @ {stamp} ===\n'.encode()
    with os.fdopen(_open(fd, leaf, os.O_RDONLY), 'rb') as stream:
        return stream.read(len(expected)) == expected


def list_logs(root, name=None, *, dag=False):
    if name is not None and not valid_name(name):
        return []
    folders = (root / 'logs' / 'dag', root / '.dag-logs') if dag else (root / 'logs',)
    rows = []
    for folder in (*folders, root):
        match_name = name + '-dag' if folder == root and dag and name else name
        try:
            with _directory(folder) as fd:
                for modified, stamp, pid, leaf in _entries(fd, match_name):
                    if folder == root:
                        try:
                            if _flat_dag(fd, leaf, stamp) != dag:
                                continue
                        except (OSError, ValueError):
                            continue
                    rows.append((modified, stamp, pid, folder / leaf))
        except OSError as exc:
            # O_NOFOLLOW can report ELOOP or ENOTDIR for a linked directory.
            if exc.errno not in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP):
                raise
    return [row[-1] for row in sorted(rows, reverse=True)]


def _open(parent, name, flags):
    fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=parent)
    try:
        if not _owned(os.fstat(fd)):
            raise ValueError('Expected a regular log with a single link and the current owner')
    except BaseException:
        os.close(fd)
        raise
    return fd


def service(root, name='dispatch', rotate=100 * 1024):
    """Open a private service log, serializing dispatch rotation."""
    if name not in ('dispatch', 'stderr', 'stdout'):
        raise ValueError('Unknown scheduler log')
    path = root / 'logs' / 'scheduler'
    leaf = name + '.log'
    with _directory(path, make=True, private=2) as parent:
        fcntl.flock(parent, fcntl.LOCK_EX)
        with suppress(FileNotFoundError):
            info = os.stat(leaf, dir_fd=parent, follow_symlinks=False)
            if not _owned(info):
                raise ValueError('Invalid scheduler log')
            if name == 'dispatch' and rotate is not None and info.st_size > rotate:
                with suppress(FileNotFoundError):
                    previous = os.stat(leaf+'.1', dir_fd=parent, follow_symlinks=False)
                    if not _owned(previous):
                        raise ValueError('Invalid scheduler log archive')
                os.replace(leaf, leaf+'.1', src_dir_fd=parent, dst_dir_fd=parent)
        fd = _open(parent, leaf, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
        os.fchmod(fd, 0o600)
        return os.fdopen(fd, 'ab')


def prepare(root):
    """Open the service files for launchd without rotating existing history."""
    for name in ('stdout', 'stderr', 'dispatch'):
        service(root, name, rotate=None).close()


def expire_state(path, cutoff):
    """Limit existing expiry to owned, singly linked state without following symlinks."""
    with _directory(path) as parent:
        if os.fstat(parent).st_uid != os.geteuid():
            return
        for leaf in os.listdir(parent):
            if not leaf.endswith('.json'):
                continue
            with suppress(OSError):
                info = os.stat(leaf, dir_fd=parent, follow_symlinks=False)
                if _owned(info) and info.st_mtime < cutoff:
                    os.unlink(leaf, dir_fd=parent)


def append(path, line):
    with _directory(path.parent) as parent:
        fd = _open(parent, path.name, os.O_WRONLY | os.O_APPEND)
    with os.fdopen(fd, 'a', encoding='utf-8') as stream:
        stream.write(line + '\n')


@contextmanager
def reader(path):
    with _directory(path.parent) as parent:
        fd = _open(parent, path.name, os.O_RDONLY)
    with os.fdopen(fd, 'r', encoding='utf-8', errors='replace') as f:
        yield f


def read(path):
    with reader(path) as f:
        return f.read()


def tail(path, limit=65536):
    with reader(path) as f:
        fd = f.fileno()
        size = min(limit, _MAX_TAIL)
        return os.pread(fd, size, max(0, os.fstat(fd).st_size - size)).decode('utf-8', 'replace')


def updates(root, cursors, initial=False):
    """Follow multiple logs without spawning a process for every file."""
    current = list_logs(root) + list_logs(root, dag=True)
    for name in ('stdout','stderr','dispatch'):
        current.extend((root/'.scheduler-{}.log'.format(name), root/'logs'/'scheduler'/(name+'.log')))
    for path in set(cursors).difference(current):
        del cursors[path]
    for path in current:
        try:
            with reader(path) as stream:
                fd = stream.fileno()
                info = os.fstat(fd)
                size = info.st_size
                key = (info.st_dev, info.st_ino)
                previous, start = cursors.get(path, (key, size if initial else 0))
                if key != previous or start > size:
                    start = 0
                start = max(start, size - _MAX_TAIL)
                chunk = os.pread(fd, size - start, start)
                cursors[path] = key, start + len(chunk)
                if chunk:
                    yield path, chunk.decode('utf-8', 'replace')
        except (OSError, ValueError):
            cursors.pop(path, None)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Prepare private scheduler logs or create one job log')
    parser.add_argument('root', type=Path)
    parser.add_argument('job', nargs='*')
    args = parser.parse_args()
    try:
        if not args.job:
            prepare(args.root)
        else:
            job, stamp, owner = args.job
            _, count = create(args.root / 'logs', job, stamp, int(owner))
            print(count)
    except (OSError, ValueError):
        parser.exit(1, 'Could not create a private log. Check the log folder and job name.\n')
