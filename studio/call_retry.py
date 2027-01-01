"""One new foreground model attempt, scoped to a reviewed uncertain checkpoint.

This does not settle the original call. The interruption decision only reopens
new work. A second, single-use operator decision authorizes one replacement.
"""
import secrets
import time

import agent_access
import engine
import foreground_access as access
import foreground_store as store
import graph
from graph import require
import trial_state as guard
import unknown_snapshot

_STALE = 'The step or its access changed. Refresh this run and review the attempt again.'
_BUSY = 'Wait for other model work to finish. Then review this step again.'
_NOTE = engine.REPLACEMENT_NOTE
_TTL = 300


def _receipt(digest):
    require(store._hex(digest), _STALE)
    return store.folder() / ('replacement-' + digest + '.json')


def _uncertain(event):
    return event['event'] in ('error', 'interrupted') and event.get('status') == 'uncertain'


def _reviewed(run, row, issued):
    """Verify the local approval against this occurrence and the exact preceding history."""
    record = store._read(_receipt(issued))
    require(issued == graph.digest(record) and record['run'] == run['id']
            and record['request'] == engine._binding(run) and record['node'] == row['node']
            and record['seq'] == row['seq'] - 1 and row['actor'] == 'local operator'
            and row['note'] == _NOTE and row['graph'] == run['digest']
            and record['events'] == graph.digest(run['events'][:record['seq']])
            and record['duplicateUsage'] is True and record['onlyThisStep'] is True, _STALE)
    return record


def history(run, *, current=None, pending=None):
    """Old unknowns remain in the journal. Only reviewed replacements can close their chain."""
    outstanding = None
    replacement = None
    started = inferred = False
    for event in run['events']:
        name, node = event['event'], event['node']
        if _uncertain(event):
            if outstanding is not None and not (started and node == outstanding['node']):
                return False
            outstanding, replacement = event, None
            started = inferred = False
        elif 'reviewedAttempt' in event:
            if not outstanding or replacement or name != 'retry' or node != outstanding['node']:
                return False
            replacement = _reviewed(run, event, event['reviewedAttempt'])
            if replacement['unknown'] != outstanding['seq']:
                return False
        elif outstanding and node == outstanding['node']:
            if name == 'started':
                if not replacement or started or event['attempt'] != replacement['attempt'] + 1:
                    return False
                started = True
            elif name == 'inference':
                if not started or event.get('attempt') != replacement['attempt'] + 1:
                    return False
                inferred = True
            elif name in ('completed', 'assessed', 'waiting'):
                if not inferred:
                    return False
                outstanding = replacement = None
                started = inferred = False
            elif name == 'error' and started and event['status'] == 'failed':
                # A known failure of the new attempt can use ordinary failure recovery.
                # A refused dispatch after uncertainty stays protected by replay_locks.
                if event.get('error') in ('prior_attempt', 'trial_stopped'):
                    return False
                outstanding = replacement = None
                started = inferred = False
    if current is not None:
        return outstanding and outstanding['node'] == current and not replacement
    if pending is not None:
        return (started and not inferred and replacement and graph.digest(replacement) == pending
                and run['states'][replacement['node']]['status'] == 'running')
    return outstanding is None


def _target(run, node):
    require(run['status'] in ('paused', 'uncertain') and not engine.replay_locks(run)
            and not any(k in run for k in ('needsBaseline','needsRecovery','callHold','halt'))
            and [k for k,s in run['states'].items() if s['status'] in ('running','uncertain')] == [node], _STALE)
    plan = engine._Plan.for_run(run)
    state = run['states'][node]
    require(state['status'] == 'uncertain' and state.get('token')
            and engine.uses_model(plan.nodes[node]) and node not in plan.dynamic
            and state['retries'] < engine.MAX_RETRIES and history(run, current=node), _STALE)
    require(not plan.nodes[node]['config'].get('access', {}).get('mcp'),
            'Check for external tool effects before repeating this step.')
    new_inputs = plan.inputs(run['states'], node)
    require(new_inputs and new_inputs[1] == state['versions'] and node not in engine.evidence_scope.holds(run), _STALE)
    return plan


def hint(studio, run):
    """Display-only. Never issue permission based on the display copy."""
    if not (studio.foreground and studio.home == guard.STORE and guard.separated()
            and run['status'] in ('uncertain','paused') and 'inference' in run['grants']):
        return
    node = next((k for k,v in run['states'].items() if v['status'] == 'uncertain'), None)
    if not node:
        return
    try:
        _target(run, node)
        with guard.inspect_locked(display=True) as marker, store.checked(studio, marker) as (seal, state):
            if (state['phase'] in ('enabled','sending') and seal['policy']['manual'] is True
                    and store._read(access._grant_file(run['id'])) == access._grant(studio, run['id'], seal, run)):
                return dict(node=node, held=state['phase'] == 'sending')
    except (OSError, ValueError, TypeError, KeyError, guard.StateError):
        return


def _ready(studio, key):
    require(studio.foreground and studio.home == guard.STORE and guard.separated(), _STALE)
    require(not studio.stopping and not studio.selecting and not studio.builds and not studio.active
            and not studio.turns.for_run(key), _BUSY)
    route = studio.inference_route()
    require(route.credits is False, 'This recovery requires included usage with credits off.')


def _grant(studio, key, run, seal, state):
    require(state['phase'] == 'enabled' and seal['policy']['manual'] is True
            and store._read(access._grant_file(key)) == access._grant(studio, key, seal, run), _STALE)
    return store.authorization(seal, state)


def _snapshot(studio, data):
    key, node = data['id'], data['node']
    _ready(studio, key)
    with guard.inspect_locked() as marker, store.checked(studio, marker) as (seal, state):
        # Read the private occurrence grant before lifting the historical inspection size limit.
        require(store._read(access._grant_file(key))['authorization'] == store._binding(seal), _STALE)
        with unknown_snapshot.checked(studio.engine, key, granted=True) as (run, head):
            authorization = _grant(studio, key, run, seal, state)
            require(type(data['expected']) is int and data['expected'] == len(run['events'])
                    and type(node) is str and node in run['states'], _STALE)
            s = run['states'][node]
            require(s.get('token') and s['token'] == data['token'], _STALE)
            _target(run, node)
            require(not graph.has_access(run['graph']) or agent_access.connected(studio, run),
                    'Review and reconnect Agent access in Studio before continuing.')
            budget = run.get('callBudget')
            add = int(bool(budget and budget['maximum'] == budget['used']))
            require(not add or engine.caps.valid(budget['maximum'] + 1), 'The attempt limit cannot increase.')
            return dict(run=key, node=node, seq=len(run['events']), authorization=authorization,
                        request=engine._binding(run), checkpoint=graph.digest(run), head=head,
                        events=graph.digest(run['events']), attempt=s['attempts'], add=add,
                        unknown=next(e['seq'] for e in reversed(run['events']) if _uncertain(e)),
                        budget=budget, reserve=studio.invoke.reserve)


def request(studio, data):
    require(data.get('phase') in ('preview','confirm'), _STALE)
    preview = data['phase'] == 'preview'
    graph.shape(data, 'phase id node token expected' + ('' if preview else
                ' ticket duplicateUsage onlyThisStep add'), 'Review this model attempt')
    with studio.mutex:
        prior, studio.retry_review = getattr(studio, 'retry_review', None), None
        if not preview:
            require(prior and prior['ticket'] == data['ticket'] and time.monotonic() < prior['deadline']
                    and data['duplicateUsage'] is True and data['onlyThisStep'] is True
                    and type(data['add']) is int and prior['view']['add'] == data['add'], _STALE)
        try:
            view = _snapshot(studio, data)
        except (OSError, KeyError, TypeError, guard.StateError):
            raise ValueError(_STALE) from None
        if preview:
            ticket = secrets.token_hex(32)
            studio.retry_review = dict(view=view, ticket=ticket, deadline=time.monotonic() + _TTL,
                                       route=studio.invoke, work=studio.work_grants.get(view['run']),
                                       agent=studio.agent_grants.get(view['run']))
            return dict(ticket=ticket, **{k:view[k] for k in ('node','seq','attempt','budget','add','unknown')})
        require(prior['view'] == view and _same(studio, prior), _STALE)
        prior['record'] = dict(view, version=1, ticketHash=graph.digest(prior['ticket']),
                               onlyThisStep=True, duplicateUsage=True)
        studio.schedule(view['run'], True, view['seq'], manual=view['authorization'], replacement=prior)
        return dict(id=view['run'], node=view['node'], attempt=view['attempt'] + 1)


def _same(studio, review):
    key = review['view']['run']
    return (review['route'] is studio.invoke and review['work'] is studio.work_grants.get(key)
            and review['agent'] is studio.agent_grants.get(key) and time.monotonic() < review['deadline']
            and studio.invoke.reserve == review['view']['reserve'] and studio.invoke.credits is False)


def admit(studio, seal, state, review):
    """Recheck and consume the in-memory permission at the same boundary as ordinary sends."""
    if not review.pop('once', False) or not _same(studio, review):
        return False
    record = review['record']
    with unknown_snapshot.checked(studio.engine, record['run'], granted=True) as (run, _):
        node = record['node']
        return (_grant(studio, run['id'], run, seal, state) == record['authorization']
                and run['status'] == 'running' and run['states'][node]['attempts'] == record['attempt'] + 1
                and run['events'][-1]['event'] == 'started' and run['events'][-1]['node'] == node
                and history(run, pending=graph.digest(record)))


def _begin(studio, runtime, path, review):
    record = review['record']
    key, node = record['run'], record['node']
    with studio.mutex:
        require(not studio.stopping and _same(studio, review), _STALE)
        with guard.inspect_locked(exclusive=True) as marker, store.checked(studio, marker) as (seal, state):
            with runtime._edit(path) as run:
                require(graph.digest(run) == record['checkpoint']
                        and _grant(studio, key, run, seal, state) == record['authorization'], _STALE)
                plan = _target(run, node)
                if plan.scoped:
                    require(runtime.agent_grant is not None, _STALE)
                    runtime.agent_grant.check(run)
                s = run['states'][node]
                digest = graph.digest(record)
                runtime._retry(s, s['token'], _NOTE)
                paused = run['status'] == 'paused'
                run['status'] = 'paused' if paused else engine._status(run)
                actor = dict(actor='local operator', graph=run['digest'], expiresAt=None)
                engine._event(run, 'retry', node, note=_NOTE, version=s.get('version'), **actor,
                              status=run['status'], reviewedAttempt=digest,
                              reviewedAttemptScope=engine.replacement_scope(run, digest, record['unknown'],
                                                                        record['attempt'], record['seq']))
                if paused:
                    run['status'] = engine._status(run)
                    engine._event(run, 'resume', status=run['status'], step=True, version=None, note=_NOTE, **actor)
                if record['add']:
                    # Only when explicitly approved at an exhausted cap. Preserve both
                    # the limit and its one-attempt extension in the ordinary journal.
                    budget = run['callBudget']
                    old = budget['maximum']
                    require(budget['used'] == old and engine.caps.valid(old + 1), _STALE)
                    engine._limit(run, node)
                    hold = run.pop('callHold')
                    budget['maximum'] += 1
                    engine._event(run, 'extend', hold=graph.digest(hold['token']), previous=old, add=1,
                                  maximum=old+1, version=None, status=run['status'], **actor,
                                  note='One additional attempt for the reviewed step.')
                batch = runtime._schedule(run, plan, 1, slot=True, work=runtime.work_grant, only=node,
                                          agent=runtime.agent_grant)
                require(batch and len(batch) == 1 and batch[0][0] == node, _STALE)
                run.pop('nextStep', None)
                run.update(status='running', singleDispatch=True)
                # A crash before the journal commit leaves an inert receipt. It
                # cannot be presented through the public API or start any worker.
                store.append(_receipt(digest), record)
                require(store._read(_receipt(digest)) == record, _STALE)
                return plan, run, batch[0][1]


def _after(run, plan):
    status = engine._status(run)
    if status != 'ready':
        return status
    # If every runnable successor needs allowance, surface the ordinary limit
    # immediately. Never dispatch a sibling or guess which branch will run.
    budget = run.get('callBudget')
    if budget and budget['used'] == budget['maximum']:
        next_model = None
        for key, state in run['states'].items():
            if state['status'] != 'ready':
                continue
            incoming = plan.inputs(run['states'], key)
            if incoming is None:
                continue
            if incoming is False or not engine.uses_model(plan.nodes[key]):
                return 'paused'
            next_model = next_model or key
        if next_model:
            engine._limit(run, next_model)
            return 'limited'
    return 'paused'


def execute(studio, runtime, review):
    """Use the usual adapter, worker lock, tool gates, accounting and stop boundary."""
    record = review['record']
    path = runtime._path(record['run'])
    with engine._lock(path.with_suffix('.worker'), wait=False) as idle:
        require(idle, _BUSY)
        with runtime.model_turn() as admitted:
            require(admitted, _BUSY)
            plan, run, values = _begin(studio, runtime, path, review)
            review['once'] = True
            runtime.invoke.replacement = review
            runtime._execute(path, plan, record['node'], run, values)
            with runtime._edit(path) as result:
                if result['status'] == 'running':
                    result.pop('singleDispatch', None)
                    result['status'] = _after(result, plan)
                    engine._event(result, 'settled', status=result['status'])
                return result
