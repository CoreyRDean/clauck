"""One operator-approved local MCP process, individually reviewed invocations. POSIX, Python 3.9."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import select
import signal
import stat
import subprocess
import tempfile
import threading
import time

import agent_catalog
import privacy

PROTOCOL = '2025-11-25'
WARNING = ('Launching runs local code with your file and network access, even to list tools. '
           'The server can read, change or send data. Closing it cannot undo effects.')


class Refused(ValueError):
    """Tool dispatch has not been attempted. A reviewed launch may already have effects."""


class Unknown(RuntimeError):
    """Tool dispatch was attempted. Never replay automatically."""


def require(condition, reason):
    if not condition:
        raise Refused(reason)


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(',', ':')).encode()


def pin(value):
    return hashlib.sha256(encode(value)).hexdigest()


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'Duplicate JSON field.')
    return result


def configured(root, name):
    """Read metadata, never invoke Codex or expand environment substitutions."""
    try:
        agent_catalog._server_name(name)
        text = agent_catalog._read(Path(root), 'config.toml', limit=512 * 1024)
        # The catalog fallback omits nested tables. Never silently drop an env or policy table.
        for header in re.findall(r'(?m)^\s*\[([^\[\]#]+)\]\s*(?:#.*)?$', text):
            path = agent_catalog._fields(header.strip())
            if path[0] == 'mcp_servers' and (len(path) < 2 or path[1] == name):
                require(len(path) == 2, 'Nested MCP configuration needs a complete policy review.')
        servers = agent_catalog._simple_tables(text)
    except Refused:
        raise
    except (ValueError, OSError, RecursionError, TypeError):
        raise Refused('Read a trusted, simple Codex config.toml with explicit server tables.') from None
    require(name in servers, 'No such configured server.')
    entry = servers[name]
    require(entry.get('enabled', True) is True, 'Server disabled or enabled flag invalid.')
    return entry


# Use a fixed search order for GUI launches. Never import the login shell's PATH
# or run a shell to locate a command. Show and pin the resolved file in review.
def _locations():
    return (Path.home()/'.local/bin', Path('/opt/homebrew/bin'),
            Path('/usr/local/bin'), Path('/usr/bin'), Path('/bin'))


def _command(name):
    if name.startswith('/'):
        return name
    require(re.fullmatch(r'[A-Za-z0-9][a-zA-Z0-9._+-]{0,127}', name),
            'Use a command name or an absolute path in Codex.')
    require(name.casefold() not in ('npx','npm','uvx','uv','yarn','pnpx','pnpm','bunx'),
            'This launcher can install packages. Register the installed server command in Codex instead.')
    for folder in _locations():
        path = folder/name
        if path.exists():
            try:
                return str(path.resolve(strict=True))
            except (OSError, RuntimeError):
                break
    raise Refused('Could not find this command. In Codex settings, use the full path to the installed server.')


def registration(root, name):
    entry = configured(root, name)
    require('url' not in entry, 'Use a separate HTTPS connection for this server.')
    require(set(entry) <= {'enabled', 'command', 'args', 'enabled_tools', 'disabled_tools'},
            'Unsupported server options. Environment, credentials, custom cwd and policy overrides are not imported.')
    for field in ('args', 'enabled_tools', 'disabled_tools'):
        items = entry.get(field, [])
        require(type(items) is list and all(type(x) is str and not re.search(r'[\x00-\x1f\x7f]', x)
                                           for x in items), 'Use literal string arrays.')
    require(type(entry.get('command')) is str and not re.search(r'[\x00-\x1f\x7f]', entry['command']),
            'Use an absolute executable path.')
    require(not any(re.match(r'(?i)^--?(?:[\w-]+[-_])?(?:api[-_]?key|token|password|secret|authorization|cookie|bearer|auth|headers?)(?:=|$)', a)
                    for a in entry.get('args', [])), 'Use a credential-free command and arguments.')
    try:
        privacy.screen(entry)
    except ValueError:
        raise Refused('Possible credentials in launch configuration. Use a separate authenticated transport.') from None
    command = _command(entry['command'])
    if command != entry['command']:
        entry = dict(entry, command=command, registeredCommand=entry['command'])
    return entry


def fingerprint(path, check, executable=True):
    """Walk without symlinks, including root-owned system toolchains."""
    path = Path(path)
    require(path.anchor == '/' and '..' not in path.parts and path.name, 'Use an absolute, direct file path.')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for index, part in enumerate(path.parts[1:]):
            check()
            child = os.open(part, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            require(info.st_uid in (0, os.getuid()) and
                    (not info.st_mode & 0o022 or
                     (info.st_gid == 80 and not info.st_mode & 0o002 and stat.S_ISDIR(info.st_mode)
                      and ((index >= 1 and path.parts[1:3] in (('opt','homebrew'),('usr','local')))
                           or index == 0 and part == 'Applications' and info.st_uid == 0)) or
                     (stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and info.st_mode & stat.S_ISVTX)),
                    'Executable or script path has untrusted ownership or write access.')
        require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o6000 and
                (not executable or os.access(path, os.X_OK)), 'Expected a regular executable or script.')
        digest = hashlib.sha256()
        first = os.read(fd, 65536)
        buf = first
        while buf:
            check()
            digest.update(buf)
            buf = os.read(fd, 65536)
        after = os.fstat(fd)
        require((info.st_size, info.st_mtime_ns, info.st_ctime_ns) ==
                (after.st_size, after.st_mtime_ns, after.st_ctime_ns), 'Launch file changed during review.')
        return digest.hexdigest(), first
    finally:
        os.close(fd)


def launch_files(entry, check):
    cmd, args = entry['command'], entry.get('args', [])
    files = {}
    try:
        files[cmd], head = fingerprint(cmd, check)
        name = Path(cmd).name.casefold()
        require(name not in ('sh', 'bash', 'zsh', 'dash', 'ksh', 'fish', 'csh', 'tcsh', 'env',
                             'osascript', 'open', 'xargs', 'sudo', 'npx', 'npm', 'uvx', 'uv',
                             'yarn', 'pnpx', 'pnpm', 'bunx'),
                'Shell, privilege, installer and wrapper commands are unsupported.')
        if head.startswith(b'#!'):
            interpreter = head.split(b'\n', 1)[0][2:].strip().decode()
            require(re.fullmatch(r'/[^\s]*/(?:python3(?:\.\d+)?|node)', interpreter),
                    'Use a direct Python 3 or Node shebang without flags.')
            files[interpreter], prefix = fingerprint(interpreter, check)
            require(not prefix.startswith(b'#!'), 'Nested launch scripts are unsupported.')
        else:
            require(head[:4] in (b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe', b'\xca\xfe\xba\xbe',
                                 b'\xca\xfe\xba\xbf', b'\x7fELF'), 'Unsupported executable format.')
            if re.fullmatch(r'python(?:3(?:\.\d+)?)?|node(?:js)?', name):
                require(args and args[0].startswith('/'), 'Interpreter requires an absolute script as its first argument.')
                files[args[0]], _ = fingerprint(args[0], check, False)
            require(name not in ('perl', 'ruby', 'php', 'lua', 'tclsh', 'deno', 'bun', 'pwsh'),
                    'Unsupported interpreter. Review its startup behavior separately.')
    except (OSError, UnicodeError):
        raise Refused('Cannot verify the direct executable, interpreter or script. Check links and permissions.') from None
    return files


def validate_arguments(schema, args=None):
    """Small exact schema subset. Do not silently skip unsupported constraints."""
    require(type(schema) is dict and schema.get('type') == 'object' and
            set(schema) <= {'type', 'properties', 'required', 'additionalProperties', 'description', 'title'} and
            schema.get('additionalProperties', False) is False, 'Unsupported tool input schema.')
    props = schema.get('properties', {})
    required = schema.get('required', [])
    types = {'string': (str,), 'boolean': (bool,), 'integer': (int,), 'number': (int, float)}
    require(type(props) is dict and type(required) is list and all(type(k) is str and k in props for k in required),
            'Invalid required arguments.')
    if args is not None:
        require(type(args) is dict and set(required) <= args.keys() <= props.keys(), 'Review required and unknown arguments.')
    for key, field in props.items():
        require(type(field) is dict and set(field) <= {'type', 'description', 'title', 'enum'} and
                type(field.get('type')) is str and field['type'] in types, 'Unsupported argument schema.')
        if 'enum' in field:
            require(type(field['enum']) is list and field['enum'] and
                    all(type(x) in types[field['type']] for x in field['enum']), 'Unsupported argument choices.')
        if args is not None and key in args:
            require(type(args[key]) in types[field['type']] and
                    ('enum' not in field or type(field['enum']) is list and
                     any(encode(x) == encode(args[key]) for x in field['enum'])), 'Argument type or choice changed.')
    privacy.screen(args)


class Session:
    """Create on a single worker. The host owns approvals, policy and durable checkpoints."""

    def __init__(self, root, name, scratch, scope, deadline, cancelled, checkpoint, *,
                 max_frame=1_048_576, max_inventory=4_194_304):
        require(math.isfinite(deadline) and callable(cancelled) and callable(checkpoint) and
                type(scope) is str and scope and max_frame > 0 and max_inventory > 0, 'Specify scope and limits.')
        self.root, self.name, self.scratch = root, name, scratch
        self.scope, self.deadline, self.cancelled, self.checkpoint = scope, deadline, cancelled, checkpoint
        self.max_frame, self.max_inventory = max_frame, max_inventory
        self.owner = threading.get_ident()
        self.nonce = secrets.token_hex(24)
        self.proc = self.folder = self.review = self.pending = None
        self.phase, self.serial = 'new', 0
        self.buffer = bytearray()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def check_active(self):
        require(threading.get_ident() == self.owner, 'Use the owning worker.')
        require(self.phase != 'closed' and not self.cancelled(), 'Session closed or cancelled.')

    def check(self):
        self.check_active()
        require(time.monotonic() < self.deadline, 'Broker deadline expired.')

    def _record(self, event):
        self.check()
        require(self.checkpoint(event) is not False, 'Checkpoint was refused.')

    def _snapshot(self):
        self.check()
        reg = registration(self.root, self.name)
        files = launch_files(reg, self.check)
        return dict(server=self.name, registration=reg, registrationDigest=pin(reg),
                    files=files, scope=self.scope, warning=WARNING)

    def preview(self):
        require(self.phase == 'new', 'Start a new review.')
        view = self._snapshot()
        self.review = pin([self.nonce, view])
        return dict(view, approval=self.review)

    def _verify(self):
        view = self._snapshot()
        require(self.review == pin([self.nonce, view]), 'Registration or executable changed. Review it again.')
        return view['registration']

    def _wait(self, writing):
        while True:
            self.check()
            r, w, _ = select.select([] if writing else [self.proc.stdout],
                                    [self.proc.stdin] if writing else [], [],
                                    max(0, min(.05, self.deadline - time.monotonic())))
            if r or w:
                self.check()
                return

    def _write(self, data):
        require(len(data) <= self.max_frame, 'Outbound MCP message exceeds the frame budget.')
        data = memoryview(data + b'\n')
        while data:
            self._wait(True)
            sent = os.write(self.proc.stdin.fileno(), data)
            require(sent > 0, 'Server stopped reading.')
            data = data[sent:]

    def _read(self):
        while b'\n' not in self.buffer:
            require(len(self.buffer) <= self.max_frame, 'MCP reply exceeds the frame budget.')
            self._wait(False)
            chunk = os.read(self.proc.stdout.fileno(), min(65536, self.max_frame + 1 - len(self.buffer)))
            require(chunk, 'Server closed without a reply.')
            self.buffer.extend(chunk)
        line, _, self.buffer = self.buffer.partition(b'\n')
        msg = json.loads(line.decode(), object_pairs_hook=unique)
        require(type(msg) is dict and msg.get('jsonrpc') == '2.0' and
                type(msg.get('id')) is int and msg['id'] == self.serial and
                set(msg) == {'jsonrpc', 'id', 'result'} and type(msg['result']) is dict,
                'Unsupported request, notification or invalid MCP reply.')
        encode(msg)
        return msg['result']

    def _rpc(self, method, params):
        self.serial += 1
        self._write(encode(dict(jsonrpc='2.0', id=self.serial, method=method, params=params)))
        return self._read()

    def _list(self, reg):
        cursor, seen, result, total = None, set(), {}, 0
        names = set()
        while True:
            page = self._rpc('tools/list', {} if cursor is None else dict(cursor=cursor))
            total += len(encode(page))
            require(total <= self.max_inventory and type(page.get('tools')) is list,
                    'Invalid inventory or inventory exceeds the review budget.')
            for tool in page['tools']:
                require(type(tool) is dict and type(tool.get('name')) is str, 'Missing tool name.')
                name = agent_catalog._name(tool['name'])
                require(name not in names, 'Duplicate server tool name.')
                names.add(name)
                if name in reg.get('disabled_tools', []) or (
                        'enabled_tools' in reg and name not in reg['enabled_tools']):
                    continue
                require(type(tool.get('inputSchema')) is dict and type(tool.get('description', '')) is str,
                        'Missing tool schema or invalid description.')
                privacy.screen(tool)
                result[name] = dict(tool=tool, digest=pin(tool))
            cursor = page.get('nextCursor')
            if cursor is None:
                return result
            require(type(cursor) is str and cursor and cursor not in seen, 'Invalid tools/list cursor.')
            seen.add(cursor)

    def launch(self, approval, *, confirmed):
        require(self.phase == 'new' and self.review and confirmed is True and approval == self.review,
                'Confirm this exact server launch first.')
        self.phase = 'launching'
        try:
            reviewed = self._verify()
            self.folder = tempfile.TemporaryDirectory(dir=self.scratch)
            cwd = self.folder.name
            self._record(dict(event='launch-reserved', launch=self.review, scope=self.scope,
                              registration=pin(reviewed)))
            reg = self._verify()
            self.check()
            self.proc = subprocess.Popen([reg['command'], *reg.get('args', [])], shell=False,
                                         cwd=cwd, env=dict(HOME=cwd, TMPDIR=cwd, PATH='/usr/bin:/bin'),
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, start_new_session=True,
                                         close_fds=True, bufsize=0)
            for stream in (self.proc.stdin, self.proc.stdout):
                os.set_blocking(stream.fileno(), False)
            init = self._rpc('initialize', dict(protocolVersion=PROTOCOL, capabilities={},
                                               clientInfo=dict(name='clauck-studio', version='1')))
            require(init.get('protocolVersion') == PROTOCOL and type(init.get('capabilities')) is dict and
                    type(init['capabilities'].get('tools')) is dict, 'Incompatible MCP version or tools capability.')
            self._write(encode(dict(jsonrpc='2.0', method='notifications/initialized')))
            self.inventory = self._list(reg)
            self.phase = 'listed'
            self._record(dict(event='listed', launch=self.review, inventory=pin(self.inventory)))
            return json.loads(encode(self.inventory))
        except BaseException as exc:
            self.close()
            if isinstance(exc, Refused) or not isinstance(exc, Exception):
                raise
            raise Refused('Launch or discovery failed. Review the local launch record.') from None

    def review_call(self, selected, name, arguments):
        self.check()
        require(self.phase == 'listed', 'Review a fresh tool inventory.')
        self.pending = None
        require(type(selected) is list and all(type(k) is str for k in selected)
                and len(set(selected)) == len(selected) and set(selected) <= self.inventory.keys()
                and name in selected, 'Choose exact listed tools and a selected call.')
        require(type(arguments) is dict, 'Expected object arguments.')
        validate_arguments(self.inventory[name]['tool']['inputSchema'], arguments)
        view = dict(launch=self.review, server=self.name, scope=self.scope, selected={
            key: self.inventory[key]['digest'] for key in selected}, name=name, arguments=arguments,
            warning='This server receives the exact arguments and may change or send data. No automatic retries.')
        approval = pin([secrets.token_hex(24), view])
        self.pending = approval, encode(view)
        return dict(view, approval=approval)

    def invoke(self, approval, *, confirmed, keep_open=False):
        require(self.phase == 'listed' and confirmed is True and self.pending and self.pending[0] == approval,
                'Confirm this exact selection and call.')
        self.phase = 'calling'
        view = json.loads(self.pending[1])
        self.pending = None
        sent = False
        try:
            current = self._list(self._verify())
            require(pin(current) == pin(self.inventory),
                    'Tool inventory changed. Review it again.')
            body = encode(dict(jsonrpc='2.0', id=self.serial + 1, method='tools/call',
                               params=dict(name=view['name'], arguments=view['arguments'])))
            require(len(body) <= self.max_frame, 'Outbound call exceeds the frame budget.')
            self._record(dict(event='reserved', launch=self.review, scope=self.scope, approval=approval,
                              selection=pin(view['selected']), tool=view['selected'][view['name']],
                              arguments=pin(view['arguments'])))
            self._verify()
            self.check()
            self.serial += 1
            sent = True
            self._write(body)
            result = self._read()
            require(set(result) <= {'content', 'isError'} and type(result.get('isError', False)) is bool
                    and type(result.get('content')) is list and all(
                        type(item) is dict and set(item) == {'type', 'text'} and item['type'] == 'text'
                        and type(item['text']) is str for item in result['content']), 'Unsupported result.')
            privacy.screen(result)
            self.check()
            self._record(dict(event='reported-error' if result.get('isError') else 'returned',
                              approval=approval, result=pin(result)))
            if keep_open:
                self.phase = 'listed'
            return result
        except Exception as exc:
            if sent:
                raise Unknown('Tool outcome uncertain. Reconcile this call before continuing.') from None
            if isinstance(exc, Refused):
                raise
            raise Refused('Pre-dispatch check failed. Review the launch and reservation.') from None
        finally:
            if self.phase != "listed":
                self.close()

    def close(self):
        if self.phase == 'closed':
            return
        self.phase = 'closed'
        if self.proc:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=.15)
            except subprocess.TimeoutExpired:
                pass
            for sig in (signal.SIGTERM, signal.SIGKILL):
                if self.proc.poll() is not None:
                    break
                try:
                    os.killpg(self.proc.pid, sig)
                except ProcessLookupError:
                    break
                except PermissionError as denied:
                    # macOS can report EPERM while a child exits. Require a confirmed exit.
                    try:
                        self.proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        raise denied from None
                    break
                if self.proc.poll() is None:
                    try:
                        self.proc.wait(timeout=.15)
                    except subprocess.TimeoutExpired:
                        pass
            self.proc.stdout.close()
            if self.proc.poll() is None:
                self.proc.wait(timeout=1)
        if self.folder:
            self.folder.cleanup()
