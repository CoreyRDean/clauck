"""One guarded turn at a time across cooperating Studio installs on this Mac.

No prompt, account, login, service ID or balance is written here. The marker
describes local uncertainty, never a claim about a remote bill or outcome.
"""
from contextlib import ExitStack, contextmanager, nullcontext
import fcntl
import os
from pathlib import Path
import re
import secrets
import stat
import time
import threading

import graph
import retention


STORE = Path.home() / 'Library/Application Support/Clauck Studio'
BINDING = graph.digest('studio-guarded-turn-v1')
FOREGROUND = 'foreground-access'
_DISPLAY = threading.RLock()


def separated():
    """A partial or settled decision pins the original pending receipt in place."""
    try:
        (STORE / FOREGROUND).lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


class StateError(Exception):
    """Fixed public errors only."""


def _private(info):
    return info.st_uid == os.getuid() and not info.st_mode & 0o077


def _require(ok):
    if not ok:
        raise StateError('trial_storage')


@contextmanager
def _storage():
    try:
        yield
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        raise StateError('trial_storage') from None


def _has_retirement_evidence(directory):
    # A restore or an older client must not make a surviving decision disappear
    # merely by replacing the live marker or removing the old lock.
    for name in ('guarded-turn.unknown.json', 'unknown-example.reserved', 'unknown-example.done'):
        try:
            (directory / name).lstat()
        except FileNotFoundError:
            continue
        return True
    return False


def _settled_marker(lock):
    # An interrupted replacement may be retiring an unknown turn. Neither
    # adjacent snapshot can establish which decision was intended.
    entry = Ledger._marker(lock.with_suffix('.json'))
    latest, transition = retention._head(lock, BINDING)
    _require(not transition and latest.hex() == graph.digest(entry))
    _require(entry['version'] == 2 or not _has_retirement_evidence(lock.parent))
    if separated():
        _require(entry['version'] == 1 and entry['status'] == 'pending')
    return entry


class Ledger:
    def __init__(self, lock, new):
        self.lock = lock
        self.path = lock.with_suffix('.json')
        if new:
            _require(not separated() and not os.path.lexists(self.path) and not _has_retirement_evidence(lock.parent))
            self._write(dict(version=1, id='', at=0, status='ready'), new=True)
        self.record = self._read()

    @staticmethod
    def _marker(path):
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
            info = os.fstat(stream.fileno())
            _require(_private(info) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 512)
            raw = stream.read(513)
        entry = graph.loads(raw)
        if type(entry) is dict and entry.get('version') == 2:
            graph.shape(entry, 'version id at status sourceDigest decisionDigest', 'Unknown turn')
            prior = dict(version=1, id=entry['id'], at=entry['at'], status='pending')
            _require(raw == graph.encode(entry) and type(entry['version']) is int
                     and entry['status'] == 'quarantined_unknown'
                     and type(entry['at']) is int and 0 < entry['at'] < 10**11
                     and type(entry['id']) is str and re.fullmatch('[a-f0-9]{32}', entry['id'])
                     and graph.digest(prior) == entry['sourceDigest']
                     and type(entry['decisionDigest']) is str
                     and re.fullmatch('[a-f0-9]{64}', entry['decisionDigest']))
            return entry
        graph.shape(entry, 'version id at status', 'Guarded attempt')
        _require(raw == graph.encode(entry) and type(entry['version']) is int and entry['version'] == 1
                 and type(entry['at']) is int and 0 <= entry['at'] < 10**11
                 and type(entry['id']) is str and (
                     (entry['status'] == 'ready' and entry['id'] == '' and entry['at'] == 0) or
                     (entry['status'] in ('pending', 'checked', 'acknowledged')
                      and re.fullmatch('[a-f0-9]{32}',entry['id']) and entry['at'] > 0)))
        return entry

    def _read(self):
        return _settled_marker(self.lock)

    def _write(self, entry, new=False):
        # Normal receipt transitions must never clear a retired unknown.
        _require(not separated())
        _require(new or (self.record['version'] == 1 and self._read() == self.record))
        retention.commit(self.lock, BINDING, graph.digest(entry),
                         lambda: retention.atomic(self.path, graph.encode(entry)), new=new)
        self.record = self._read()
        _require(self.record == entry)

    def pending(self):
        return self.record.copy() if self.record['status'] in ('pending', 'quarantined_unknown') else None

    def require_clear(self):
        if self.pending():
            raise StateError('prior_attempt')

    def begin(self):
        with _storage():
            self.require_clear()
            _require(self._read() == self.record)
            self._write(dict(version=1,id=secrets.token_hex(16),at=int(time.time()),status='pending'))
            self._reserved = self.record['id']

    def cancel_unsent(self):
        """Only the writer can cancel a reservation before its first write."""
        with _storage():
            _require(self.record['version'] == 1 and self.record['status'] == 'pending'
                     and self._read() == self.record and
                     getattr(self, '_reserved', None) == self.record['id'])
            self._write(dict(version=1, id='', at=0, status='ready'))

    def finish(self):
        with _storage():
            _require(self.record['version'] == 1 and self.record['status'] == 'pending'
                     and self._read() == self.record)
            self._write(dict(self.record, status='checked'))

    def acknowledge(self, expected):
        # The operator has separately checked the possible effect. Never mark
        # the turn successful, repeat a request or resume a workflow here.
        if separated() or self.record['version'] != 1 or not self.pending() or not isinstance(expected,dict) or graph.encode(expected) != graph.encode(self.record):
            raise StateError('prior_attempt')
        with _storage():
            _require(self._read() == self.record)
            self._write(dict(self.record, status='acknowledged'))


@contextmanager
def _display_turn():
    """Let an in-process display read finish before trying the real file lock.

    A short read can otherwise spend a worker attempt without sending a turn.
    Never queue provider calls, wait for another process, or relax LOCK_NB.
    """
    if not _DISPLAY.acquire(timeout=0.25):
        raise StateError('busy')
    try:
        yield
    finally:
        _DISPLAY.release()


def inspect_pending():
    """Return a verified pending receipt or None. Never create or reconcile state."""
    with inspect_locked(display=True) as pending:
        return pending


@contextmanager
def inspect_locked(*, exclusive=False, display=False):
    """Keep a stable receipt during an operator action, without repair.

    Only short, local display reads can opt in. They must not wait for a
    workspace mutex, a run lock or a provider while holding the display turn.
    """
    with ExitStack() as stack:
        if display:
            _require(not exclusive)
            # ExitStack closes the shared file descriptor before the mutex.
            stack.enter_context(_display_turn())
        with _display_turn() if exclusive else nullcontext():
            pending = _inspection(stack, exclusive)
        yield pending


def _inspection(stack, exclusive):
    with _storage():
        try:
            directory = STORE.lstat()
        except FileNotFoundError:
            return None
        _require(stat.S_ISDIR(directory.st_mode) and _private(directory))
        lock = STORE / 'guarded-turn.lock'
        # Check the lock last. A first writer must create it before either sibling.
        for path in (lock.with_suffix('.head'), lock.with_suffix('.json'), lock):
            try:
                path.lstat()
            except FileNotFoundError:
                continue
            break
        else:
            _require(os.path.samestat(directory, STORE.lstat()) and not _has_retirement_evidence(STORE)
                     and not separated())
            return None

        stream = stack.enter_context(os.fdopen(os.open(
            lock, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), 'rb'))
        fd = stream.fileno()
        info = os.fstat(fd)
        _require(stat.S_ISREG(info.st_mode) and _private(info) and info.st_nlink == 1)
        try:
            fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise StateError('busy') from None
        _require(os.path.samestat(info, lock.lstat()))
        entry = _settled_marker(lock)
        _require(os.path.samestat(info, lock.lstat()) and os.path.samestat(directory, STORE.lstat()))
        return entry if entry['status'] in ('pending', 'quarantined_unknown') else None


def automatic_inference_blocked():
    """A workspace that missed the original incident must still honor the shared hold."""
    return inspect_pending() is not None


@contextmanager
def locked():
    """Hold the same user-wide lock through postflight, also across --home roots."""
    with ExitStack() as stack:
        # Stop coordinating with polls before yielding. The exclusive flock
        # remains in force through postflight, including for other processes.
        with _display_turn(), _storage():
            STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
            info = STORE.lstat()
            _require(stat.S_ISDIR(info.st_mode) and _private(info))
            lock = STORE / 'guarded-turn.lock'
            if _has_retirement_evidence(STORE) or separated():
                _require(os.path.lexists(lock))
            flags = os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW
            try:
                fd = os.open(lock, flags | os.O_CREAT | os.O_EXCL | getattr(os, "O_EXLOCK", 0), 0o600)
                new = True
            except FileExistsError:
                fd = os.open(lock, flags)
                new = False
            stream = stack.enter_context(os.fdopen(fd, 'r+b'))
            info = os.fstat(stream.fileno())
            _require(stat.S_ISREG(info.st_mode) and _private(info) and info.st_nlink == 1)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise StateError('busy') from None
            _require(os.path.samestat(info, lock.lstat()))
            ledger = Ledger(lock, new)
        yield ledger
