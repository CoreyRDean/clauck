"""Per-occurrence high-water marks. The caller holds the existing file lock.

The lock retains the request digest even if the entire delivery folder goes
away. Its sibling head records the latest committed snapshot. A crash during a
replace permits either adjacent snapshot only until the first reconciliation.
No effect may begin before the corresponding commit returns.
"""
import hashlib
import os
import re
import stat
import tempfile
from pathlib import Path


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            if stream.write(data) != len(data):
                raise OSError('Short checkpoint write')
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(tmp, path)
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            tmp.unlink(missing_ok=True)


def _check(ok):
    if not ok:
        raise ValueError('Missing, stale or conflicting checkpoint. Reconcile the private store.')


def _read(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        info = os.fstat(stream.fileno())
        _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
               info.st_uid == os.getuid() and not info.st_mode & 0o077 and info.st_size <= 256)
        return stream.read(257)


def unused(lock):
    _check(not _read(lock) and not os.path.lexists(lock.with_suffix('.head')))


def _digest(value):
    _check(isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value))
    return bytes.fromhex(value)


def _mark(lock, request):
    unused(lock)
    with os.fdopen(os.open(lock, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW), 'ab') as marker:
        data = _digest(request)
        _check(marker.write(data) == len(data))
        marker.flush()
        os.fsync(marker.fileno())


def _write(lock, request, current, pending=b''):
    data = _digest(request) + current + pending
    atomic(lock.with_suffix('.head'), data + hashlib.sha256(data).digest())


def _head(lock, request):
    path = lock.with_suffix('.head')
    _check(_read(lock) == _digest(request) and os.path.lexists(path))
    data = _read(path)
    _check(len(data) in (96, 128) and data[:32] == _digest(request) and
           hashlib.sha256(data[:-32]).digest() == data[-32:])
    return data[32:64], data[64:-32]


def baseline(lock, request, checksum):
    """Only after the operator reconciles this exact unmarked journal."""
    observed = _digest(checksum)
    _mark(lock, request)
    _write(lock, request, observed)


def verify(lock, request, checksum, *, inspect_only=False, reconcile=True):
    observed = _digest(checksum)
    if not _read(lock) and not os.path.lexists(lock.with_suffix('.head')):
        if inspect_only:
            return False
        raise ValueError('Reconcile the older record before continuing. Open Runs to inspect it.')
    latest, pending = _head(lock, request)
    _check(observed in (latest, pending))
    if pending and reconcile:
        _write(lock, request, observed)
    return True


def commit(lock, request, checksum, save, *, new=False):
    change = _digest(checksum)
    if new:
        _mark(lock, request)
        _write(lock, request, change)
    else:
        latest, pending = _head(lock, request)
        _check(not pending)
        _write(lock, request, latest, change)
    save()
    if not new:
        _write(lock, request, change)
