"""Prepare a separate, local run from one completed step. Nothing dispatches here."""
import fcntl
import os

import engine
import graph
import retention
from graph import require


LOCAL = {'script', 'check', 'loop'}


class SnapshotBusy(ValueError):
    """A writer holds the run lock. No snapshot has been verified yet."""


def _snapshot(runtime, run_id):
    """Like peek, but refuse untracked or half-committed snapshots, even if final."""
    path = runtime._path(run_id)
    lock = path.with_suffix('.lock')
    try:
        with os.fdopen(os.open(lock, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
            fd = stream.fileno()
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise SnapshotBusy('The run is changing. Refresh and try again.') from exc
            require(os.path.samestat(os.fstat(fd), lock.lstat()), 'Run lock changed')
            run, checksum = runtime._checked(path, limit=8_000_000)
            latest, pending = retention._head(lock, engine._binding(run))
            require(not pending and latest.hex() == checksum,
                    'The run needs a committed checkpoint')
            return run, checksum
    except OSError as exc:
        raise ValueError('The run is unavailable or changing') from exc


def _history(run, plan):
    # Deliberately narrower than audit.trace, which would rerun every local operation.
    records = {name: [] for name in plan.nodes}
    for seq, event in enumerate(run['events'], 1):
        name, kind = event['node'], event['event']
        require(event['seq'] == seq and event.get('status') in (None, 'waiting', 'ready', 'completed')
                and not {'failure', 'evidence', 'referenceMode', 'provenance', 'error'} & event.keys(),
                'Check earlier attempts before starting another run')
        if name:
            require(name in records, 'Unknown step')
            records[name].append(event)
        else:
            require(kind == ('created' if seq == 1 else 'settled'), 'Choose a clean local run')
    for name, node in plan.nodes.items():
        state, events = run['states'][name], records[name]
        order = (['started', 'waiting', 'completed', 'approve'] if node['kind'] == 'human'
                 else ['started', 'completed'])
        require([e['event'] for e in events] == order and state['attempts'] == 1
                and events[0]['attempt'] == 1 and events[0]['versions'] == state['versions']
                and not state['retries'] and not state['revisions']
                and all(e['version'] == state['version'] for e in events if e['event'] in ('approve', 'completed'))
                and state.keys() <= {'status', 'attempts', 'retries', 'revisions', 'versions',
                                     'output', 'version', 'expiresAt'}, 'Choose a clean local run')


def _source(run, key):
    g = graph.validate(run['graph'])
    require(run['grants'] == [] and 'reference' not in run and 'callHold' not in run and not graph.effects(g),
            'Run from a step supports local operations only')
    require(run['status'] == 'completed', 'Choose a completed run')
    plan = engine._Plan(g)
    require(isinstance(key, str) and '/' not in key and key in plan.nodes
            and plan.nodes[key]['kind'] in LOCAL, 'Choose a top-level local step')
    kept = plan.affected(key)
    require(not plan.targets and not plan.aggregates and
            all(e['when'] == 'always' and 'outlet' not in e for e in g['edges']) and
            all(when == 'always' for wires in plan.edges.values() for _, _, when in wires),
            'Conditional routes, named exits and revision targets need a whole run')
    states = run['states']
    require(states.keys() == plan.nodes.keys(), 'Incomplete run')
    _history(run, plan)
    for name, node in plan.nodes.items():
        allowed = LOCAL | ({'human'} if name in kept else {'input', 'cycle'})
        require(node['kind'] in allowed and not engine.uses_model(node) and not engine.answer_gate(node),
                'Use a whole run for earlier decisions, forms, repeats or nested reruns')
        if node['kind'] in LOCAL:
            require(node['config']['op'] in {
                'identity', 'join', 'upper', 'lower', 'trim', 'collect', 'field', 'contains',
                'equals', 'count', 'template', 'nonempty', 'append'
            }, 'Use a whole run for specialized operations')
        state = states[name]
        active = plan.inputs(states, name)
        require(active and state['status'] == 'completed', 'Expected a completed step')
        out = state['output']
        version = graph.digest([run['id'], name, state['attempts'], active[1], out])
        require(state['versions'] == active[1] and state['version'] == version
                and graph.matches(out, node['out']),
                'Changed output or input versions')
    return plan, kept


def preview(runtime, parent, key, *, template=None):
    """Private preview. Keep original ports and every incoming side input at a join."""
    run, checksum = _snapshot(runtime, parent)
    plan, kept = _source(run, key)
    g = run['graph']
    selected = plan.nodes[key]
    if template is not None:
        require(selected['kind'] == 'script' and selected['config']['op'] == 'template'
                and type(template) is str, 'Only a selected template can change')
        selected['config']['arg'] = template
    nodes = [n for n in g['nodes'] if n['id'] in kept]
    sources, inputs, recorded, edges, roots = {}, {}, {}, [], []
    index = 0
    for edge in g['edges']:
        if edge['to'] not in kept:
            continue
        source = edge['from']
        if source not in kept:
            if source not in sources:
                index += 1
                while 'saved' + str(index) in plan.nodes:
                    index += 1
                seed = sources[source] = 'saved' + str(index)
                state = run['states'][source]
                inputs[seed] = state['output']
                recorded[seed] = dict(source=source, version=state['version'])
                roots.append(dict(plan.nodes[source], id=seed, kind='input', config={},
                                  label=f'Recorded input {index}'))
            edge = {**edge, 'from': sources[source]}
        edges.append(edge)
    require(roots and len(graph.encode(inputs)) <= graph.LIMIT, 'Check the size of recorded inputs')
    child = graph.validate(dict(format=1, name=f'Fork from {key}', version='1.0.0',
                                nodes=roots + nodes, edges=edges, packages={}))
    return dict(parent=parent, checksum=checksum, digest=run['digest'], step=key,
                rerun=[n['id'] for n in nodes], decisions=[n['id'] for n in nodes if n['kind'] == 'human'],
                recorded=recorded, graph=child, inputs=inputs)


def stage(runtime, parent, key, occurrence, expected, *, template=None):
    """The private link precedes creation. A retry can finish after a lost response."""
    require(occurrence != parent, 'Choose a new run ID')
    current = preview(runtime, parent, key, template=template)
    require(graph.digest(current) == expected, 'Preview changed. Review this step again.')
    path = runtime._path(occurrence)
    link, lock = path.with_suffix('.fork'), path.with_suffix('.lock')
    record = graph.encode([occurrence, parent, key, expected])
    if os.path.lexists(path):
        require(os.path.lexists(link) and retention._read(link) == record, 'The run ID conflicts')
        require(origin(runtime, occurrence) == current, 'The run ID conflicts')
        return occurrence, False
    require(not os.path.lexists(path.with_suffix('.worker')) and
            not os.path.lexists(path.with_suffix('.head')) and
            (os.path.lexists(lock) == os.path.lexists(link)), 'Unresolved run record')
    with engine._lock(lock, wait=False) as acquired:
        require(acquired and not os.path.lexists(path), 'The run ID conflicts')
        retention.unused(lock)
        if os.path.lexists(link):
            require(retention._read(link) == record, 'The run ID conflicts')
        else:
            retention.atomic(link, record)
    return runtime.create_once(current['graph'], current['inputs'], [], occurrence, call_limit=0)


def origin(runtime, child):
    """Verify the local relationship. The portable graph contains no parent receipt."""
    run, _ = _snapshot(runtime, child)
    link = runtime._path(child).with_suffix('.fork')
    require(os.path.lexists(link), 'No local link. The run no longer matches this parent')
    occurrence, parent, key, expected = graph.loads(retention._read(link))
    require(occurrence == child and parent != child and not run['grants']
            and run['events'][0].get('callLimit') == 0,
            'No local rerun link')
    g = run['graph']
    config = next((n['config'] for n in g['nodes'] if n['id'] == key), {})
    template = config.get('arg') if config.get('op') == 'template' else None
    actual = preview(runtime, parent, key, template=template)
    require(graph.digest(actual) == expected and
            graph.encode([g, run['inputs']]) == graph.encode([actual['graph'], actual['inputs']]),
            'The run no longer matches this parent')
    return actual


def request(studio, data, *, save):
    graph.shape(data, 'id node checkpoint template' + (' occurrence preview' if save else ''), 'Fork')
    parent, key = data['id'], data['node']
    require(parent not in studio.active and parent not in studio.errors, 'Refresh the run and check its log')
    current = preview(studio.engine, parent, key, template=data['template'])
    require(current['checksum'] == data['checkpoint'], 'Refresh the run and review this step again')
    if save:
        require(graph.digest(current) == data['preview'], 'Review this preview again')
        child, created = stage(studio.engine, parent, key, data['occurrence'], data['preview'],
                               template=data['template'])
        return dict(id=child, created=created)
    return dict(preview=graph.digest(current), rerun=current['rerun'], decisions=current['decisions'],
                recorded=[dict(item, value=graph.encode(current['inputs'][seed]).decode())
                          for seed, item in current['recorded'].items()])
