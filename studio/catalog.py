"""Cycle Library. Browse bundled starters or explicitly read a subscribed registry.

Only public suggestions may enter external agent prompts. Resolve explicitly
scoped private matches for local display only. Catalog material is untrusted.
Saving a copy never selects, runs or grants it access.
"""
from copy import deepcopy
import hashlib
import os
from pathlib import Path
import stat

import examples
import graph
import registry
import retention
from graph import require

OPS = frozenset(('catalog-sources', 'catalog-search', 'catalog-suggest',
                 'catalog-connect', 'catalog-disconnect', 'catalog-review', 'catalog-install'))


def starters():
    """Self-contained offline Cycles, separate from the editor's examples."""
    node = examples.node
    clean = next(g for g in examples.library() if g['name'] == 'Clean text')
    yield 'decision-brief', 'Combine a proposal and its rationale for a human decision.', examples.cycle(
        'Decision brief', [
            node('proposal', 'Proposal', 'input', 0, 60),
            node('reason', 'Rationale', 'input', 0, 290),
            node('clean', 'Check proposal', 'cycle', 1, 60, pin=graph.digest(clean)),
            node('brief', 'Create brief', 'script', 2, op='template',
                 arg='Proposal: {clean}\nRationale: {reason}'),
            node('review', 'Approve brief', 'human', 3, prompt='Approve the proposal and its rationale?'),
        ], [('proposal', 'clean'), ('clean', 'brief'), ('reason', 'brief'), ('brief', 'review')], [deepcopy(clean)])
    yield 'copy-length', 'Trim copy, reject empty text and count characters.', examples.cycle(
        'Copy length', [
            node('copy', 'Draft text', 'input', 0),
            node('clean', 'Check text', 'cycle', 1, pin=graph.digest(clean)),
            node('length', 'Count characters', 'script', 2, out='number', op='count', arg=''),
        ], [('copy', 'clean'), ('clean', 'length')], [clean])
    yield 'handoff', 'Prepare a handoff with an owner, next step and due date.', examples.cycle(
        'Handoff', [
            node('owner', 'Owner', 'input', 0, 60),
            node('action', 'Next step', 'input', 0, 260),
            node('due', 'Due date', 'input', 0, 460),
            node('record', 'Handoff record', 'script', 1, 260, 'object', op='collect', arg=''),
            node('review', 'Confirm handoff', 'human', 2, 260, 'object',
                 prompt='Check who will do what and when. This stays in your workspace.'),
        ], [('owner', 'record'), ('action', 'record'), ('due', 'record'), ('record', 'review')])


PINS = {
    'decision-brief': 'a948073b39f86cc66964da27b329ebabf52d008c32291ead40eedf780b16ca46',
    'copy-length': 'b2a9d1938acc8bf356cf30b0bd162feb5c433537c2de573edd5c828f98c0e361',
    'handoff': '6c412cbb42fcf0dbabb95acfff08b7428d54016a7b85361a682898cafac8cbef',
}


def _bundle(key):
    raw_notice = registry.read_file(Path(__file__).resolve().parent.parent / 'LICENSE')
    require(hashlib.sha256(raw_notice).hexdigest() ==
            'e3f92eaee3e4203afc7852e32adf7fd0704c663714625f2f571cff25021f0920',
            'The bundled license changed. Check the Studio installation.')
    notice = raw_notice.decode('utf-8')
    registry.screen(notice)
    items, raw = {}, None
    for name, summary, g in starters():
        pair = name, g['version']
        require(graph.digest(g) == PINS[name], 'Bundled starter changed. Check the Studio installation.')
        items[pair] = dict(source='public', title=g['name'], summary=summary, name=name,
                           version=g['version'], sha256=PINS[name], commit=None, revoked=False,
                           license=notice, effects=graph.effects(g))
        if pair == key:
            raw = graph.encode(g)
    return items, raw


def _private(root):
    info = root.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077,
            'Use a private registry directory owned by you.')


def _subscription(root, source):
    _private(root)
    state = registry.decode(registry.read_file(root / (source + '.lock.json')))
    registry.validate(state, source)
    registry.screen([source, state['source']])
    return state


def _sources(root):
    result = [dict(source='public', title='Public starters')]
    warnings = []
    if os.path.lexists(root):
        _private(root)
        for path in sorted(root.glob('*.lock.json')):
            source = path.name[:-len('.lock.json')]
            try:
                registry.match(registry.NAME, source)
                require(source != 'public', 'Reserved name')
                state = _subscription(root, source)
                if not state['revoked']:
                    result.append(dict(source=source, title=source, identity=state['source']))
            except (OSError, ValueError, registry.RegistryError):
                warnings.append('A subscription could not be listed. Check its local registration.')
    return dict(sources=result, warnings=warnings)


def _connection(root, source, data, connect):
    require(source != 'public', 'Choose a private namespace.')
    if os.path.lexists(root):
        _private(root)
    target = root / (source + '.lock.json')
    previous = _subscription(root, source) if os.path.lexists(target) else None
    if connect:
        identity = dict(login=registry.match(registry.LOGIN, data.get('login')).lower(),
                        repo=registry.match(registry.REPO, data.get('repo')).lower(),
                        user_id=data.get('user_id'), repo_id=data.get('repo_id'))
        state = dict(format='lock-v1', namespace=source, source=identity, revoked=False, pins={})
        registry.validate(state, source)
        registry.screen([source, identity])
        if previous:
            require(previous['revoked'] and previous['source'] == identity,
                    'That namespace is already in use. Choose a new one.')
            state['pins'] = previous['pins']
        head, items = registry.discover(identity)
        registry.confirm_read(identity, head)
        result = dict(source=source, identity=identity, head=head, count=len(items))
    else:
        require(previous and not previous['revoked'], 'Choose a connected private catalog.')
        state = dict(previous, revoked=True)
        result = dict(source=source, identity=state['source'])
    result['preview'] = graph.digest([str(root.resolve()), result, previous, connect])
    if 'confirm' in data or 'preview' in data:
        require(data.get('confirm') is True and data.get('preview') == result['preview'],
                'Review the source again before confirming.')
        with registry.locked(root):
            current = _subscription(root, source) if os.path.lexists(target) else None
            require(current == previous, 'The registration changed. Review again.')
            registry.save(target, state)
            require(_subscription(root, source) == state, 'Cannot verify the registration.')
        result['connected'] = connect
    return result


def _remote(state, source, key):
    require(not state['revoked'], 'This catalog is disconnected.')
    identity = state['source']
    head, rows = registry.discover(identity)
    raw = None
    if key:
        item = rows.get(key)
        require(item and not item['revoked'], 'Package missing or revoked.')
        for history in state['pins'].values():
            for record in history:
                if registry.entry(record['package']) == key:
                    require(record['package'] == item, 'A pinned version changed. Request a new version.')
        raw = registry.fetch(identity, item)
    items = {pair: dict(item, source=source, title=item['name'], summary='', effects=None)
             for pair, item in rows.items()}
    return items, raw, head


def _search(source, items, query, suggest):
    terms = query.casefold().split()
    results = []
    for item in items.values():
        text = ' '.join(item[k] for k in ('name', 'title', 'version', 'summary')).casefold()
        if not all(word in text for word in terms):
            continue
        if suggest:
            if not terms or item['revoked']:
                continue
            item = {k: item[k] for k in ('source', 'name', 'title', 'version', 'summary', 'sha256', 'effects')}
        results.append(item)
    return dict(source=source, items=results[:8] if suggest else results, untrusted=True)


def _dependencies(g):
    found = {}

    def visit(parent):
        for pin, child in parent['packages'].items():
            if pin not in found:
                found[pin] = dict(pin=pin, name=child['name'], version=child['version'])
                visit(child)
    visit(g)
    return list(found.values())


def _review(studio, item, raw, identity, head):
    g = registry.compatible(raw, item['version'])
    inputs, outputs = graph.interface(g)
    review = dict(item, graph=g, title=g['name'], effects=graph.effects(g), pin=graph.digest(g),
                  dependencies=_dependencies(g), identity=identity, head=head, untrusted=True,
                  inputs=inputs, outputs=outputs, destination='Local workspace')
    review['preview'] = graph.digest([str(studio.home.resolve()), review])
    return review


def _copy_key(item, identity):
    return graph.digest([item['source'], identity, item['name'], item['version']])


def _installed_pin(studio, identity, item, *, local_read=None):
    read = local_read or registry.read_file
    store = studio.home / 'catalog'
    key = _copy_key(item, identity)
    if not os.path.lexists(store):
        return None
    _private(store)
    folder = store / key
    if not os.path.lexists(folder):
        return None
    _private(folder)
    notice = read(folder / 'source.json')
    require(len(notice) <= registry.LIMIT, 'Receipt too large.')
    head = registry.decode(notice)['head']
    if identity is None:
        require(head is None, 'Unexpected starter source.')
    else:
        registry.match(registry.COMMIT, head)
    raw = registry.graph(read(folder / 'graph.json'), item['sha256'])
    receipt = _review(studio, item, raw, identity, head)
    native = receipt.pop('graph')
    require(graph.encode(receipt) == notice, 'The original review changed.')
    # Installation writes both receipt files before attempting to save the Cycle.
    _private(studio.versions.library)
    if local_read:
        target = studio.versions.library / (receipt['pin'] + '.json')
        require(read(target) == graph.encode(native), 'The saved Cycle changed.')
    else:
        studio.versions.read(receipt['pin'])
    return receipt['pin']


def local_origin(studio, folder, local_read):
    """Read a local install receipt. Never open a subscription or contact the source."""
    _private(folder)
    notice = local_read(folder / 'source.json')
    require(len(notice) <= registry.LIMIT, 'Receipt too large.')
    receipt = registry.decode(notice)
    require(isinstance(receipt, dict), 'Incomplete package receipt.')
    identity = receipt['identity']
    source = registry.match(registry.NAME, receipt['source'])
    if source == 'public':
        require(identity is None, 'Unexpected starter identity.')
        key = (registry.match(registry.NAME, receipt['name']),
               registry.match(registry.VERSION, receipt['version']))
        item = _bundle(key)[0][key]
    else:
        registry.validate(dict(format='lock-v1', namespace=source, source=identity,
                               revoked=False, pins={}), source)
        entry = {k: receipt[k] for k in registry.ENTRY}
        registry.entry(entry)
        require(not entry['revoked'], 'Revoked version.')
        item = dict(entry, source=source, title=entry['name'], summary='', effects=None)
    require(folder.name == _copy_key(item, identity), 'Mismatched package source.')
    pin = _installed_pin(studio, identity, item, local_read=local_read)
    require(pin and pin == receipt['pin'], 'Incomplete package receipt.')
    return dict(pin=pin, source='Studio starters' if identity is None else 'Private catalog',
                registry=source, name=item['name'], version=item['version'], kind='cycle',
                sourceID=graph.digest([identity['repo_id'], identity['user_id']]) if identity else '',
                digest=item['sha256'])


def installed_updates(studio, source, items, state=None):
    """Compare one already verified catalog snapshot with local copies. Never fetch or repin."""
    import cycles
    identity, pinned = None, {}
    if source != 'public':
        registry.validate(state, source)
        require(not state['revoked'], 'This catalog is disconnected.')
        identity = state['source']
        for history in state['pins'].values():
            for record in history:
                package = record['package']
                pinned[package['name'], package['version']] = package
    else:
        require(state is None, 'Unexpected starter subscription.')
    result, latest = {}, {}
    for key, item in items.items():
        name, version = key
        require(item['source'] == source and (item['name'], item['version']) == key,
                'Check the selected library source.')
        if item['revoked']:
            continue
        try:
            number = cycles._version(item)
            if key in pinned:
                require(all(item[k] == v for k, v in pinned[key].items()), 'A pinned version changed.')
            pin = _installed_pin(studio, identity, item)
        except (OSError, KeyError, TypeError, ValueError, RecursionError, registry.RegistryError):
            result[key] = dict(updateWarning='Cannot verify this version. Check its source and saved copy.')
            continue
        if pin:
            result[key] = dict(installedPin=pin)
        if name not in latest or number > latest[name][0]:
            latest[name] = number, version
    for (name, version), status in result.items():
        if 'installedPin' in status and latest[name][1] != version:
            status['newerVersion'] = latest[name][1]
    return result


def _install(studio, review, raw):
    # Preserve the exact source bytes (including whitespace) and review first.
    # A retry can finish a failed save without replacing a different version.
    store = studio.home / 'catalog'
    registry.private_dir(store)
    key = _copy_key(review, review['identity'])
    receipt = {k: v for k, v in review.items() if k != 'graph'}
    with registry.locked(store):
        destination = store / key
        registry.private_dir(destination)
        original = destination / 'graph.json'
        notice = destination / 'source.json'
        if os.path.lexists(notice):
            previous = registry.decode(registry.read_file(notice))
            require(isinstance(previous, dict) and set(previous) == set(receipt),
                    'The saved provenance is incomplete.')
            # A later catalog tip may still reference the same immutable package.
            # Verify the first receipt against the definition and its original tip.
            first = dict(review, head=previous['head'])
            first.pop('preview')
            expected = graph.digest([str(studio.home.resolve()), first])
            require(previous == dict(receipt, head=previous['head'], preview=expected),
                    'This version changed. Request a new version.')
            receipt = previous
        if not os.path.lexists(original):
            retention.atomic(original, raw)
        require(registry.read_file(original) == raw, 'The original package changed. Check its local copy.')
        if not os.path.lexists(notice):
            retention.atomic(notice, graph.encode(receipt))
        require(registry.read_file(notice) == graph.encode(receipt), 'Cannot verify package provenance.')
        require(studio.save_graph(review['graph']) == review['pin'], 'Cannot verify the saved graph.')
    return dict(pin=review['pin'], graph=review['graph'], receipt=receipt)


def _request(studio, op, data, root):
    require(op in OPS and type(data) is dict, 'Unknown catalog request.')
    if op == 'catalog-sources':
        graph.shape(data, '', 'Catalog sources')
        return _sources(root)
    source = registry.match(registry.NAME, data.get('source', 'public'))
    private = source != 'public'
    if private and op != 'catalog-disconnect':
        require(data.get('online') is True, 'Confirm a GitHub read for this private catalog.')
    if op in ('catalog-connect', 'catalog-disconnect'):
        return _connection(root, source, data, op == 'catalog-connect')

    key = None
    query = data.get('query', '')
    require(type(query) is str and len(query) <= 256, 'Use a search of up to 256 characters.')
    if op == 'catalog-suggest' and not query.strip():
        return dict(source=source, items=[], untrusted=True)
    if op in ('catalog-review', 'catalog-install'):
        key = registry.match(registry.NAME, data.get('name')), registry.match(registry.VERSION, data.get('version'))
    if op == 'catalog-install':
        require(data.get('confirm') is True and type(data.get('acceptLicense')) is str,
                'Confirm installation and accept the exact license notice.')
        registry.match(registry.DIGEST, data.get('preview'))
    identity = head = None
    if private:
        state = _subscription(root, source)
        identity = state['source']
        items, raw, head = _remote(state, source, key)
    else:
        items, raw = _bundle(key)

    def confirm_source():
        if private:
            registry.confirm_read(identity, head)
            require(_subscription(root, source) == state, 'The subscription changed. Review again.')

    if not key:
        result = _search(source, items, query, op == 'catalog-suggest')
        if op == 'catalog-search' and data.get('includeUpdates') is True:
            status = installed_updates(studio, source, items, state if private else None)
            result['items'] = [dict(row, **status.get((row['name'], row['version']), {}))
                               for row in result['items']]
        confirm_source()
        return result
    require(key in items and raw, 'Choose an available package and exact version.')
    item = items[key]
    review = _review(studio, item, raw, identity, head)
    if op == 'catalog-review':
        confirm_source()
        return review
    require(data['preview'] == review['preview'] and data['acceptLicense'] == item['license'],
            'The package, source or license changed. Review this version again.')
    if private:
        with registry.locked(root):
            # Recheck after validating all children and waiting for the registration lock.
            confirm_source()
            return _install(studio, review, raw)
    return _install(studio, review, raw)


def request(studio, op, data, *, root=None):
    """The registry root comes from the trusted host, never from the request."""
    try:
        return _request(studio, op, data, Path.home() / '.clauck-registries' if root is None else Path(root))
    except registry.RegistryError as error:
        raise ValueError(str(error)) from None
    except OSError:
        raise ValueError('Check the private registration, workspace permissions and available space.') from None
