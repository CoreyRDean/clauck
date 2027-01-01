"""Public MCP registrations only. One reviewed endpoint per pinned HTTPS channel."""
import copy
import http.client
import ipaddress
import json
import re
from pathlib import Path
import secrets
import socket
import ssl
import threading
import time

import agent_catalog
import agent_mcp
import privacy
import stdio_broker as wire
from stdio_broker import require, Refused

AUTH = 'This endpoint requires authentication. Use its authorized client. Studio cannot reuse a Codex login.'
BAD = 'Choose an approved public HTTPS endpoint at /mcp, without credentials, query, fragment or custom port.'
WARN = ('Connect anonymously to this HTTPS endpoint. Discovery sends protocol and client details. '
        'Each tool call sends the reviewed arguments and can have external effects. No Codex identity is used.')


def endpoint(source, name):
    """The trusted host supplies parsed public metadata, never headers or OAuth state."""
    try:
        reg = copy.deepcopy(source(name))
        require(type(reg) is dict and reg.get('enabled', True) is True, 'Registration disabled or unavailable.')
        require(set(reg) <= {'url','enabled','enabled_tools','disabled_tools'}, AUTH)
        url = reg.get('url')
        require(type(url) is str and re.fullmatch(
            r'https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}/mcp', url), BAD)
        host = url[8:-4]
        require(len(host) <= 253 and not host.endswith(('.localhost','.local','.internal','.arpa','.onion')), BAD)
        for k in ('enabled_tools','disabled_tools'):
            items = reg.get(k, [])
            require(type(items) is list and all(agent_catalog._name(n) for n in items), BAD)
        privacy.screen(reg)
        return reg
    except Refused:
        raise
    except Exception:
        raise Refused(BAD) from None


def public_ip(addresses):
    """Use one vetted IPv4 literal. Never hand the DNS name back to the dialer."""
    try:
        ips = [ipaddress.IPv4Address(x) for x in addresses if type(x) is str]
        require(ips and len(ips) == len(addresses) and all(
            ip.is_global and not ip.is_multicast and not ip.is_reserved
            and ip not in ipaddress.ip_network('192.0.0.0/24')
            and ip not in ipaddress.ip_network('192.88.99.0/24') for ip in ips),
            'Only verified public IPv4 answers are supported.')
        return str(ips[0])
    except (ValueError, TypeError):
        raise Refused('Refused ambiguous, private or unsupported DNS resolution.') from None


def resolve(name, deadline, cancelled):
    # libc can keep resolving after cancellation. It never receives authority to
    # send requests. Abandon its result before creating a network connection.
    complete = threading.Event()
    addresses = []
    def lookup():
        try:
            records = socket.getaddrinfo(name, 443, socket.AF_INET, socket.SOCK_STREAM)
            addresses.extend(row[4][0] for row in records)
        except (OSError, UnicodeError):
            pass
        finally:
            complete.set()
    threading.Thread(target=lookup, daemon=True).start()
    until = min(deadline, time.monotonic()+10)
    while not complete.wait(.05):
        require(not cancelled() and time.monotonic()<until, 'Server lookup stopped. Review the connection again.')
    require(addresses and not cancelled() and time.monotonic()<until, 'Cannot verify the server address.')
    return addresses


def dial(host, ip, deadline):
    # Use the system CA bundle directly, never inherited proxy or CA variables.
    roots = Path('/private/etc/ssl/cert.pem').read_text('ascii')
    return PinnedTLS(host, ip, roots, deadline)


def _single_event(reply, limit):
    """Stop at the first nonempty data event. A one-shot server may keep streaming."""
    raw = bytearray()
    data = False
    while len(raw) <= limit:
        line = reply.readline(limit + 1 - len(raw))
        if not line:
            break
        raw.extend(line)
        if line.startswith(b'data:') and line[5:].strip():
            data = True
        if data and line in (b'\n', b'\r\n'):
            break
    return bytes(raw)


class PinnedTLS:
    """Direct, one-shot TLS. Requires reviewed public root certificates supplied by the host."""
    def __init__(self, host, ip, roots_pem, deadline):
        self.ip = public_ip([ip])
        self.http = http.client.HTTPConnection(host, port=443)
        self.http.auto_open = 0
        # Do not import proxy settings, system credentials or environment-selected trust files.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_verify_locations(cadata=roots_pem)
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        deadline = min(deadline,time.monotonic()+8)
        try:
            raw.settimeout(max(0, deadline-time.monotonic()))
            raw.connect((ip,443))
            raw.settimeout(max(0, deadline-time.monotonic()))
            self.http.sock = context.wrap_socket(raw, server_hostname=host)
            require(self.alive(), 'Peer changed before MCP initialization.')
        except BaseException:
            raw.close()
            self.close()
            raise

    def alive(self):
        try:
            sock = self.http.sock
            return sock is not None and sock.getpeername() == (self.ip,443)
        except OSError:
            return False

    def interrupt(self):
        sock = self.http.sock or getattr(self, '_reading', None)
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def post(self, headers, body, limit, deadline, *, single=False):
        require(self.alive(), 'Session disconnected. Review a new connection.')
        self.http.sock.settimeout(max(0, deadline-time.monotonic()))
        self.http.request('POST', '/mcp', body=body, headers=headers)
        self._reading = self.http.sock
        try:
            with self.http.getresponse() as reply:
                if reply.status in (401,403,407) or 300 <= reply.status < 400:
                    return reply.status, [], b''
                require(single or not reply.will_close, 'This endpoint requires reconnecting. Use a persistent endpoint.')
                if single and reply.headers.get_content_type() == 'text/event-stream':
                    data = _single_event(reply, limit)
                else:
                    data = reply.read(limit + 1)
                return reply.status, reply.getheaders(), data
        finally:
            self._reading = None

    def close(self):
        self.http.close()


class Session(wire.Session):
    """Reuse the exact-selection, tool-drift, reservation and uncertain-result path."""
    def __init__(self, name, scope, cancelled, checkpoint, *, source, authorize, resolve, dial):
        super().__init__(None, name, None, scope, time.monotonic()+120, cancelled, checkpoint)
        self.source, self.authorize, self.resolve, self.dial = source, authorize, resolve, dial
        self.channel = self.session_id = self.reply = None

    def metadata(self):
        reg = endpoint(self.source, self.name)
        # Host policy must attest an anonymous public endpoint, not just any syntactically valid URL.
        try:
            allowed = self.authorize(self.name, reg['url']) is True
        except Exception:
            allowed = False
        require(allowed, 'Cannot verify permission for this anonymous endpoint. Check the registration policy.')
        return reg

    def _snapshot(self):
        self.check()
        reg = self.metadata()
        return dict(server=self.name, registration=reg, registrationDigest=wire.pin(reg),
                    files={}, scope=self.scope, warning=WARN)

    def launch(self, approval, *, confirmed):
        require(self.phase == 'new' and self.review and confirmed is True and approval == self.review,
                'Review this exact public endpoint first.')
        self.phase = 'launching'
        try:
            reg = self._verify()
            self._record(dict(event='launch-reserved', launch=self.review, scope=self.scope,
                              registration=wire.pin(reg)))
            host = reg['url'][8:-4]
            self._verify()
            ip = public_ip(self.resolve(host+'.',self.deadline))
            self._verify()
            self.channel = self.dial(host,ip,self.deadline)
            init = self._rpc('initialize', dict(protocolVersion=wire.PROTOCOL, capabilities={},
                                               clientInfo=dict(name='clauck-studio',version='1')))
            require(init.get('protocolVersion') == wire.PROTOCOL and type(init.get('capabilities')) is dict
                    and type(init['capabilities'].get('tools')) is dict, 'Unsupported MCP version or tools.')
            self._write(wire.encode(dict(jsonrpc='2.0',method='notifications/initialized')))
            self.inventory = self._list(reg)
            self._record(dict(event='listed', launch=self.review, inventory=wire.pin(self.inventory)))
            self.phase = 'listed'
            return copy.deepcopy(self.inventory)
        except BaseException as exc:
            self.close()
            if isinstance(exc, Refused) or not isinstance(exc, Exception):
                raise
            raise Refused('Cannot verify this remote connection. Review the endpoint and start again.') from None

    def _write(self, data):
        self._verify()
        require(self.channel.alive() and len(data) <= self.max_frame, 'Disconnected or oversized MCP request.')
        request = json.loads(data)
        initial = request['method']=='initialize'
        headers = {'Content-Type':'application/json','Accept':'application/json, text/event-stream'}
        if not initial:
            headers['MCP-Protocol-Version'] = wire.PROTOCOL
            if self.session_id:
                headers['Mcp-Session-Id'] = self.session_id
        # The absolute deadline also applies to a server that sends one byte
        # at a time. Stop the socket on cancellation without resubmitting.
        channel, done = self.channel, threading.Event()
        end = min(self.deadline, time.monotonic()+20)
        def monitor():
            while not done.wait(.08):
                if self.cancelled() or time.monotonic() >= end:
                    channel.interrupt()
                    return
        watcher = threading.Thread(target=monitor, daemon=True)
        watcher.start()
        try:
            status, pairs, body = channel.post(headers, data, self.max_frame, end)
        finally:
            done.set()
            watcher.join()
        require(time.monotonic() < end, 'The endpoint stopped responding. Review this connection again.')
        self.check()
        require(status not in (401,403,407), AUTH)
        require(not 300 <= status < 400, 'Redirect refused. Review the actual endpoint separately.')
        require(status != 404, 'Endpoint or session expired. Review a new connection.')
        require(len(body) <= self.max_frame, 'Remote reply exceeds the frame budget.')
        meta = {}
        for k,v in pairs:
            k = k.lower()
            require(k not in ('set-cookie','location','content-encoding','www-authenticate','proxy-authenticate'),
                    'Cookies, redirects, compression and authentication are unsupported.')
            if k in ('mcp-session-id','content-type','mcp-protocol-version'):
                require(k not in meta, 'Duplicate response header.')
                meta[k] = v
        require(meta.get('mcp-protocol-version',wire.PROTOCOL)==wire.PROTOCOL, 'Protocol changed.')
        if 'mcp-session-id' in meta:
            sid = meta['mcp-session-id']
            require(re.fullmatch(r'[!-~]+',sid) and (initial or sid==self.session_id), 'Session changed.')
            self.session_id = sid
        if 'id' not in request:
            require(status == 202 and not body, 'Expected empty HTTP 202 notification acknowledgment.')
            return
        require(status == 200 and meta.get('content-type','').split(';')[0].strip().lower()=='application/json',
                'Choose a server with JSON responses. Event streams are unsupported.')
        message = json.loads(body.decode(), object_pairs_hook=wire.unique)
        require(type(message) is dict and set(message)=={'jsonrpc','id','result'} and
                message['jsonrpc']=='2.0' and type(message['id']) is int and message['id']==self.serial
                and type(message['result']) is dict, 'Unexpected MCP reply.')
        require(not self.session_id or self.session_id.encode() not in wire.encode(message['result']),
                'A reply included a private session identifier.')
        self.reply = message['result']

    def _read(self):
        result,self.reply = self.reply,None
        return result

    def close(self):
        self.phase = 'closed'
        self.session_id = self.pending = self.reply = None
        if self.channel:
            self.channel.close()
            self.channel = None


class Server(agent_mcp._Server):
    """Select explicitly in mcp-preview. The operator-facing UI must identify the transport."""
    def __init__(self, studio, node, name, expected):
        agent_mcp._eligible(studio,name)
        self.studio,self.node,self.name = studio,node,name
        self.expected = copy.deepcopy(expected)
        self.ticket = secrets.token_hex(24)
        self.stop,self.lock = threading.Event(),threading.Lock()
        self.scope = wire.pin([node,name,self.ticket])
        self.selection = self.owner = self.receipt = None
        self.summaries = {}
        root = Path(getattr(studio,'mcp_root',Path.home()/'.codex'))
        # Read the exact named registration again before each request. The
        # window reviews the public endpoint before any DNS or TLS. The host
        # verifies effective account and administrator policy before launch.
        def source(target):
            return wire.configured(root,target)
        def authorize(target,url):
            return (target == name and studio.mcp_eligible(name) is True
                    and not self.cancelled() and source(target).get('url') == url)
        self.wire = Session(name,self.scope,self.cancelled,self.log,source=source,authorize=authorize,
                            resolve=lambda host,end:resolve(host,end,self.cancelled),dial=dial)
        reg = self.wire.preview()['registration']
        self.registration = agent_mcp._registration(reg,{})
        require(expected is None or (expected['server']==name and expected['registration']==self.registration),
                'Registration changed. Review a new connection.')
        self.preview = dict(ticket=self.ticket,node=node,server=name,registration=self.registration,
                            transport='https',endpoint=reg['url'],files={},warning=WARN)

    def check(self):
        agent_mcp._eligible(self.studio,self.name)
        channel = self.wire.channel
        require(not self.cancelled() and self.wire.phase in ('listed','calling') and
                channel and channel.alive() and
                agent_mcp._registration(self.wire.metadata(),{})==self.registration,
                'Check the remote endpoint and review a fresh connection.')
