"""Window-local review and consent. No skill text or authority in the journal."""
import secrets
import time

import agent_catalog
import agent_mcp
import engine
import graph
import privacy

OPS = ('agent-catalog', 'agent-preview', 'agent-add', 'agent-review', 'agent-reconnect', 'attempt-history', 'attempt-guidance')
_REVIEW = 'Review Agent access again in Studio before starting a new run.'
_REFRESH = 'Agent instructions changed or are unavailable. Reload the catalog, reselect the instructions and review a new run.'


def _load(home, access):
    rows, used = [], 0
    for pin in access['instructions']:
        row = agent_catalog.preview(home, pin['id'], pin['digest'])
        used += len(row['text'].encode())
        graph.require(used <= 65536, 'Choose fewer instructions for this Agent. The limit is 64 KiB.')
        rows.append(row)
    return rows


def _review(home, g):
    agents = []
    size = 0
    for key, node in engine._Plan(g).nodes.items():
        if 'access' not in node['config']:
            continue
        access = node['config']['access']
        entry = dict(node=key, instructions=_load(home, access), tools=access['tools'])
        if access.get('runTools'):
            entry['runTools'] = True
        if 'mcp' in access:
            entry['mcp'] = access['mcp']
        size += len(graph.encode(entry))
        graph.require(size <= 2_000_000, 'Choose fewer instructions across this Cycle.')
        agents.append(entry)
    graph.require(agents, 'No Agent resources to review.')
    return agents


def request(studio, op, data):
    if op in ('attempt-history', 'attempt-guidance'):
        import attempt_history
        return attempt_history.request(studio, data, guidance=op == 'attempt-guidance')
    if op == 'agent-catalog':
        graph.shape(data, '', 'Agent catalog')
        return agent_catalog.catalog(studio.home, hints=True)
    if op == 'agent-preview':
        graph.shape(data, 'id digest', 'Agent instructions')
        return agent_catalog.preview(studio.home, data['id'], data['digest'])
    if op == 'agent-add':
        graph.shape(data, 'name text', 'Studio skill')
        return agent_catalog.add(studio.home, data['name'], data['text'])
    if op == 'agent-reconnect':
        graph.shape(data, 'id accessConsent', 'Reconnect Agent access')
        with studio.mutex:
            graph.require(not studio.stopping and type(data['id']) is str
                          and data['id'] not in studio.active, 'Wait for the run to stop.')
            run = studio.engine.peek(data['id'])
            sizes = consume(studio, data, run['graph'], True, run=run)
            bind(studio, run, sizes)
        return dict(id=run['id'], connected=True)
    graph.require(op == 'agent-review', _REVIEW)
    if 'id' in data:
        graph.shape(data, 'id', 'Review saved Agent access')
        run = studio.engine.peek(data['id'])
        identity = (run['id'], engine._binding(run))
        g = graph.validate(run['graph'])
    else:
        graph.shape(data, 'graph', 'Agent review')
        identity = None
        g = graph.validate(data['graph'])
    agents = _review(studio.home, g)
    digest = graph.digest(g)
    ticket = secrets.token_hex(24)
    with studio.mutex:
        while len(studio.agent_reviews) >= 16:
            studio.agent_reviews.pop(next(iter(studio.agent_reviews)))
        studio.agent_reviews[ticket] = (digest, time.monotonic() + 300, identity)
    return dict(ticket=ticket, digest=digest, agents=agents)


def consume(studio, data, g, local, *, run=None):
    """Called under the Studio mutex, before provider checks or reference admission."""
    if not graph.has_access(g):
        graph.require('accessConsent' not in data, _REVIEW)
        return False
    graph.require(local, _REVIEW)
    consent = data.get('accessConsent')
    graph.shape(consent, 'ticket confirmed', 'Review Agent access in Studio')
    graph.require(type(consent['ticket']) is str and consent['confirmed'] is True, _REVIEW)
    token = studio.agent_reviews.pop(consent['ticket'], None)
    identity = (run['id'], engine._binding(run)) if run is not None else None
    graph.require(token and token[0] == graph.digest(g) and token[1] >= time.monotonic()
                  and token[2] == identity, _REVIEW)
    agents = _review(studio.home, g)
    if any('mcp' in row for row in agents):
        graph.require('usageCredits' not in (run or data).get('grants', []),
                      'MCP tools require a manual run with included usage only.')
        agent_mcp.verify(studio, g)
    references = 'reference' in run if run is not None else 'references' in data
    if not references and any(row['tools'] for row in agents):
        import plan_inspection
        inputs = run['inputs'] if run is not None else plan_inspection.run_flags(data)
        graph.require(not plan_inspection.requires_originals(engine._Plan(g), inputs),
                      'Select local references together with the Agent tools allowed to read them.')
    return _sizes(agents)


def _sizes(agents):
    return {row['node']:len(engine.instruction_prefix(row['instructions']).encode()) for row in agents}


def bind(studio, run, sizes):
    graph.require(graph.has_access(run['graph']), _REVIEW)
    studio.agent_grants[run['id']] = Grant(studio.home, run, agent_mcp.bind(studio, run), sizes)


def require_connected(studio, key, local):
    saved = studio.engine.peek(key)
    if graph.has_access(saved['graph']):
        graph.require(local and connected(studio, saved),
                      'Review and reconnect Agent access in Studio before continuing.')


def connected(studio, run):
    grant = studio.agent_grants.get(run['id'])
    return (grant is not None and grant.identity == (run['id'], run['digest'], engine._binding(run))
            and (grant.mcp is None or agent_mcp.connected(studio, run)))


class Grant:
    """One explicit start in one Studio process. Never reconstructed from saved state."""

    def __init__(self, home, run, mcp=None, sizes=None):
        self.mcp = mcp
        self.home = home
        self.sizes = sizes if sizes is not None else _sizes(_review(home, run['graph']))
        self.identity = run['id'], run['digest'], engine._binding(run)

    def check(self, run):
        if self.mcp is not None:
            self.mcp.check(run)
        graph.require(self.identity == (run['id'], run['digest'], engine._binding(run)), _REVIEW)

    def prepare(self, run, key, prompt):
        self.check(run)
        access = engine._Plan(run['graph']).nodes[key]['config']['access']
        try:
            rows = _load(self.home, access)
        except ValueError:
            raise ValueError(_REFRESH) from None
        prefix = engine.instruction_prefix(rows)
        graph.require(len(prefix.encode()) == self.sizes[key], _REFRESH)
        prompt = prefix + prompt
        # The review sheet and the adapter measure this same assembled request.
        # The 64 KiB confirmation threshold is not an execution limit.
        size = len(prompt.encode())
        if size > graph.LIMIT:
            raise engine.AgentRequestTooLarge(size)
        privacy.screen(prompt)
        return prompt
