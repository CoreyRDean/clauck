"""Bounded, in-memory ZIP references. No paths are opened or extracted."""
import hashlib
import re
import stat
import struct
import unicodedata
import zlib

import privacy


MAX_ARCHIVE = 128 * 1024**2
MAX_ENTRIES = 4096
MAX_TOTAL = 256 * 1024**2
MAX_DOCUMENT = 16 * 1024**2
_EXTENSIONS = frozenset('txt md markdown json jsonl csv rst ts tsx py js jsx swift'.split())
_PRIVATE = {'__macosx', '__pycache__', 'node_modules', 'venv'}
_SECRET = re.compile(r'(?:^|[._ -])(?:credentials?|secrets?|passwords?|tokens?|id_(?:rsa|dsa|ecdsa|ed25519)|'
                     r'private[_-]?key|api[_-]?key)(?:$|[._ -])')
_CONTROL = re.compile(r'[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f]')


def metadata(name: str) -> bool:
    return any(part.startswith('.') or part in _PRIVATE or _SECRET.search(part)
               for part in name.casefold().split('/'))


def exclusion(name: str, size: int) -> str:
    if metadata(name):
        return 'Metadata or private file'
    _, dot, suffix = name.rpartition('/')[2].rpartition('.')
    if not dot or suffix.casefold() not in _EXTENSIONS:
        return 'Unsupported file type'
    if size > MAX_DOCUMENT:
        return 'Document exceeds 16 MiB'
    return ''


def content_reason(data: bytes) -> str:
    try:
        text = data.decode('utf-8')
        if _CONTROL.search(text):
            return 'Binary content'
        privacy.screen(text)
    except UnicodeDecodeError:
        return 'Invalid UTF-8'
    except privacy.Sensitive:
        return 'Possible credential'
    return ''


def _check(valid):
    if not valid:
        raise ValueError('Invalid, ambiguous or unsafe ZIP. Use a single standard ZIP with unique relative paths.')


def _register(raw, directory, seen, explicit):
    _check(0 < len(raw) <= 1024)
    try:
        name = raw.decode('utf8')
        privacy.screen(name)
    except (UnicodeError, privacy.Sensitive):
        raise ValueError('ZIP contains a sensitive or unreadable path.') from None
    _check('\\' not in name and ':' not in name and
           not any(unicodedata.category(c) in ('Cc', 'Cf', 'Zl', 'Zp') for c in name))
    parts = (name[:-1] if directory else name).split('/')
    _check(len(parts) <= 64 and name not in explicit)
    explicit.add(name)
    # Include implied directories. Reject aliases and file/directory conflicts
    # in either order, but allow a later explicit directory record.
    tree = seen
    for i, part in enumerate(parts):
        _check(part and part == part.strip() and not part.endswith('.'))
        key = unicodedata.normalize('NFC', part.casefold())
        folder = directory or i < len(parts) - 1
        original, tree = tree.setdefault(key, (part, {} if folder else None))
        _check(original == part and (tree is not None) == folder)
    return name


def _extra(extra, raw):
    extra = memoryview(extra)
    while extra:
        _check(len(extra) >= 4)
        kind, length = struct.unpack_from('<HH', extra)
        _check(4 + length <= len(extra) and kind != 1)  # ZIP64 is outside this profile.
        if kind == 0x7075:  # Alternate Unicode path
            _check(extra[9:4+length] == raw)
        extra = extra[4+length:]


def _members(data):
    # Check the count before allocating entries. ZipFile builds the full
    # directory in its constructor, even if the stated count is smaller.
    if type(data) is not bytes or len(data) > MAX_ARCHIVE:
        raise ValueError('Choose a ZIP up to 128 MiB.')
    end = data.rfind(b'PK\x05\x06', max(0, len(data) - 65557))
    _check(0 <= end <= len(data) - 22)
    disk, first, count, total, length, start, comment = struct.unpack_from('<4H2LH', data, end+4)
    _check(disk == first == 0 and count == total and start + length == end and end + 22 + comment == len(data))
    if count > MAX_ENTRIES:
        raise ValueError('ZIP exceeds 4096 entries.')
    pos, expanded = start, 0
    seen, explicit, members, spans = {}, set(), [], []
    hidden = set()
    for _ in range(count):
        _check(pos + 46 <= end and data[pos:pos+4] == b'PK\x01\x02')
        flags, method, crc, packed, size, n, x, c, disk, attrs, local = struct.unpack_from(
            '<HH4xLLLHHHH2xLL', data, pos + 8)
        pos += 46
        _check(disk == 0 and pos + n + x + c <= end and not flags & ~0x80e)
        raw = data[pos:pos+n]
        directory = raw.endswith(b'/')
        name = _register(raw, directory, seen, explicit)
        _extra(data[pos+n:pos+n+x], raw)
        pos += n + x + c
        kind = stat.S_IFMT(attrs >> 16)
        _check(kind in (0, stat.S_IFDIR if directory else stat.S_IFREG))
        _check(directory or not attrs & 0x10)
        if attrs & stat.FILE_ATTRIBUTE_HIDDEN:
            hidden.add(name)
        _check(not directory or (size == crc == 0))
        expanded += size
        if expanded > MAX_TOTAL:
            raise ValueError('ZIP exceeds 256 MiB of uncompressed data.')

        _check(local + 30 <= start and data[local:local+4] == b'PK\x03\x04')
        lf, lm, lc, lp, ls, ln, lx = struct.unpack_from('<HH4xLLLHH', data, local+6)
        begin = local + 30 + ln + lx
        stop = begin + packed
        _check((lf, lm) == (flags, method) and stop <= start and data[local+30:local+30+ln] == raw)
        _extra(data[local+30+ln:begin], raw)
        _check(method != 0 or packed == size)
        if flags & 8:
            _check(all(v in (0, expected) for v, expected in zip((lc, lp, ls), (crc, packed, size))))
            if data[stop:stop+4] == b'PK\x07\x08':
                stop += 4
            _check(stop + 12 <= start and struct.unpack_from('<LLL', data, stop) == (crc, packed, size))
            stop += 12
        else:
            _check((lc, lp, ls) == (crc, packed, size))
        spans.append((local, stop))
        if not directory:
            members.append((name, size, crc, method, memoryview(data)[begin:begin+packed]))
    _check(pos == end)
    cursor = 0
    for begin, stop in sorted(spans):
        _check(cursor == begin)
        cursor = stop
    _check(cursor == start)
    # A hidden directory record can follow its children in the central directory.
    def is_hidden(name):
        return name in hidden or any(name[:m.end()] in hidden for m in re.finditer('/', name))

    return [(*entry, is_hidden(entry[0])) for entry in members]


def _document(name, size, crc, method, body, hidden):
    if hidden:
        return 'Hidden item', b''
    reason = exclusion(name, size)
    if reason:
        return reason, b''
    if method == 0:
        data = bytes(body)
    elif method == 8:
        # Detect understated lengths, including a valid CRC of a prefix.
        stream = zlib.decompressobj(-15)
        try:
            data = stream.decompress(body, size + 1)
        except zlib.error:
            raise ValueError('Corrupt ZIP document.') from None
        _check(stream.eof and not stream.unused_data and not stream.unconsumed_tail)
    else:
        return 'Unsupported ZIP compression', b''
    _check(len(data) == size and zlib.crc32(data) == crc)
    return content_reason(data), data


def inspect_zip(data: bytes) -> list:
    rows = []
    for member in _members(data):
        name, size = member[:2]
        reason, raw = _document(*member)
        rows.append(dict(name=name, bytes=size, reason=reason,
                         sha256='' if reason else hashlib.sha256(raw).hexdigest()))
    return rows


def read_many_zip(data: bytes, names: list) -> dict:
    if (type(names) is not list or len(names) > MAX_ENTRIES or
            any(type(n) is not str for n in names) or len(set(names)) != len(names)):
        raise ValueError('Choose unique ZIP documents.')
    members = {entry[0]: entry for entry in _members(data)}
    result = {}
    for name in names:
        if name not in members:
            raise ValueError('Missing ZIP document.')
        reason, raw = _document(*members[name])
        if reason:
            raise ValueError(reason)
        result[name] = raw
    return result


def read_zip(data: bytes, name: str) -> bytes:
    return read_many_zip(data, [name])[name]
