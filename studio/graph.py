"""Studio graph format 1. This module has no provider or filesystem access."""
import hashlib
import heapq
import json
import math
import re
from collections import defaultdict

TYPES = ('text', 'object', 'boolean', 'number', 'array')
SLUG = re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,47}')
CONFIG = {'input': '', 'human': 'prompt', 'agent': 'prompt fields',
          'review': 'criteria target', 'cycle': 'pin', 'repeat': 'pin limit', 'script': 'op arg',
          'loop': 'op arg until limit', 'check': 'op arg'}
LIMIT = 2_000_000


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


def effects(g):
    if any(n['kind'] in ('agent', 'review') or
           (n['kind'] == 'human' and n['config'].get('form', {}).get('mode') in ('guided', 'adaptive')) or
           (n['kind'] in ('cycle', 'repeat') and n['config'].get('limit', 1) > 0 and
            effects(g['packages'][n['config']['pin']]))
           for n in g['nodes']):
        return ['inference']
    return []


def interface(g):
    """Public ports are stable node IDs. Labels and positions are presentation."""
    used = {edge['from'] for edge in g['edges']}
    return ({n['id']: n['out'] for n in g['nodes'] if n['kind'] == 'input'},
            {n['id']: n['out'] for n in g['nodes'] if n['id'] not in used})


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


def validate(g, *, document_plan=None, step_ranks=None):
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
        require(fuel[0] >= 0, 'More than 256 expanded nodes')
        by_id, children, costs = {}, {}, {}
        for n in nodes:
            shape(n, 'id label kind x y out config', 'Node')
            i, kind, c = n['id'], n['kind'], n['config']
            require(slug(i) and i not in by_id, 'Invalid or duplicate node ID ' + str(i))
            by_id[i] = n
            require(string(n['label']) and len(n['label']) <= 160 and
                    all(type(n[k]) is int and abs(n[k]) <= 100000 for k in ('x', 'y')),
                    i + ': check label or coordinates')
            require(n['out'] in TYPES and string(kind) and kind in CONFIG, i + ': unknown kind or type')
            fields = CONFIG[kind]
            if kind == 'input' and c != {}:
                require(n['out'] == 'text' and type(c) is dict and c.get('required') is True,
                        i + ': only text inputs can set required to true. Otherwise use an empty config.')
                fields = 'required'
            if kind == 'agent' and type(c) is dict and 'contract' in c:
                fields += ' contract'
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
                    require(type(c['limit']) is int and 0 <= c['limit'] <= 25,
                            i + ': choose a repeat count from 0 to 25')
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
                require(fuel[0] >= 0, 'More than 256 expanded nodes')
                require(iterations[0] >= 0, 'More than 256 iterations across expanded graph')
        require(set(children) == set(packages), 'Remove unreferenced packages')
        incoming = defaultdict(dict)
        for e in edges:
            named = type(e) is dict and 'outlet' in e
            shape(e, 'from to port type when' + (' outlet' if named else ''), 'Edge')
            a, b, p = e['from'], e['to'], e['port']
            require(slug(a) and slug(b) and a in by_id and b in by_id, 'Unknown endpoint')
            require(slug(p) and p not in incoming[b], b + ': duplicate or invalid port ' + str(p))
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
        while ready:
            _, i = heapq.heappop(ready)
            ancestors[i] = parents[i].union(*(ancestors[a] for a in parents[i]))
            _contract(by_id[i], incoming[i], ancestors[i], by_id, children)
            if by_id[i]['kind'] == 'review' and len(incoming[i]) == 2:
                _support(i, incoming, by_id)
            if by_id[i]['kind'] == 'loop':
                iterations[0] -= by_id[i]['config']['limit']
                require(iterations[0] >= 0, 'More than 256 iterations across expanded graph')
            for rank, child in dependents[i]:
                remaining[child] -= 1
                if remaining[child] == 0:
                    heapq.heappush(ready, (rank, child))
        require(len(ancestors) == len(by_id), 'Circular dependencies. Use a bounded loop node.')
        ports = interface(graph)
        layouts[id(graph)] = (by_id, incoming, list(ancestors), ports, packages)
        return ports

    visit(g, (), _digest_bytes(encoded))
    # Walk each definition once with unknown inputs, including zero-repeat
    # bodies. Then specialize each executed call site within the expansion cap.
    for child in layouts:
        _shapes(child, layouts, {}, document_plan if child == id(g) else None)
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
    check(types, 'connect an input')
    if 'prompt' in c:
        check(string(c['prompt']), 'Enter text in the Instructions field.')
    if 'target' in c:
        check(slug(c['target']) and c['target'] in ancestors and nodes[c['target']]['kind'] == 'agent',
              'target must be an upstream agent')
    if k == 'human':
        if 'form' in c:
            import gates
            check(out == 'object', 'an answer gate returns an object')
            gates.validate(c['form'], incoming)
        else:
            check(types == [out])
    elif k in ('cycle', 'repeat'):
        sources, sinks = children[c['pin']]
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
                  and type(c['limit']) is int and 0 <= c['limit'] <= 25 and type(c['until']) is str)
        elif k == 'check':
            if op == 'schema':
                ports('Matches a format', ('object',), 'object')
            elif op == 'sources':
                ports('Verify source files', ('object',), 'object')
                check(not arg or re.fullmatch('[a-f0-9]{64}', arg), 'expected object and optional inventory digest')
            elif op == 'nonempty':
                ports('Has a value', result=types[0])
            else:
                check(op in ('contains', 'equals'), 'Choose a supported check.')
                ports('Contains text' if op == 'contains' else 'Equals text', ('text',), 'text')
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
        elif op in ('equals', 'contains'):
            ports('Contains text' if op == 'contains' else 'Equals text', ('text',), 'boolean')
        else:
            actions = {'trim': 'Trim whitespace', 'upper': 'Make uppercase', 'lower': 'Make lowercase'}
            check(op in actions, 'Choose a supported script action.')
            ports(actions[op], ('text',), 'text')

        if op == 'contains':
            _require_search_text(n, arg)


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


def _shapes(index, layouts, arguments, document_plan=None):
    """Propagate declarations per instance, including across named exits."""
    nodes, incoming, order, (_, exits), packages = layouts[index]
    declarations = {}
    for key in order:
        n = nodes[key]
        values = {port: declarations[e['from'], e.get('outlet')] for port, e in incoming[key].items()}
        if n['kind'] == 'input':
            schema = arguments.get(key)
        elif n['kind'] in ('cycle', 'repeat'):
            config = n['config']
            child = id(packages[config['pin']])
            sources, _ = layouts[child][3]
            schema = next(iter(values.values()))
            for _ in range(config.get('limit', 1)):
                args = dict.fromkeys(sources, schema) if len(sources) == 1 else values
                outputs = _shapes(child, layouts, args)
                for name, value in outputs.items():
                    declarations[key, name] = value
                if len(outputs) == 1:
                    schema = next(iter(outputs.values()))
                else:
                    schema = dict(type='object', properties=outputs) if all(outputs.values()) else None
        else:
            schema = _declaration(n, values, declarations)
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
    return {name: declarations[name, None] for name in exits}


def _document_types(node, incoming, values):
    # Open objects and arrays are checked at runtime. Only reject impossible
    # paths or text assignments when the declared wire or schema proves it.
    import gates
    for name, path in loads(node['config']['arg'])['documents'].items():
        port, *keys = gates.components(path)
        schema = values[port]
        kind = incoming[port]['type']
        reason = node['id'] + ' · ' + name + ' needs a field that exists on ' + port + '.'
        for key in keys:
            if kind == 'array':
                require(re.fullmatch('0|[1-9][0-9]{0,8}', key), reason)
                schema = schema['items'] if schema else None
            elif kind == 'object':
                if schema is not None:
                    require(key in schema['properties'], reason)
                    schema = schema['properties'][key]
            else:
                require(kind is None, reason)
            kind = schema.get('type') if schema else None
        require(name.endswith('.json') or kind in (None, 'text', 'string'),
                node['id'] + ' · ' + name + ' needs text. Select a text field or use a .json file.')


def _declaration(node, values, declarations):
    """Track known shapes through pass-through operations without guessing dynamic values."""
    c, kind = node['config'], node['kind']
    source = next(iter(values.values())) if len(values) == 1 else None
    if kind == 'review':
        return declarations[c['target'], None]
    if kind == 'agent':
        if 'contract' in c:
            return contract(c['contract'], c['fields'])
        return dict(type='object', properties={k: dict(type='string') for k in c['fields']})
    if kind == 'check' and c['op'] == 'schema':
        import structured
        schema = contract(loads(c['arg']))
        require(source is None or structured.compatible(source, schema),
                node['id'] + ': schema conflicts with the upstream fields')
        return schema
    if kind == 'check' or (kind == 'human' and 'form' not in c) or (
            kind == 'script' and c['op'] == 'identity'):
        return source
    if kind == 'script' and c['op'] == 'field' and source is not None:
        child = source['properties'].get(c['arg'])
        require(child is not None, node['id'] + ': no such upstream field')
        expected = {'integer':'number', 'string':'text'}.get(child['type'], child['type'])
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


def compute(node, values):
    """Pure operations only. Validate dynamic results before reuse."""
    c = node['config']
    op, arg = c['op'], c['arg']
    if op == 'contains':
        _require_search_text(node, arg)
    check_aggregate(values, arg if op == 'join' else '')
    value = next(iter(values.values()))
    if node['kind'] == 'check':
        if op == 'schema':
            import structured
            reason = structured.problem(value, contract(loads(arg)))
            require(not reason, node['label'] + ' failed. ' + reason)
            passed = True
        elif op == 'sources':
            from intake import check_sources
            check_sources(value, arg)
            passed = True
        elif op == 'nonempty':
            passed = value not in ('', [], {}, None)
        else:
            passed = arg in value if op == 'contains' else value == arg
        require(passed, node['label'] + ' failed')
    elif node['kind'] == 'loop':
        for _ in range(c['limit']):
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
    elif op == 'contains':
        value = arg in value
    elif op == 'equals':
        value = value == arg
    elif op != 'identity':
        value = transform(op, value, arg)
    require(matches(value, node['out']) and len(encode(value)) <= LIMIT, 'Invalid output type or size')
    return value


def transform(op, value, arg):
    if op == 'append':
        return value + arg
    return {'upper': str.upper, 'lower': str.lower, 'trim': str.strip}[op](value)
