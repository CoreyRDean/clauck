"""Prepare a local run from one completed step or corrected inputs. Never dispatch."""
import fcntl
import os

import engine
import graph
import retention
from graph import require


LOCAL = {'script', 'check', 'loop'}
CORRECTION = '@inputs'  # Invalid as a step ID. Private .fork link only.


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


def _stopped(run, plan, records):
    """Only one local Check failure or rejection and its never-started descendants."""
    status, states = run['status'], run['states']
    stopped = [k for k,s in states.items() if s['status'] == status]
    require(len(stopped) == 1, 'Choose a run with one local stop.')
    key, = stopped
    node, state, events = plan.nodes[key], states[key], records[key]
    order = ['started', 'waiting', 'reject'] if status == 'rejected' else ['started', 'error']
    active = plan.inputs(states, key)
    require(state['attempts'] == 1 and not state['retries'] and not state['revisions']
            and [e['event'] for e in events] == order and events[0]['attempt'] == 1
            and active and active[1] == events[0]['versions'] == state['versions']
            and events[-1]['status'] == status, 'Cannot verify the stopped step.')
    if status == 'rejected':
        require(node['kind'] == 'human' and not engine.answer_gate(node)
                and events[-1].get('actor') == 'local operator' and events[-1]['graph'] == run['digest']
                and events[1]['versions'] == state['versions']
                and graph.digest(engine.candidate_value(node, active[0])) ==
                    graph.digest(state['candidate']) == events[1]['candidate'],
                'Cannot verify the rejected copy.')
    else:
        require(node['kind'] == 'check' and events[-1]['attempt'] == 1
                and events[-1]['error'] == state['error'] == node['label'] + ' failed',
                'Only a failed local comparison can be corrected here.')
    blocked = plan.affected(key)
    for name in blocked - {key}:
        require(states[name] == dict(status='cancelled' if status == 'rejected' else 'ready',
                                     attempts=0, retries=0, revisions=0) and not records[name],
                'Resolve other attempts first.')
    return blocked


def _history(run, plan, *, partial=False):
    # Deliberately narrower than audit.trace, which would rerun every local operation.
    records = {name: [] for name in plan.nodes}
    for seq, event in enumerate(run['events'], 1):
        name, kind = event['node'], event['event']
        stop_event = 'reject' if run['status'] == 'rejected' else 'error'
        local_stop = partial and event.get('status') == run['status'] and kind in ('settled', stop_event)
        require(event['seq'] == seq and (local_stop or event.get('status') in (None, 'waiting', 'ready', 'completed'))
                and not {'failure', 'evidence', 'referenceMode'} & event.keys()
                and (local_stop and kind == 'error' and event.get('provenance') is None
                     or not {'provenance', 'error'} & event.keys()),
                'Check earlier attempts before starting another run')
        if name:
            require(name in records, 'Unknown step')
            records[name].append(event)
        else:
            require(kind == ('created' if seq == 1 else 'settled'), 'Choose a clean local run')
    excluded = _stopped(run, plan, records) if partial else set()
    for name, node in plan.nodes.items():
        if name in excluded:
            continue
        state, events = run['states'][name], records[name]
        order = (['started', 'waiting', 'completed', 'approve'] if node['kind'] == 'human'
                 else ['started', 'completed'])
        require([e['event'] for e in events] == order and state['attempts'] == 1
                and events[0]['attempt'] == 1 and events[0]['versions'] == state['versions']
                and not state['retries'] and not state['revisions']
                and all(e['version'] == state['version'] for e in events if e['event'] in ('approve', 'completed'))
                and state.keys() <= {'status', 'attempts', 'retries', 'revisions', 'versions',
                                     'output', 'version', 'expiresAt'}, 'Choose a clean local run')
    return excluded


def _source(run, key):
    g = graph.validate(run['graph'])
    require(run['grants'] == [] and 'reference' not in run and 'callHold' not in run and not graph.effects(g),
            'Run from a step supports local operations only')
    partial = key == CORRECTION and run['status'] in ('failed', 'rejected')
    require(partial or run['status'] == 'completed', 'Choose a completed run')
    require(not graph.has_dynamic(g), 'Start a new run to generate another plan.')
    plan = engine._Plan(g)
    if key != CORRECTION:
        require(isinstance(key, str) and '/' not in key and key in plan.nodes
                and plan.nodes[key]['kind'] in LOCAL, 'Choose a top-level local step')
    kept = plan.affected(key) if key != CORRECTION else set()
    require(not plan.targets and not plan.aggregates and
            all(e['when'] == 'always' and 'outlet' not in e for e in g['edges']) and
            all(when == 'always' for wires in plan.edges.values() for _, _, when in wires),
            'Conditional routes, named exits and revision targets need a whole run')
    states = run['states']
    require(states.keys() == plan.nodes.keys(), 'Incomplete run')
    excluded = _history(run, plan, partial=partial)
    for name, node in plan.nodes.items():
        allowed = LOCAL | ({'human'} if name in kept else {'input', 'cycle'})
        if key == CORRECTION:
            allowed = LOCAL | {'human', 'input', 'cycle'}
        require(node['kind'] in allowed and not engine.uses_model(node) and not engine.answer_gate(node),
                'Use a whole run for earlier decisions, forms, repeats or nested reruns')
        if node['kind'] in LOCAL:
            require(node['config']['op'] in {
                'identity', 'join', 'upper', 'lower', 'trim', 'collect', 'field', 'contains',
                'equals', 'not_contains', 'not_equals', *graph.PAIR_RULES,
                'count', 'template', 'nonempty', 'empty', 'result', 'text_receipt', 'coverage_v1', 'questions', 'append'
            }, 'Use a whole run for specialized operations')
        if name in excluded:
            continue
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
    require(key != CORRECTION, 'Choose a top-level local step')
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


def correctable(run):
    """Display hint. Preview and creation each reopen the committed parent."""
    if ('reference' in run or run.get('needsBaseline') or run.get('needsRecovery')
            or run['status'] not in ('completed', 'failed', 'rejected') or run.get('grants')):
        return False
    try:
        if any(n['out'] == 'text' for n in graph.input_nodes(run['graph']).values()):
            _source(run, CORRECTION)
            return True
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
        pass
    return False


def correction(runtime, parent, changes, *, recorded_inputs=None):
    """Use the verified starting record, never values or approvals supplied as a plan."""
    run, checksum = _snapshot(runtime, parent)
    require(not os.path.lexists(runtime._path(parent).with_suffix('.fork')),
            'Open the original run to correct its inputs.')
    plan, _ = _source(run, CORRECTION)
    g, states = run['graph'], run['states']
    roots = graph.input_nodes(g)
    require(roots.keys() == run['inputs'].keys() and all(
        graph.encode(run['inputs'][key]) == graph.encode(states[key]['output']) for key in roots
    ), 'The starting record changed.')
    for event in run['events']:
        if event['event'] == 'approve':
            require(event.get('graph') == run['digest'] and event.get('actor') == 'local operator',
                    'Cannot verify the original decision.')
    if recorded_inputs is not None:
        # Reconstruct the edit from the child, then check all other values in origin().
        changes = {key: recorded_inputs[key] for key in roots if key in recorded_inputs
                   and recorded_inputs[key] != run['inputs'][key]}
    require(type(changes) is dict and changes and changes.keys() <= roots.keys(),
            'Change a starting text value to review its effects.')
    changed, affected = [], set()
    for key, node in roots.items():
        if key not in changes:
            continue
        after, before = changes[key], run['inputs'][key]
        require(node['out'] == 'text' and type(after) is str and after != before,
                'Choose a changed text input.')
        graph.require_input(node, after)
        changed.append(dict(key=key, label=node['label'], before=before, after=after))
        affected.update(plan.affected(key))
    require(all(k in affected or state['status'] == 'completed' for k, state in states.items()),
            'Change a value that reaches the stopped step. No unrelated decision can resolve it.')
    # Only include whole pinned children. A partially affected child might otherwise
    # run an independent decision again, or drop a guard inside the child.
    require(all((key.split('/')[0] in affected) == (key in affected) for key in plan.nodes),
            'Part of a nested Cycle would run again. Review a whole run instead.')
    edges = [e for e in g['edges'] if e['to'] in affected]
    boundary = {edge['from'] for edge in edges} - affected
    inputs, recorded, nodes, packages = dict(changes), {}, [], {}
    for step in g['nodes']:
        key = step['id']
        if key in boundary:
            # Retain the exact port and output type, never the producer or its authority.
            inputs[key] = states[key]['output']
            recorded[key] = dict(source=key, version=states[key]['version'])
            if step['kind'] != 'input':
                step = dict(step, label=('Recorded · ' + step['label'])[:160], kind='input', config={})
        elif key not in affected:
            continue
        if step['kind'] == 'cycle':
            pin = step['config']['pin']
            packages[pin] = g['packages'][pin]
        nodes.append(step)
    require(len(graph.encode(inputs)) <= graph.LIMIT, 'Check the size of recorded inputs.')
    child = graph.validate(dict(format=1, name=('Correction · ' + g['name'])[:120],
                                version=g['version'], nodes=nodes, edges=edges, packages=packages))
    decisions = [k for k, n in plan.nodes.items() if n['kind'] == 'human']
    return dict(parent=parent, checksum=checksum, digest=run['digest'], step=CORRECTION,
                labels={k: n['label'] for k, n in plan.nodes.items()},
                stopped=[k for k, s in states.items() if s['status'] in ('failed', 'rejected')],
                changed=changed, rerun=[k for k in plan.nodes if k in affected],
                decisions=[k for k in decisions if k in affected],
                unchanged=[k for k in plan.nodes if k not in affected],
                keptDecisions=[k for k in decisions if k not in affected],
                recorded=recorded, graph=child, inputs=inputs)


def stage(runtime, parent, key, occurrence, expected, *, template=None, changes=None):
    """The private link precedes creation. A retry can finish after a lost response."""
    require(occurrence != parent, 'Choose a new run ID')
    current = (correction(runtime, parent, changes) if key == CORRECTION
               else preview(runtime, parent, key, template=template))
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
    actual = (correction(runtime, parent, None, recorded_inputs=run['inputs']) if key == CORRECTION
              else preview(runtime, parent, key, template=template))
    require(graph.digest(actual) == expected and
            graph.encode([g, run['inputs']]) == graph.encode([actual['graph'], actual['inputs']]),
            'The run no longer matches this parent')
    return actual


def request(studio, data, *, save):
    require(type(data) is dict and type(data.get('id')) is str, 'Choose a run.')
    editing = 'changes' in data
    fields = 'id checkpoint changes' if editing else 'id node checkpoint template'
    graph.shape(data, fields + (' occurrence preview' if save else ''), 'Fork')
    parent, key = data['id'], CORRECTION if editing else data['node']
    require(parent not in studio.active and parent not in studio.errors, 'Refresh the run and check its log')
    current = (correction(studio.engine, parent, data['changes']) if editing
               else preview(studio.engine, parent, key, template=data['template']))
    require(current['checksum'] == data['checkpoint'], 'Refresh the run and review this step again')
    if save:
        require(graph.digest(current) == data['preview'], 'Review this preview again')
        child, created = stage(studio.engine, parent, key, data['occurrence'], data['preview'],
                               template=data.get('template'), changes=data.get('changes'))
        return dict(id=child, created=created)
    fields = ('changed', 'unchanged', 'keptDecisions', 'stopped', 'labels')
    extra = {k: current[k] for k in fields} if editing else {}
    return dict(preview=graph.digest(current), rerun=current['rerun'], decisions=current['decisions'], **extra,
                recorded=[dict(item, value=graph.encode(current['inputs'][seed]).decode())
                          for seed, item in current['recorded'].items()])
