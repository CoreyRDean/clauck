"""Operator-directed inspection. No assistant-controlled tool, automatic link or branch fallback."""
from pathlib import Path
import hashlib
import os
import re

import evidence_git
import evidence_media
import evidence_requests as req
import evidence_url
import graph
import privacy
import ref_files
from graph import require

_LIMIT = 16 * 1024 * 1024
_KINDS = ('file', 'folder', 'repo', 'pdf', 'image', 'url', 'text')
_SCOPE = {
    'repo': 'Read committed files from this one local ref. No fetch, current working changes, remote identity or PR status.',
    'url': 'Send this address to the site once by HTTPS. No login, query, cookies, redirects or linked resources. Up to 2 MB.',
    'file': 'Read this local text file or index supported text in this ZIP. No writes.',
    'folder': 'Index supported text recursively in this folder. Links, private and unsupported items are excluded.',
    'image': 'Recognize text locally from one PNG or JPEG. Check the words against the screenshot before using them.',
    'pdf': 'Extract local PDF text by page. Scanned pages, diagrams and layout can be missed.',
    'text': 'Use the text you supply. Studio cannot establish its origin or completeness.'}


def spec(data, previous=None):
    """Describe an exact operation without probing any path, resolving DNS or sending text."""
    graph.shape(data, 'kind locator ref excluded depth required', 'Source')
    kind, address = data['kind'], data['locator']
    require(kind in _KINDS and type(address) is str and type(data['required']) is bool
            and data['depth'] in ('light', 'deep'), 'Choose a source, depth and scope.')
    ref, excluded = data['ref'], data['excluded']
    require(type(ref) is str and type(excluded) is list and len(excluded) <= 24
            and all(type(x) is str for x in excluded) and len(set(excluded)) == len(excluded),
            'Name each excluded ref once.')
    require(kind == 'repo' or not ref and not excluded, 'Only a repository can preserve Git constraints.')
    privacy.screen(data)
    if previous:
        require(set(previous['excluded']) <= set(excluded), 'Keep every excluded ref when correcting a source.')
        require(not previous['required'] or data['required'],
                'Use a recorded exception if this source is no longer needed.')
        if previous['kind'] == 'repo':
            require(kind == 'repo', 'Supply an exact checkout for this request. Add alternatives separately.')
    if kind == 'text':
        require(address.strip() and len(address.encode()) <= 64 * 1024,
                'Paste up to 64 KiB of text. Use a file for a longer passage.')
        item = req.description(kind, 'Supplied text')
        item['origin'] = req.origin(address)
    else:
        require(address.strip() and address.isprintable() and len(address.encode()) <= 1024
                and address == address.strip(), 'Review the complete address first.')
        if kind == 'url':
            evidence_url.public_url(address)
            require(not req.is_repo(address), 'Use a local checkout and an exact ref for repository evidence.')
        else:
            if address.startswith('~/'):
                address = str(Path.home()) + address[1:]
            require(address.startswith('/') and not address.startswith('//'),
                    'Enter an absolute local path. For a repository URL, supply a local checkout and ref. '
                    'To verify a pull request, add an exported review or diff separately.')
            ref_files._parts(address[1:])
            if kind == 'repo':
                selected, branch = evidence_git._selection(ref)
                for name in excluded:
                    omit, other = evidence_git._selection(name)
                    require(omit != selected and not (branch and branch == other), 'That ref is excluded.')
                if previous and previous['ref'] and ref != previous['ref']:
                    require(evidence_git._selection(previous['ref']) == (selected, branch),
                            'This request is pinned to another ref. Add a separate source to change the scope.')
        item = req.description(kind, address, ref, excluded)
    item.update(required=data['required'], depth=data['depth'])
    return item, address, _SCOPE[kind]


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _raw(path):
    with ref_files._source(path) as (fd, kind, _):
        require(kind == 'file', 'Select a single local file.')
        return ref_files._read(fd, os.fstat(fd).st_size, _LIMIT)


def _pages(version, pages, omissions):
    entries, texts = [], {}
    for page in pages:
        name, text = page['name'], page['text']
        payload = text.encode()
        privacy.screen([name, text])
        texts[name] = (payload, page['method'])
        entries.append(dict(name=name, bytes=len(payload), sha256=_hash(payload),
                            reason='' if text.strip() else 'No text'))
    return dict(version=version, entries=entries, pages=texts, omissions=omissions)


def inventory(row, address, cancelled):
    kind = row['kind']
    if kind == 'url':
        data = evidence_url.fetch(address, cancelled)
        return _pages(data['version'], [dict(name=address, text=data['text'], method=data['method'])],
                      data['omissions'] + ['One saved response. The page may change. No links were followed.'])
    if kind == 'text':
        return _pages(_hash(address.encode()), [dict(name='Pasted text', text=address, method='operator text')],
                      ['Supplied excerpt only. Studio did not open the original.'])
    if kind in ('pdf', 'image'):
        raw = _raw(address)
        parsed = evidence_media.extract(raw, kind)
        pages = [dict(name=row['title'] + ' · page ' + str(p['number']), text=p['text'], method=p['method'])
                 for p in parsed['pages']]
        return _pages(_hash(raw), pages, parsed['omissions'])
    if kind == 'repo':
        return evidence_git.inventory(Path(address), row['ref'], row['excluded'])
    # Check the selected kind while taking the inventory under the same descriptor.
    data = ref_files.snapshot(address, expected=kind)
    return dict(version=data['sha256'], entries=data['entries'], snapshot=data,
                omissions=[] if kind == 'file' and data['kind'] == 'file' else
                ['Only eligible UTF-8 text is available. An inventory does not establish file review.'])


def summary(index):
    names = index['entries']
    eligible = [e for e in names if not e['reason'] and e['bytes']]
    missing = len(names) - len(eligible)
    notes = index['omissions'][:12]
    if missing:
        notes = notes + [str(missing) + ' excluded or empty items.']
    if len(index['omissions']) > 12:
        notes = notes + [str(len(index['omissions']) - 12) + ' additional omissions in the inventory.']
    return dict(version=index['version'], available=len(eligible), total=len(names),
                bytes=sum(e['bytes'] for e in eligible), omissions=notes)


def _read(row, address, index, names, recheck=False):
    if row['kind'] == 'repo':
        blobs = evidence_git.read(Path(address), row['ref'], row['excluded'], index['version'], names)
    elif 'snapshot' in index:
        blobs = ref_files.read_many(address, index['snapshot'], names)
    else:
        if recheck and row['kind'] in ('pdf', 'image'):
            # Bind the recognized text to the exact file. Never represent OCR as a second reading.
            require(_hash(_raw(address)) == index['version'], 'The file changed. Inspect the new version.')
        return {name:index['pages'][name] for name in names}
    return {k:(v, 'UTF-8 text') for k, v in blobs.items()}


def _window(raw, start, size):
    # Byte coordinates are half-open in the exact named text, including any BOM.
    require(0 <= start < len(raw), 'Choose a byte inside the selected text.')
    while start > 0 and (raw[start] & 0xc0) == 0x80:
        start -= 1
    end = min(len(raw), start + size)
    while end < len(raw) and (raw[end] & 0xc0) == 0x80:
        end -= 1
    return start, end, raw[start:end].decode('utf-8')


def locate(row, address, index, name, term, offset, size):
    require(type(term) is str and term.isprintable() and len(term) <= 128 or term == '',
            'Enter a short literal phrase or clear Find.')
    require(type(name) is str and type(offset) is int and offset >= 0 and type(size) is int
            and 16 <= size <= 8192, 'Choose a starting byte and 16 to 8192 bytes of text.')
    privacy.screen(term)
    items = {e['name']:e for e in index['entries'] if not e['reason'] and e['bytes']}
    if not name:
        require(term and row['depth'] == 'deep' and offset == 0, 'Choose a file or use Deep to find a phrase.')
        names, total = [], 0
        for key, entry in items.items():
            if len(names) >= 128 or total + entry['bytes'] > _LIMIT:
                break
            total += entry['bytes']
            names.append(key)
        require(names, 'Choose an individual file up to 16 MiB.')
    else:
        require(name in items, 'Select an available item from this version.')
        names = [name]
    results = _read(row, address, index, names)
    matches = []
    for key in names:
        raw, method = results[key]
        require(_hash(raw) == items[key]['sha256'], 'This source changed. Inspect the new version.')
        if term:
            # Keep offsets exact even for Unicode. Match ASCII case-insensitively.
            hit = raw.lower().find(term.encode().lower(), offset)
            if hit < 0:
                continue
            matches.append(dict(name=key, byte=hit))
        else:
            matches.append(dict(name=key, byte=offset))
    search = dict(scanned=len(names), eligible=len(items), matched=len(matches), hits=matches[:24])
    if not matches:
        return dict(search=search, passage=None, omissions=[])
    key, pos = matches[0]['name'], matches[0]['byte']
    raw, method = results[key]
    length = len(term.encode())
    require(length <= size, 'Use an excerpt large enough for the whole phrase.')
    before = min(size // 3, size - length)
    start, end, quote = _window(raw, max(0, pos - before) if term else pos, size)
    if pos + length > end:
        # A UTF-8 leading boundary can move the window left by three bytes.
        start, end, quote = _window(raw, pos, size)
    require(quote.strip(), 'No visible words here. Try another position or file.')
    p = dict(location=key, start=start, end=end, size=len(raw), quote=quote, digest=graph.digest(quote),
             contentHash=_hash(raw), method=method, verification='snapshot' if 'pages' in index else 'reread')
    if term:
        p.update(hitStart=pos, hitEnd=pos + length)
    privacy.screen(p)
    notes = list(summary(index)['omissions'])
    if start or end < len(raw):
        notes.append(f'Excerpt only. {start} earlier and {len(raw) - end} later bytes omitted.')
    if len(items) > 1:
        notes.append(f'Only this passage from 1 of {len(items)} available items is included.')
    return dict(passage=p, search=search, omissions=notes)


def verify(row, address, index, passage):
    name = passage['location']
    raw, method = _read(row, address, index, [name], True)[name]
    require(_hash(raw) == passage['contentHash'] and method == passage['method']
            and len(raw) == passage['size']
            and raw[passage['start']:passage['end']] == passage['quote'].encode(),
            'The source changed. Reopen it and choose a passage.')
