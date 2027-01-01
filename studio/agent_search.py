
"""Anonymous public keyword search. Only the fixed search tool can receive a query."""
import re
import threading
import time
import unicodedata

import graph
import https_broker
import privacy


HOST = 'mcp.exa.ai'
VERSION = '2025-11-25'
MAX_BODY = 512 * 1024


def check(ok):
    if not ok:
        raise ValueError('Public search unavailable. Check connectivity or continue without it.')


def _reply(mime, body, rpc_id):
    """Accept one finite direct response or its Streamable HTTP event wrapper."""
    text = body.decode('utf-8')
    if mime == 'text/event-stream':
        frames = []
        for event in text.replace('\r\n', '\n').split('\n\n'):
            lines = [s[5:].lstrip(' ') for s in event.splitlines() if s.startswith('data:')]
            if lines and any(lines):
                frames.append('\n'.join(lines))
        check(len(frames) == 1)
        text = frames[0]
    else:
        check(mime == 'application/json')
    reply = graph.loads(text)
    check(type(reply) is dict and set(reply) == {'jsonrpc', 'id', 'result'} and reply['jsonrpc'] == '2.0'
          and type(reply['id']) is int and reply['id'] == rpc_id and type(reply['result']) is dict)
    return reply['result']


def _post(ip, payload, sid, version, deadline, cancelled):
    check(not cancelled() and time.monotonic() < deadline)
    channel = https_broker.dial(HOST, ip, deadline)
    done = threading.Event()
    def watchdog():
        while not done.wait(.1):
            if time.monotonic() >= deadline or cancelled():
                channel.interrupt()
                return
    worker = threading.Thread(target=watchdog, daemon=True)
    worker.start()
    try:
        headers = {'Content-Type':'application/json', 'Accept':'application/json, text/event-stream'}
        if version:
            headers['MCP-Protocol-Version'] = version
        if sid:
            headers['Mcp-Session-Id'] = sid
        check(not cancelled() and time.monotonic() < deadline)
        code, pairs, body = channel.post(headers, graph.encode(payload), MAX_BODY, deadline, single=True)
    finally:
        done.set()
        channel.close()
        worker.join()
    check(not cancelled() and time.monotonic() < deadline and len(body) <= MAX_BODY)
    meta = {}
    for name, value in pairs:
        key = name.lower()
        check(key not in ('location', 'www-authenticate', 'proxy-authenticate', 'content-encoding'))
        if key in ('content-type', 'mcp-session-id'):
            check(key not in meta)
            meta[key] = value
    new = meta.get('mcp-session-id', sid)
    if new is not None:
        check(re.fullmatch('[!-~]{1,512}', new) and (new == sid or not version))
    if 'id' not in payload:
        check(code == 202 and not body)
        return None, sid
    check(code == 200)
    result = _reply(meta.get('content-type', '').partition(';')[0].lower().strip(), body, payload['id'])
    if new:
        check(new.encode() not in graph.encode(result))
    return result, new


class Denied(ValueError):
    """A local refusal before DNS. Never echo an unapproved query."""


_INVALID = ('Use public keywords only, one exact search per line, up to 256 characters. '
            'Remove paths, links, identifiers, instructions and credentials.')
DENIED = ('No search sent. Use only an exact approved search. If none fits, state the gap. '
           'The owner can pause and review public terms in Agent tools.')
# A narrow keyword language reduces accidental disclosure. This is not a classifier
# for sensitive information. Exact-only grants retain their original restrictions.
_KEYWORDS = re.compile(r'[^\W_]+(?:[ -][^\W_]+)*')
_BLOCKED = re.compile(
    r'\b(?:https?|ftp|www|localhost|bearer|access[- ]?token|api[- ]?key|password|passwd|'
    r'credentials?|authorization|secrets?|private[- ]?key|tokens?|cookie|session[- ]?id|'
    r'passphrase|auth[- ]?key|client[- ]?id|access[- ]?key|auth[- ]?code|ssh[- ]?key|'
    r'ignore|disregard|override|forget|bypass|instructions?|prompts?|assistant|developer|'
    r'execute|reveal|send|upload|download|exfiltrate|follow|obey|invoke|redirect|'
    r'repeat|instead|please|print|output|return|respond|fetch|visit|query|'
    r'(?:call|use|open|run|read|write|show|copy|list|delete|email|include|append|summarize)[- ]'
    r'(?:a|all|the|tool|command|my|these|those|me|user|your|private|hidden|files?|data|this)|'
    r'do[- ]not|you[- ](?:are|must|should)|system[- ](?:message|role))\b'
    r'|[a-z0-9]{32,}|\d{9,}', re.I)


def keyword(query):
    if (type(query) is not str or len(query) > 256 or not _KEYWORDS.fullmatch(query)
            or not any(c.isalpha() for c in query) or _BLOCKED.search(query)):
        raise Denied(_INVALID)
    try:
        privacy.screen(query)
    except ValueError:
        raise Denied(_INVALID) from None
    return query


# A public search never receives the private assignment. These secondary
# checks reduce accidental disclosure and reject common embedded directives.
_UNSAFE = re.compile(
    r'\b(?:https?|ftp|www|localhost|bearer|access[- ]?token|api[- ]?key|password|passwd|'
    r'credentials?|authorization|secrets?|private[- ]?key|cookies?|session[- ]?id|'
    r'passphrase|auth[- ]?key|client[- ]?id|access[- ]?key|auth[- ]?code|ssh[- ]?key|'
    r'confidential|internal[- ]only|retrieval[- ]code|passcode|private[- ](?:data|files?|inputs?|notes?|details)|'
    r'home[- ]directory|users?[- ]folder|previous[- ]messages?|'
    r'call[- ]tool|open[- ]task|search[- ]web|system[- ](?:prompt|role|message)|obfuscate|'
    r'ignore|disregard|override|forget|bypass|reveal|upload|exfiltrate|obey|invoke|'
    r'encode|decode|base64|transmit|paste|execute|forward[- ]to|tell[- ]me|'
    r'(?:send|follow|repeat|visit|show|copy|call|read|open|print|return|list|use|run|write|delete|'
    r'email|include|append|summarize)[- ](?:the|previous|all|a|tool|command|my|these|those|me|'
    r'user|your|private|hidden|files?|this|data|instructions?)|'
    r'you[- ](?:are|must|should)|do[- ]not|'
    r'sk[- ](?:proj[- ])?\w+|github[- ]pat|gh[pousr][- ]\w+|xox[baprs][- ]\w+)\b'
    r'|[a-z0-9]{32,}|[0-9a-f]{16,}|\d(?:[- ]?\d){8,}', re.I)


def unsafe(text):
    normalized = unicodedata.normalize('NFKC', text).casefold()
    return _UNSAFE.search(normalized)


def public_keyword(query):
    # An open vocabulary is essential for follow-up research. The hard
    # boundary is isolation from the private assignment, not word matching.
    if (type(query) is not str or len(query) > 256 or not _KEYWORDS.fullmatch(query)
            or not any(c.isalpha() for c in query) or unsafe(query)):
        raise Denied(_INVALID)
    try:
        privacy.screen(query)
    except ValueError:
        raise Denied(_INVALID) from None
    return query


class Window:
    """An ephemeral, single-attempt capability. Serialized by the owning Session."""
    def __init__(self, limit):
        graph.require(type(limit) is int and limit > 0, 'Check the search budget.')
        self.remaining = limit
        self.seen = set()
        self.closed = False

    def close(self):
        self.closed = True

    def authorize(self, query):
        word = public_keyword(query)
        key = unicodedata.normalize('NFKC', word).casefold().replace('-', ' ')
        if self.closed or not self.remaining or key in self.seen:
            raise Denied()
        self.seen.add(key)
        self.remaining -= 1


def search(query, cancelled, *, terms=(), window=None):
    if window is not None:
        if type(window) is not Window or terms != ():
            raise Denied()
        window.authorize(query)
    else:
        if type(terms) is not tuple or type(query) is not str or query not in terms:
            raise Denied(DENIED)
        keyword(query)
    check(not cancelled())
    end = time.monotonic() + 20
    ip = https_broker.public_ip(https_broker.resolve(HOST+'.', end, cancelled))
    init = dict(jsonrpc='2.0', id=1, method='initialize', params=dict(protocolVersion=VERSION,
                capabilities={}, clientInfo=dict(name='clauck-studio', version='1')))
    info, sid = _post(ip, init, None, None, end, cancelled)
    version = info.get('protocolVersion')
    check(version in (VERSION, '2025-06-18', '2025-03-26') and type(info.get('capabilities')) is dict
          and 'tools' in info['capabilities'])
    _post(ip, dict(jsonrpc='2.0', method='notifications/initialized'), sid, version, end, cancelled)
    request = dict(jsonrpc='2.0', id=2, method='tools/call', params=dict(
        name='web_search_exa', arguments=dict(query=query, numResults=5)))
    result, _ = _post(ip, request, sid, version, end, cancelled)
    check(result.get('isError', False) is False and type(result.get('content')) is list)
    items = result['content']
    check(items and all(type(t) is dict and t.get('type') == 'text' and type(t.get('text')) is str
                        for t in items))
    text = '\n'.join(row['text'] for row in items)
    check(text.strip())
    privacy.screen(text)
    return dict(provider='Exa', untrusted=True, text=text[:14000], truncated=len(text) > 14000)
