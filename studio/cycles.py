"""Extract a branch and inspect immutable, local Cycle updates. No provider."""
from contextlib import contextmanager
from copy import deepcopy
import os
from pathlib import Path
import re
import tempfile

from graph import digest, effects, encode, interface, loads, require, result_type, shape, slug, string, validate, require_child_steps
import privacy


def _fresh(base, used):
    root = base[:43]
    value = root
    i = 1
    while value in used or not slug(value):
        i += 1
        value = root + '_' + str(i)
    used.add(value)
    return value


def _dependencies(g):
    used = {node['config']['pin'] for node in g['nodes'] if node['kind'] in ('cycle', 'repeat')}
    g['packages'] = {pin: child for pin, child in g['packages'].items() if pin in used}


def ports(g):
    inputs, outputs = interface(g)
    return dict(inputs=inputs, outputs=outputs, type=result_type(outputs))


def _position(occupied, x, y):
    """Keep the preferred column and use the nearest free lane, as in web/arrange.js."""
    x = max(-100000, min(100000, x))
    y = max(-100000, min(100000, y))
    # A 208 x 118 card plus 24 units of clearance blocks at most two lanes.
    # With <=256 cards even a one-sided search fits the coordinate range.
    column = [n['y'] for n in occupied if abs(n['x'] - x) < 232]
    for i in range(2 * len(column) + 1):
        for row in (y + 176 * i, y - 176 * i):
            if abs(row) <= 100000 and all(abs(row - other) >= 142 for other in column):
                return dict(x=x, y=row)
    raise ValueError('No free lane for this step.')


def extract(original, selected, name):
    """Move steps into a new child. Keep run inputs, route predicates and consumer ports."""
    parent = deepcopy(validate(original))
    require(string(name) and name == name.strip() and len(name) <= 120, 'Enter a Cycle name up to 120 characters')
    require(name != parent['name'], 'Choose a different name from the parent')
    nodes = {n['id']: n for n in parent['nodes']}
    require(type(selected) is list and 0 < len(selected) <= len(nodes) and
            all(slug(k) and k in nodes for k in selected) and len(selected) == len(set(selected)),
            'Choose distinct steps in this graph')
    move = {k for k in selected if nodes[k]['kind'] != 'input'}
    require(move, 'Choose at least one step after a run input')
    for key, node in nodes.items():
        target = node['config'].get('target')
        require(not target or (key in move) == (target in move),
                f'Keep {key} and its revision target {target} together')
    # A cut that leaves and re-enters the selection would turn the parent into a cycle.
    outside = {e['to'] for e in parent['edges'] if e['from'] in move and e['to'] not in move}
    for _ in range(len(nodes)):
        more = {e['to'] for e in parent['edges'] if e['from'] in outside} - outside
        if not more:
            break
        require(not more & move, 'Include the intervening steps. This branch leaves the selection and returns.')
        outside.update(more)

    body = [n for n in parent['nodes'] if n['id'] in move]
    require_child_steps(body)
    anchors = [n for n in body if not any(e['to'] == n['id'] and e['from'] in move for e in parent['edges'])]
    anchor = min(anchors, key=lambda n: (n['x'], n['y']))
    x, y = anchor['x'], anchor['y']
    instance = _fresh('cycle', set(nodes))
    used = set(move)
    # A value can cross the boundary both as an aggregate and as a projection.
    aliases, exits, starts, taps = {}, {}, [], []
    inner, outer, crossings = [], [], []
    tapped = {e['from'] for e in parent['edges'] if e['from'] in move and
              (e['to'] in move or 'outlet' in e)}
    for edge in parent['edges']:
        a, b = edge['from'], edge['to']
        outlet = edge.get('outlet')
        key = a, outlet
        if b in move and a not in move:
            if key not in aliases:
                source = nodes[a]
                alias = _fresh(a if outlet is None else a + '_' + outlet, used)
                aliases[key] = alias
                label = source['label'] + (' · ' + outlet if outlet else '')
                starts.append(dict(id=alias, label=label[:160], kind='input',
                                   out=edge['type'], config={},
                                   **_position(body + starts + taps, x - 270, y + len(starts) * 160)))
                outer.append(dict(edge, to=instance, port=alias, when='always'))
            wire = dict(edge, **{'from': aliases[key]})
            wire.pop('outlet', None)
            inner.append(wire)
        elif a in move and b not in move:
            if key not in exits:
                if a not in tapped:
                    exits[key] = a
                else:
                    alias = _fresh('exit_' + a + ('_' + outlet if outlet else ''), used)
                    exits[key] = alias
                    taps.append(dict(id=alias, label=('Return ' + (outlet or nodes[a]['label']))[:160],
                                     kind='script', out=edge['type'], config=dict(op='identity', arg=''),
                                     **_position(body + starts + taps, max(n['x'] for n in body) + 270,
                                                 y + len(taps) * 160)))
                    inner.append(dict(edge, to=alias, port='value', when='always'))
            wire = dict(edge, **{'from': instance})
            wire.pop('outlet', None)
            crossings.append((wire, exits[key]))
            outer.append(wire)
        elif b in move:
            inner.append(edge)
        else:
            outer.append(edge)

    child = dict(format=1, name=name, version='1.0.0', nodes=starts + body + taps,
                 edges=inner, packages=parent['packages'])
    _dependencies(child)
    validate(child)
    pin = digest(child)
    contract = ports(child)
    for wire, exit_name in crossings:
        if len(contract['outputs']) > 1:
            wire['outlet'] = exit_name
    replacement = dict(id=instance, label=name, kind='cycle', x=x, y=y,
                       out=contract['type'], config=dict(pin=pin))
    original_outputs = interface(original)[1]
    parent['nodes'] = [replacement if n is anchor else n for n in parent['nodes']
                       if n['id'] not in move or n is anchor]
    # A sibling outgoing wire would otherwise hide a selected terminal.
    # Retain all named exits when this parent itself has a multi-port contract.
    if len(original_outputs) > 1:
        for key in original_outputs:
            if key not in move:
                continue
            end = nodes[key]
            position = _position(parent['nodes'], max(x + 320, end['x']), end['y'])
            parent['nodes'].append(dict(end, kind='script', config=dict(op='identity', arg=''),
                                        **position))
            wire = {'from': instance, 'to': key, 'port': 'value', 'type': end['out'], 'when':'always'}
            if len(contract['outputs']) > 1:
                wire['outlet'] = key
            outer.append(wire)
    parent['packages'][pin] = child
    parent['edges'] = outer
    _dependencies(parent)
    validate(parent)
    if len(original_outputs) > 1:
        require(interface(parent)[1] == original_outputs, 'The branch would change exposed outputs')
    require(effects(parent) == effects(original), 'The selection changes requested permissions')
    return dict(graph=parent, base=digest(original), id=instance, pin=pin, ports=contract,
                steps=len(move), effects=effects(child), preview=digest(parent))


def _version(g):
    require(re.fullmatch(r'(0|[1-9][0-9]{0,8})(\.(0|[1-9][0-9]{0,8})){2}', g['version']),
            'Use three version numbers, at most nine digits each, without leading zeros')
    return tuple(map(int, g['version'].split('.')))


def successor(previous, child):
    validate(previous)
    validate(child)
    require(previous['name'] == child['name'], 'Keep the name for a new version or use Fork to edit')
    require(_version(child) > _version(previous), 'Choose a version higher than ' + previous['version'])


def update(original, key, child):
    """An invalid result can only be previewed or edited. Never save or execute here."""
    parent = deepcopy(validate(original))
    node = next((n for n in parent['nodes'] if n['id'] == key), None)
    require(node and node['kind'] in ('cycle', 'repeat'), 'Select a pinned Cycle')
    old = node['config']['pin']
    previous = parent['packages'][old]
    successor(previous, child)
    require_child_steps(child['nodes'])
    before, after = ports(previous), ports(child)
    pin = digest(child)
    node['config']['pin'] = pin
    node['out'] = after['type']
    parent['packages'][pin] = deepcopy(child)
    _dependencies(parent)
    issues = {}
    changes = []
    inputs = after['inputs']
    if len(inputs) == len(before['inputs']) == 1 and inputs.keys() != before['inputs'].keys():
        changes.append('The same wire will feed a renamed input. Confirm what that input means.')
    if (max(len(before['outputs']), len(after['outputs'])) > 1 and before['outputs'] != after['outputs']
            and (any(e['from'] == key and 'outlet' not in e for e in parent['edges'])
                 or not any(e['from'] == key for e in parent['edges']))):
        changes.append('The complete result has different fields. Check all consumers of that object.')
    for index, edge in enumerate(parent['edges']):
        if edge['from'] == key:
            expected = after['outputs'].get(edge['outlet']) if 'outlet' in edge else after['type']
            if expected is None:
                issues[index] = 'Output ' + edge['outlet'] + ' was removed'
            elif edge['type'] != expected:
                issues[index] = 'Output changed from ' + edge['type'] + ' to ' + expected
        if edge['to'] == key:
            expected = next(iter(inputs.values())) if len(inputs) == 1 else inputs.get(edge['port'])
            if expected is None:
                issues[index] = 'Input ' + edge['port'] + ' was removed'
            elif edge['type'] != expected:
                issues[index] = 'Input needs ' + expected + ' instead of ' + edge['type']
    error = ''
    try:
        validate(parent)
    except ValueError as problem:
        error = str(problem)
        culprit = error.split(':')[0]
        if not issues:
            for index, edge in enumerate(parent['edges']):
                if edge['to'] == culprit or (culprit == key and edge['from'] == key):
                    issues[index] = error
    return dict(graph=parent, id=key, base=digest(original), pin=pin, previous=old, before=before,
                after=after, fromVersion=previous['version'], toVersion=child['version'],
                priorEffects=effects(previous), effects=effects(child), error=error, changes=changes,
                conflicts=[dict(index=index, message=msg) for index, msg in issues.items()])


@contextmanager
def library_lock(directory, *, write=True):
    """Use the same directory lock as save_graph, including across Studio windows."""
    import fcntl
    import drafts
    fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        drafts._directory(directory)
        require(os.path.samestat(directory.lstat(), os.fstat(fd)), 'Check the private library folder.')
        yield
    finally:
        os.close(fd)


class Versions:
    """Explicit, append-only edges between saved hashes. A name match is never an update."""
    def __init__(self, library):
        self.library = Path(library)
        self.root = self.library.parent / 'versions'
        self.root.mkdir(mode=0o700, exist_ok=True)
        st = self.root.stat()
        require(not self.root.is_symlink() and st.st_uid == os.getuid() and not st.st_mode & 0o077,
                'Choose a private versions folder')

    @staticmethod
    def _pin(key):
        require(type(key) is str and re.fullmatch('[a-f0-9]{64}', key), 'Invalid version digest')
        return key

    def read(self, key):
        path = self.library / (self._pin(key) + '.json')
        require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 2_000_000,
                'Saved Cycle is missing or unsafe')
        g = validate(loads(path.read_bytes()))
        require(digest(g) == key, 'The saved Cycle changed')
        return g

    def chain(self, key):
        links = []
        for _ in range(256):
            path = self.root / (self._pin(key) + '.json')
            require(not path.is_symlink(), 'Invalid version link')
            if not path.exists():
                return links
            require(path.is_file() and path.stat().st_size <= 512, 'Invalid version link')
            record = loads(path.read_bytes())
            shape(record, 'previous next', 'Version link')
            require(record['previous'] == key, 'Changed version link')
            child = self.read(record['next'])
            successor(self.read(key), child)
            key = record['next']
            links.append(dict(pin=key, version=child['version']))
        raise ValueError('Too many linked versions. Fork the latest copy.')

    def record(self, previous, child, save, *, cog=False):
        successor(previous, child)
        privacy.screen([previous, child])
        a, b = digest(previous), digest(child)
        marker = self.library.parent / 'cogs' / (a + '.json')
        require(cog or not os.path.lexists(marker),
                'Use Design Cog for a new Cog version. Fork to edit it as a separate Cycle.')
        path = self.root / (a + '.json')
        link = encode(dict(previous=a, next=b))
        if path.exists():
            require(not path.is_symlink() and path.is_file() and path.stat().st_size == len(link)
                    and path.read_bytes() == link, 'A newer version already exists. Review the update first.')
            self.read(a)
            self.read(b)
            return b
        save(previous)
        save(child)
        with tempfile.NamedTemporaryFile(dir=self.root) as temp:
            temp.write(link)
            temp.flush()
            os.fsync(temp.fileno())
            # A deletion can occur between the two saves. Publish a link only
            # while both immutable definitions still exist under the library lock.
            with library_lock(self.library):
                self.read(a)
                self.read(b)
                try:
                    os.link(temp.name, path)
                except FileExistsError:
                    raise ValueError('Another editor saved an update. Reopen the Cycle first.')
            folder = os.open(self.root, os.O_RDONLY)
            try:
                os.fsync(folder)
            finally:
                os.close(folder)
        return b
