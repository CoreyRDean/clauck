"""Apply an ordered batch to a copy of a format 1 graph.

Pass {"graph": g, "expected": graph.digest(g), "changes": [...]} to edit.
Supply 1 to 2048 changes in these forms. Use complete format 1 nodes and edges.

    {"op": "rename", "name": "New title"}
    {"op": "add", "node": node}
    {"op": "add", "node": node, "child": child_graph}
    {"op": "update", "id": "a", "fields": {"label": "Title"}}
    {"op": "move", "id": "a", "x": 0, "y": 100}
    {"op": "connect", "edge": edge}
    {"op": "disconnect", "to": "b", "port": "source"}
    {"op": "remove", "id": "a"}

An update replaces any subset of label, out and config. Supply the entire
config when changing it. Keep the same child pin for an existing ID, even after removal. To add a Cycle or Repeat,
use an existing pin or supply a child whose digest matches the new pin.
Removal also drops incident wires and releases unused packages at batch end.
For a new wire to a Cycle or Repeat, set port to the child input ID.
Disconnect a port before reconnecting it. The final graph must validate.

Retain the input graph for undo. Restore it only if its digest matches
previous and the current graph still matches the returned digest.
"""
from collections import Counter
from copy import deepcopy

import graph


_FIELDS = {
    'rename': 'name',
    'add': 'node',
    'update': 'id fields',
    'move': 'id x y',
    'connect': 'edge',
    'disconnect': 'to port',
    'remove': 'id',
}


def _pin(node):
    if node['kind'] in ('cycle', 'repeat'):
        config = node['config']
        graph.require(type(config) is dict and graph.string(config.get('pin')),
                      'Supply a child pin')
        return config['pin']


def _apply(g, nodes, change):
    op = change.get('op') if type(change) is dict else None
    graph.require(type(op) is str and op in _FIELDS, 'Choose an operation from ' + ', '.join(_FIELDS))
    fields = _FIELDS[op]
    if op == 'add' and 'child' in change:
        fields += ' child'
    graph.shape(change, 'op ' + fields, op)
    edges = g['edges']
    packages = g['packages']
    if op == 'rename':
        g['name'] = change['name']
    elif op == 'add':
        node = change['node']
        graph.shape(node, 'id label kind x y out config', 'Node')
        key = node['id']
        graph.require(graph.slug(key) and key not in nodes, 'Choose an unused node ID')
        pin = _pin(node)
        if 'child' in change:
            child = change['child']
            graph.require(pin and graph.digest(child) == pin, 'Child digest must match the node pin')
            if pin not in packages:
                packages[pin] = graph.validate(child)
        graph.require(pin is None or pin in packages, 'Supply the pinned child')
        nodes[key] = node
    elif op in ('connect', 'disconnect'):
        edge = change['edge'] if op == 'connect' else change
        if op == 'connect':
            named = type(edge) is dict and 'outlet' in edge
            graph.shape(edge, 'from to port type when' + (' outlet' if named else ''), 'Edge')
            graph.require(graph.slug(edge['from']) and edge['from'] in nodes, 'Choose a source node')
        to, port = edge['to'], edge['port']
        graph.require(graph.slug(to) and to in nodes and graph.slug(port), 'Check destination and port')
        old = next((e for e in edges if e['to'] == to and e['port'] == port), None)
        if op == 'connect':
            graph.require(old is None, 'Disconnect the occupied port first')
            pin = _pin(nodes[to])
            if pin:
                inputs, _ = graph.interface(packages[pin])
                graph.require(port in inputs, to + ': use a child input ID from ' + ', '.join(inputs))
            edges.append(edge)
        else:
            graph.require(old is not None, 'No wire at this port')
            edges.remove(old)
    else:
        key = change['id']
        graph.require(graph.slug(key) and key in nodes, 'Choose an existing node')
        node = nodes[key]
        if op == 'remove':
            del nodes[key]
            g['edges'] = [e for e in edges if key not in (e['from'], e['to'])]
        elif op == 'move':
            node.update(x=change['x'], y=change['y'])
        else:
            patch = change['fields']
            graph.require(type(patch) is dict and patch and patch.keys() <= {'label', 'out', 'config'},
                          'Update label, out or config')
            pin = _pin(node)
            node.update(patch)
            graph.require(_pin(node) == pin, 'Keep the original child pin')


def edit(data):
    """Return a validated proposal. Do not save it, run it or grant effects."""
    graph.shape(data, 'graph expected changes', 'Graph edit')
    original, changes = data['graph'], data['changes']
    previous = graph.digest(graph.validate(original))
    graph.require(data['expected'] == previous, 'Graph changed. Check its digest and review the edits again.')
    graph.require(type(changes) is list and 1 <= len(changes) <= 2048, 'Supply 1 to 2048 changes')
    draft = deepcopy(original)
    nodes = {n['id']: n for n in draft['nodes']}
    pins = {key: _pin(n) for key, n in nodes.items() if _pin(n)}
    for index, change in enumerate(changes, 1):
        try:
            _apply(draft, nodes, deepcopy(change))
        except ValueError as exc:
            raise ValueError(f'Change {index}. {exc}') from None

    draft['nodes'] = list(nodes.values())
    for key in pins.keys() & nodes.keys():
        graph.require(_pin(nodes[key]) == pins[key], 'Use a new node ID for a different child')
    used = {_pin(n) for n in draft['nodes']}
    draft['packages'] = {p: child for p, child in draft['packages'].items() if p in used}
    graph.validate(draft, check_fields=True)
    return dict(graph=draft, previous=previous, digest=graph.digest(draft),
                summary=dict(operations=dict(Counter(c['op'] for c in changes)),
                             nodes=len(nodes), wires=len(draft['edges']),
                             effectsBefore=graph.effects(original), effectsAfter=graph.effects(draft)))
