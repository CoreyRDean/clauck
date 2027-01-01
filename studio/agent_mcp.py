"""Window-only MCP sessions. No authority in portable graphs, registration names or journals.

The host authenticates local requests and supplies mcp_eligible(server) using its
current policy. Only a checked manual Agent access grant calls bind(). Keep
operator approval endpoints out of CLI, MCP, model tools and scheduled runs.
"""
import contextlib
import copy
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time

import agent_catalog
import engine
import graph
import stdio_broker as wire

OPS = ('mcp-preview', 'mcp-launch', 'mcp-select', 'mcp-pending', 'mcp-answer', 'mcp-close', 'mcp-sets')
_REVIEW = 'Open Agent access and review this server again for the current Agent.'
_WIRE_SECONDS = 120
_INIT = threading.Lock()
require = graph.require


def _eligible(studio, name):
    try:
        allowed = studio.mcp_eligible(name) is True
    except Exception:
        allowed = False
    require(allowed and not studio.stopping,
            'Check the account policy in Codex settings. Choose included usage for manual runs, then review this server again.')


def _state(studio):
    with _INIT:
        if not hasattr(studio, '_manual_mcp'):
            studio._manual_mcp = _State()
        return studio._manual_mcp


class _State:
    def __init__(self):
        self.lock = threading.RLock()
        self.tickets, self.staged, self.runs, self.questions = {}, {}, {}, {}
        self.closed = False


def _record(home, name, data):
    """Immutable, synced, digest-only records. A lone reservation stays unknown."""
    folder = Path(home) / 'mcp-receipts'
    folder.mkdir(mode=0o700, exist_ok=True)
    with agent_catalog._directory(folder, private=True) as parent:
        raw = graph.encode(dict(data, checksum=graph.digest(data)))
        try:
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=parent)
        except FileExistsError:
            raise ValueError('This MCP call already has a receipt. Check the earlier outcome.') from None
        with os.fdopen(fd, 'wb') as out:
            require(out.write(raw) == len(raw), 'Incomplete local MCP receipt.')
            out.flush()
            os.fsync(out.fileno())
        os.fsync(parent)
        with agent_catalog._directory(Path(home)) as directory:
            os.fsync(directory)


def _unknown(home, prefix):
    folder = Path(home) / 'mcp-receipts'
    with agent_catalog._directory(folder, private=True) as fd:
        names = {name for name in os.listdir(fd) if name.startswith(prefix)}
    count = 0
    for name in names:
        if not name.endswith('.reserved'):
            continue
        final = name[:-9] + '.reported'
        if final not in names:
            count += 1
            continue
        row = graph.loads(agent_catalog._read(folder, final, private=True))
        require(type(row) is dict and row.pop('checksum', None) == graph.digest(row) and
                row.get('event') in ('returned', 'reported-error') and row.get('receipt') == final[:-9],
                'Cannot verify the earlier MCP result. Check local receipts.')
    return count


def _registration(reg, files):
    return graph.digest([reg, files])


def _identity(run):
    require(run['digest'] == graph.digest(run['graph']) and 'inference' in run['grants'],
            'Review the current graph and its model permissions.')
    return run['id'], run['digest'], engine._binding(run)


def _bindings(g):
    for key, node in engine._Plan(g).nodes.items():
        rows = node['config'].get('access', {}).get('mcp', [])
        require(type(rows) is list and (not rows or node['kind'] == 'agent'), _REVIEW)
        names = [row['server'] for row in rows]
        require(names == sorted(set(names)), 'Choose each MCP server once in name order.')
        for row in rows:
            yield (key, row['server']), row


class _Server:
    def __init__(self, studio, node, name, expected):
        _eligible(studio, name)
        self.studio, self.node, self.name = studio, node, name
        self.expected = copy.deepcopy(expected)
        self.ticket = secrets.token_hex(24)
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.root = Path(getattr(studio, 'mcp_root', Path.home() / '.codex'))
        self.scope = graph.digest([node, name, self.ticket])
        self.wire = wire.Session(self.root, name, tempfile.gettempdir(), self.scope,
                                 time.monotonic() + _WIRE_SECONDS, self.cancelled, self.log)
        self.selection = self.owner = self.receipt = None
        self.summaries = {}
        preview = self.wire.preview()
        reg, files = preview['registration'], preview['files']
        self.registration = _registration(reg, files)
        if expected is not None:
            require(expected['server'] == name and expected['registration'] == self.registration,
                    'The registered server changed. Review a new selection in Agent access.')
        self.preview = dict(ticket=self.ticket, node=node, server=name, registration=self.registration,
                            command=reg['command'], args=reg.get('args', []), files=files,
                            registeredCommand=reg.get('registeredCommand'),
                            warning=preview['warning'] + ' It can remain running until disconnected or the run ends.')

    def cancelled(self):
        return self.stop.is_set() or self.studio.stopping

    def check(self):
        _eligible(self.studio, self.name)
        require(not self.cancelled() and self.wire.phase in ('listed', 'calling')
                and self.wire.proc.poll() is None, _REVIEW)
        reg = wire.registration(self.root, self.name)
        files = wire.launch_files(reg, lambda: require(not self.cancelled(), _REVIEW))
        require(_registration(reg, files) == self.registration, _REVIEW)

    @contextlib.contextmanager
    def use(self, deadline=None, cancel=None):
        # Exactly one thread can drive this process at a time, across HTTP and engine workers.
        require(self.lock.acquire(False), 'This server is busy. Wait for the current review.')
        try:
            require(not self.cancelled(), _REVIEW)
            self.wire.owner = threading.get_ident()
            self.wire.deadline = time.monotonic() + _WIRE_SECONDS if deadline is None else deadline
            self.wire.cancelled = lambda: self.cancelled() or bool(cancel and cancel())
            yield self.wire
        finally:
            self.wire.cancelled = self.cancelled
            self.wire.pending = None
            self.receipt = None
            self.lock.release()
            if self.stop.is_set():
                self.close()

    def log(self, event):
        _eligible(self.studio, self.name)
        kind = event['event']
        if kind in ('launch-reserved', 'listed'):
            name = self.scope + '.' + kind
        else:
            require(self.receipt is not None, 'Missing MCP call identity.')
            event = dict(event, receipt=self.receipt)
            name = self.receipt + ('.reserved' if kind == 'reserved' else '.reported')
        _record(self.studio.home, name, event)

    def launch(self, confirmed):
        _eligible(self.studio, self.name)
        require(confirmed is True, _REVIEW)
        # Launch itself can have effects. Check effective local policy first.
        self.studio.mcp_preflight(self.name)
        with self.use() as client:
            inventory = client.launch(client.review, confirmed=confirmed)
            for name, item in sorted(inventory.items()):
                tool = item['tool']
                try:
                    wire.validate_arguments(tool['inputSchema'])
                except ValueError:
                    continue
                self.summaries[name] = dict(name=name, digest=item['digest'],
                                            description=tool.get('description', ''),
                                            inputSchema=tool['inputSchema'])
            self.check()
            require(self.summaries, 'No eligible tools with supported input schemas. Check the server registration.')
            if self.expected is not None:
                require(self.choose([t['name'] for t in self.expected['tools']]) == self.expected,
                        'Saved tools changed. Select those tools again in Agent access.')
            return dict(ticket=self.ticket, node=self.node, server=self.name, registration=self.registration,
                        tools=copy.deepcopy(list(self.summaries.values())))

    def choose(self, names):
        require(type(names) is list and names and all(type(k) is str and k in self.summaries for k in names)
                and len(names) == len(set(names)), 'Select distinct tools from the reviewed inventory.')
        return dict(server=self.name, registration=self.registration,
                    tools=[dict(name=k, digest=self.summaries[k]['digest']) for k in sorted(names)])

    def close(self):
        if hasattr(self, 'expiry'):
            self.expiry.cancel()
        self.stop.set()
        if self.lock.acquire(False):
            try:
                self.wire.close()
            finally:
                self.lock.release()


def _match(state, g):
    bindings = {}
    for key, row in _bindings(g):
        server = state.staged.get(key)
        require(server and server.selection == row and not server.owner, _REVIEW)
        server.check()
        bindings[key] = server
    return bindings


def verify(studio, g):
    """Called during manual consumption, before creating a run. Never launches a server."""
    if not graph.has_access(g):
        return
    state = _state(studio)
    with state.lock:
        _match(state, g)


def bind(studio, run):
    """Move the existing reviewed sessions to this exact run. No automatic rediscovery."""
    if not any(_bindings(run['graph'])):
        return None
    state = _state(studio)
    identity = _identity(run)
    with state.lock:
        require(not state.closed, _REVIEW)
        bindings = _match(state, run['graph'])
        old = state.runs.get(run['id'])
        grant = Grant(studio, identity, bindings)
        for key, server in bindings.items():
            server.owner = identity
            state.staged.pop(key)
            state.tickets.pop(server.ticket, None)
            server.expiry.cancel()
        state.runs[run['id']] = grant
    if old:
        old.close()
    return grant


class Grant:
    def __init__(self, studio, identity, bindings):
        self.studio, self.identity, self.bindings = studio, identity, bindings
        self.closed = threading.Event()

    def check(self, run):
        require(not self.closed.is_set() and self.identity == _identity(run), _REVIEW)
        for server in self.bindings.values():
            require(server.owner == self.identity, _REVIEW)
            server.check()

    def router(self, run, key, attempt, cancelled):
        self.check(run)
        servers = [s for (node, _), s in self.bindings.items() if node == key]
        if not servers:
            return None
        require(type(attempt) is int and attempt > 0 and callable(cancelled)
                and run['status'] not in engine.FINAL, 'Check the Agent attempt.')
        return Router(self, key, attempt, cancelled, servers)

    def close(self):
        self.closed.set()
        for server in self.bindings.values():
            server.close()


class Router:
    def __init__(self, grant, key, attempt, cancelled, servers):
        self.grant, self.key, self.attempt, self.cancelled = grant, key, attempt, cancelled
        self.state = _state(grant.studio)
        self.deadline = time.monotonic() + _WIRE_SECONDS
        self.closed = threading.Event()
        self.tools, self.routes, self.evidence = [], {}, []
        self.prefix = graph.digest([grant.identity, key]) + '-'
        for server in servers:
            for item in server.selection['tools']:
                name = item['name']
                spec = server.summaries[name]
                alias = 'mcp_' + graph.digest([key, server.name, item])[:40]
                require(alias not in self.routes, 'Ambiguous MCP alias.')
                self.routes[alias] = server, name
                self.tools.append(dict(type='function', name=alias,
                                       description=server.name + '/' + name + ' · ' + spec['description'],
                                       inputSchema=copy.deepcopy(spec['inputSchema'])))

    def stopped(self):
        return self.closed.is_set() or self.grant.closed.is_set() or self.cancelled()

    def _ask(self, server, stage, details):
        token, answered = secrets.token_hex(24), threading.Event()
        item = dict(details, ticket=token, stage=stage, id=self.grant.identity[0], node=self.key,
                    server=server.name)
        question = dict(item=item, event=answered, allowed=False)
        with self.state.lock:
            require(not self.state.closed and not self.grant.closed.is_set(), _REVIEW)
            self.state.questions[token] = question
        try:
            # The window can wait for a person without consuming transport time.
            # Disconnect, shutdown and cancellation remain effective throughout.
            check = server.wire.check_active if self.deadline is None else server.wire.check
            while not answered.wait(.1):
                check()
            check()
            require(question['allowed'] is True, 'The operator declined the MCP ' + stage + '.')
            if self.deadline is None:
                server.wire.deadline = time.monotonic() + _WIRE_SECONDS
        finally:
            with self.state.lock:
                self.state.questions.pop(token, None)

    def call(self, alias, arguments, call_id):
        require(type(alias) is str and alias in self.routes and type(call_id) is str and call_id,
                'Unknown MCP tool or call ID.')
        server, name = self.routes[alias]
        receipt = self.prefix + graph.digest([self.attempt, call_id])
        home = server.studio.home
        with server.use(self.deadline, self.stopped) as client:
            client.check()
            server.check()
            server.receipt = receipt
            require(not (Path(home) / 'mcp-receipts' / (receipt + '.reserved')).exists(),
                    'This MCP request has already been dispatched.')
            args = copy.deepcopy(arguments)
            view = client.review_call([t['name'] for t in server.selection['tools']], name, args)
            details = dict(tool=name, arguments=args, previousUnknown=_unknown(home, self.prefix))
            self._ask(server, 'call', details)
            server.check()
            client.check()
            try:
                result = client.invoke(view['approval'], confirmed=True, keep_open=True)
            except wire.Unknown:
                raise ValueError('MCP result unknown. Check for effects before approving another call.') from None
            self._ask(server, 'result', dict(details, result=result))
            server.check()
            client.check()
            _record(home, receipt + '.approved', dict(event='approved-for-return', result=graph.digest(result)))
            client.check()
            self.evidence.append(dict(server=server.name, name=name, receipt=receipt,
                                      arguments=graph.digest(args), result=graph.digest(result)))
            return graph.encode(result).decode()

    def close(self):
        self.closed.set()


def finish(studio, run_id):
    state = _state(studio)
    with state.lock:
        grant = state.runs.pop(run_id, None)
    if grant:
        grant.close()


def shutdown(studio):
    state = _state(studio)
    with state.lock:
        state.closed = True
        resources = list(state.tickets.values()) + list(state.runs.values())
        state.tickets.clear()
        state.staged.clear()
        state.runs.clear()
        for question in state.questions.values():
            question['event'].set()
        state.questions.clear()
    for resource in resources:
        resource.close()


def _drop(state, ticket):
    with state.lock:
        server = state.tickets.pop(ticket, None)
        if server and state.staged.get((server.node, server.name)) is server:
            state.staged.pop((server.node, server.name))
    if server:
        server.close()


def request(studio, op, data):
    """Caller must enforce local_log. Never expose these operations as agent tools."""
    state = _state(studio)
    require(not state.closed and not studio.stopping and type(data) is dict and op in OPS, _REVIEW)
    if op == 'mcp-sets':
        import mcp_sets
        return mcp_sets.request(studio, state, data)
    if op == 'mcp-pending':
        graph.shape(data, '', 'MCP requests')
        with state.lock:
            return dict(items=[copy.deepcopy(q['item']) for q in state.questions.values()],
                        active=sorted(state.runs))
    if op == 'mcp-answer':
        graph.shape(data, 'ticket allow', 'MCP answer')
        require(type(data['allow']) is bool and type(data['ticket']) is str, 'Choose allow or decline.')
        with state.lock:
            q = state.questions.pop(data['ticket'], None)
            require(q, 'This MCP decision has ended. Check the current call.')
            q['allowed'] = data['allow']
            q['event'].set()
        return dict(ok=True)
    if op == 'mcp-close':
        if 'id' in data:
            graph.shape(data, 'id', 'Disconnect this run')
            finish(studio, data['id'])
        else:
            graph.shape(data, 'ticket', 'Disconnect this server')
            _drop(state, data['ticket'])
        return dict(ok=True)
    if op == 'mcp-preview':
        graph.shape(data, 'node server' + (' selection' if 'selection' in data else ''), 'MCP launch')
        node, name = data['node'], data['server']
        require(graph.string(node) and type(name) is str, 'Choose a registered server and an Agent.')
        agent_catalog._server_name(name)
        expected = data.get('selection')
        if expected is not None:
            graph.shape(expected, 'server registration tools', 'Saved MCP tools')
            with state.lock:
                old = state.staged.get((node, name))
                if old and expected == old.selection:
                    try:
                        old.check()
                    except ValueError:
                        pass
                    else:
                        return dict(connected=True, node=node, server=name, registration=old.registration)
        root = Path(getattr(studio, 'mcp_root', Path.home() / '.codex'))
        registration = wire.configured(root, name)
        if 'url' in registration:
            import https_broker
            server = https_broker.Server(studio, node, name, expected)
        else:
            server = _Server(studio, node, name, expected)
        with state.lock:
            require(not state.closed, _REVIEW)
            state.tickets[server.ticket] = server
            # A preview or an unapplied edit must never leave a child running
            # indefinitely. Bound grants live until disconnect or the run ends.
            server.expiry = threading.Timer(300, _drop, args=(state,server.ticket))
            server.expiry.daemon = True
            server.expiry.start()
        return copy.deepcopy(server.preview)
    graph.shape(data, 'ticket confirmed' if op == 'mcp-launch' else 'ticket tools', 'MCP session')
    with state.lock:
        server = state.tickets.get(data['ticket'])
        require(server and not server.owner and server.selection is None, _REVIEW)
    if op == 'mcp-launch':
        try:
            return server.launch(data['confirmed'])
        except BaseException:
            _drop(state, server.ticket)
            raise
    with server.use():
        server.check()
        selected = server.choose(data['tools'])
        require(server.expected is None or selected == server.expected, _REVIEW)
        key = server.node, server.name
        with state.lock:
            require(not state.closed and state.tickets.get(server.ticket) is server and not server.selection, _REVIEW)
            server.selection = selected
            old = state.staged.get(key)
            state.staged[key] = server
    if old:
        _drop(state, old.ticket)
    return dict(node=server.node, selection=copy.deepcopy(selected))


def connected(studio, run):
    if not any(_bindings(run['graph'])):
        return True
    state = _state(studio)
    with state.lock:
        grant = state.runs.get(run['id'])
    if not grant:
        return False
    try:
        grant.check(run)
    except (ValueError, OSError):
        return False
    return True
