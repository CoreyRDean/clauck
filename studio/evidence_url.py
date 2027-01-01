"""One anonymous GET after the caller consumes approval for this exact URL.

The injected transport is a trusted offline test seam. Treat all returned text
as untrusted evidence, never markup, instructions, or authority to fetch links.
"""
import hashlib
from html.parser import HTMLParser
import json
import re
import threading
import time

import api_call
import privacy

MAX_BYTES = api_call.MAX_BYTES
TIMEOUT = 30
_INVALID = ('Choose a public HTTPS document on port 443. Remove credentials, '
            'query, fragment, path escapes and private addresses.')
_PATH = re.compile(r'[A-Za-z0-9._~/-]*')
_MIME = re.compile(r'(text/plain|text/html|application/json)'
                   r'(?:\s*;\s*charset\s*=\s*(?:"(utf-8|us-ascii)"|(utf-8|us-ascii)))?', re.I | re.ASCII)
_SECRET = re.compile(r'(?:^|[._~-])(?:access[-_]?token|api[-_]?key|auth|bearer|cookie|credentials?|'
                     r'key|oauth|password|passwd|secret|session(?:id)?|sig(?:nature)?|token)(?:$|[._~-])',
                     re.I | re.ASCII)


class FetchError(ValueError):
    def __init__(self, message, attempted=False):
        super().__init__(message)
        self.attempted = attempted


def public_url(url: str) -> str:
    """Validate locally without resolving the name or normalizing the approved string."""
    if type(url) is not str or not url.startswith('https://') or len(url) > MAX_BYTES:
        raise FetchError(_INVALID)
    authority, _, path = url[8:].partition('/')
    host = authority.removesuffix(':443')
    if (len(host) > 253 or not api_call._HOST.fullmatch(host)
            or host.lower().endswith(('.local', '.internal', '.localhost', '.arpa', '.onion',
                                      '.localdomain', '.home', '.lan', '.corp', '.intranet'))
            or not _PATH.fullmatch(path) or path.startswith('/') or '//' in path):
        raise FetchError(_INVALID)
    for part in host.split('.') + path.split('/'):
        if (part in ('.', '..') or _SECRET.search(part)
                or re.search(r'[A-Za-z0-9]{32,}', part)):
            raise FetchError(_INVALID)
    try:
        privacy.screen(url)
    except ValueError:
        raise FetchError(_INVALID) from None
    return url


class _Text(HTMLParser):
    """Extract static character data. This is not a browser or a sanitizer."""
    _skip = {'head', 'script', 'style', 'template', 'noscript', 'iframe', 'object',
             'canvas', 'svg', 'math', 'audio', 'video'}
    _void = set('area base br col embed hr img input link meta param source track wbr'.split())
    _blocks = set('article aside blockquote br div footer h1 h2 h3 h4 h5 h6 header hr '
                  'li main nav ol p pre section table td th tr ul'.split())

    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.append(tag)
            return
        if tag in self._blocks:
            self.parts.append('\n')
        if tag not in self._void and (tag in self._skip or 'hidden' in dict(attrs)):
            self.hidden.append(tag)

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag in self._blocks:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _invalid_json(_):
    raise ValueError()


def _unique(items):
    result = dict(items)
    if len(items) != len(result):
        raise ValueError()
    return result


def _document(url, status, mime, raw):
    if type(status) is not int or status != 200:
        raise FetchError('Expected a complete HTTP 200 document. No redirects or retries.', True)
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise FetchError('Expected a nonempty document of at most 2 MB.', True)
    match = _MIME.fullmatch(mime.strip())
    if not match:
        raise FetchError('Choose UTF-8 plain text, HTML or JSON without additional media parameters.', True)
    kind = match[1].lower()
    codec = (match[2] or match[3] or 'utf-8').lower()
    text = raw.decode('utf-8-sig' if codec == 'utf-8' else 'ascii')
    omissions = ['UTF-8 byte order mark removed.'] if raw.startswith(b'\xef\xbb\xbf') else []
    if text.startswith('\ufeff') or re.search(r'[\x00-\x08\x0b\x0e-\x1f\x7f]', text):
        raise ValueError()
    if kind == 'text/html':
        parser = _Text()
        parser.feed(text)
        parser.close()
        text = '\n'.join(line.strip() for line in ''.join(parser.parts).splitlines() if line.strip())
        omissions.append('Static HTML text only. Markup, metadata, scripts, styles, hidden sections '
                         'and embedded media are omitted. Layout and whitespace may differ. '
                         'CSS visibility is not evaluated. No links or dynamic content loaded.')
    elif kind == 'application/json':
        # Keep the original representation. Never round large numbers or flatten objects.
        privacy.screen(json.loads(text, parse_constant=_invalid_json, object_pairs_hook=_unique,
                                  parse_int=str, parse_float=str))
    if not text.strip() or len(text.encode('utf-8')) > MAX_BYTES:
        raise FetchError('No usable text within 2 MB. Choose another document.', True)
    privacy.screen(text)
    return dict(url=url, version=hashlib.sha256(raw).hexdigest(), bytes=len(raw),
                text=text, method=kind, omissions=omissions)


def fetch(url: str, cancelled=lambda: False, *, transport=None) -> dict:
    """Trusted test transport(url, stopped) returns (HTTP status, Content-Type, bytes)."""
    url = public_url(url)
    deadline = time.monotonic() + TIMEOUT
    attempted = False

    def stopped():
        return time.monotonic() >= deadline or cancelled()

    try:
        if stopped():
            raise FetchError('Document retrieval stopped before dispatch.')
        if transport is None:
            response = _https(url, stopped, deadline)
        else:
            attempted = True
            response = transport(url, stopped)
        attempted = True
        if stopped():
            raise FetchError('Document retrieval stopped. No retry was made.', True)
        result = _document(url, *response)
        if stopped():
            raise FetchError('Document retrieval stopped. No retry was made.', True)
        return result
    except privacy.Sensitive:
        raise FetchError('Possible credential in the document. Choose a public source without secrets.',
                         attempted) from None
    except FetchError:
        raise
    except Exception:
        raise FetchError('Document unavailable, invalid or potentially sensitive. No retry was made.',
                         attempted) from None


def _https(url, stopped, deadline):
    import https_broker as broker

    authority, _, path = url[8:].partition('/')
    host = authority.removesuffix(':443')
    try:
        ip = broker.public_ip(broker.resolve(host + '.', deadline, stopped))
    except Exception:
        raise FetchError('Could not verify public IPv4 addresses for this host. No GET was sent.') from None
    if stopped():
        raise FetchError('Document retrieval stopped before dispatch.')
    try:
        channel = broker.dial(host, ip, deadline)
    except Exception:
        raise FetchError('Could not verify the HTTPS connection. No GET was sent.') from None
    done = threading.Event()
    attempted = False

    def interrupt():
        while not done.wait(.05):
            try:
                if not stopped():
                    continue
            except Exception:
                pass
            channel.interrupt()
            return

    try:
        try:
            if not channel.alive() or stopped():
                raise ValueError()
            http = channel.http
            http.set_debuglevel(0)
            http.sock.settimeout(max(0, deadline - time.monotonic()))
            http.putrequest('GET', '/' + path, skip_host=True, skip_accept_encoding=True)
            http.putheader('Host', authority)
            http.putheader('Accept', 'text/plain, text/html, application/json')
            http.putheader('Accept-Encoding', 'identity')
            http.putheader('Connection', 'close')
            channel._reading = http.sock
            watcher = threading.Thread(target=interrupt, daemon=True)
            watcher.start()
            try:
                if stopped() or not channel.alive():
                    raise ValueError()
                attempted = True
                http.endheaders()
                with http.getresponse() as reply:
                    types = reply.headers.get_all('Content-Type', [])
                    if (reply.status != 200 or len(types) != 1 or 'Content-Range' in reply.headers
                            or not (reply.chunked or reply.length is not None)):
                        raise ValueError()
                    status, raw = api_call._read_reply(reply, MAX_BYTES)
                    return status, types[0], raw
            finally:
                done.set()
                watcher.join()
                channel._reading = None
        finally:
            channel.close()
    except Exception:
        raise FetchError('Could not verify a complete public HTTPS document. No redirect or retry.',
                         attempted) from None
