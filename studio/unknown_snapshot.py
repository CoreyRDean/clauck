"""Hold one private, committed journal for an unknown-outcome review."""
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import os
import stat

import engine
import graph
import retention


_LIMIT = 8_000_000
_READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def _require(ok):
    if not ok:
        raise ValueError('Cannot verify this run checkpoint. Refresh and review the run again.')


def _stamp(info):
    _require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
             and info.st_nlink == 1 and not info.st_mode & 0o077)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mode, info.st_mtime_ns, info.st_ctime_ns)


def _open(stack, runtime, run_id, granted):
    path = runtime._path(run_id)
    lock, head = path.with_suffix('.lock'), path.with_suffix('.head')
    directory = os.open(path.parent, _READ | os.O_DIRECTORY)
    stack.callback(os.close, directory)
    files = {}

    def pin(name):
        fd = os.open(name.name, _READ, dir_fd=directory)
        stack.callback(os.close, fd)
        files[name] = fd, _stamp(os.fstat(fd))
        return fd

    def unchanged():
        info = os.fstat(directory)
        _require(info.st_uid == os.getuid() and not info.st_mode & 0o077
                 and os.path.samestat(info, path.parent.lstat()))
        for name, (fd, stamp) in files.items():
            _require(_stamp(os.fstat(fd)) == stamp == _stamp(name.lstat()))

    unchanged()
    guard = pin(lock)
    try:
        fcntl.flock(guard, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        raise ValueError('The run is busy. Refresh and try again.') from None
    journal = pin(path)
    receipt = pin(head)
    unchanged()
    # Historical QA review stays bounded. A granted manual journal can grow
    # as new work completes. Pin its current size before reading either copy.
    limit = os.fstat(journal).st_size if granted else _LIMIT
    run, checksum = runtime._checked(path, limit=limit)
    binding = engine._binding(run)
    latest, pending = retention._head(lock, binding)
    _require(not pending and latest.hex() == checksum)
    # The shared validators reopen paths. Bind their results to the held files.
    raw = graph.loads(os.read(journal, limit + 1))
    _require(raw.pop('checksum') == checksum == graph.digest(raw))
    raw_head = os.read(receipt, 129)
    _require(os.read(guard, 33) == bytes.fromhex(binding) and len(raw_head) == 96
             and raw_head[:64] == bytes.fromhex(binding) + latest
             and raw_head[64:] == hashlib.sha256(raw_head[:64]).digest())
    unchanged()
    return (run, hashlib.sha256(raw_head).hexdigest()), unchanged


@contextmanager
def checked(runtime, run_id, *, granted=False):
    """Yield the raw run and its head's file digest under a nonblocking shared lock."""
    with ExitStack() as stack:
        try:
            snapshot, unchanged = _open(stack, runtime, run_id, granted)
        except (AttributeError, IndexError, KeyError, OSError, OverflowError, RecursionError, TypeError):
            raise ValueError('Cannot read a private, committed run checkpoint.') from None
        yield snapshot
        try:
            unchanged()
        except OSError:
            raise ValueError('The run checkpoint changed during review.') from None
