"""One configured step in a regular pinned Cycle. The drawer is a private index."""
from copy import deepcopy
import fcntl
import os
import re
from pathlib import Path
from urllib.parse import unquote

import cycles
import graph
import inspection
import privacy
import retention
from graph import require, shape

_PIN = re.compile(r'[a-f0-9]{64}')
_PATH = re.compile(
    r'(?:file:/{1,3}|\b[a-z]:[\\/]|\\\\[^\\\s]+\\|(?<!\w)(?:~/|\$[{]?HOME[}]?/|/'
    r'(?:Users|home|private|Volumes|tmp|var|etc|Library|Applications|opt|usr|System)/))', re.I)


def _local_material(obj):
    """Best-effort screen. The window also shows the complete proposed definition."""
    privacy.screen(obj)
    todo = [obj]
    while todo:
        item = todo.pop()
        if type(item) is dict:
            todo.extend(item)
            todo.extend(item.values())
        elif type(item) is list:
            todo.extend(item)
        elif type(item) is str:
            for _ in range(5):
                require(not _PATH.search(item), 'Remove local paths from the Cog. Supply a value at run time.')
                decoded = unquote(re.sub(r'\\u([0-9a-fA-F]{4})|\\([\\/])',
                                         lambda m: m[2] or chr(int(m[1], 16)), item))
                if item == decoded:
                    break
                item = decoded
            else:
                raise ValueError('Remove encoded paths or values before saving the Cog.')


def build(spec):
    """Accept declarations only. No source graph, upstream values, local accounts or grants."""
    shape(spec, 'name version step inputs', 'Cog')
    step, inputs = spec['step'], spec['inputs']
    shape(step, 'id label kind out config', 'Cog step')
    require(graph.string(spec['name']) and spec['name'] == spec['name'].strip()
            and spec['name'].isprintable(), 'Enter a name for the Cog.')
    require(step['kind'] in ('agent', 'script') and type(step['config']) is dict,
            'Save an Agent or Transform as a Cog. Package other steps as a Cycle.')
    config = step['config']
    require('target' not in config, 'Package the branch as a Cycle to keep its revision target.')
    access = config.get('access')
    require(type(access) is not dict or 'mcp' not in access,
            'This Agent uses a local MCP connection. Disconnect it in Agent resources before saving a Cog.')
    require(type(inputs) is list and inputs, 'Declare an input for this Cog before saving.')
    require(graph.slug(step['id']), 'Enter a valid output ID.')
    inspection.safe_numbers(spec)
    _local_material(spec)
    nodes, edges = [], []
    for index, row in enumerate(inputs):
        shape(row, 'port type when required', 'Cog input')
        port = row['port']
        require(graph.slug(port) and port != step['id'], 'Use a distinct ID for the output and each input.')
        require(type(row['required']) is bool, 'Choose whether this input requires text.')
        nodes.append(dict(id=port, label=port, kind='input', out=row['type'],
                          config={'required': True} if row['required'] else {}, x=0, y=index * 160))
        edges.append({'from': port, 'to': step['id'], 'port': port,
                      'type': row['type'], 'when': row['when']})
    nodes.append(dict(deepcopy(step), x=300, y=80 * (len(inputs) - 1)))
    child = dict(format=1, name=spec['name'], version=spec['version'], nodes=nodes, edges=edges, packages={})
    require(len(graph.encode(child)) <= graph.LIMIT, 'The Cog exceeds the graph size limit.')
    graph.validate(child, check_fields=True)
    cycles._version(child)
    return child


def _spec(child):
    steps = [n for n in child['nodes'] if n['kind'] != 'input']
    require(len(steps) == 1 and not child['packages'], 'This Cycle is not a Cog.')
    step = {k: steps[0][k] for k in ('id', 'label', 'kind', 'out', 'config')}
    starts = graph.input_nodes(child)
    inputs = [dict(port=e['port'], type=e['type'], when=e['when'],
                   required=starts[e['from']]['config'].get('required', False))
              for e in child['edges'] if e['from'] in starts]
    spec = dict(name=child['name'], version=child['version'], step=step, inputs=inputs)
    require(graph.digest(build(spec)) == graph.digest(child), 'The definition does not match this Cog.')
    return spec


def _position(row):
    require(all(type(row[k]) is int and abs(row[k]) <= 100000 for k in ('x', 'y')),
            'Arrange the Cog canvas before saving.')


def _layout(layout, spec):
    """The sidecar can never supply executable settings. No paths or resource contents."""
    shape(layout, 'center view cards', 'Cog canvas')
    shape(layout['center'], 'x y', 'Cog position')
    shape(layout['view'], 'x y z', 'Cog view')
    _position(layout['center'])
    _position(layout['view'])
    z, cards = layout['view']['z'], layout['cards']
    require(type(z) in (int, float) and .1 <= z <= 4 and type(cards) is list, 'Check the Cog view.')
    require(not cards or spec['step']['kind'] == 'agent', 'A Transform has no Agent resources.')
    selection = dict(instructions=[], tools=[])
    for card in cards:
        shape(card, 'x y kind id digest', 'Resource card')
        _position(card)
        kind, key = card['kind'], card['id']
        if kind == 'tool':
            require(card['digest'] == '', 'Select a built-in file tool.')
            selection['tools'].append(key)
        else:
            require(kind == 'skill', 'Select a skill or a file tool.')
            selection['instructions'].append(dict(id=key, digest=card['digest']))
    graph._access(selection)
    pins = {p['id']: p['digest'] for p in spec['step']['config'].get('access', {}).get('instructions', [])}
    require(all(pins.get(p['id'], p['digest']) == p['digest'] for p in selection['instructions']),
            'The canvas shows a different skill version. Reopen the Cog.')
    _local_material(layout)
    require(len(graph.encode(layout)) <= graph.LIMIT, 'The local canvas exceeds the document size limit.')


def _path(root, pin):
    require(type(pin) is str and _PIN.fullmatch(pin), 'Select a saved Cog.')
    path = root / (pin + '.json')
    require(not path.is_symlink(), 'Invalid local Cog record.')
    return path


def _read(studio, root, pin):
    path = _path(root, pin)
    require(path.is_file() and path.stat().st_size <= graph.LIMIT and
            path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077,
            'The local Cog record is missing or unsafe.')
    meta = graph.loads(path.read_bytes())
    shape(meta, 'pin favorite layout', 'Saved Cog')
    require(meta['pin'] == pin and type(meta['favorite']) is bool, 'The local Cog record changed.')
    child = studio.versions.read(pin)
    spec = _spec(child)
    _layout(meta['layout'], spec)
    return dict(meta, graph=child, spec=spec, layoutPin=graph.digest(meta['layout']))


def _row(item):
    spec = item['spec']
    return dict(pin=item['pin'], favorite=item['favorite'], name=spec['name'],
                version=spec['version'], kind=spec['step']['kind'], type=spec['step']['out'])


def _review(studio, root, data):
    child = build(data['spec'])
    layout, previous = data['layout'], data['previous']
    _layout(layout, data['spec'])
    pin = graph.digest(child)
    mode = 'new'
    before = None
    favorite = False
    if previous != '':
        old = _read(studio, root, previous)
        require(old['layoutPin'] == data['basis'], 'The local canvas changed. Reopen the saved Cog before editing.')
        before, favorite = old['spec'], old['favorite']
        if previous == pin:
            mode = 'layout'
        else:
            mode = 'version'
            cycles.successor(old['graph'], child)
            newer = studio.versions.chain(previous)
            # Only an exact orphan can finish a save interrupted after the version link.
            require(not newer or (len(newer) == 1 and newer[0]['pin'] == pin and not _path(root, pin).exists()),
                    'A newer version exists. Start with that version or use a new name.')
            require(not _path(root, pin).exists(), 'This version already belongs to the drawer.')
    elif _path(root, pin).exists():
        raise ValueError('This Cog is already saved. Open it from the drawer.')
    if mode != 'layout':
        require(not studio.versions.chain(pin), 'Use the latest version or choose a new name.')
    meta = dict(pin=pin, favorite=favorite, layout=deepcopy(layout))
    require(len(graph.encode(meta)) <= graph.LIMIT, 'The local canvas exceeds the document size limit.')
    review = graph.digest(dict(previous=previous, basis=data.get('basis'), meta=meta, mode=mode))
    return dict(mode=mode, pin=pin, graph=child, ports=cycles.ports(child), before=before,
                review=review, meta=meta)


def _request(studio, root, op, data):
    if op == 'cog-list':
        shape(data, '', 'Saved Cogs')
        rows, skipped = [], 0
        if root.exists():
            for path in root.glob('*.json'):
                try:
                    rows.append(_row(_read(studio, root, path.stem)))
                except (OSError, ValueError, RecursionError):
                    skipped += 1
        return dict(items=sorted(rows, key=lambda r: (r['kind'], r['name'].casefold(), r['version'])),
                    skipped=skipped)
    if op == 'cog-read':
        shape(data, 'pin', 'Read Cog')
        return _read(studio, root, data['pin'])
    if op == 'cog-favorite':
        shape(data, 'pin favorite', 'Favorite Cog')
        item = _read(studio, root, data['pin'])
        require(type(data['favorite']) is bool, 'Choose whether to favorite this Cog.')
        item['favorite'] = data['favorite']
        retention.atomic(_path(root, data['pin']), graph.encode(dict(data, layout=item['layout'])))
        return _row(item)
    require(op in ('cog-review', 'cog-save'), 'Unknown Cog operation.')
    shape(data, 'spec layout previous' + (' basis' if data.get('previous') else '') +
          (' review' if op == 'cog-save' else ''), 'Review Cog')
    result = _review(studio, root, data)
    if op == 'cog-review':
        return result
    require(result['review'] == data['review'], 'The proposed Cog changed. Review it again.')
    pin, child = result['pin'], result['graph']
    if result['mode'] == 'new':
        # If a prior save wrote the complete graph but lost its drawer receipt,
        # read back the exact bytes. No name-based recovery or duplicate write.
        if os.path.lexists(studio.library / (pin + '.json')):
            require(graph.encode(studio.versions.read(pin)) == graph.encode(child),
                    'The saved definition changed. Review the original file.')
        else:
            studio.save_graph(child, original={'name': ''})
    elif result['mode'] == 'version':
        studio.versions.record(studio.versions.read(data['previous']), child, studio.save_graph, cog=True)
    from cycles import library_lock
    with library_lock(studio.library):
        studio.versions.read(pin)
        retention.atomic(_path(root, pin), graph.encode(result['meta']))
        return _row(_read(studio, root, pin))


def request(studio, op, data):
    root = Path(studio.home) / 'cogs'
    write = op in ('cog-favorite', 'cog-save')
    if write:
        root.mkdir(exist_ok=True, mode=0o700)
    if not root.exists() and not root.is_symlink():
        return _request(studio, root, op, data)
    fd = os.open(root, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        require(st.st_uid == os.getuid() and not st.st_mode & 0o077, 'Use a private Cog directory.')
        fcntl.flock(fd, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        return _request(studio, root, op, data)
    finally:
        os.close(fd)
