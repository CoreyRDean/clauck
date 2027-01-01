"""Immutable, inert imports. History is never a journal, a grant or a trigger.

A local converter supplies reviewed data directly to install(). The request
surface accepts identifiers only. CLI and MCP can inspect the catalog and file
receipts. Only a person in the window can preview a selected original.
"""
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

import graph
import privacy
from retention import atomic

_HASH = re.compile(r'[a-f0-9]{64}')
_MAX_FILE = 8_000_000
_MAX_INDEX = 3_000_000
_KINDS = ('definition', 'settings', 'log', 'state', 'previous')
_ISSUE = 'This import is missing or has changed. Check the private backup.'


def _check(ok):
    graph.require(ok, _ISSUE)


def _pin(value):
    _check(type(value) is str and _HASH.fullmatch(value))
    return value


def _private(info):
    return info.st_uid == os.getuid() and not (info.st_mode & 0o077)


def _directory(path):
    info = path.lstat()
    _check(stat.S_ISDIR(info.st_mode) and _private(info))
    return path


def _read(path, size, sha):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        info = os.fstat(stream.fileno())
        _check(_private(info) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
               and info.st_size <= size)
        raw = stream.read(size + 1)
        _check(len(raw) <= size and hashlib.sha256(raw).hexdigest() == sha)
        return raw


def _line(text, limit=240):
    return type(text) is str and 0 < len(text) <= limit and text.isprintable()


def validate(index):
    graph.shape(index, 'format label items records settings', 'Import')
    _check(type(index['format']) is int and index['format'] == 1 and _line(index['label'], 80))
    items, records, settings = (index[k] for k in ('items', 'records', 'settings'))
    _check(type(items) is list and 1 <= len(items) <= 256 and type(records) is list
           and len(records) <= 10000 and type(settings) is list and len(settings) <= 32)
    _check(all(_line(s, 500) for s in settings))
    keys = set()
    for item in items:
        graph.shape(item, 'key name pin note cron timezone', 'Imported Cycle')
        key = item['key']
        _check(type(key) is str and graph.SLUG.fullmatch(key) and key not in keys)
        keys.add(key)
        _check(_line(item['name'], 100) and _line(item['note'], 800))
        if item['pin'] is not None:
            _pin(item['pin'])
        cron = item['cron']
        if cron is None:
            _check(item['timezone'] is None)
        else:
            _check(item['pin'] is not None and _line(cron, 120) and _line(item['timezone'], 100))
    distinct = set()
    for row in records:
        graph.shape(row, 'key kind name bytes sha256 time exit', 'Import record')
        _check(type(row['key']) is str and row['key'] in keys and row['kind'] in _KINDS)
        _check(_line(row['name']) and row['name'] not in distinct)
        distinct.add(row['name'])
        _check(type(row['bytes']) is int and 0 <= row['bytes'] <= _MAX_FILE)
        _pin(row['sha256'])
        _check(type(row['time']) is int and 0 <= row['time'] < 253402300800)
        code = row['exit']
        _check(code is None or (row['kind'] == 'log' and type(code) is int and 0 <= code <= 255))
    privacy.screen(index)
    _check(len(graph.encode(index)) <= _MAX_INDEX)
    return index


def _root(home):
    return _directory(Path(home)) / 'transfers'


def _load(home, batch):
    base = _directory(_directory(_root(home)) / _pin(batch))
    index = validate(graph.loads(_read(base / 'index.json', _MAX_INDEX, batch)))
    return index, _directory(base / 'objects')


def _original(folder, row):
    raw = _read(folder / row['sha256'], row['bytes'], row['sha256'])
    _check(len(raw) == row['bytes'])
    return raw


def verify(home, batch):
    index, folder = _load(home, batch)
    for row in index['records']:
        _original(folder, row)
    return len(index['records'])


def install(home, index, objects):
    """Publish an exact, preselected batch once. No reads from caller-supplied paths."""
    raw = graph.encode(validate(index))
    batch = hashlib.sha256(raw).hexdigest()
    expected = {row['sha256'] for row in index['records']}
    _check(type(objects) is dict and expected == set(objects))
    _check(sum(map(len, objects.values())) <= 128_000_000)
    for row in index['records']:
        data = objects[row['sha256']]
        _check(type(data) is bytes and len(data) == row['bytes']
               and hashlib.sha256(data).hexdigest() == row['sha256'])
    root = _root(home)
    root.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(_directory(root), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if not os.path.lexists(root / batch):
            stage = Path(tempfile.mkdtemp(prefix='.incoming-', dir=root))
            try:
                (stage / 'objects').mkdir(mode=0o700)
                for key, data in objects.items():
                    atomic(stage / 'objects' / key, data)
                atomic(stage / 'index.json', raw)
                os.rename(stage, root / batch)
                os.fsync(fd)
            finally:
                if stage.exists():
                    shutil.rmtree(stage)
        verify(home, batch)
        return batch
    finally:
        os.close(fd)


def batches(home):
    root = _root(home)
    result, issues = [], 0
    if os.path.lexists(root):
        for entry in sorted(_directory(root).iterdir()):
            if not _HASH.fullmatch(entry.name):
                continue
            try:
                index, _ = _load(home, entry.name)
                counts = {item['key']: dict(files=0, logs=0) for item in index['items']}
                for row in index['records']:
                    counts[row['key']]['files'] += 1
                    counts[row['key']]['logs'] += int(row['kind'] == 'log')
                items = [dict(item, **counts[item['key']]) for item in index['items']]
                result.append(dict(batch=entry.name, label=index['label'], settings=index['settings'],
                                   items=items))
            except (OSError, ValueError, RecursionError):
                issues += 1
    return dict(batches=result, unreadable=issues)


def history(home, batch, key):
    index, _ = _load(home, batch)
    _check(any(item['key'] == key for item in index['items']))
    return dict(records=[dict(row, id=i) for i, row in enumerate(index['records']) if row['key'] == key])


def preview(home, data):
    graph.shape(data, 'batch id sha256', 'View original')
    index, folder = _load(home, data['batch'])
    n = data['id']
    _check(type(n) is int and 0 <= n < len(index['records']))
    row = index['records'][n]
    _check(row['sha256'] == data['sha256'])
    raw = _original(folder, row)
    graph.require(len(raw) <= 1_000_000, 'This record is too large to preview. Use the private backup.')
    try:
        text = raw.decode()
        privacy.screen(text)
    except (UnicodeError, privacy.Sensitive):
        raise ValueError('This record may contain private credentials or binary data. Preview is off.') from None
    return dict(text=text, sha256=row['sha256'])
