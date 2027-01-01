"""Studio graph format 1. This module has no provider or filesystem access."""
import hashlib
import heapq
import json
import math
import re
from collections import defaultdict

TYPES = ('text', 'object', 'boolean', 'number', 'array')
TEXT_RULES = {'equals': 'Equals text', 'not_equals': 'Does not equal text',
              'contains': 'Contains text', 'not_contains': 'Does not contain text'}
PAIR_RULES = ('equals_input', 'not_equals_input', 'contains_input', 'not_contains_input')
SLUG = re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,47}')
CONFIG = {'dynamic': 'goal guidance generator maxSteps maxIterations allowInference allowScripts allowHalt',
          'halt': 'mode reason', 'input': '', 'human': 'prompt', 'agent': 'prompt fields',
          'review': 'criteria target', 'cycle': 'pin', 'repeat': 'pin limit', 'script': 'op arg',
          'api': 'method url headers body auth fields timeout maxBytes mock sample',
          'program': 'language source stdin argv timeout maxBytes',
          'loop': 'op arg until limit', 'check': 'op arg'}
LIMIT = 2_000_000
SCHEMA_LIMIT = 65536


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def loads(raw):
    def pairs(items):
        result = dict(items)
        require(len(items) == len(result), 'Duplicate key')
        return result

    def bad(value):
        raise ValueError('Non-finite number')

    value = json.loads(raw, object_pairs_hook=pairs, parse_constant=bad)
    encode(value)
    return value


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode()


def _digest_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return _digest_bytes(encode(value))


def matches(value, kind):
    return {str: 'text', dict: 'object', bool: 'boolean', int: 'number',
            float: 'number', list: 'array'}.get(type(value)) == kind and (
                type(value) is not float or math.isfinite(value))


def _stop_rule(kind, rule, key):
    """Only inspect the carried value. No expressions, paths or coercion."""
    shape(rule, 'op field value' if kind == 'object' else 'op value', key + ' stop condition')
    op, value = rule['op'], rule['value']
    text = string(value)
    require((kind == 'text' and op == 'contains' and text) or
            (kind == 'boolean' and op == 'equals' and type(value) is bool) or
            (kind == 'number' and op == 'atLeast' and type(value) is int and abs(value) <= 9007199254740991) or
            (kind == 'object' and op == 'field' and slug(rule['field']) and (type(value) is bool or text)),
            key + ': check the stop condition against the Cycle output type')


def stop_matches(rule, value):
    op, goal = rule['op'], rule['value']
    if op == 'contains':
        return type(value) is str and goal in value
    if op == 'atLeast':
        return matches(value, 'number') and value >= goal
    if op == 'field':
        value = value.get(rule['field']) if type(value) is dict else None
    return type(value) is type(goal) and value == goal


def input_nodes(g):
    return {n['id']: n for n in g['nodes'] if n['kind'] == 'input'}


def require_input(node, value, *, type_error=None):
    require(matches(value, node['out']), type_error or node['id'] + ' requires ' + node['out'])
    if node['config'].get('required') is True:
        require(string(value), 'Enter nonblank text for ' + node['id'] + '.')


def slug(value):
    return (type(value) is str and SLUG.fullmatch(value)
            and value not in ('constructor', 'prototype', 'toString', 'hasOwnProperty'))


def string(value):
    return type(value) is str and bool(value.strip())


def shape(obj, keys, where):
    require(type(obj) is dict and set(obj) == set(keys.split()),
            where + ' requires exactly ' + keys)


REFERENCE_TOOLS = ('list_sources', 'search_sources', 'read_source')
RUN_TOOLS = ('working_files', 'search_web', 'choose_searches')


# Portable job requirements. The only values allowed here describe the task.
# Runtime grants, host names, tool handles and inventory never belong in this field.
NEEDS = {'list_sources': 'List original files', 'search_sources': 'Search original text',
         'read_source': 'Read original files', 'working_files': 'Working files',
         'search_web': 'Public search', 'choose_searches': 'Agent-selected searches',
         'browser': 'Browser tests', 'images': 'Image input', 'commands': 'Command execution'}


def _needs(key, needs):
    require(type(needs) is dict and needs and needs.keys() <= NEEDS.keys()
            and all(level in ('required', 'optional') for level in needs.values()),
            key + ': choose supported Agent needs and mark each required or optional.')
    require(not {'search_web', 'choose_searches'} <= needs.keys(),
            key + ': choose one public search mode.')


def has_access(g):
    return any('access' in n['config'] or (
        n['kind'] in ('cycle', 'repeat') and n['config'].get('limit', 1) > 0
        and has_access(g['packages'][n['config']['pin']])) for n in g['nodes'])


def run_tools(access):
    # Eligibility only. Originals still follow the explicit tools list.
    return access is None or access.get('runTools') is True


def _access(value):
    extended = type(value) is dict and 'mcp' in value
    if type(value) is dict and 'runTools' in value:
        require(not extended, 'Choose run tools or connected MCP tools for this Agent.')
        shape(value, 'instructions tools runTools', 'Agent access')
        require(value['runTools'] is True and value['instructions'],
                'Select instructions to use with run tools, or use run defaults.')
    else:
        shape(value, 'instructions tools mcp' if extended else 'instructions tools', 'Agent access')
    if extended:
        servers = value['mcp']
        require(type(servers) is list and servers, 'Select at least one MCP server.')
        previous = ''
        for row in servers:
            shape(row, 'server registration tools', 'MCP selection')
            server, pin = row['server'], row['registration']
            require(type(server) is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_. -]{0,63}', server)
                    and server == server.strip()
                    and server > previous and type(pin) is str and re.fullmatch('[a-f0-9]{64}', pin)
                    and type(row['tools']) is list and row['tools'],
                    'Select distinct, pinned MCP servers and tools in name order.')
            previous, last = server, ''
            for tool in row['tools']:
                shape(tool, 'name digest', 'MCP tool')
                name = tool['name']
                require(type(name) is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', name)
                        and name > last and type(tool['digest']) is str
                        and re.fullmatch('[a-f0-9]{64}', tool['digest']),
                        'Select distinct, pinned MCP tools in name order.')
                last = name
    pins, tools = value['instructions'], value['tools']
    require(type(pins) is list and type(tools) is list
            and all(tool in REFERENCE_TOOLS for tool in tools)
            and len(tools) == len(set(tools)), 'Choose instructions and distinct reference tools.')
    seen = set()
    for pin in pins:
        shape(pin, 'id digest', 'Agent instruction pin')
        key = pin['id']
        require(type(key) is str and key not in seen and (
            key == 'user/AGENTS.md' or re.fullmatch(
                r'(?:studio|codex|agents|system)/[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', key))
            and type(pin['digest']) is str and re.fullmatch('[a-f0-9]{64}', pin['digest']),
            'Choose distinct, pinned Agent instructions from the catalog.')
        seen.add(key)


def has_dynamic(g):
    return any(n['kind'] == 'dynamic' for n in g['nodes']) or any(
        has_dynamic(child) for child in g['packages'].values())


def live_api(node):
    return node['kind'] == 'api' and node['config']['mock'] is False


def has_api(g, *, live=False):
    return any(live_api(n) if live else n['kind'] == 'api' for n in g['nodes']) or any(
        has_api(child, live=live) for child in g['packages'].values())


def has_program(g):
    """A per-attempt decision in the window, never a standing graph grant."""
    return any(n['kind'] == 'program' for n in g['nodes']) or any(
        has_program(child) for child in g['packages'].values())


def effects(g):
    # A child can stop siblings and ancestors outside its own package. Its
    # contents can request that privilege but cannot supply the parent grant.
    result = set()

    def visit(definition, nested):
        for n in definition['nodes']:
            kind, config = n['kind'], n['config']
            if kind in ('agent', 'review') or (kind == 'human' and
                    config.get('form', {}).get('mode') in ('guided', 'adaptive')):
                result.add('inference')
            if kind == 'dynamic':
                if config['generator'] == 'agent' or config['allowInference']:
                    result.add('inference')
                if config['allowHalt']:
                    result.add('haltParent')
            if kind == 'halt' and nested:
                result.add('haltParent')
            if kind in ('cycle', 'repeat') and config.get('limit', 1) > 0:
                visit(definition['packages'][config['pin']], True)

    visit(g, False)
    return sorted(result)


def require_child_steps(nodes):
    """Reject top-level starts before offering a valid standalone definition as a child."""
    for n in nodes:
        require('startOnRun' not in n['config'],
                n['id'] + ': Start on run is only available in the top-level workflow. '
                'Keep this step in the parent or use a version with a wired input.')


def interface(g):
    """Public ports are stable node IDs. Labels and positions are presentation."""
    used = {edge['from'] for edge in g['edges']}
    return ({n['id']: n['out'] for n in g['nodes'] if n['kind'] == 'input'},
            {n['id']: n['out'] for n in g['nodes'] if n['id'] not in used and n['kind'] != 'halt'})


def result_ports(g):
    """Unconnected inputs are private starts. Use an explicit step to return one."""
    ends = interface(g)[1]
    return [n['id'] for n in g['nodes'] if n['kind'] != 'input' and n['id'] in ends]


def input_aliases(g):
    """Report legacy single-input names once per validated definition, even at zero repeats."""
    aliases = []
    seen = set()

    def visit(definition, fingerprint):
        inputs = {pin: interface(child)[0] for pin, child in definition['packages'].items()}
        ports = {edge['to']: edge['port'] for edge in definition['edges']}
        for node in definition['nodes']:
            if node['kind'] not in ('cycle', 'repeat'):
                continue
            pin = node['config']['pin']
            sources = inputs[pin]
            port = ports[node['id']]
            if len(sources) == 1 and port not in sources:
                fingerprint = fingerprint or digest(definition)
                aliases.append(dict(graphDigest=fingerprint, node=node['id'], kind=node['kind'],
                                    pin=pin, port=port, expected=next(iter(sources))))
        for pin, child in sorted(definition['packages'].items()):
            if pin not in seen:
                seen.add(pin)
                visit(child, pin)

    visit(g, None)
    return aliases


def result_type(outputs):
    return next(iter(outputs.values())) if len(outputs) == 1 else 'object'


def check_live_api_changes(draft, source):
    """Builder may retain a configured live step at its original path. Sending always needs approval."""
    # A reviewed Builder response may edit an opted-in task. It cannot
    # enable a new independent start, move one or undo the owner's choice.
    def starts(g):
        return {n['id']: n['kind'] for n in g['nodes'] if n['config'].get('startOnRun')}
    require(starts(draft) == (starts(source) if source else {}),
            'Keep existing starts. Change Start on run in the step settings.')
    if not has_api(draft, live=True):
        return
    prior = {n['id']: n for n in source['nodes']} if source else {}
    for n in draft['nodes']:
        old = prior.get(n['id'])
        if live_api(n):
            require(old and live_api(old) and digest(old['config']) == digest(n['config']),
                    'Use sample API responses in Builder. Enable live requests in Studio.')
        if n['kind'] in ('cycle', 'repeat'):
            original = (source['packages'][old['config']['pin']]
                        if old and old['kind'] == n['kind'] else None)
            check_live_api_changes(draft['packages'][n['config']['pin']], original)


def validate(g, *, document_plan=None, step_ranks=None, proposal=False, api_base=None,
             check_fields=False, field_scope=None):
    encoded = encode(g)
    require(len(encoded) <= LIMIT, 'Graph exceeds 2 MB')
    versions, layouts = {}, {}
    fuel = [256]
    iterations = [256]

    def visit(graph, ancestry, fingerprint):
        shape(graph, 'format name version nodes edges packages', 'Graph')
        require(type(graph['format']) is int and graph['format'] == 1, 'Expected format 1')
        name, version = graph['name'], graph['version']
        require(string(name) and len(name) <= 120 and type(version) is str and
                re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version), 'Check name and x.y.z version')
        require(len(ancestry) < 8 and name not in ancestry, 'Recursive or too deep cycle ' + name)
        key = (name, version)
        require(versions.setdefault(key, fingerprint) == fingerprint,
                'Conflicting content for ' + name + ' ' + version)
        nodes, edges, packages = graph['nodes'], graph['edges'], graph['packages']
        require(nodes != [], 'This graph is empty. Add an Input or describe the workflow you want to build.')
        require(type(nodes) is list and type(edges) is list and len(edges) <= 512
                and type(packages) is dict, 'Expected nodes, edges and packages')
        fuel[0] -= len(nodes)
        require(fuel[0] >= 0, 'More than 256 expanded nodes. Review loop limits or simplify pinned Cycles.')
        by_id, children, costs = {}, {}, {}
        for n in nodes:
            shape(n, 'id label kind x y out config', 'Node')
            i, kind, c = n['id'], n['kind'], n['config']
            require(slug(i) and i not in by_id, 'Invalid or duplicate node ID ' + str(i))
            by_id[i] = n
            require(string(n['label']) and len(n['label']) <= 160 and
                    all(type(n[k]) is int and abs(n[k]) <= 100000 for k in ('x', 'y')),
                    i + ': check label or coordinates')
            require(string(kind) and kind in CONFIG and
                    (n['out'] == 'none' if kind == 'halt' else n['out'] in TYPES), i + ': unknown kind or type')
            fields = CONFIG[kind]
            if type(c) is dict and 'startOnRun' in c:
                if ancestry:
                    require_child_steps([n])
                require(kind in ('agent', 'api') and c['startOnRun'] is True,
                        i + ': only a prompt-only Agent or an offline API sample can start on run. '
                        'Remove startOnRun to use a wire.')
                fields += ' startOnRun'
            if kind == 'repeat' and type(c) is dict and 'until' in c:
                fields += ' until'
                _stop_rule(n['out'], c['until'], i)
                require(c.get('limit') != 0, i + ': Repeat until needs at least one pass')
            if kind == 'halt' and type(c) is dict and 'mode' not in c:
                fields = 'reason'
            if kind == 'input' and c != {}:
                require(n['out'] == 'text' and type(c) is dict and c.get('required') is True,
                        i + ': only text inputs can set required to true. Otherwise use an empty config.')
                fields = 'required'
            if kind == 'agent' and type(c) is dict and 'contract' in c:
                fields += ' contract'
            if kind == 'agent' and type(c) is dict and 'needs' in c:
                fields += ' needs'
                _needs(i, c['needs'])
            if kind == 'agent' and type(c) is dict and 'access' in c:
                fields += ' access'
                _access(c['access'])
            if kind == 'human' and type(c) is dict and 'form' in c:
                fields += ' form'
            if kind in ('human','check','script') and type(c) is dict and 'target' in c:
                fields += ' target'
            if kind == 'human' and type(c) is dict and 'expiresAfter' in c:
                fields += ' expiresAfter'
                require(type(c['expiresAfter']) is int and 1 <= c['expiresAfter'] <= 604800,
                        i + ': approval window must be 1 to 604800 seconds')
            shape(c, fields, i + ' config')
            if kind in ('cycle', 'repeat'):
                pin = c['pin']
                if kind == 'repeat':
                    require(type(c['limit']) is int and 0 <= c['limit'] <= 256,
                            i + ': choose a repeat count from 0 to 256')
                require(string(pin) and pin in packages and
                        (pin in children or digest(packages[pin]) == pin),
                        i + ': missing or changed package')
                count = c.get('limit', 1)
                # Check the definition even when the body is unreachable. Charge
                # every expanded instance against the same budgets.
                before = fuel[0], iterations[0]
                if pin not in children:
                    # Validate every definition separately, including a skipped
                    # package at the outer limit. Charge only executed copies.
                    fuel[0] = iterations[0] = 256
                    children[pin] = visit(packages[pin], ancestry + (name,), pin)
                    costs[pin] = 256 - fuel[0], 256 - iterations[0]
                fuel[0] = before[0] - count * costs[pin][0]
                iterations[0] = before[1] - count * costs[pin][1]
                if kind == 'repeat':
                    iterations[0] -= count
                require(fuel[0] >= 0, 'More than 256 expanded nodes. Review loop limits or simplify pinned Cycles.')
                require(iterations[0] >= 0, 'More than 256 iterations across expanded graph. Review loop limits and reduce passes.')
        require(set(children) == set(packages), 'Remove unreferenced packages')
        incoming = defaultdict(dict)
        for e in edges:
            named = type(e) is dict and 'outlet' in e
            shape(e, 'from to port type when' + (' outlet' if named else ''), 'Edge')
            a, b, p = e['from'], e['to'], e['port']
            require(slug(a) and slug(b) and a in by_id and b in by_id, 'Unknown endpoint')
            require(slug(p) and p not in incoming[b], b + ': duplicate or invalid port ' + str(p))
            require(by_id[a]['kind'] != 'halt', 'Halt is terminal and has no output.')
            wire_type = by_id[a]['out']
            if named:
                require(by_id[a]['kind'] == 'cycle' and slug(e['outlet']),
                        a + ': only a Cycle can expose a named output')
                outputs = children[by_id[a]['config']['pin']][1]
                require(e['outlet'] in outputs, a + ': missing output ' + e['outlet'])
                wire_type = outputs[e['outlet']]
            require(e['type'] == wire_type, a + ': wire type must match output')
            require(e['when'] == 'always' or (e['type'] == 'boolean' and e['when'] in ('true', 'false', 'only-true', 'only-false')),
                    a + ': route requires a Boolean')
            incoming[b][p] = e
        # Visit the earliest ready node in source order to preserve diagnostics.
        # Multiple ports can depend on the same parent.
        parents = {i: {e['from'] for e in incoming[i].values()} for i in by_id}
        dependents = defaultdict(list)
        remaining = {}
        ready = []
        for rank, i in enumerate(by_id):
            remaining[i] = len(parents[i])
            if not parents[i]:
                ready.append((rank, i))
            for parent in parents[i]:
                dependents[parent].append((rank, i))
        ancestors = {}
        coverage = {}
        while ready:
            _, i = heapq.heappop(ready)
            ancestors[i] = parents[i].union(*(ancestors[a] for a in parents[i]))
            _contract(by_id[i], incoming[i], ancestors[i], by_id, children)
            if by_id[i]['kind'] == 'check' and by_id[i]['config']['op'] == 'coverage_v1':
                author = incoming[i]['draft']['from']
                owner = incoming[i]['approved']['from']
                require(len([e for e in incoming[author].values() if e['from'] == owner]) == 1,
                        i + ': connect the same approval directly to ' + author + ' once.')
                require(coverage.setdefault(author, owner) == owner,
                        i + ': use one approved source per author.')
            if by_id[i]['kind'] == 'review' and len(incoming[i]) == 2:
                _support(i, incoming, by_id)
            if by_id[i]['kind'] == 'dynamic':
                # Charge even mutually exclusive branches. A Repeat multiplies
                # the whole definition's reservation, exactly like ordinary work.
                require(len(ancestry) < 7, 'Leave one Cycle level for the generated plan.')
                fuel[0] -= by_id[i]['config']['maxSteps']
                iterations[0] -= by_id[i]['config']['maxIterations']
                require(fuel[0] >= 0 and iterations[0] >= 0,
                        'Dynamic reservations exceed 256 expanded steps or iterations. Reduce the limits.')
            if by_id[i]['kind'] == 'loop':
                iterations[0] -= by_id[i]['config']['limit']
                require(iterations[0] >= 0, 'More than 256 iterations across expanded graph. Review loop limits and reduce passes.')
            for rank, child in dependents[i]:
                remaining[child] -= 1
                if remaining[child] == 0:
                    heapq.heappush(ready, (rank, child))
        require(len(ancestors) == len(by_id), 'Circular dependencies. Use a bounded loop node.')
        ports = interface(graph)
        layouts[id(graph)] = (by_id, incoming, list(ancestors), ports, packages)
        return ports

    visit(g, (), _digest_bytes(encoded))
    if proposal:
        check_live_api_changes(g, api_base)
    if check_fields:
        # New work needs the same field checks as a proposal. Keep the original
        # checks below for the stored format, including unused child definitions.
        # An execution check must never change the rules for live API edits.
        _shapes(id(g), layouts, {}, proposal=True, root=True, path=(), scope=field_scope)
    # Walk each definition once with unknown inputs, including zero-repeat
    # bodies. Then specialize each executed call site within the expansion cap.
    for child in layouts:
        _shapes(child, layouts, {}, document_plan if child == id(g) else None,
                proposal=proposal, root=child == id(g))
    if step_ranks is not None:
        # Top-level display order. Saved order breaks ties among ready steps.
        step_ranks.update((key, rank) for rank, key in enumerate(layouts[id(g)][2]))
    return g


def _support(key, incoming, nodes):
    # A supporting memo must come from this very artifact. Every path from
    # the memo must lead back to its author, so both inputs skip together.
    target = nodes[key]['config']['target']
    pending = [incoming[key]['context']['from']]
    allowed = {'script','agent','check','review'}
    seen = {target}
    require(pending[0] != target, key + ': choose distinct supporting evidence')
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        edges = incoming[name].values()
        require(nodes[name]['kind'] in allowed and edges and all(e['when']=='always' for e in edges),
                key + ': context must derive only from the reviewed artifact on unconditional wires')
        pending.extend(e['from'] for e in edges)


def _contract(n, incoming, ancestors, nodes, children):
    i, k, out, c = n['id'], n['kind'], n['out'], n['config']
    types = [e['type'] for e in incoming.values()]

    def check(ok, reason='incompatible ports or operation'):
        require(ok, i + ': ' + reason)

    def ports(action, accepted=TYPES, result=None, *, many=False):
        check(many or len(types) == 1, f'{action} needs one input. You connected {len(types)}.')
        for name, edge in incoming.items():
            actual = edge['type']
            if actual not in accepted:
                wanted = ' or '.join(accepted) if accepted != ('object',) else 'an object'
                hint = ''
                if actual == 'object' and accepted == ('text',):
                    hint = ' Add a Script before this step. Choose Read one field and enter a text field name.'
                check(False, f'{action} needs {wanted} at port {name}. The connected type is {actual}.' + hint)
        if result is not None:
            check(out == result, f'{action} has {out} output. Set the output to {result}.')

    if k == 'input':
        check(not types, 'an input cannot have incoming wires')
        return
    if c.get('startOnRun'):
        check(not incoming, 'Choose either Start on run or an incoming wire.')
        if k == 'agent':
            check(c.get('access') == dict(tools=[], instructions=[]),
                  'For Start on run, choose no tools or skills in Agent resources.')
            check('required' not in c.get('needs', {}).values(),
                  'A prompt-only Agent cannot require resources. Remove the requirement or use an input.')
            check(string(c['prompt']) and not re.search(r'\{\s*[A-Za-z_][A-Za-z0-9_.-]*\s*\}', c['prompt']),
                  'Write self-contained instructions without input placeholders.')
    else:
        check(types, 'connect an input')
    if 'prompt' in c:
        check(string(c['prompt']), 'Enter text in the Instructions field.')
    if 'target' in c:
        check(slug(c['target']) and c['target'] in ancestors and nodes[c['target']]['kind'] == 'agent',
              'target must be an upstream agent')
    if k == 'dynamic':
        import dynamic_cycle
        check(len(types) == 1, 'Connect exactly one starting value to this Dynamic Cycle.')
        dynamic_cycle.validate(n, types[0])
    elif k == 'halt':
        check(len(types) == 1, 'Connect one wire to Halt. Set a condition on a Boolean wire.')
        check(c.get('mode', 'soft') in ('soft', 'hard'), 'Choose Soft or Hard.')
        check(string(c['reason']) and len(c['reason']) <= 400, 'Enter a Halt reason up to 400 characters.')
    elif k == 'api':
        import api_call
        check(out == 'object', 'An API call returns an object.')
        api_call.validate(n, {port: e['type'] for port, e in incoming.items()})
    elif k == 'program':
        import local_script
        local_script.validate(n, {port: e['type'] for port, e in incoming.items()})
    elif k == 'human':
        if 'form' in c:
            import gates
            check(out == 'object', 'an answer gate returns an object')
            gates.validate(c['form'], incoming)
        else:
            check(types == [out])
    elif k in ('cycle', 'repeat'):
        sources, sinks = children[c['pin']]
        check(sinks, 'A nested Cycle needs a result in addition to its Halt branch.')
        if len(sources) == 1:
            check(types == list(sources.values()), 'connect one ' + next(iter(sources.values())) + ' input')
        else:
            check({port: e['type'] for port, e in incoming.items()} == sources,
                  'match Cycle inputs ' + ', '.join(name + ' (' + t + ')' for name, t in sources.items()))
            check(not any(e['when'].startswith('only-') for e in incoming.values()),
                  'put a required condition inside the Cycle on the step it gates')
        check(out == result_type(sinks), 'Cycle output must be ' + result_type(sinks))
        if k == 'repeat':
            check(len(sources) == len(sinks) == 1 and types == [out],
                  'a repeated graph must preserve its type with one input and one output')
    elif k in ('agent', 'review'):
        values = c['fields' if k == 'agent' else 'criteria']
        check(out == 'object' and type(values) is list and 1 <= len(values) <= 50
              and all((slug(v) if k == 'agent' else string(v)) for v in values)
              and len(values) == len(set(values)), 'expected distinct fields or criteria and object output')
        if k == 'review':
            single = types == ['object'] and next(iter(incoming.values()))['from'] == c['target']
            supported = (set(incoming) == {'artifact','context'} and types == ['object','object']
                         and incoming['artifact']['from'] == c['target'])
            check(single or supported, 'review requires its agent, or two object ports named artifact and context')
    else:
        op, arg = c['op'], c['arg']
        check(string(op) and type(arg) is str)
        if k == 'loop':
            check(types == ['text'] and out == 'text' and op in ('upper', 'lower', 'trim', 'append')
                  and type(c['limit']) is int and 0 <= c['limit'] <= 256 and type(c['until']) is str)
        elif op in PAIR_RULES:
            check(len(types) == 2, f'Connect two inputs to compare. You connected {len(types)}.')
            check(len({(e['from'], e.get('outlet')) for e in incoming.values()}) == 2,
                  'Connect two different outputs to compare.')
            check(not arg, 'Use an empty arg for a comparison between inputs.')
            check(types[0] == types[1], f'Use the same type for both inputs. You connected {types[0]} and {types[1]}.')
            accepted = ('text',) if 'contains' in op else TYPES
            ports('Compare inputs', accepted, types[0] if k == 'check' else 'boolean', many=True)
        elif op in TEXT_RULES:
            ports(TEXT_RULES[op], ('text',), 'text' if k == 'check' else 'boolean')
        elif k == 'check':
            if op == 'result':
                ports('Require a result', result=types[0])
                check(not arg, 'Require a result takes no argument.')
                check(next(iter(incoming.values()))['when'] == 'always',
                      'Use Always on the wire to Require a result. Put the condition on the preceding step.')
            elif op == 'coverage_v1':
                check(not arg and set(incoming) == {'approved', 'draft'} and types == ['object', 'object']
                      and out == 'object', 'Use two object inputs named approved and draft. Leave arg empty.')
                gate, author = nodes[incoming['approved']['from']], incoming['draft']['from']
                check(gate['kind'] == 'human' and 'form' not in gate['config'],
                      'Connect approved directly to a Person approval, without a form.')
                check(c.get('target') == author, 'Connect draft directly to the author and set that Agent as the repair target.')
                check(all(e['when'] == 'always' for e in incoming.values()), 'Use Always on both wires.')
                import requirement_check
                config = nodes[author]['config']
                check('contract' in config, 'Choose structured output for ' + author + ' before comparing coverage.')
                requirement_check.declared(author, contract(config['contract'], config['fields']))
            elif op == 'text_receipt':
                check(sorted(types) == ['object', 'text'] and out == 'text',
                      'Connect the original text and one receipt object. Choose text output.')
                check(len({e['from'] for e in incoming.values()}) == 2,
                      'Use different steps for the original text and its receipt.')
                check(all(e['when'] == 'always' for e in incoming.values()),
                      'Use Always on both wires. Put conditions on the preceding steps.')
                check(arg and arg == arg.strip() and arg.isprintable() and arg not in ('.', '..')
                      and not set('/\\:').intersection(arg),
                      'Enter the exact file name without a path.')
            elif op == 'questions':
                ports('Check the review questions', ('object',), 'object')
                check(re.fullmatch(r'[1-9][0-9]*', arg), 'Enter the expected number of questions.')
            elif op == 'schema':
                ports('Matches a format', ('object',), 'object')
            elif op == 'sources':
                ports('Verify source files', ('object',), 'object')
                check(not arg or re.fullmatch('[a-f0-9]{64}', arg), 'expected object and optional inventory digest')
            elif op in ('nonempty', 'empty'):
                ports('Has a value' if op == 'nonempty' else 'Does not have a value', result=types[0])
            else:
                check(False, 'Choose a supported check.')
        elif op == 'dependencies':
            ports('Check a task plan', ('object',), 'object')
            check(slug(arg), 'choose the field containing a task list')
        elif op == 'program':
            from program import validate_program
            validate_program(arg, {name: edge['type'] for name, edge in incoming.items()}, out)
        elif op == 'identity':
            ports('Pass through', result=types[0])
        elif op == 'documents':
            from packet import document_map
            ports('Choose files for a ZIP', result='object', many=True)
            try:
                document_map(arg,incoming)
            except ValueError as exc:
                raise ValueError(i + ' · ' + str(exc)) from None
        elif op in ('collect', 'bundle'):
            ports('Group inputs' if op == 'collect' else 'Pack inputs into a ZIP', result='object', many=True)
            if op=='bundle':
                bundle_ports(incoming)
        elif op == 'field':
            ports('Read one field', ('object',))
            check(string(arg), 'Read one field needs a field name.')
        elif op == 'template':
            ports('Write from a template', result='text', many=True)
            check(set(re.findall(r'\{([\w-]+)\}', arg)) <= incoming.keys(),
                  'Use only connected input names in the template.')
        elif op == 'join':
            ports('Join text', ('text',), 'text', many=True)
        elif op == 'count':
            ports('Count items', ('object', 'array', 'text'), 'number')
        elif op == 'fixture':
            ports('Look up a value', ('text',), 'object')
            mapping = loads(arg)
            check(type(mapping) is dict and all(type(item) is dict for item in mapping.values()),
                  'Each lookup result must be an object.')
        else:
            actions = {'trim': 'Trim whitespace', 'upper': 'Make uppercase', 'lower': 'Make lowercase'}
            check(op in actions, 'Choose a supported script action.')
            ports(actions[op], ('text',), 'text')

        if op == 'contains':
            _require_search_text(n, arg)
        elif op == 'not_contains':
            check(string(arg), 'Enter text in Text to find. Spaces alone are not enough.')


class EmptyCriterion(ValueError):
    """A formerly accepted check needs a human correction before execution."""


def check_search_repair(g):
    """Check a legacy snapshot after EmptyCriterion. Never change it or its pins."""
    nodes = []
    for node in g['nodes']:
        config = node['config']
        if (node['kind'] in ('check', 'script') and type(config) is dict and config.get('op') == 'contains'
                and type(config.get('arg')) is str and not string(config['arg'])):
            node = dict(node, config=dict(config, arg='Needs a search term'))
        nodes.append(node)
    # Recheck all other constraints, including every unedited nested definition.
    validate(dict(g, nodes=nodes))


def _require_search_text(node, arg):
    if not string(arg):
        raise EmptyCriterion(node.get('id', 'Contains') +
                             ': Enter text in Text to find. Spaces alone are not enough.')


def bundle_ports(ports):
    names = {k.lower() for k in ports if slug(k)}
    require(1<=len(ports)<=510 and len(names)==len(ports) and 'manifest' not in names,
            'Use at most 510 distinct bundle ports, ignoring case. Manifest is reserved.')


def contract(envelope, fields=None):
    import structured
    shape(envelope, 'version schema', 'Contract')
    require(type(envelope['version']) is int and envelope['version'] == 1,
            'Use schema contract version 1')
    schema = envelope['schema']
    structured.validate(schema)
    keys = schema['required']
    require(1 <= len(keys) <= 50 and all(slug(k) for k in keys),
            'Use 1 to 50 distinct output names starting with a letter')
    require(fields is None or fields == keys, 'Output names and order must match the schema')
    require(len(encode(envelope)) <= 32768, 'Schema contract exceeds 32 KiB')

    def numbers(part):
        if type(part) in (float, int):
            require(abs(part) <= 9007199254740991, 'Schema numbers exceed the safe range')
            require(type(part) is int or not part.is_integer(), 'Write whole schema numbers as integers')
        elif type(part) is dict:
            for item in part.values():
                numbers(item)
        elif type(part) is list:
            for item in part:
                numbers(item)
    numbers(schema)
    return schema


def _answer_type(field):
    kind = field['kind']
    if kind == 'multiple':
        return dict(type='array', items=dict(type='string'))
    return dict(type={'text':'string', 'paragraph':'string', 'choice':'string', 'toggle':'boolean'}.get(kind, kind))


class FieldProblem(ValueError):
    """Report declared field IDs and types only. Never send a sample or prompt."""
    def __init__(self, node, edge, fields, path):
        name = node['config']['arg']
        options = {key: _wire_type(val) for key, val in fields.items() if val and slug(key)}
        location = '/'.join((*path, node['id']))
        expected = _wire_type(fields[name]) if fields.get(name) else None
        message = (f'field requires {expected} output' if expected else 'no such upstream field')
        usable = [key for key, kind in options.items() if kind == node['out']]
        hint = (' Choose a field on ' + edge['from'] + '.' if not expected else
                ' Check the output type of this step.')
        if usable and not expected:
            hint += ' Matching fields include ' + ', '.join(usable[:3]) + '.'
        super().__init__(location + ': ' + message + '.' + hint)
        self.detail = dict(node=node['id'], source=edge['from'], port=edge['port'], path=list(path),
                           output=node['out'], expected=expected, fields=options)


def _wire_type(schema):
    kind = schema['type']
    return {'integer': 'number', 'string': 'text'}.get(kind, kind)


def _shapes(index, layouts, arguments, document_plan=None, *, proposal=False, root=False, path=None, scope=None):
    """Propagate declarations per instance, including across named exits."""
    nodes, incoming, order, (_, exits), packages = layouts[index]
    declarations = {}
    read = declarations.get if scope is not None else declarations.__getitem__
    contingent = set()
    for key in order:
        # A named exit may bypass the other exits of its pinned Cycle. For
        # single-step rehearsal, only specialize the actual prerequisite tree.
        if scope is not None and (*path, key) not in scope:
            continue
        n = nodes[key]
        if proposal and ((n['kind'] == 'input' and not root) or
                         n['kind'] in ('cycle', 'repeat', 'dynamic') or
                         any(e['when'] != 'always' or e['from'] in contingent for e in incoming[key].values())):
            # An always wire still carries nothing when its producer skipped.
            # Independently activated child ports need the same treatment.
            contingent.add(key)
        # Other inputs of a partially visited child have no declaration here.
        values = {port: read((e['from'], e.get('outlet'))) for port, e in incoming[key].items()}
        if n['kind'] == 'input':
            schema = arguments.get(key)
        elif n['kind'] in ('cycle', 'repeat'):
            config = n['config']
            child = id(packages[config['pin']])
            sources, _ = layouts[child][3]
            schema = next(iter(values.values()))
            carried = []
            for _ in range(config.get('limit', 1)):
                args = dict.fromkeys(sources, schema) if len(sources) == 1 else values
                outputs = _shapes(child, layouts, args, proposal=proposal,
                                  path=None if path is None else (*path, key), scope=scope)
                for name, value in outputs.items():
                    declarations[key, name] = value
                if len(outputs) == 1:
                    schema = next(iter(outputs.values()))
                    if 'until' in config:
                        carried.append(schema)
                else:
                    schema = dict(type='object', properties=outputs) if all(outputs.values()) else None
                    if proposal and schema:
                        schema['optional'] = set(outputs)
            if carried and any(part != schema for part in carried):
                # An earlier pass can supply the final value.
                schema = None
        elif proposal and n['kind'] == 'script' and n['config']['op'] == 'collect':
            # Use actual port names, including optional branch inputs. An absent
            # port can never appear. A conditional port can be present or absent.
            schema = dict(type='object', properties=values,
                          optional={p for p, edge in incoming[key].items()
                                    if edge['when'] in ('true', 'false') or
                                    (edge['when'] == 'always' and edge['from'] in contingent)})
        elif proposal and n['kind'] == 'human' and n['config'].get('form', {}).get('fields'):
            fields = n['config']['form']['fields']
            _form_types(n, fields, incoming[key], values)
            schema = dict(type='object', properties={
                f['id']: dict(_answer_type(f), nullable=not f['required']) for f in fields})
        else:
            # Attach an editable location only on a fresh preflight. The
            # stored proposal grammar and journal messages stay unchanged.
            field = (path, next(iter(incoming[key].values()))) if (
                path is not None and n['kind'] == 'script' and n['config']['op'] == 'field') else None
            schema = _declaration(n, values, declarations, proposal=proposal, field=field)
        if proposal and schema is None:
            # Preserve the known wire type. An object without properties or
            # an array without items is open. Its members need runtime data.
            schema = dict(type='string' if n['out'] == 'text' else n['out'])
        if n['kind'] == 'script' and n['config']['op'] == 'documents':
            _document_types(n, incoming[key], values)
        declarations[key, None] = schema
    if document_plan:
        # Validate references to declared sources using the same rules as a
        # finished graph. New sources have no schema until the proposal arrives.
        ports = document_plan['wires']
        links = {p:dict(type=nodes[k]['out'] if k in nodes else None) for p,k in ports.items()}
        known = {p:declarations.get((k, None)) for p,k in ports.items()}
        _document_types(dict(id=document_plan['target'],config=dict(arg=document_plan['raw'])), links, known)
    return {name: read((name, None)) for name in exits}


def _path_type(node, path, incoming, values, *, accept_null=False):
    """Follow a JSON pointer through known fields. Stop inferring at open data."""
    import gates
    port, *keys = gates.components(path)
    schema = values[port]
    kind = incoming[port]['type']
    reason = node + ' needs a field that exists on ' + port + '.'
    for key in keys:
        if kind == 'array':
            require(re.fullmatch('0|[1-9][0-9]{0,8}', key), reason)
            schema = schema.get('items') if schema else None
        elif kind == 'object':
            if schema is not None and 'properties' in schema:
                require(key in schema['properties'], reason)
                schema = schema['properties'][key]
            else:
                schema = None
        else:
            require(kind is None, reason)
        kind = schema.get('type') if schema else None
    if accept_null and schema and schema.get('nullable'):
        return None
    return kind


def _document_types(node, incoming, values):
    for name, path in loads(node['config']['arg'])['documents'].items():
        label = node['id'] + ' · ' + name
        kind = _path_type(label, path, incoming, values)
        require(name.endswith('.json') or kind in (None, 'text', 'string'),
                label + ' needs text. Select a text field or use a .json file.')


def _form_types(node, fields, incoming, values):
    for field in fields:
        label = node['id'] + ' · ' + field['id']
        if field['source']:
            kind = _path_type(label, field['source'], incoming, values, accept_null=not field['required'])
            expected = _answer_type(field)['type']
            actual = {'text':'string', 'integer':'number'}.get(kind, kind)
            require(actual in (None, expected) or (kind == 'null' and not field['required']),
                    label + ' field requires a matching starting value.')
        for option in field['options']:
            if option['source']:
                _path_type(label, option['source'], incoming, values)


def _declaration(node, values, declarations, *, proposal=False, field=None):
    """Track known shapes through pass-through operations without guessing dynamic values."""
    c, kind = node['config'], node['kind']
    source = next(iter(values.values())) if len(values) == 1 else None
    if kind == 'review':
        return declarations[c['target'], None]
    if kind == 'api':
        properties = {'status': dict(type='number'), 'ok': dict(type='boolean')}
        for name, field in c['fields'].items():
            properties[name] = dict(type='string' if field['type'] == 'text' else field['type'])
            if field['type'] in ('object', 'array'):
                properties[name]['open'] = True
        # Error responses can omit selected fields.
        return dict(type='object', properties=properties, optional=set(c['fields']))
    if kind == 'agent':
        if 'contract' in c:
            return contract(c['contract'], c['fields'])
        return dict(type='object', properties={k: dict(type='string') for k in c['fields']})
    if kind == 'check' and c['op'] == 'coverage_v1':
        return values['draft']
    if kind == 'check' and c['op'] == 'text_receipt':
        for shape in values.values():
            if shape and 'properties' in shape:
                for key, expected in (('name','string'), ('bytesMatch','boolean'), ('bytes','integer'),
                                      ('sha256','string'), ('readback','string')):
                    field_type = shape['properties'].get(key, {}).get('type')
                    require(field_type == expected or expected == 'integer' and field_type == 'number',
                            node['id'] + ': receipt needs ' + key + ' (' + expected + ').')
        return dict(type='string')
    if kind == 'check' and c['op'] in PAIR_RULES:
        return next(iter(values.values()))
    if kind == 'check' and c['op'] == 'schema':
        import structured
        schema = contract(loads(c['arg']))
        require(source is None or structured.compatible(source, schema, partial=proposal),
                node['id'] + ': schema conflicts with the upstream fields')
        return schema
    if kind == 'check' or (kind == 'human' and 'form' not in c) or (
            kind == 'script' and c['op'] == 'identity'):
        return source
    if kind == 'script' and c['op'] == 'field' and source is not None and 'properties' in source:
        child = source['properties'].get(c['arg'])
        if field is not None and (child is None or _wire_type(child) != node['out']):
            path, edge = field
            raise FieldProblem(node, edge, source['properties'], path)
        require(child is not None, node['id'] + ': no such upstream field')
        expected = _wire_type(child)
        require(node['out'] == expected, node['id'] + ': field requires ' + expected + ' output')
        return child
    return None


def check_aggregate(values, separator=''):
    """Bound the encoded inputs before joining, packaging or copying them."""
    size = 2 + max(len(values) - 1, 0) * max(1, len(encode(separator)) - 2)
    lengths = {}
    for key, value in values.items():
        mark = id(value)
        if mark not in lengths:
            lengths[mark] = len(encode(value))
        size += len(encode(key)) + 1 + lengths[mark]
        require(size <= LIMIT, 'Combined inputs exceed 2 MB')


def script_config(data):
    """Check an isolated visual edit without evaluating the script or any inputs."""
    shape(data,'op arg ports','Local action')
    op, raw, ports = data['op'], data['arg'], data['ports']
    require(op in ('program','fixture','documents') and type(raw) is str and type(ports) is dict
            and len(ports)<=512 and all(slug(k) and v in TYPES for k,v in ports.items()),
            'Check the action and its input types.')
    require(ports, 'Connect at least one input to the script before applying these changes.')
    import privacy
    privacy.screen(raw)
    value = loads(raw)
    privacy.screen(value)
    out = 'object'
    if op == 'program':
        require(type(value) is dict and type(value.get('steps')) is list and
                all(type(s) is dict for s in value['steps']) and type(value.get('result')) is str,
                'Provide actions and choose a result.')
        types = dict(ports)
        for step in value['steps']:
            require(slug(step.get('let')), 'Give each action a name.')
            types[step['let']] = step.get('type')
        out = types.get(value['result'])
        require(out in TYPES, 'Choose the result of an action or an input.')
    incoming = {k:dict(type=t) for k,t in ports.items()}
    _contract(dict(id='Script', kind='script', config=dict(op=op,arg=raw),out=out),
              incoming, set(), {}, {})
    if op == 'documents':
        _document_types(dict(id='ZIP',config=dict(arg=raw)),incoming,dict.fromkeys(ports))
    return dict(out=out)


def _compare(node, values):
    op, other = node['config']['op'], node['config']['arg']
    if op in PAIR_RULES:
        require(len(values) == 2, 'Both inputs must be active for this comparison.')
        value, other = values.values()
        require(any(matches(value, t) and matches(other, t) for t in TYPES),
                'Both inputs must have the same type.')
        op = op[:-len('_input')]
        if 'contains' in op:
            require(string(other), 'The second input must be nonblank text to search for.')
    else:
        require(len(values) == 1, 'Connect one text input.')
        value = next(iter(values.values()))
        if 'contains' in op:
            _require_search_text(node, other)
    if 'contains' in op:
        require(type(value) is str, 'Search requires a text input.')
        matched = other in value
    else:
        # Match the local program's equality rule. JSON distinguishes false from 0.
        matched = encode(value) == encode(other)
    return not matched if op.startswith('not_') else matched


def review_questions(value):
    # An empty line never consumes a decision. Keep the exact draft unchanged.
    shape(value, 'draft questions', 'Review input')
    require(string(value['draft']) and string(value['questions']),
            'Enter a draft and at least one review question. Use one question per line.')
    return [line for line in re.split(r'\r\n?|\n', value['questions']) if line.strip()]


def text_receipt(values, name):
    """Compare supplied data only. No file lookup or execution."""
    text = next((v for v in values.values() if type(v) is str), None)
    claim = next((v for v in values.values() if type(v) is dict), None)
    require(len(values) == 2 and text is not None and claim is not None,
            'Missing original text or receipt. Check both routes.')
    require(claim.get('name') == name, 'Receipt name does not match the expected file.')
    require(claim.get('bytesMatch') is True, 'The receipt must report bytesMatch as true.')
    data = text.encode()
    require(type(claim.get('bytes')) is int and claim['bytes'] == len(data),
            'Receipt bytes must match the UTF-8 byte count.')
    require(claim.get('sha256') == _digest_bytes(data),
            'Receipt sha256 does not match this text. Check the revision.')
    require(claim.get('readback') == text, 'Receipt readback must match the exact original text.')
    return text


def empty_result(value):
    """A required result must exist. Zero and false are useful answers."""
    return value in (None, [], {}) or (type(value) is str and not value.strip())


def compute(node, values, *, stop=None):
    """Pure operations only. Validate dynamic results before reuse."""
    c = node['config']
    op, arg = c['op'], c['arg']
    check_aggregate(values, arg if op == 'join' else '')
    if node['kind'] == 'check' and op == 'result':
        require(values, 'The preceding step was skipped. '
                'Check its route and starting values.')
    if node['kind'] == 'check' and op == 'coverage_v1':
        import requirement_check
        try:
            requirement_check.compare(values)
        except ValueError as error:
            raise ValueError(c['target'] + ' · ' + str(error)) from error
        return values['draft']
    if node['kind'] == 'check' and op == 'text_receipt':
        return text_receipt(values, arg)
    require(values, 'Connect an input.')
    value = next(iter(values.values()))
    if op in TEXT_RULES or op in PAIR_RULES:
        matched = _compare(node, values)
        if node['kind'] == 'check':
            require(matched, node['label'] + ' failed')
        else:
            value = matched
    elif node['kind'] == 'check':
        if op == 'schema':
            import structured
            reason = structured.problem(value, contract(loads(arg)))
            require(not reason, node['label'] + ' failed. ' + reason)
            passed = True
        elif op == 'sources':
            from intake import check_sources
            check_sources(value, arg)
            passed = True
        elif op == 'questions':
            count = len(review_questions(value))
            require(str(count) == arg,
                    f'Expected {arg} questions. Received {count}. Use the planner to change the number of decisions.')
            passed = True
        elif op == 'result':
            require(not empty_result(value),
                    'The preceding step returned an empty result. Check its source value.')
            passed = True
        elif op in ('nonempty', 'empty'):
            passed = (value in ('', [], {}, None)) == (op == 'empty')
        else:
            raise ValueError('Choose a supported check.')
        require(passed, node['label'] + ' failed')
    elif node['kind'] == 'loop':
        for _ in range(c['limit']):
            if stop is not None and stop():
                raise ValueError('Halt stopped the loop before the next pass.')
            if c['until'] and c['until'] in value:
                break
            value = transform(op, value, arg)
            require(len(value) <= LIMIT, 'Loop output too large')
        require(not c['until'] or c['until'] in value, 'Loop limit reached')
    elif op == 'documents':
        from packet import documents
        value = documents(values,arg)[0]
    elif op == 'bundle':
        from packet import bundle
        value = bundle(values)[0]
    elif op == 'dependencies':
        from dependencies import analyze
        value = analyze(value, arg)
    elif op == 'program':
        from program import execute
        value = execute(arg, values, node['out'])
    elif op == 'collect':
        value = dict(values)
    elif op == 'join':
        value = arg.join(values.values())
    elif op == 'template':
        def substitute(m):
            v = values.get(m[1])
            require(v is not None, 'Missing port ' + m[1])
            return v if isinstance(v, str) else encode(v).decode()
        lengths = {}
        size = len(arg.encode())
        for match in re.finditer(r'\{([\w-]+)\}', arg):
            port = match[1]
            if port not in lengths:
                lengths[port] = len(substitute(match).encode())
            size += lengths[port] - len(match[0])
        require(size <= LIMIT, 'Template output too large')
        value = re.sub(r'\{([\w-]+)\}', substitute, arg)
    elif op == 'field':
        require(arg in value, 'Missing field ' + arg)
        value = value[arg]
    elif op == 'fixture':
        mapping = loads(arg)
        require(value in mapping, 'Missing offline fixture')
        value = mapping[value]
    elif op == 'count':
        value = len(value)
    elif op != 'identity':
        value = transform(op, value, arg)
    require(matches(value, node['out']) and len(encode(value)) <= LIMIT, 'Invalid output type or size')
    return value


def transform(op, value, arg):
    if op == 'append':
        return value + arg
    return {'upper': str.upper, 'lower': str.lower, 'trim': str.strip}[op](value)
