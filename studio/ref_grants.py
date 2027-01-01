"""Private, single-run grants for foreground source selections."""
from contextlib import contextmanager
import fcntl
import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
import threading
import time

import graph
import ref_archive
import retention


_DAY = 86400
_MAX_RECORD = 64 * 1024 * 1024
_HEX = re.compile('[0-9a-f]{64}')


class EvidenceChanged(ValueError):
    """Safe notice from the local receipt comparison."""


class _SelectionLimit(ValueError):
    pass


def _check(ok):
    if not ok:
        raise ValueError('Invalid reference')


@contextmanager
def _safe():
    # A filesystem exception can contain an absolute path or a source name.
    try:
        yield
    except (_SelectionLimit, EvidenceChanged):
        raise
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        raise ValueError('Cannot verify the selected references. Review the sources again.') from None


def _private(info):
    _check(info.st_uid == os.getuid() and not info.st_mode & 0o077)


def _read(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        info = os.fstat(stream.fileno())
        _private(info)
        _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= _MAX_RECORD)
        raw = stream.read(info.st_size + 1)
        _check(len(raw) == info.st_size)
    value = graph.loads(raw)
    _check(type(value) is dict and raw == graph.encode(value))
    return value


def _write(path, value):
    data = graph.encode(value)
    _check(len(data) <= _MAX_RECORD)
    retention.atomic(path, data)


def _select(available, selected):
    remaining = set(selected)
    sources = {}
    for prefix, source in available.items():
        entries = []
        for entry in source['entries']:
            name = prefix + entry['name']
            if name in remaining:
                _check(entry['reason'] == '' and _HEX.fullmatch(entry['sha256']))
                entries.append(entry)
                remaining.remove(name)
        if entries:
            sources[prefix] = dict(source, entries=entries)
    _check(not remaining)
    return sources


def _documents(sources):
    import ref_files
    # All selected documents share one in-memory reader, even across archives.
    sizes = [entry['bytes'] for source in sources.values() for entry in source['entries']]
    _check(all(type(size) is int and size >= 0 for size in sizes))
    if sum(sizes) > ref_archive.MAX_TOTAL:
        raise _SelectionLimit('Select files with a combined size of up to 256 MiB.')
    result = {}
    for prefix, source in sources.items():
        snapshot = dict(source)
        path = snapshot.pop('path')
        names = [entry['name'] for entry in snapshot['entries']]
        if len(names) == 1:
            data = {names[0]: ref_files.read(path, snapshot, names[0])}
        else:
            data = ref_files.read_many(path, snapshot, names)
        for entry in snapshot['entries']:
            raw = data[entry['name']]
            _check(type(raw) is bytes and len(raw) == entry['bytes']
                   and hashlib.sha256(raw).hexdigest() == entry['sha256'])
            result[prefix + entry['name']] = raw
    return result


class Store:
    def __init__(self, home):
        self.root = Path(home).absolute() / 'references'

    @contextmanager
    def _locked(self):
        for directory in (self.root.parent, self.root):
            directory.mkdir(mode=0o700, exist_ok=True)
            info = directory.lstat()
            _private(info)
            _check(stat.S_ISDIR(info.st_mode))
        flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(self.root / 'binding.lock', flags, 0o600)
        try:
            info = os.fstat(fd)
            _private(info)
            _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def _expire(self, now):
        for path in self.root.glob('draft-*.json'):
            token = path.stem[6:]
            if _HEX.fullmatch(token) and path.lstat().st_mtime <= now - _DAY:
                # An unrelated broken draft must not block a new review.
                try:
                    draft = _read(path)
                    receipt = draft.pop('receipt', None)
                    expected = token if receipt is None else receipt
                    if graph.digest(draft) == expected and draft['created'] <= now - _DAY:
                        path.unlink()
                except (OSError, ValueError, KeyError, TypeError, RecursionError):
                    continue

    def prepare(self, paths):
        """Only the trusted operator supplies local paths."""
        import ref_files
        if type(paths) is not list or not 1 <= len(paths) <= 8:
            raise ValueError('Choose one to eight local sources.')
        with _safe():
            _check(all(type(p) is str and os.path.isabs(p) and Path(p).name for p in paths))
            with self._locked():
                self._expire(time.time())
            sources = []
            review = []
            for path in paths:
                snap = ref_files.snapshot(path, include_excluded=True)
                public = dict(kind=snap['kind'], sha256=snap['sha256'], entries=snap['entries'])
                review.append(dict(public, label=Path(path).name))
                sources.append(dict(public, path=path))
            return self._draft(review, sources=sources)

    def _draft(self, review, **origin):
        draft = dict(created=int(time.time()), nonce=secrets.token_hex(16), **origin)
        token = graph.digest(draft)
        with self._locked():
            _write(self.root / ('draft-' + token + '.json'), draft)
        return dict(token=token, sources=review, maxSelectedBytes=ref_archive.MAX_TOTAL)

    def _prior(self, occurrence, receipt):
        """Read the immutable binding only. Do not open any selected source."""
        with _safe():
            _check(_HEX.fullmatch(receipt) and re.fullmatch('[0-9a-f]{32}', occurrence))
            for directory in (self.root.parent, self.root):
                info = directory.lstat()
                _private(info)
                _check(stat.S_ISDIR(info.st_mode))
            grant = _read(self.root / ('run-' + occurrence + '.json'))
            _check(grant.pop('receipt') == receipt and grant['occurrence'] == occurrence
                   and graph.digest(grant) == receipt)
            return grant['sources']

    def replay(self, occurrence, receipt, count, *, draft=False):
        """Preview only the names in the verified binding. Preserve gaps in source IDs."""
        with _safe():
            sources = self._prior(occurrence, receipt)
            _check(type(sources) is dict and 1 <= len(sources) <= 8)
            review = []
            for prefix, source in sources.items():
                _check(re.fullmatch('S[1-8]/', prefix) and source['entries'])
                entries = [dict(name=e['name'], bytes=e['bytes'], reason=e['reason'])
                           for e in source['entries']]
                review.append(dict(prefix=prefix, label=Path(source['path']).name, entries=entries))
            _check(sum(len(item['entries']) for item in review) == count)
            if not draft:
                return dict(sources=review, maxSelectedBytes=ref_archive.MAX_TOTAL)
            with self._locked():
                self._expire(time.time())
            # Keep the receipt private and verify it again when the operator starts.
            return self._draft(review, prior=dict(occurrence=occurrence, receipt=receipt))

    def _selection(self, grant, selected):
        _check(0 <= time.time() - grant['created'] < _DAY)
        if 'prior' in grant:
            available = self._prior(**grant['prior'])
        else:
            available = {'S%d/' % n: source for n, source in enumerate(grant['sources'], 1)}
        return _select(available, selected)

    def refresh(self, token, selected):
        """Explicitly rescan previously picked roots. No new files are selected or authorized."""
        with _safe():
            _check(_HEX.fullmatch(token) and type(selected) is list and selected
                   and all(type(s) is str for s in selected) and len(set(selected)) == len(selected))
            with self._locked():
                grant = _read(self.root / ('draft-' + token + '.json'))
                _check(graph.digest(grant) == token)
                if 'prior' in grant:
                    raise EvidenceChanged('Choose the new versions in Inputs. A replay keeps its original scope.')
                before = self._selection(grant, selected)
            fresh = self.prepare([s['path'] for s in grant['sources']])
            old = {prefix + e['name']:e['sha256'] for prefix, s in before.items() for e in s['entries']}
            now = {'S%d/' % i + e['name']:e['sha256'] for i, s in enumerate(fresh['sources'], 1)
                   for e in s['entries'] if not e['reason']}
            fresh['differences'] = [dict(id=k, before=old[k], after=now.get(k)) for k in sorted(old)
                                    if old[k] != now.get(k)]
            fresh['retained'] = sorted(k for k in old if k in now)
            return fresh

    def preview_documents(self, token, selected):
        """Recheck an unconsumed selection without issuing access or accepting paths."""
        with _safe():
            _check(_HEX.fullmatch(token))
            _check(type(selected) is list and selected and all(type(s) is str for s in selected)
                   and len(set(selected)) == len(selected))
            with self._locked():
                grant = _read(self.root / ('draft-' + token + '.json'))
                _check(graph.digest(grant) == token)
                return _documents(self._selection(grant, selected))

    def bind(self, token, occurrence, selected, *, evidence=None):
        """Consume one preview. A duplicate request returns its original receipt."""
        with _safe():
            _check(_HEX.fullmatch(token) and re.fullmatch('[0-9a-f]{32}', occurrence))
            _check(type(selected) is list and selected and all(type(s) is str for s in selected)
                   and len(set(selected)) == len(selected))
            parts = [token, occurrence, sorted(selected)]
            if evidence is not None:
                parts.append(evidence.identity)
            request = graph.digest(parts)
            path = self.root / ('run-' + occurrence + '.json')
            draft = self.root / ('draft-' + token + '.json')
            with self._locked():
                published = os.path.lexists(path)
                grant = _read(path if published else draft)
                fresh = not published and graph.digest(grant) == token
                if fresh:
                    sources = self._selection(grant, selected)
                    documents = _documents(sources)
                    body = dict(request=request, occurrence=occurrence, sources=sources,
                                created=grant['created'])
                    if evidence is not None:
                        body['initialEvidence'] = evidence.capture(documents)
                    grant = dict(body, receipt=graph.digest(body))
                    # Consume the token before publication. A crash between
                    # writes allows only this exact request to finish.
                    _write(draft, grant)
                receipt = grant.pop('receipt')
                _check(grant['request'] == request and grant['occurrence'] == occurrence
                       and graph.digest(grant) == receipt)
                if not published:
                    if not fresh:
                        # A failed rename left a pending grant. Recheck the original
                        # review window and selected bytes before publication.
                        _check(0 <= time.time() - grant['created'] < _DAY)
                        _documents(grant['sources'])
                    os.rename(draft, path)
                    directory = os.open(self.root, os.O_RDONLY)
                    try:
                        os.fsync(directory)
                    finally:
                        os.close(directory)
                if evidence is not None:
                    evidence.accept(occurrence, receipt, grant['initialEvidence'])
                return receipt

    def open(self, occurrence, receipt):
        """Recheck selected bytes before each use. Never resolve a caller's path."""
        with _safe():
            return _documents(self._prior(occurrence, receipt))



class Picker:
    """Only the owning window's input pipe can register paths for preview."""

    _ticket = re.compile('[0-9a-f]{32}')
    _message = 'Choose the files again in the Studio app on your Mac.'
    _frame = 16384

    def __init__(self):
        self._ready = threading.Condition()
        self._listening = False
        self._seen = set()
        self._pending = None

    def _register(self, line):
        item = graph.loads(line.decode('utf-8'))
        graph.shape(item, 'ticket paths', 'Picker selection')
        ticket, paths = item['ticket'], item['paths']
        _check(type(ticket) is str and self._ticket.fullmatch(ticket))
        _check(type(paths) is list and 1 <= len(paths) <= 8 and
               all(type(p) is str and p.startswith('/') and len(p.encode()) <= 1024
                   and not re.search(r'[\x00-\x1f\x7f]', p) and
                   all(part not in ('', '.', '..') for part in p[1:].split('/')) for p in paths)
               and len(set(paths)) == len(paths))
        with self._ready:
            # A repeated native frame cannot replace or renew an earlier selection.
            if ticket not in self._seen and len(self._seen) < 65536:
                self._seen.add(ticket)
                self._pending = (ticket, paths, time.monotonic() + 60)
                self._ready.notify_all()

    def listen(self, stream):
        """Consume bounded JSON lines until the window closes its pipe."""
        with self._ready:
            _check(not self._listening)
            self._listening = True
        try:
            while True:
                line = stream.readline(self._frame + 1)
                if not line:
                    return
                if len(line) > self._frame or not line.endswith(b'\n'):
                    while line and not line.endswith(b'\n'):
                        line = stream.readline(self._frame + 1)
                    continue
                try:
                    self._register(line)
                except (ValueError, RecursionError, OverflowError):
                    continue  # Discard malformed frames without logging private data.
        finally:
            with self._ready:
                self._listening = False
                self._pending = None
                self._ready.notify_all()

    def preview(self, data, store):
        """Redeem a single ticket. Never accept a filename from the page."""
        if (type(data) is not dict or data.keys() != {'ticket'} or
                type(data['ticket']) is not str or not self._ticket.fullmatch(data['ticket'])):
            raise ValueError(self._message)
        ticket = data['ticket']
        with self._ready:
            # The HTTP request can arrive before Python consumes the pipe write.
            self._ready.wait_for(lambda: ticket in self._seen or not self._listening, timeout=1)
            if not self._pending or self._pending[0] != ticket:
                raise ValueError(self._message)
            _, paths, expires = self._pending
            self._pending = None
            if time.monotonic() >= expires:
                raise ValueError(self._message)
        return store.prepare(paths)
