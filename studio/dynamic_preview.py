"""Local rehearsal and explicit connection edits for one generated plan. No dispatch."""
import secrets

import dynamic_cycle
import dynamic_runtime
import graph
import privacy
import rehearsal
from graph import require


_CHANGED = 'This plan or its input changed. Reopen the plan to check the current version.'


def replacement(state, prior, data):
    """Derive a wire edit from the recorded reply, never a second client-side graph."""
    if 'source' not in data:
        return data['reply']
    need = dynamic_runtime.connection(state, prior)
    require(need and graph.slug(data['source']) and data['source'] in [r['id'] for r in need['choices']],
            'Choose an available source for this connection.')
    child = dynamic_runtime._connect(state['rejectedPlan']['graph'], need, data['source'])
    return dict(graph=graph.encode(child).decode())


def stamp(run, key, entry):
    # A preview binds the exact input, proposal and revision. It is not an approval token.
    return graph.digest(['plan-preview',run['id'],run['digest'],key,len(run['events']),entry['versions'],
                         entry['inputDigest'],entry['pin'],entry['reply'],run.get('callBudget')])


def _trial(node, entry, value):
    child = entry['graph']
    privacy.screen(value)
    report = rehearsal.preview(child, {entry['input']:value},
                               result_check=(entry['result'], lambda v: dynamic_cycle.validate_result(node, v)))
    issues = []
    for step in report['steps']:
        if step['status'] in ('failed','blocked','halted'):
            sources = [e['from'] for e in child['edges'] if e['to']==step['id']]
            issues.append(dict(id=step['id'], kind=step['kind'], label=step['label'], sources=sources,
                               status=step['status'], reason=step['reason']))
    issues.extend(report['nestedFailures'])
    # Approval cannot discard a failed check on a parallel branch.
    status = 'failed' if any(i['status']=='failed' for i in issues) else report['status']
    trial = dict(status=status, issues=issues, simulated=report['simulated'])
    result = next(s for s in report['steps'] if s['id']==entry['result'])
    if trial['status'] in ('completed','simulated'):
        if result['status']=='skipped':
            trial.update(status='failed',issues=[dict(id=result['id'],label=result['label'],
                         kind=result['kind'],status='failed',sources=[],reason='The result step was skipped.')])
        elif 'output' in result:
            trial['output'] = result['output']
        else:
            trial['outputOmitted'] = True
    return trial


def confirm(run, plan, key, entry, preview):
    require(preview == stamp(run, key, entry), 'The preview changed. Try this replacement again.')
    trial = _trial(plan.nodes[key], entry, _input(run, plan, key, entry))
    require(trial['status'] != 'failed', 'The local preview failed. Correct the plan before saving.')


def inspect(run, data):
    """Use the same authority and candidate checks as submission, on a read-only snapshot."""
    import engine
    key = data.get('node')
    plan = engine._Plan.for_run(run)
    require(graph_safe(run, plan, key, data.get('expected')), _CHANGED)
    if 'candidate' in data:
        graph.shape(data, 'id node expected candidate', 'Try a pending plan')
        entry = run['dynamic'].get(key)
        require(entry and not entry['approved'] and run['states'][key]['status']=='waiting'
                and entry['candidate']==data['candidate'], _CHANGED)
        dynamic_cycle.admit(plan.nodes[key], plan.nodes[plan.edges[key][0][0]]['out'], entry['graph'],
                            value=_input(run, plan, key, entry))
    else:
        graph.shape(data, 'id node expected ' + ('source' if 'source' in data else 'reply'), 'Preview replacement')
        entry = prepare(run, plan, data, graph.digest('preview only'))
    args = _input(run, plan, key, entry)
    node = plan.nodes[key]
    report = {k:entry[k] for k in ('pin','input','result','steps','iterations','turns','effects')}
    budget = run.get('callBudget')
    report.update(stamp=stamp(run,key,entry),inputType=plan.nodes[plan.edges[key][0][0]]['out'],
                  outputType=node['out'], trial=_trial(node, entry, args),
                  attemptsLeft=None if budget is None else budget['maximum']-budget['used'])
    if 'source' in data:
        report['edit'] = dict(source=data['source'], graph=entry['graph'])
    return report


def graph_safe(run, plan, key, expected):
    import engine
    return (type(key) is str and key in plan.dynamic and type(expected) is int and expected==len(run['events'])
            and run['status'] in ('waiting','paused','failed','limited')
            and not any(run.get(k) for k in ('needsBaseline','needsRecovery','workerSettling','queuedWork','halt'))
            and not engine.replay_locks(run)
            and all(s['status'] not in ('running','uncertain') for s in run['states'].values()))


def _input(run, plan, key, entry):
    current = plan.inputs(run['states'], key)
    require(current and current[1] == entry['versions'], _CHANGED)
    value, = current[0].values()
    require(graph.digest(value)==entry['inputDigest'], _CHANGED)
    return value


def prepare(run, plan, data, token_hash):
    """Validate the same proposed edit for a rehearsal or a fresh approval."""
    key = data['node']
    require(run['status'] in ('paused', 'failed', 'limited')
            and graph_safe(run, plan, key, data['expected'])
            and not any(e.get('status') == 'uncertain' for e in run['events'])
            and key not in run['dynamic'] and plan.nodes[key]['config']['generator'] == 'agent', _CHANGED)
    state = run['states'][key]
    prior = dynamic_runtime._declined_output(run['events'], key, state['attempts'])
    require(state['status'] == 'failed' and prior and state.get('error') ==
            run['events'][prior['failedAt']-1]['error'], _CHANGED)
    reply = replacement(state, prior, data)
    privacy.screen(reply)
    repairs = []
    try:
        child = dynamic_cycle.decode(reply, repairs, review_type=dynamic_runtime._review_type(plan, key))
    except ValueError:
        raise ValueError(dynamic_cycle.rejection(reply)) from None
    entry = dynamic_runtime._material(run, plan, key, child, reply, token_hash, repairs, prior)
    dynamic_runtime._composition(run, (key, entry))
    return entry


def replace(runtime, data):
    """Install an operator proposal. No work is scheduled or approved by this action."""
    import engine
    fields = 'source preview' if 'source' in data else 'reply preview' if 'preview' in data else 'reply'
    graph.shape(data, 'id node expected ' + fields, 'Replace generated Cycle')
    key = data['node']
    path = runtime._path(data['id'])
    with runtime._edit(path) as run, engine._lock(path.with_suffix('.worker'), wait=False) as idle:
        require(idle, 'Review the hold or active request before replacing a plan.')
        plan = engine._Plan.for_run(run)
        token = secrets.token_hex(16)
        entry = prepare(run, plan, data, graph.digest(token))
        if 'preview' in data:
            confirm(run, plan, key, entry, data['preview'])
        state = run['states'][key]
        run['dynamic'][key] = dict(entry, approved=False)
        state.pop('error')
        state.update(status='waiting', candidate=entry['candidate'], token=token)
        if run['status'] != 'paused':
            run['status'] = engine._status(run)
        engine._event(run, 'dynamic-replaced', key, actor='local operator', graph=run['digest'],
                      **{k: entry[k] for k in ('candidate', 'pin', 'versions', 'tokenHash', 'replacement')})
        engine._Plan.for_run(run)
        return dict(id=run['id'], node=key, token=token)
