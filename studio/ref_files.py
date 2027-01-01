"""Local reference inventories and exact reads. Paths come from the operator only."""
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
import stat
import unicodedata

import privacy
import ref_archive


MAX_ITEMS = ref_archive.MAX_ENTRIES
MAX_DEPTH = 32
MAX_TOTAL = ref_archive.MAX_TOTAL
MAX_ZIP = ref_archive.MAX_ARCHIVE
MAX_FILE = ref_archive.MAX_DOCUMENT
_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def _require(condition, message='The source changed or is unavailable. Review the source again.'):
    if not condition:
        raise ValueError(message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _parts(name):
    _require(type(name) is str and 0 < len(name.encode()) <= 1024 and '\\' not in name
             and ':' not in name and not any(unicodedata.category(c) in ('Cc', 'Cf', 'Zl', 'Zp') for c in name),
             'Choose a source with readable file names.')
    parts = name.split('/')
    _require(len(parts) <= MAX_DEPTH and not any(p in ('', '.', '..') for p in parts),
             'Choose a shallower source without empty or relative path components.')
    return parts


def _blocked(info, device, private_root=False):
    if info.st_dev != device:
        return 'Different volume'
    if not private_root and getattr(info, 'st_flags', 0) & stat.UF_HIDDEN:
        return 'Hidden item'
    if stat.S_ISDIR(info.st_mode):
        return ''
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return 'Link or special file'
    return ''


@contextmanager
def _child(parent, name, before, device, private_root=False):
    # Each lookup uses a single component under an open directory. Check both
    # sides of open to catch a replacement between stat and open.
    _require(not _blocked(before, device, private_root),
             'Choose a local file or folder without links or hidden components.')
    flags = _FLAGS | (os.O_DIRECTORY if stat.S_ISDIR(before.st_mode) else 0)
    fd = os.open(name, flags, dir_fd=parent)
    try:
        now = os.fstat(fd)
        _require(os.path.samestat(before, now) and not _blocked(now, device, private_root))
        yield fd
    finally:
        os.close(fd)


def _checkout(fd):
    try:
        os.stat('.git', dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


_CHOOSE_REPO = 'Choose Repository and confirm an exact ref for this checkout.'


@contextmanager
def _walk(parent, parts, absolute=False, *, reject_checkouts=False):
    device = os.fstat(parent).st_dev
    with ExitStack() as stack:
        for i, part in enumerate(parts):
            _require(not ref_archive.metadata(part), 'Choose a source outside private or hidden folders.')
            info = os.stat(part, dir_fd=parent, follow_symlinks=False)
            # macOS hides /private, which contains local temporary directories.
            private_root = absolute and i == 0 and part == 'private'
            parent = stack.enter_context(_child(parent, part, info, device, private_root))
            if reject_checkouts and stat.S_ISDIR(info.st_mode):
                _require(not _checkout(parent), _CHOOSE_REPO)
        yield parent


@contextmanager
def _source(path, *, reject_checkouts=False):
    try:
        _require(type(path) is str and path.startswith('/'),
                 'Choose an absolute path to a local file or folder.')
        parts = _parts(path[1:])
        _require(parts[0].casefold() not in ('volumes', 'network', 'net', 'dev', 'home'),
                 'Choose a source on the local startup volume.')
        privacy.screen(parts[-1])
        root = os.open('/', _FLAGS | os.O_DIRECTORY)
        try:
            with _walk(root, parts, absolute=True, reject_checkouts=reject_checkouts) as fd:
                kind = ('folder' if stat.S_ISDIR(os.fstat(fd).st_mode) else
                        'zip' if parts[-1].casefold().endswith('.zip') else 'file')
                yield fd, kind, parts[-1]
        finally:
            os.close(root)
    except (OSError, UnicodeError):
        raise ValueError('Cannot open this local source. Check the path and file access.') from None


def _read(fd, size, limit):
    _require(0 <= size <= limit, 'Choose a file up to 16 MiB or a ZIP up to 128 MiB.')
    before = os.fstat(fd)
    _require(before.st_size == size and stat.S_ISREG(before.st_mode) and before.st_nlink == 1)
    with os.fdopen(fd, 'rb', closefd=False) as stream:
        data = stream.read(size + 1)
    after = os.fstat(fd)
    _require(len(data) == size and after.st_nlink == 1 and after.st_size == size
             and before.st_ctime_ns == after.st_ctime_ns and before.st_mtime_ns == after.st_mtime_ns)
    return data


def _folder(root, *, reject_checkouts=False):
    entries = []
    count = total = 0
    device = os.fstat(root).st_dev

    def visit(parent, prefix):
        nonlocal count, total
        if reject_checkouts and _checkout(parent):
            _require(prefix, _CHOOSE_REPO)
            entries.append(dict(name=prefix[:-1], bytes=0, sha256='', reason=_CHOOSE_REPO))
            return
        with os.scandir(parent) as children:
            for child in children:
                count += 1
                _require(count <= MAX_ITEMS, 'Choose a folder with at most 4096 items.')
                name = prefix + child.name
                _parts(name)
                privacy.screen(name)
                reason = 'Private or generated item' if ref_archive.metadata(child.name) else ''
                size, digest = 0, ''
                if not reason:
                    info = os.stat(child.name, dir_fd=parent, follow_symlinks=False)
                    reason = _blocked(info, device)
                    if not reason and stat.S_ISDIR(info.st_mode):
                        with _child(parent, child.name, info, device) as nested:
                            visit(nested, name + '/')
                        continue
                    size = info.st_size
                    reason = reason or ref_archive.exclusion(name, size)
                if not reason:
                    total += size
                    _require(total <= MAX_TOTAL, 'Choose a folder with up to 256 MiB of supported files.')
                    with _child(parent, child.name, info, device) as fd:
                        data = _read(fd, size, MAX_FILE)
                    reason = ref_archive.content_reason(data)
                    if not reason:
                        digest = _sha(data)
                    del data
                entries.append(dict(name=name, bytes=size, sha256=digest, reason=reason))
        if reject_checkouts:
            _require(not _checkout(parent), _CHOOSE_REPO)

    visit(root, '')
    entries.sort(key=lambda e: e['name'])
    manifest = json.dumps(entries, sort_keys=True, separators=(',', ':')).encode()
    result = dict(kind='folder', entries=entries, sha256=_sha(manifest))
    if reject_checkouts:
        result['rejectCheckouts'] = True
    return result


def snapshot(path, *, include_excluded=False, expected=None):
    """Review a private path locally. Retain only relative names, sizes, reasons and digests."""
    with _source(path, reject_checkouts=expected == 'folder') as (fd, kind, name):
        if expected is not None:
            _require((expected == 'folder') == (kind == 'folder'), 'Select the matching source type.')
        if kind == 'folder':
            return _folder(fd, reject_checkouts=expected == 'folder')
        size = os.fstat(fd).st_size
        if kind == 'zip':
            data = _read(fd, size, MAX_ZIP)
            return dict(kind=kind, sha256=_sha(data), entries=ref_archive.inspect_zip(data))
        reason = ref_archive.exclusion(name, size)
        if not reason:
            data = _read(fd, size, MAX_FILE)
            reason = ref_archive.content_reason(data)
        _require(not reason or include_excluded, reason)
        digest = '' if reason else _sha(data)
        return dict(kind=kind, sha256=digest,
                    entries=[dict(name=name, bytes=size, sha256=digest, reason=reason)])


def read_many(path, snapshot, names):
    """Reopen a trusted receipt. Folder receipts may retain only the approved entries."""
    _require(type(names) is list and 0 < len(names) <= MAX_ITEMS
             and all(type(n) is str for n in names) and len(set(names)) == len(names))
    _require(type(snapshot) is dict and type(snapshot.get('entries')) is list
             and len(snapshot['entries']) <= MAX_ITEMS and type(snapshot.get('sha256')) is str
             and snapshot.get('kind') in ('file', 'folder', 'zip')
             and all(type(e) is dict and type(e.get('name')) is str and
                     type(e.get('sha256')) is str and 'bytes' in e and 'reason' in e
                     for e in snapshot['entries']))
    pins = {e['name']: e for e in snapshot['entries']}
    _require(len(pins) == len(snapshot['entries']) and all(
        n in pins and pins[n]['reason'] == '' and type(pins[n]['bytes']) is int
        and 0 <= pins[n]['bytes'] <= MAX_FILE for n in names))
    _require(sum(pins[n]['bytes'] for n in names) <= MAX_TOTAL)
    result = {}
    guard = snapshot['kind'] == 'folder' and snapshot.get('rejectCheckouts') is True
    with _source(path, reject_checkouts=guard) as (fd, kind, base):
        _require(kind == snapshot['kind'])
        if kind == 'zip':
            data = _read(fd, os.fstat(fd).st_size, MAX_ZIP)
            _require(_sha(data) == snapshot['sha256'])
            result = ref_archive.read_many_zip(data, names)
            _require(result.keys() == set(names))
        else:
            for name in names:
                size = pins[name]['bytes']
                _require(not ref_archive.exclusion(name, size))
                if kind == 'file':
                    _require(name == base and pins[name]['sha256'] == snapshot['sha256'])
                    result[name] = _read(fd, size, MAX_FILE)
                else:
                    with _walk(fd, _parts(name), reject_checkouts=guard) as child:
                        result[name] = _read(child, size, MAX_FILE)
        for name, data in result.items():
            _require(len(data) == pins[name]['bytes'] and _sha(data) == pins[name]['sha256'])
    return result


def read(path, snapshot, name):
    return read_many(path, snapshot, [name])[name]
