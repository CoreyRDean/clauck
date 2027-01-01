
"""Local corrections for Builder replies. Never change saved nodes or drop a wire."""
from collections import Counter, defaultdict

from graph import digest, slug, require


GUIDE = ('Check every node and wire before returning the graph. Keep each retainedConfig reference '
         'exact. identity takes one wire. For several wires use collect for a named object or join '
         'for text inputs. Check all field names, types and gates through the final output.')


def missing_source(original, draft):
    """Describe one unresolved wire, without guessing what its missing source meant.

    Run this only after validation reached the endpoint check. A named outlet,
    a condition or a removed step needs more than a source choice.
    """
    prior = {node['id'] for node in original['nodes']}
    nodes = {node['id']: node for node in draft['nodes']}
    children = defaultdict(list)
    missing = None
    for edge in draft['edges']:
        if edge['to'] not in nodes:
            return None
        if edge['from'] not in nodes:
            if (missing or edge['when'] != 'always' or 'outlet' in edge or
                    not slug(edge['from']) or not slug(edge['port']) or
                    edge['from'] in prior or edge['to'] in prior):
                return None
            missing = edge
        else:
            children[edge['from']].append(edge['to'])
    if not missing or len(nodes) != len(draft['nodes']):
        return None
    target = missing['to']
    downstream, pending = set(), [target]
    while pending:
        key = pending.pop()
        if key not in downstream:
            downstream.add(key)
            pending.extend(children[key])
    # This wire would change the outgoing connections of an existing gate.
    protected = {n['id'] for n in original['nodes'] if n['kind'] in ('human', 'review', 'check', 'halt')}
    choices = [dict(id=key, label=node['label'], kind=node['kind'])
               for key, node in nodes.items() if key not in downstream
               and key not in protected and node['kind'] != 'halt' and node['out'] == missing['type']]
    if choices:
        return dict(target=target, label=nodes[target]['label'], port=missing['port'],
                    missing=missing['from'], type=missing['type'], choices=choices)


def reconnect(original, draft, choice):
    """Change only the requested source. All proposal checks still follow."""
    need = missing_source(original, draft)
    require(need and type(choice) is dict and set(choice) == {'target', 'port', 'missing', 'source'}
            and all(choice[k] == need[k] for k in ('target', 'port', 'missing'))
            and choice['source'] in [n['id'] for n in need['choices']], 'Review the missing connection again.')
    edge, = (item for item in draft['edges'] if item['from'] == need['missing'])
    edge['from'] = choice['source']
    return (f"You selected {choice['source']} for {need['target']} · {need['port']}. "
            f"The original reply named a missing step, {need['missing']}.")


def restore(draft, retained):
    """Restore known local settings when a matching placeholder was omitted."""
    if not retained:
        return []
    nodes = draft['nodes']
    ids = Counter(n.get('id') for n in nodes if type(n) is dict)
    changes = []
    for n in nodes:
        if type(n) is not dict:
            continue
        key = n.get('id')
        old = retained.get(key)
        if not old or ids[key] != 1 or (n.get('kind'), n.get('out')) != (old['kind'], old['out']):
            continue
        config = n.get('config', {})
        if type(config) is not dict or 'retainedConfig' in config:
            continue
        # Never accept a replacement alongside an instruction to keep the
        # original private. Keep this operation local and visible in the diff.
        if config and digest(config) != digest(old['config']):
            # When a reply reconstructs a prompt from context, preserve the private original.
            # Never adopt a proposed tool grant, edited field list, gate, rule or schema here.
            if (n['kind'] not in ('agent', 'human', 'review') or 'prompt' not in config
                    or type(config['prompt']) is not str or 'access' in config or
                    any(k not in old['config'] or digest(value) != digest(old['config'][k])
                        for k, value in config.items() if k != 'prompt')):
                continue
        n['config'] = dict(retainedConfig=digest(old['config']))
        changes.append('Kept the private settings for ' + key + '.')
    return changes


def _whole_result(key, nodes, outputs):
    """Follow even indirect consumers. Approval forwards the exact value."""
    pending, seen = [key], set()
    while pending:
        src = pending.pop()
        if src in seen:
            continue
        seen.add(src)
        for edge in outputs[src]:
            consumer = nodes[edge['to']]
            kind, config = consumer['kind'], consumer['config']
            if edge.get('when') != 'always' or edge.get('type') != nodes[src].get('out'):
                return False
            if kind == 'agent':
                continue
            if ((kind == 'human' and 'form' not in config) or
                    (kind == 'script' and config.get('op') in ('collect', 'bundle', 'identity'))):
                pending.append(consumer['id'])
            else:
                return False
    return True


def check_fields(draft):
    """A collected object's top-level keys and types are known even after approval."""
    nodes = {n['id']: n for n in draft['nodes']}
    inputs = defaultdict(dict)
    for e in draft['edges']:
        inputs[e['to']][e['port']] = e
    for n in nodes.values():
        if n['kind'] != 'script' or n['config']['op'] != 'field':
            continue
        key = n['id']
        # The complete validator has established acyclicity and single-input arity.
        while len(inputs[key]) == 1:
            key = next(iter(inputs[key].values()))['from']
            parent = nodes[key]
            kind, config = parent['kind'], parent['config']
            if kind == 'script' and config['op'] == 'collect':
                wire = inputs[key].get(n['config']['arg'])
                require(wire and wire['type'] == n['out'],
                        n['id'] + ' needs a field with a matching input name and type from ' + key + '.')
                break
            if not (kind == 'human' and 'form' not in config or kind == 'check'
                    or kind == 'script' and config['op'] == 'identity'):
                break


def connections(source, draft, fixed):
    """Normalize clear multi-input requests in a single pass, then run the full validator."""
    previous = {n['id'] for n in source['nodes']}
    nodes = {n['id']: n for n in draft['nodes']}
    if len(nodes) != len(draft['nodes']):
        return []
    inputs, outputs = defaultdict(list), defaultdict(list)
    for edge in draft['edges']:
        inputs[edge['to']].append(edge)
        outputs[edge['from']].append(edge)
    changes = []
    for key, n in nodes.items():
        links = inputs[key]
        if (key in previous or n.get('kind') != 'script' or n.get('config') not in (dict(op='identity', arg=''), dict(op='identity'))
                or len(links) < 2 or (fixed and key == fixed.get('target'))):
            continue
        ports = [e.get('port') for e in links]
        if not all(slug(p) for p in ports) or len(set(ports)) != len(ports):
            continue
        if any(e.get('when') != 'always' or e['from'] not in nodes for e in links):
            continue
        if not _whole_result(key, nodes, outputs):
            continue
        if n.get('out') == 'object':
            n['config'] = dict(op='collect', arg='')
            action = 'Grouped all inputs by name'
        elif n.get('out') == 'text' and all(e.get('type') == 'text' for e in links):
            n['config'] = dict(op='join', arg='\n\n')
            action = 'Joined all text inputs with a blank line in wire order'
        else:
            continue
        changes.append(action + ' at ' + key + ' (' + ', '.join(ports) + ').')
    return changes
