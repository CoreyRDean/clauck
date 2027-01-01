"""Root-wide admission fence. Mutations require the caller's journal lock.

A cancellation request or an adapter acknowledgement is not evidence that an
external effect did not happen. Only a known outcome clears that uncertainty.
"""
import engine
import graph


def external(node):
    return engine.uses_model(node) or node['kind'] == 'program' or graph.live_api(node)


def check(run, plan):
    """Fire the first eligible Halt, preferring Hard for simultaneous arrivals."""
    if not plan.halts or run['status'] in engine.FINAL:
        return
    states = run['states']
    for key in plan.halts:
        if states[key]['status'] != 'ready':
            continue
        active = plan.inputs(states, key)
        if not active:
            continue
        config = plan.nodes[key]['config']
        graph.require('/' not in key or 'haltParent' in run['grants'],
                      'A child Halt requires permission to stop the whole run.')
        states[key].update(status='halted', versions=active[1])
        running, reserved, unknown = [], [], []
        for name, state in states.items():
            status = state['status']
            if state.pop('reserved', False):
                reserved.append(name)
            elif status == 'running':
                running.append(name)
                if external(plan.nodes[name]):
                    unknown.append(name)
                continue
            elif status == 'uncertain':
                unknown.append(name)
            if status in ('ready', 'waiting', 'running'):
                state['status'] = 'cancelled'
            state.pop('token', None)
        for field in ('nextStep', 'singleDispatch', 'callHold'):
            run.pop(field, None)
        run['status'] = 'halted'
        mode = config.get('mode', 'soft')
        engine._event(run, 'halt', key, mode=mode, reason=config['reason'], versions=active[1],
                      active=running, reserved=reserved, unresolved=list(unknown), status='halted')
        run['halt'] = dict(node=key, mode=mode, reason=config['reason'], seq=len(run['events']),
                           active=running, pending=list(running), unresolved=unknown, acknowledged=[])
        return


def escalate(run, expected):
    halt = run.get('halt')
    graph.require(run['status'] == 'halted' and halt and type(expected) is int
                  and expected == halt['seq'], 'Review the current Halt first.')
    if halt['mode'] == 'soft' and halt['pending']:
        halt['mode'] = 'hard'
        engine._event(run, 'halt-hard', halt['node'], actor='local operator', halt=expected,
                      pending=list(halt['pending']), status='halted')


def stopped(run, key, *, boundary=False):
    """Cancellation is cooperative and scoped to this one active attempt."""
    halt = run.get('halt')
    if not halt:
        return run['status'] in ('cancelled', 'rejected')
    if key not in halt['pending']:
        return True
    if halt['mode'] != 'hard':
        return boundary
    if key not in halt['acknowledged']:
        halt['acknowledged'].append(key)
        engine._event(run, 'halt-ack', key, halt=halt['seq'])
    return True


def settle(run, key, node, *, result=None, error=None, known=True):
    """Preserve late evidence. Never open a gate or another review round."""
    halt, state = run['halt'], run['states'][key]
    graph.require(key in halt['pending'] and state['status'] == 'running', 'Stale halted worker.')
    halt['pending'].remove(key)
    if known and key in halt['unresolved']:
        halt['unresolved'].remove(key)
    unresolved = key in halt['unresolved']
    if error is not None:
        state.update(status='uncertain' if unresolved else 'cancelled', error=error)
    elif halt['mode'] == 'soft' and node['kind'] not in ('human', 'review'):
        engine._complete(run, key, result)
    else:
        state.update(status='cancelled', lateResult=result)
    engine._event(run, 'halt-result', key, halt=halt['seq'], status=state['status'],
                  unresolved=unresolved, result=graph.digest(result) if error is None else None)


def recover(run, plan):
    """Called only after acquiring the abandoned worker lock."""
    for key in list(run['halt']['pending']):
        if engine.uses_references(run, plan, key):
            attempt = run['states'][key]['attempts']
            evidence = engine._reference_summary(run, key, attempt)
            engine._event(run, 'interrupted', key, status='uncertain', attempt=attempt, **evidence)
        settle(run, key, plan.nodes[key], error='Worker interrupted after Halt.', known=False)
