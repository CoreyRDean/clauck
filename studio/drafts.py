"""Private recovery of a builder request and its editable source.

Each immutable saved graph has one slot. The empty pin selects a new workflow.
A deletion retains only a version marker, so a delayed save cannot revive it.
Recovery never writes the library or grants permission to run the graph.
"""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import secrets
import stat

import graph as spec
import inspection
import privacy
import retention


_RECORD_LIMIT = spec.LIMIT + 40_000  # Up to six JSON bytes per request character.
_PIN = re.compile('[0-9a-f]{64}')


class Conflict(ValueError):
    """The editor must reload the slot before it can make this change."""


def _directory(path):
    info = path.lstat()
    spec.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                 and not info.st_mode & 0o077, 'Use a private Studio folder.')


def _read(path, limit):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        info = os.fstat(stream.fileno())
        spec.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                     and info.st_uid == os.getuid() and not info.st_mode & 0o077
                     and info.st_size <= limit, 'Check the private Studio file.')
        raw = stream.read(limit + 1)
        spec.require(len(raw) <= limit, 'The Studio file is too large.')
        return spec.loads(raw), info.st_mtime_ns // 1_000_000


def _check(source, intent):
    spec.require(type(intent) is str and len(intent) <= 6000, 'Use up to 6,000 request characters.')
    spec.shape(source, 'format name version nodes edges packages', 'Builder graph')
    spec.require(len(spec.encode(source)) <= spec.LIMIT, 'The graph exceeds 2 MB.')
    privacy.screen([source, intent])
    inspection.safe_numbers(source)
    if source['nodes'] == []:
        spec.require(type(source['format']) is int and source['format'] == 1
                     and type(source['name']) is str and len(source['name']) <= 120
                     and type(source['version']) is str
                     and source['edges'] == [] and source['packages'] == {},
                     'Check the empty builder graph.')
    else:
        spec.validate(source)


class Drafts:
    def __init__(self, home):
        self.home = Path(home)
        _directory(self.home)
        self.folder = self.home / 'builder-drafts'
        self.folder.mkdir(mode=0o700, exist_ok=True)
        _directory(self.folder)

    @contextmanager
    def _lock(self, exclusive):
        _directory(self.home)
        _directory(self.folder)
        fd = os.open(self.folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            yield
        finally:
            os.close(fd)

    def _path(self, pin):
        spec.require(type(pin) is str and (not pin or _PIN.fullmatch(pin)), 'Check the saved graph pin.')
        return self.folder / ((pin or 'new') + '.json')

    def _stale(self, pin):
        if not pin:
            return False
        try:
            library = self.home / 'cycles'
            _directory(library)
            source, _ = _read(library / (pin + '.json'), spec.LIMIT)
            return spec.digest(spec.validate(source)) != pin
        except (OSError, ValueError, TypeError, RecursionError, KeyError, IndexError):
            return True

    def _current(self, pin):
        path = self._path(pin)
        try:
            record, modified = _read(path, _RECORD_LIMIT)
        except FileNotFoundError:
            return dict(pin=pin, version='', graph=None, intent='', stale=self._stale(pin)), None
        spec.shape(record, 'format pin nonce graph intent version', 'Builder draft')
        version = record.pop('version')
        spec.require(type(record['format']) is int and record['format'] == 1
                     and record['pin'] == pin and version == spec.digest(record),
                     'The builder draft changed on disk.')
        source, intent = record['graph'], record['intent']
        if source is None:
            spec.require(intent == '', 'Check the deleted draft.')
        else:
            _check(source, intent)
        return dict(pin=pin, version=version, graph=source, intent=intent,
                    stale=self._stale(pin)), modified

    def load(self, pin):
        """Return the latest slot, including its version if previously deleted."""
        with self._lock(False):
            return self._current(pin)[0]

    def list(self):
        """List active drafts without exposing request text or graph bodies."""
        items, warnings = [], []
        with self._lock(False):
            for path in self.folder.glob('*.json'):
                try:
                    pin = '' if path.stem == 'new' else path.stem
                    slot, modified = self._current(pin)
                    if slot['graph'] is not None:
                        items.append(dict(pin=pin, version=slot['version'], stale=slot['stale'],
                                          modified=modified, name=slot['graph']['name']))
                except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError):
                    warnings.append('Cannot read one builder draft.')
        items.sort(key=lambda item: (-item['modified'], item['pin']))
        return dict(items=items, warnings=warnings)

    def save(self, pin, version, graph, intent):
        """Save a valid or empty graph and its exact request after a version check."""
        _check(graph, intent)
        return self._change(pin, version, graph, intent)

    def delete(self, pin, version):
        """Discard only the specified version, even if its saved source is gone."""
        return self._change(pin, version, None, '')

    def _change(self, pin, version, source, intent):
        with self._lock(True):
            slot, _ = self._current(pin)
            if version != slot['version']:
                raise Conflict('Another window changed the builder draft. Reopen it first.')
            if source is not None and slot['stale']:
                raise Conflict('The saved graph changed or is missing. Recover the draft as a copy.')
            if source is None and slot['graph'] is None:
                return slot
            record = dict(format=1, pin=pin, nonce=secrets.token_hex(16), graph=source, intent=intent)
            record['version'] = spec.digest(record)
            raw = spec.encode(record)
            spec.require(len(raw) <= _RECORD_LIMIT, 'The builder draft is too large.')
            retention.atomic(self._path(pin), raw)
            return dict(slot, version=record['version'], graph=source, intent=intent)
