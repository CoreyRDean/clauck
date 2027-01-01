"""One API call. The Studio window owns one-shot consent, dispatch and recovery.

A graph supplies a template, never a credential or permission to send. Mock
execution does not import the network adapter. Only selected fields may leave
this module. Treat every real transport error as potentially post-dispatch.
"""
import re
import threading
import time
from urllib.parse import quote, unquote

import graph
import privacy

_SAFE_INTEGER = (1 << 53) - 1  # Largest consecutive integer in the JSON client.
MAX_TIMEOUT = _SAFE_INTEGER
MAX_BYTES = graph.LIMIT
_KEYS = 'method url headers body auth fields timeout maxBytes mock sample'
_METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')
_PARAM = re.compile(r'\{([^{}]*)\}|[{}]')
_HOST = re.compile(r'(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}')
_HEADER = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_MANAGED = {'host', 'connection', 'keep-alive', 'content-length', 'content-encoding',
            'transfer-encoding', 'te', 'trailer', 'upgrade', 'expect', 'accept-encoding',
            'forwarded', 'x-http-method-override', 'x-method-override', 'x-http-method'}
_SENSITIVE = re.compile(r'(?:auth(?:entication|orization)?|cookie|password|passwd|credential|'
                        r'api[-_ ]?key|token|secret|signature|session[-_ ]?id|private[-_ ]?key)$', re.I)
_CREDENTIAL_PARAM = re.compile(r'(?:^|[-_ ])(?:auth(?:entication|orization)?|bearer|cookie|password|'
                               r'api[-_ ]?key|token|secret|signature|session)(?:$|[-_ ])', re.I)
_MISSING = object()
_URL_ERROR = 'Use a fixed public HTTPS DNS name on port 443 without credentials or fragments.'
_SECRET_ERROR = 'Keep credentials out of saved values. Use one-time bearer access instead.'


class UnknownOutcome(ValueError):
    """The destination may have processed the request. Do not retry implicitly."""


def _require(ok, message):
    if not ok:
        raise ValueError('API call · ' + message)


def _json(value):
    """Require plain JSON data, including inside arrays and objects."""
    try:
        raw = graph.encode(value)
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise ValueError('API call · Use finite JSON values and valid UTF-8 text.') from None
    _require(len(raw) <= graph.LIMIT, 'The JSON value exceeds 2 MB.')
    todo = [value]
    while todo:
        part = todo.pop()
        if type(part) is dict:
            _require(all(type(k) is str for k in part), 'Use string keys in JSON objects.')
            todo.extend(part.values())
        elif type(part) is list:
            todo.extend(part)
        elif type(part) in (int, float):
            _require(abs(part) <= _SAFE_INTEGER, 'Use text for numbers outside the browser safe range.')
        else:
            _require(part is None or type(part) in (str, bool), 'Use JSON values.')
    return raw


def _sensitive(key, *, parameter=False):
    return bool(_SENSITIVE.search(key) or key.lower() == 'bearer' or
                (parameter and (key.lower() in ('key', 'sig') or _CREDENTIAL_PARAM.search(key))))


def _public(value, secret=''):
    """Reject credential-like fields and literal or URL-escaped echoes of this call's token."""
    privacy.screen(value)
    todo = [value]
    while todo:
        item = todo.pop()
        if type(item) is dict:
            _require(not any(_sensitive(k) for k in item), _SECRET_ERROR)
            todo.extend(item.values())
            todo.extend(item.keys())
        elif type(item) is list:
            todo.extend(item)
        elif type(item) in (int, float):
            _require(abs(item) <= _SAFE_INTEGER, 'Use text for numbers outside the browser safe range.')
        if secret and type(item) not in (list, dict):
            # The service may echo a token as a JSON number, boolean or null.
            text = item if type(item) is str else graph.encode(item).decode()
            _require(secret not in text and secret not in unquote(text), _SECRET_ERROR)


def _expand(template, ports, values, *, url):
    """Bound repeated substitutions before joining them. Never expand a substituted value again."""
    result, pos, room = [], 0, graph.LIMIT
    for match in _PARAM.finditer(template):
        name = match[1]
        _require(graph.slug(name) and name in ports, 'Connect every named {port} in the URL and headers.')
        _require(ports[name] in (('text', 'number', 'boolean') if url else ('text',)),
                 'Use text, numbers or Booleans in the URL and text in headers.')
        value = 'x' if values is None else values[name]
        if type(value) is not str:
            value = graph.encode(value).decode()
        room -= match.start() - pos
        _require(len(value) <= room, 'Expanded request exceeds 2 MB.')
        if url:
            value = quote(value, safe='')
        room -= len(value)
        _require(room >= 0, 'Expanded request exceeds 2 MB.')
        result.extend((template[pos:match.start()], value))
        pos = match.end()
    _require(len(template)-pos <= room, 'Expanded request exceeds 2 MB.')
    result.append(template[pos:])
    return ''.join(result)


def _url(raw, ports, values):
    _require(type(raw) is str and re.fullmatch(r'[!-~]+', raw) and
             raw[:8].lower() == 'https://' and '#' not in raw and '\\' not in raw and
             not re.search(r'%(?![A-Fa-f0-9]{2})', raw), _URL_ERROR)
    address, separator, query = raw[8:].partition('?')
    authority, _, path = address.partition('/')
    host = authority.lower().removesuffix(':443')
    _require(len(host) <= 253 and _HOST.fullmatch(host) and
             not host.endswith(('.localhost','.local','.internal','.arpa','.onion')), _URL_ERROR)
    path = _expand(path, ports, values, url=True)
    _require(not any(unquote(part) in ('.', '..') for part in path.split('/')),
             'Use explicit path segments instead of dot segments.')
    result = 'https://' + host + '/' + path
    # Placeholder names are allowed in values only. Percent escapes must not hide a credential key.
    for pair in query.split('&'):
        name = pair.partition('=')[0]
        _require('{' not in name and '}' not in name, 'Use placeholders in query values only.')
        _require(not _sensitive(unquote(name), parameter=True), _SECRET_ERROR)
    result += separator + _expand(query, ports, values, url=True)
    _require(len(result) <= graph.LIMIT, 'Expanded URL exceeds 2 MB.')
    privacy.screen(unquote(result))
    return result


def _headers(raw, ports, values, body):
    _require(type(raw) is dict, 'Map header names to text.')
    result, seen, room = {}, set(), graph.LIMIT
    for key, template in raw.items():
        _require(type(key) is str and _HEADER.fullmatch(key) and type(template) is str,
                 'Use HTTP header names and text values.')
        lower = key.lower().replace('_', '-')
        _require(lower not in seen, 'Use each header name once, ignoring case.')
        _require(lower not in _MANAGED and not lower.startswith(('proxy-', 'x-forwarded-')),
                 'Remove transport, proxy or routing headers. Studio sets them directly.')
        _require(not _sensitive(lower, parameter=True), _SECRET_ERROR)
        value = _expand(template, ports, values, url=False)
        _require(re.fullmatch('[ -~]*', value), 'Headers require printable ASCII on one line.')
        _require(not re.match(r' *(?:basic|bearer|digest) +\S', value, re.I), _SECRET_ERROR)
        room -= len(key) + len(value)
        _require(room >= 0, 'Expanded headers exceed 2 MB.')
        seen.add(lower)
        result[key] = value
    if body and 'content-type' not in seen:
        result['Content-Type'] = 'application/json'
    _public(result)
    return result


def _status(status):
    _require(type(status) is int and 100 <= status <= 599, 'Choose an HTTP status from 100 to 599.')


def validate(node, ports):
    """Validate the exact portable contract against input names and wire types."""
    _require(type(node) is dict and node.get('kind') == 'api' and node.get('out') == 'object',
             'Choose an API call with object output.')
    c = node.get('config')
    start = type(c) is dict and 'startOnRun' in c
    graph.shape(c, _KEYS + (' startOnRun' if start else ''), 'API call')
    if start:
        _require(c['startOnRun'] is True and ports == {} and c['mock'] is True and c['auth'] == '' and c['body'] == '',
                 'Start on run needs a fixed offline sample without wires, authentication or a request body.')
    else:
        _require(type(ports) is dict and ports and
                 all(graph.slug(name) and kind in graph.TYPES for name, kind in ports.items()),
                 'Connect at least one named input.')
    _json(c)
    _require(c['method'] in _METHODS, 'Choose GET, POST, PUT, PATCH or DELETE.')
    _require(c['auth'] in ('', 'bearer'), 'Choose no authentication or a one-time bearer token.')
    _require(type(c['mock']) is bool, 'Choose a sample or a real request.')
    _require(type(c['timeout']) is int and 1 <= c['timeout'] <= MAX_TIMEOUT,
             'Choose a positive whole number of seconds.')
    _require(type(c['maxBytes']) is int and 1 <= c['maxBytes'] <= MAX_BYTES,
             'Choose a response limit from 1 to 2,000,000 bytes.')
    body = c['body']
    _require(type(body) is str and (not body or (c['method'] != 'GET' and body in ports)),
             'Choose a connected input for the JSON body. GET has no body.')
    _url(c['url'], ports, None)
    _headers(c['headers'], ports, None, body)
    fields = c['fields']
    _require(type(fields) is dict, 'Map each output name to a JSON pointer and type.')
    for key, field in fields.items():
        _require(graph.slug(key) and key not in ('status','ok'), 'Use valid field names other than status and ok.')
        _require(not _sensitive(key), _SECRET_ERROR)
        graph.shape(field, 'path type', 'API output field')
        path = field['path']
        _require(type(path) is str and (not path or path.startswith('/')) and not re.search(r'~(?![01])', path),
                 'Use a JSON pointer starting with / or leave it empty for the whole reply.')
        _require(not any(_sensitive(k) for k in path.split('/')), _SECRET_ERROR)
        _require(field['type'] in graph.TYPES, 'Choose a Studio type for every output.')
    graph.shape(c['sample'], 'status body', 'Sample response')
    _status(c['sample']['status'])
    _public(c['sample']['body'])
    privacy.screen(c)
    if start:
        # The response is already known. Reject an impossible field mapping
        # or byte limit locally, without calling the transport.
        _select(c, c['sample']['status'], graph.encode(c['sample']['body']), '')


def required_ports(node):
    """Referenced wire names only. Other wires may sequence a fixed request."""
    c = node['config']
    names = {m[1] for text in [c['url'], *c['headers'].values()] for m in _PARAM.finditer(text)}
    if c['body']:
        names.add(c['body'])
    return names


def validate_secret(node, secret):
    """No credentials are accepted during sample playback or anonymous execution."""
    c = node['config']
    if not c['mock'] and c['auth'] == 'bearer':
        _require(type(secret) is str and len(secret) + len('Authorization: Bearer \r\n') <= graph.LIMIT and
                 re.fullmatch(r'[A-Za-z0-9._~+/-]+=*', secret),
                 'Enter a one-time bearer token without the Bearer prefix or spaces.')
    else:
        _require(type(secret) is str and not secret, 'Do not supply a token for this request.')


def preview(node, values):
    """Return detached, reviewable data. Body is the typed value or None for no body."""
    _require(type(values) is dict, 'Supply the connected inputs.')
    try:
        graph.check_aggregate(values)  # A single wire may feed many named ports.
    except (TypeError, RecursionError, OverflowError):
        raise ValueError('API call · Supply JSON inputs.') from None
    _json(values)
    ports = {k:next((t for t in graph.TYPES if graph.matches(v,t)), None) for k,v in values.items()}
    validate(node, ports)
    c = node['config']
    body = values[c['body']] if c['body'] else None
    _public(body)
    result = dict(method=c['method'], url=_url(c['url'], ports, values),
                  headers=_headers(c['headers'], ports, values, c['body']), body=body,
                  auth=c['auth'], timeout=c['timeout'], maxBytes=c['maxBytes'], mock=c['mock'])
    return graph.loads(_json(result))


def _pointer(value, path):
    if path:
        for token in path.split('/')[1:]:
            key = token.replace('~1','/').replace('~0','~')
            if type(value) is dict and key in value:
                value = value[key]
            elif (type(value) is list and len(key) <= len(str(len(value))) and
                  re.fullmatch(r'0|[1-9][0-9]*', key) and int(key) < len(value)):
                value = value[int(key)]
            else:
                return _MISSING
    return value


def _select(c, status, raw, secret):
    _status(status)
    _require(c['mock'] or status >= 200, 'Expected a final HTTP status.')
    _require(type(raw) is bytes and len(raw) <= c['maxBytes'], 'Reply exceeds the chosen byte limit.')
    out = dict(status=status, ok=200 <= status < 300)
    if not c['fields']:
        return out
    try:
        data = graph.loads(raw.decode('utf-8'))
    except (ValueError, RecursionError, OverflowError):
        if not out['ok']:
            return out
        raise ValueError('API call · Expected a valid UTF-8 JSON response.') from None
    for name, field in c['fields'].items():
        value = _pointer(data,field['path'])
        if not out['ok'] and not graph.matches(value, field['type']):
            continue
        _require(graph.matches(value, field['type']), 'Check the selected response paths and types.')
        out[name] = value
    graph.check_aggregate(out)
    # Output names and status/ok are fixed locally. Only inspect the returned values for echoes.
    _public([v for k, v in out.items() if k not in ('status', 'ok')], secret)
    return out


def invoke(node, values, cancelled, *, secret='', transport=None):
    """Execute once after the caller's exact approval. Never infer consent from graph data."""
    node = graph.loads(_json(node))  # Freeze response mappings before calling any outside code.
    request = preview(node, values)
    validate_secret(node, secret)
    _require(callable(cancelled) and not cancelled(), 'Cancelled before dispatch.')
    c = node['config']
    if request['mock']:
        sample = c['sample']
        return _select(c,sample['status'],graph.encode(sample['body']),'')
    _require(transport is None or callable(transport), 'Check the HTTPS transport.')
    body = None if request['body'] is None else graph.encode(request['body'])
    headers = request['headers']
    if secret:
        # The fixed authority and header names do not come from the token field.
        _public([request['url'].split('/', 3)[3], *headers.values()], secret)
        if body is not None:
            _public(request['body'], secret)
        headers['Authorization'] = 'Bearer ' + secret
    deadline = time.monotonic() + request['timeout']

    def stopped():
        return time.monotonic() >= deadline or cancelled()

    try:
        if transport is None:
            status, raw = _https(request, body, stopped, deadline)
        else:
            status, raw = transport(request, body, stopped)
        result = _select(c, status, raw, secret)
        if not stopped():
            return result
    except Exception:
        # Errors may include server text, headers or request bytes. Never chain them.
        pass
    finally:
        headers.pop('Authorization', None)
    raise UnknownOutcome('API call · Outcome unknown. Check the destination before sending again.')


def _read_reply(reply, limit):
    """Reject truncated fixed-length bodies, ambiguous framing and compressed replies."""
    framing = {}
    for key, value in reply.getheaders():
        name = key.lower()
        if name in ('content-length', 'transfer-encoding', 'content-encoding'):
            _require(name not in framing, 'Ambiguous response headers.')
            framing[name] = value.strip().lower()
    _require(framing.get('content-encoding','identity') == 'identity', 'Expected an uncompressed response.')
    length = framing.get('content-length')
    if 'transfer-encoding' in framing:
        _require(framing['transfer-encoding'] == 'chunked' and length is None, 'Unsupported response framing.')
    if length is not None:
        # 304 may report the size of a prior representation, without a response body.
        _require(re.fullmatch('[0-9]+',length), 'Invalid response length.')
        length = 0 if reply.status == 304 else int(length)
        _require(length <= limit, 'Reply exceeds the chosen byte limit.')
    raw = reply.read(limit + 1)
    _require(len(raw) <= limit and (length is None or len(raw) == length), 'Incomplete or oversized response.')
    return reply.status, raw


def _https(request, body, stopped, deadline):
    """One foreground send. No automatic retries, redirect handling, cookies or proxy inheritance."""
    import https_broker

    host, _, target = request['url'][8:].partition('/')
    ip = https_broker.public_ip(https_broker.resolve(host+'.', deadline, stopped))
    _require(not stopped(), 'Request stopped.')
    # The shared broker connects to the numeric address only and verifies the
    # peer, certificate and hostname. Its HTTPConnection cannot reopen itself.
    channel = https_broker.dial(host, ip, deadline)
    done = threading.Event()

    def interrupt():
        # The socket timeout alone cannot stop a server trickling bytes indefinitely.
        while not done.wait(.05):
            try:
                if not stopped():
                    continue
            except Exception:
                pass
            channel.interrupt()
            return

    try:
        _require(channel.alive() and not stopped(), 'Request stopped before sending.')
        http = channel.http
        http.set_debuglevel(0)
        http.sock.settimeout(max(0,min(threading.TIMEOUT_MAX,deadline-time.monotonic())))
        http.putrequest(request['method'], '/'+target, skip_accept_encoding=True)
        for key, value in request['headers'].items():
            http.putheader(key, value)
        if body is not None:
            http.putheader('Content-Length', str(len(body)))
        watcher = threading.Thread(target=interrupt,daemon=True)
        watcher.start()
        try:
            _require(not stopped(), 'Request stopped before sending.')
            channel._reading = http.sock  # Connection: close detaches the socket after headers.
            http.endheaders(body)
            with http.getresponse() as reply:
                return _read_reply(reply,request['maxBytes'])
        finally:
            done.set()
            watcher.join()
            channel._reading = None
    finally:
        channel.close()
