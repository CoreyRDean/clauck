"""Resolve unambiguous reserved identifiers in untrusted proposals before validation."""
from graph import interface, require


def _default_port(node, packages, alias):
    """Only a single value consumer can ignore the source-derived port name."""
    kind, config = node['kind'], node['config']
    if kind in ('cycle', 'repeat'):
        inputs, _ = interface(packages[config['pin']])
        return next(iter(inputs)) if len(inputs) == 1 else None
    if kind in ('loop', 'review', 'dynamic', 'halt') or (kind == 'human' and 'form' not in config):
        return alias
    if kind in ('script', 'check') and config.get('op') in (
            'trim', 'upper', 'lower', 'field', 'count', 'fixture', 'identity', 'join',
            'dependencies', 'schema', 'sources', 'empty', 'nonempty', 'result', 'questions', 'equals',
            'not_equals', 'contains', 'not_contains'):
        return alias
    return None


def repair(source, draft, fixed):
    """Rename only reserved IDs on the parsed proposal, within this graph's namespace."""
    from graph import SLUG, slug

    declared = {}
    reserved = []
    for node in draft['nodes']:
        key = node['id']
        require(key not in declared, 'Duplicate node ID ' + key[:48] +
                '. Give each step a unique ID and update its wires and revision targets.')
        declared[key] = node
        if SLUG.fullmatch(key) and not slug(key):
            reserved.append(key)
    if not reserved:
        return []

    authored = {node['id'] for node in source['nodes']}
    require(authored.isdisjoint(reserved), 'Correct the reserved ID in the original graph first.')
    occupied = set(declared) | authored
    # Never turn a dangling endpoint or requested ZIP source into a valid
    # reference just because its spelling matches the proposed alias.
    if fixed:
        occupied.add(fixed.get('target'))
        occupied.update(fixed.get('wires', {}).values())
    refs = []
    require(type(draft.get('edges')) is list and all(type(e) is dict for e in draft['edges']),
            'Use a list of wires with valid endpoints.')
    incoming = {}
    for edge in draft['edges']:
        refs.extend(((edge, 'from'), (edge, 'to')))
        incoming[edge['to']] = incoming.get(edge['to'], 0) + 1
    for node in draft['nodes']:
        if node.get('kind') in ('review', 'human', 'script', 'check') and 'target' in node['config']:
            refs.append((node['config'], 'target'))
    for item, field in refs:
        require(type(item[field]) is str, 'Use node IDs for wire endpoints and revision targets.')
        occupied.add(item[field])

    aliases = {}
    for key in reserved:
        name = key + '_step'
        number = 1
        while name in occupied:
            number += 1
            name = key + '_step_' + str(number)
        aliases[key] = name
        occupied.add(name)
    notes = ['Studio renamed a reserved node ID and updated its references · ' + old + ' → ' + new
             for old, new in aliases.items()]
    for edge in draft['edges']:
        port, target = edge['port'], edge['to']
        if port not in aliases:
            continue
        replacement = None
        if port == edge['from'] and incoming[target] == 1 and target in declared:
            replacement = _default_port(declared[target], draft['packages'], aliases[port])
        require(replacement, 'A wire uses the reserved port name ' + port +
                '. Choose a different port and update its input references.')
        edge['port'] = replacement
        notes.append('Studio updated a default input port on ' + aliases.get(target, target) +
                     ' · ' + port + ' → ' + replacement)
    for node in draft['nodes']:
        if node['id'] in aliases:
            node['id'] = aliases[node['id']]
    for item, field in refs:
        if item[field] in aliases:
            item[field] = aliases[item[field]]
    return notes
