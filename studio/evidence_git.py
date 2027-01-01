"""Read verified Git commit bytes locally. No checkout, Git process or configuration."""
from collections import Counter
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import stat
import struct
import unicodedata
import zlib

import privacy
import ref_archive
import ref_files


_MIB = 1024 * 1024
_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
_HEX = re.compile('[0-9a-f]{40}')
_BAD = ('Cannot verify the exact local commit. Choose a complete, ordinary SHA-1 checkout '
        'or supply exported files for that commit.')
_LIMIT = ('Choose a smaller checkout or export only the needed files. Limits include 16 MiB per '
          'object, 50,000 tree entries, 32 folders deep, 64 packs, 128 MiB of indexes, '
          '64 delta levels and 512 MiB of decoded data.')
_REF = ('Choose an exact local branch such as dev, a tracking ref such as refs/remotes/origin/dev, '
        'or a full 40-character lowercase commit ID. Local refs cannot establish open pull requests.')
_CHANGED = 'The selected commit changed. Review the new local inventory before reading it.'
_SUFFIXES = frozenset(('txt md markdown rst adoc json jsonl csv xml yaml yml toml ini sql html htm '
                      'css scss sass less js jsx mjs cjs ts tsx vue svelte py swift php rb go rs '
                      'java kt kts sh bash zsh c h cpp hpp cs scala ex exs dart graphql proto').split())
_PRIVATE = re.compile(r'(^|[-_. ])(env|keys?|auth|passwd|oauth|keychain|certificates?|'
                      r'cookies?|sessions?|keystore|private|apikeys?)([-_. ]|$)', re.I)


class _Error(ValueError):
    pass


def _check(ok, message=_BAD):
    if not ok:
        raise _Error(message)


def _selection(ref):
    _check(type(ref) is str and 0 < len(ref) <= 255, _REF)
    privacy.screen(ref)
    if _HEX.fullmatch(ref):
        return ref, ''
    prefix = 'refs/remotes/' if ref.startswith('refs/remotes/') else 'refs/heads/'
    branch = ref[len(prefix):] if ref.startswith(prefix) else ref
    parts = branch.split('/')
    _check((not ref.startswith('refs/') or ref.startswith(prefix))
           and (prefix == 'refs/heads/' or len(parts) >= 2)
           and len(parts) <= 32 and '..' not in branch
           and all(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', p)
                   and not p.endswith(('.', '.lock')) and p.upper() != 'HEAD' for p in parts)
           and not re.fullmatch(r'(?:pull|pulls|pr|open[-_]prs?)(?:/.*)?', branch, re.I), _REF)
    return prefix + branch, '/'.join(parts[1:]) if prefix == 'refs/remotes/' else branch


def _path(name):
    _check(type(name) is str and 0 < len(name.encode()) <= 1024 and not set('\\:') & set(name)
           and not any(unicodedata.category(c) in ('Cc', 'Cf', 'Zl', 'Zp') for c in name)
           and all(p not in ('', '.', '..') for p in name.split('/')), 'Unsafe or ambiguous source name.')
    privacy.screen(name)


@contextmanager
def _open(root, parts, *, folder=False, exact=False):
    """Use one component at a time. No repository link may redirect a lookup."""
    device = os.fstat(root).st_dev
    fd = os.dup(root)
    try:
        for i, part in enumerate(parts):
            if exact:
                with os.scandir(fd) as items:
                    for count, entry in enumerate(items, 1):
                        _check(count <= 50000, _LIMIT)
                        if entry.name == part:
                            break
                    else:
                        raise FileNotFoundError()
            directory = folder or i < len(parts) - 1
            before = os.stat(part, dir_fd=fd, follow_symlinks=False)
            _check(before.st_dev == device and (stat.S_ISDIR(before.st_mode) if directory else
                   stat.S_ISREG(before.st_mode) and before.st_nlink == 1))
            child = os.open(part, _FLAGS | (os.O_DIRECTORY if directory else 0), dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            _check(os.path.samestat(before, info) and (directory or info.st_nlink == 1))
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _checkout(path):
    _check(isinstance(path, (str, Path)))
    path = Path(path)
    _check(path.anchor == '/' and len(path.parts) > 1 and '..' not in path.parts
           and not any(p.casefold() == '.git' for p in path.parts), 'Choose an absolute checkout folder.')
    _path('/'.join(path.parts[1:]))
    # Apply the same startup-volume, hidden-component and symlink policy as local files.
    with ref_files._source(str(path)) as (checkout, kind, _):
        _check(kind == 'folder')
        info = os.stat('.git', dir_fd=checkout, follow_symlinks=False)
        _check(stat.S_ISDIR(info.st_mode), 'Choose the primary checkout with a .git directory '
               'and the exact ref, or supply exported files. Linked worktrees are not followed.')
        with _open(checkout, ['.git'], folder=True, exact=True) as git:
            yield git


def _file(root, name, limit, *, exact=False):
    with _open(root, name.split('/'), exact=exact) as fd:
        size = os.fstat(fd).st_size
        _check(size <= limit, _LIMIT)
        raw = os.pread(fd, size + 1, 0)
        _check(len(raw) == size)
        return raw


def _resolve(git, ref):
    if _HEX.fullmatch(ref):
        return ref
    try:
        raw = _file(git, ref, 128, exact=True)
    except FileNotFoundError:
        try:
            packed = _file(git, 'packed-refs', 8 * _MIB)
        except FileNotFoundError:
            raise _Error(_REF) from None
        matches = [line.partition(b' ')[0] for line in packed.splitlines()
                   if line.partition(b' ')[2] == ref.encode()]
        _check(len(matches) == 1, _REF)
        raw = matches[0]
    _check(re.fullmatch(rb'[0-9a-f]{40}\n?', raw), _REF)
    return raw[:40].decode()


def _u32(data, offset):
    return struct.unpack_from('>I', data, offset)[0]


def _locate(index, oid):
    """Search a v2 pack index without constructing a map of all objects."""
    count = _u32(index, 1028)
    lo = _u32(index, 4 + 4 * oid[0]) if oid[0] else 0
    hi = _u32(index, 8 + 4 * oid[0])
    _check(0 <= lo <= hi <= count and 1032 + count * 28 + 40 <= len(index))
    while lo < hi:
        mid = (lo + hi) // 2
        pos = 1032 + 20 * mid
        key = index[pos:pos + 20]
        if key == oid:
            offset = _u32(index, 1032 + 24 * count + 4 * mid)
            if offset & (1 << 31):
                slot = 1032 + 28 * count + 8 * (offset & 0x7fffffff)
                _check(slot + 8 <= len(index) - 40)
                offset = struct.unpack_from('>Q', index, slot)[0]
            return offset
        if key < oid:
            lo = mid + 1
        else:
            hi = mid
    return None


def _varint(data, at, value=0, shift=0):
    while shift < 56:
        byte = data[at]
        at += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, at
        shift += 7
    raise _Error(_BAD)


def _delta(base, changes, budget):
    old, at = _varint(changes, 0)
    size, at = _varint(changes, at)
    _check(old == len(base))
    budget(size)
    out = bytearray()
    while at < len(changes):
        op = changes[at]
        at += 1
        _check(op)
        if op & 128:
            offset = length = 0
            for bit in range(7):
                if op & (1 << bit):
                    if bit < 4:
                        offset |= changes[at] << (8 * bit)
                    else:
                        length |= changes[at] << (8 * (bit - 4))
                    at += 1
            length = length or 65536
            _check(offset + length <= len(base))
            out.extend(base[offset:offset + length])
        else:
            _check(at + op <= len(changes))
            out.extend(changes[at:at + op])
            at += op
        _check(len(out) <= size)
    _check(len(out) == size)
    return bytes(out)


class _Objects:
    def __init__(self, git):
        self.git = git
        self.remaining = 512 * _MIB
        self.indexes = None

    def budget(self, size):
        self.remaining -= size
        _check(self.remaining >= 0 and size <= 16 * _MIB + 64, _LIMIT)

    @contextmanager
    def locate(self, oid):
        if self.indexes is None:
            self.indexes = []
            remaining = 128 * _MIB
            with _open(self.git, ['objects', 'pack'], folder=True) as folder, os.scandir(folder) as files:
                for n, f in enumerate(files, 1):
                    _check(n <= 512, _LIMIT)
                    if not re.fullmatch(r'pack-[0-9a-f]{40}\.idx', f.name):
                        continue
                    _check(len(self.indexes) < 64, _LIMIT)
                    raw = _file(folder, f.name, remaining)
                    remaining -= len(raw)
                    _check(raw[:8] == b'\xfftOc\0\0\0\2' and raw[-40:-20].hex() == f.name[5:-4]
                           and hashlib.sha1(memoryview(raw)[:-20]).digest() == raw[-20:])
                    self.indexes.append((f.name[:-4] + '.pack', raw))
        for name, index in self.indexes:
            offset = _locate(index, oid)
            if offset is not None:
                with _open(self.git, ['objects', 'pack', name]) as fd:
                    header = os.pread(fd, 12, 0)
                    _check(header[:4] == b'PACK' and _u32(header, 4) in (2, 3)
                           and _u32(header, 8) == _u32(index, 1028)
                           and os.pread(fd, 20, os.fstat(fd).st_size - 20) == index[-40:-20])
                    yield fd, offset
                    return
        raise _Error(_BAD)

    def packed(self, fd, offset, depth):
        _check(depth <= 64, _LIMIT)
        _check(12 <= offset < os.fstat(fd).st_size - 20)
        head = os.pread(fd, 48, offset)
        kind = (head[0] >> 4) & 7
        size, at = head[0] & 15, 1
        if head[0] & 128:
            size, at = _varint(head, at, size, 4)
        self.budget(size)
        if kind == 6:  # OFS_DELTA encodes a backwards distance, most significant byte first.
            distance = head[at] & 127
            while head[at] & 128:
                at += 1
                _check(at < 19)
                distance = ((distance + 1) << 7) | (head[at] & 127)
            at += 1
            _check(distance > 0)
        elif kind == 7:
            base_id = head[at:at + 20]
            at += 20
        else:
            _check(kind in (1, 2, 3))
        inflater = zlib.decompressobj()
        raw = bytearray()
        while not inflater.eof:
            _check(at <= 17 * _MIB, _LIMIT)
            chunk = os.pread(fd, 16384, offset + at)
            _check(chunk)
            at += len(chunk)
            raw.extend(inflater.decompress(chunk, size + 1 - len(raw)))
            _check(len(raw) <= size)
        _check(len(raw) == size)
        if kind < 6:
            return (b'', b'commit', b'tree', b'blob')[kind], bytes(raw)
        if kind == 6:
            tag, base = self.packed(fd, offset - distance, depth + 1)
        else:
            tag, base = self.get(base_id, depth + 1)
        return tag, _delta(base, raw, self.budget)

    def get(self, oid, depth=0):
        _check(len(oid) == 20 and depth <= 64, _LIMIT)
        name = oid.hex()
        try:
            compressed = _file(self.git, 'objects/' + name[:2] + '/' + name[2:], 17 * _MIB)
        except FileNotFoundError:
            with self.locate(oid) as (fd, offset):
                tag, data = self.packed(fd, offset, depth)
        else:
            decoder = zlib.decompressobj()
            raw = decoder.decompress(compressed, 16 * _MIB + 65)
            self.budget(len(raw))
            _check(decoder.eof and not decoder.unused_data)
            header, sep, data = raw.partition(b'\0')
            tag = header.partition(b' ')[0]
            _check(sep and header == tag + b' ' + str(len(data)).encode())
        digest = hashlib.sha1(tag + b' ' + str(len(data)).encode() + b'\0')
        digest.update(data)
        _check(digest.digest() == oid)
        return tag, data


def _entry_reason(name, mode):
    if mode == b'120000':
        return 'symlinks skipped'
    if mode == b'160000':
        return 'submodules skipped'
    if ref_archive.metadata(name) or _PRIVATE.search(name.rsplit('/', 1)[-1]):
        return 'private or metadata entries skipped'
    if mode != b'40000' and name.rsplit('/', 1)[-1].rpartition('.')[2].casefold() not in _SUFFIXES:
        return 'unsupported file types skipped'
    return ''


def _files(store, tree, omitted, counter, prefix='', depth=0):
    _check(depth <= 32, _LIMIT)
    tag, raw = store.get(tree)
    _check(tag == b'tree')
    pos, seen = 0, set()
    while pos < len(raw):
        counter[0] += 1
        _check(counter[0] <= 50000, _LIMIT)
        space = raw.index(b' ', pos)
        end = raw.index(b'\0', space + 1)
        mode, part = raw[pos:space], raw[space + 1:end].decode()
        oid = raw[end + 1:end + 21]
        pos = end + 21
        _check(mode in (b'40000', b'100644', b'100755', b'120000', b'160000')
               and len(oid) == 20 and '/' not in part)
        name = prefix + part
        _path(name)
        key = unicodedata.normalize('NFC', part).casefold()
        _check(key not in seen, 'Case or Unicode collisions make the selected tree ambiguous.')
        seen.add(key)
        reason = _entry_reason(name, mode)
        if reason:
            omitted[reason] += 1
        elif mode == b'40000':
            yield from _files(store, oid, omitted, counter, name + '/', depth + 1)
        else:
            yield name, oid


def _inspect(path, ref, excluded, version=None, names=None):
    target, branch = _selection(ref)
    _check(type(excluded) is list and len(excluded) <= 128, 'List up to 128 exact ref exclusions.')
    blocked = [_selection(item) for item in excluded]
    _check(not any(target == item or (branch and branch == other) for item, other in blocked),
           'This ref is excluded. Choose a different, explicitly approved ref.')
    requested = None
    if names is not None:
        _check(type(names) is list and 0 < len(names) <= 16384, 'Choose 1 to 16,384 inventoried files.')
        for name in names:
            _path(name)
        requested = set(names)
        _check(len(requested) == len(names), 'Choose each file only once.')
    with _checkout(path) as git:
        commit = _resolve(git, target)
        _check(version is None or commit == version, _CHANGED)
        _check(not any(commit == item for item, _ in blocked), 'This exact commit is excluded.')
        if not branch:
            for item, other in blocked:
                if other:
                    _check(_resolve(git, item) != commit, 'This commit is an excluded branch tip.')
        store = _Objects(git)
        tag, body = store.get(bytes.fromhex(commit))
        tree = body.partition(b'\n')[0]
        _check(tag == b'commit' and re.fullmatch(rb'tree [a-f0-9]{40}', tree))
        omitted, entries, data = Counter(), [], {}
        total = 0
        for name, oid in _files(store, bytes.fromhex(tree[5:].decode()), omitted, [0]):
            if requested is not None and name not in requested:
                continue
            tag, blob = store.get(oid)
            _check(tag == b'blob')
            reason = ref_archive.content_reason(blob)
            if blob.startswith(b'version https://git-lfs.github.com/spec/'):
                reason = 'Git LFS pointer'
            if reason:
                omitted[reason + ' skipped'] += 1
                continue
            total += len(blob)
            _check(total <= 128 * _MIB and len(entries) < 16384,
                   'Choose a narrower checkout or export up to 16,384 files and 128 MiB of text.')
            entries.append(dict(name=name, bytes=len(blob), sha256=hashlib.sha256(blob).hexdigest(), reason=''))
            if requested is not None:
                data[name] = blob
        with _checkout(path) as current:
            _check(os.path.samestat(os.fstat(git), os.fstat(current))
                   and _resolve(current, target) == commit, _CHANGED)
        if requested is not None:
            _check(data.keys() == requested, 'Choose only exact text file names from this inventory.')
            return data
        notices = ['Only committed bytes from the selected local ref. Working changes are excluded.',
                   'Remote identity, current remote state and open pull requests are unverified.']
        notices.extend('%d %s.' % (n, reason) for reason, n in sorted(omitted.items()))
        return dict(ref=ref, version=commit, entries=sorted(entries, key=lambda e: e['name']),
                    omissions=notices)


def _safe(*args):
    try:
        return _inspect(*args)
    except _Error:
        raise
    except (OSError, ValueError, OverflowError, IndexError, TypeError, RecursionError, struct.error, zlib.error):
        raise ValueError(_BAD) from None


def inventory(path, ref, excluded):
    """Return screened plain file metadata for one exact local commit."""
    return _safe(path, ref, excluded)


def read(path, ref, excluded, version, names):
    """Re-resolve the selected ref before and after reading exact, verified blobs."""
    _check(type(version) is str and _HEX.fullmatch(version), _CHANGED)
    _check(type(names) is list, 'Choose files from this inventory.')
    return _safe(path, ref, excluded, version, names)
