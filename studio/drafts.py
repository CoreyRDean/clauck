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


# The window accepts a 4.1 MB request. Reserve room for a full graph, an
# independently editable request and the versioned local envelope.
_RECORD_LIMIT = 2 * spec.LIMIT + 1024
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
    spec.require(type(intent) is str and len(spec.encode(intent)) <= spec.LIMIT,
                 'The draft request exceeds 2 MB as JSON. Keep a copy and save a smaller section.')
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


# Explicit, immutable window copies. Keep the existing draft slots, CLI
# responses and proposal receipts independent of this opt-in history.
def _check_copy(value):
    spec.shape(value, 'graph intent lines compare selected range', 'Builder conversation')
    source, intent = value['graph'], value['intent']
    _check(source, intent)
    privacy.screen(value)
    rows = value['lines']
    spec.require(type(rows) is list and all(
        type(row) is list and len(row) == 2 and all(type(field) is str for field in row)
        for row in rows), 'Check the visible conversation.')
    # No callback data, questions to append, run tickets, grants or accounts.
    pair = value['compare']
    if pair is not None:
        spec.shape(pair, 'base reply request', 'Earlier changes')
        base = source if pair['base'] is None else pair['base']
        _check(base, pair['request'])
        _check(pair['reply'], '')
        spec.validate(pair['reply'], proposal=True, api_base=base)
    selected = value['selected']
    spec.require(selected is None or
                 type(selected) is int and 0 <= selected < len(source['edges']) or
                 type(selected) is str and any(n['id'] == selected for n in source['nodes']),
                 'Select a current step or connection.')
    span = value['range']
    spec.require(type(span) is list and len(span) == 3 and
                 type(span[0]) is int and type(span[1]) is int and
                 0 <= span[0] <= span[1] <= len(intent.encode('utf-16-le')) // 2 and
                 span[2] in ('forward', 'backward', 'none'), 'Check the cursor position.')


def conversation(home, op, data):
    """Save or inspect only a local conversation. Loading has no run effects."""
    fields = {'conversation-list': '', 'conversation-keep': 'copy',
              'conversation-open': 'key', 'conversation-delete': 'key'}
    spec.shape(data, fields[op], 'Private Builder copy')
    store = Drafts(home)
    # Same incoming HTTP limit, plus the local version and nonce on disk.
    limit = 4_100_000 + 1024

    def path(key):
        spec.require(type(key) is str and _PIN.fullmatch(key), 'Choose a saved conversation.')
        return store.folder / (key + '.conversation')

    def read(key):
        try:
            record, modified = _read(path(key), limit)
        except FileNotFoundError:
            raise Conflict('This copy is gone. Refresh the list.') from None
        spec.shape(record, 'format nonce copy', 'Conversation record')
        spec.require(type(record['format']) is int and record['format'] == 1 and
                     spec.digest(record) == key, 'The saved conversation changed on disk.')
        _check_copy(record['copy'])
        return record['copy'], modified

    with store._lock(op in ('conversation-keep', 'conversation-delete')):
        if op == 'conversation-list':
            items, warnings = [], []
            for file in store.folder.glob('*.conversation'):
                try:
                    item, modified = read(file.stem)
                    items.append(dict(key=file.stem, name=item['graph']['name'], modified=modified,
                                      changes=item['compare'] is not None, lines=len(item['lines'])))
                except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError):
                    warnings.append('Cannot read one Builder conversation.')
            items.sort(key=lambda item: (-item['modified'], item['key']))
            return dict(items=items, warnings=warnings)
        if op == 'conversation-keep':
            _check_copy(data['copy'])
            record = dict(format=1, nonce=secrets.token_hex(16), copy=data['copy'])
            raw = spec.encode(record)
            spec.require(len(raw) <= limit, 'This conversation exceeds the local request size.')
            key = spec.digest(record)
            target = path(key)
            spec.require(not os.path.lexists(target), 'Choose a new copy.')
            retention.atomic(target, raw)
            item, _ = read(key)
            return dict(key=key, copy=item)
        item, _ = read(data['key'])
        if op == 'conversation-delete':
            path(data['key']).unlink()
            return dict(deleted=data['key'])
        return dict(key=data['key'], copy=item)
