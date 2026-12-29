"""Private Studio activity history. Retain the current and prior 512 KiB segments."""
from contextlib import contextmanager
import fcntl
import os
import stat
import time

import activity_meta
import graph


_SEGMENT = 512 * 1024
_LINE = 1024
_LOCK_TIMEOUT = 1.0
_CURRENT = 'current.jsonl'
_PREVIOUS = 'previous.jsonl'


@contextmanager
def _private(name, flags, parent=None):
    fd = os.open(name, flags | os.O_NONBLOCK | os.O_NOFOLLOW, 0o600, dir_fd=parent)
    try:
        info = os.fstat(fd)
        folder = flags & os.O_DIRECTORY
        if (info.st_uid != os.getuid() or info.st_mode & 0o077
                or (not folder and (not stat.S_ISREG(info.st_mode)
                                    or info.st_nlink != 1 or info.st_size > _SEGMENT))):
            raise OSError('Check the private Studio activity folder and files.')
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _locked(root, write=False):
    # Lock the directory because rotation replaces the file names.
    with _private(root, os.O_RDONLY | os.O_DIRECTORY) as home:
        if write:
            try:
                os.mkdir('activity', 0o700, dir_fd=home)
            except FileExistsError:
                pass
        with _private('activity', os.O_RDONLY | os.O_DIRECTORY, home) as folder:
            mode = fcntl.LOCK_EX if write else fcntl.LOCK_SH
            deadline = time.monotonic() + _LOCK_TIMEOUT
            while True:
                try:
                    fcntl.flock(folder, mode | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError('Studio activity history is busy.') from None
                    time.sleep(min(remaining, 0.01))
            yield folder


def _read_exact(fd, size, offset=0):
    # A short read can end at a valid newline and silently hide a later outcome.
    if size > _SEGMENT:
        raise OSError('Studio activity history is too large.')
    data = bytearray()
    while len(data) < size:
        chunk = os.pread(fd, size - len(data), offset + len(data))
        if not chunk:
            raise OSError('Incomplete Studio activity read.')
        data.extend(chunk)
    return bytes(data)


def append(root, event):
    """Return False for rejected metadata. Storage errors propagate to the caller."""
    event = activity_meta.validate(event)
    if event is None:
        return False
    line = graph.encode(event) + b'\n'
    if len(line) > _LINE:
        return False
    with _locked(root, write=True) as folder:
        flags = os.O_RDWR | os.O_CREAT | os.O_APPEND
        with _private(_CURRENT, flags, folder) as fd:
            size = os.fstat(fd).st_size
            # Invalidate an interrupted tail, even if only its newline was lost.
            prefix = b'!\n' if size and _read_exact(fd, 1, size - 1) != b'\n' else b''
            if size + len(prefix) + len(line) <= _SEGMENT:
                return _write(fd, prefix + line)
        try:
            with _private(_PREVIOUS, os.O_RDONLY, folder):
                pass
        except FileNotFoundError:
            pass
        os.replace(_CURRENT, _PREVIOUS, src_dir_fd=folder, dst_dir_fd=folder)
        with _private(_CURRENT, flags | os.O_EXCL, folder) as fd:
            return _write(fd, line)


def _write(fd, data):
    if os.write(fd, data) != len(data):
        raise OSError('Incomplete Studio activity record.')
    os.fsync(fd)
    return True


def recent(root, limit=100):
    """Return up to 500 validated records in reverse append order without creating files."""
    return read_history(root, limit)[0]


def read_history(root, limit=100):
    """Also report skipped damaged records within the requested window."""
    if type(limit) is not int or limit < 0:
        raise ValueError('Use a nonnegative integer for the activity limit.')
    limit = min(limit, 500)
    rows = []
    partial = False
    if not limit:
        return rows, partial
    try:
        with _locked(root) as folder:
            for name in (_CURRENT, _PREVIOUS):
                try:
                    with _private(name, os.O_RDONLY, folder) as fd:
                        data = _read_exact(fd, os.fstat(fd).st_size)
                except FileNotFoundError:
                    continue
                end = data.rfind(b'\n')
                if end != len(data) - 1:
                    partial = True
                while end >= 0:
                    start = data.rfind(b'\n', 0, end) + 1
                    line = data[start:end]
                    end = start - 1
                    if not line.startswith(b'{') or len(line) >= _LINE:
                        partial = True
                        continue
                    try:
                        event = activity_meta.validate(graph.loads(line.decode()))
                    except (ValueError, RecursionError, OverflowError):
                        event = None
                    if event is None:
                        partial = True
                        continue
                    rows.append(event)
                    if len(rows) == limit:
                        return rows, partial
    except FileNotFoundError:
        pass
    return rows, partial
