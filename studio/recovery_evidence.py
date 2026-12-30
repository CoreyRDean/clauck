"""Read-only consistency check for one selection. A match conveys no authority."""
import re

import call_limit
import engine
import graph
import recovery_preview


INTENT = 'retire-as-unknown-no-replay'
MAX_AGE = 120
_RUN_FIELDS = {'id', 'protocol', 'digest', 'graph', 'inputs', 'grants', 'events', 'states',
               'status', 'callBudget', 'reference'}
_CHALLENGE = {'nonceHash', 'issuedAt', 'expiresAt', 'snapshotHash', 'markerHash'}
_DESCRIPTOR = {'intent', 'snapshotHash', 'markerHash', 'reviewHash'}


def _fresh(challenge, now):
    if type(challenge) is not dict or challenge.keys() != _CHALLENGE:
        return False
    start, end = challenge['issuedAt'], challenge['expiresAt']
    nonce = challenge['nonceHash']
    return (all(type(n) is int for n in (start, end, now))
            and 0 <= start <= now < end <= start + MAX_AGE
            and type(nonce) is str and re.fullmatch('[a-f0-9]{64}', nonce) is not None)


def _compound(run, marker):
    summary = recovery_preview.preview(run, marker)
    if (not summary['candidate'] or summary['holdBinding'] != 'unbound'
            or summary['uncertainFailures'] != 1 or run['status'] not in ('failed', 'paused')
            or not run.keys() <= _RUN_FIELDS or graph.digest(run['graph']) != run['digest']):
        return False
    if (run['events'][0].get('occurrence') != run['id']
            or any(type(e['time']) not in (int, float) or e['time'] < 0 for e in run['events'])):
        return False
    engine._binding(run)
    plan = engine._Plan(run['graph'])
    states = run['states']
    if states.keys() != plan.nodes.keys() or engine._status(run) != 'failed':
        return False
    models = {k for k, n in plan.nodes.items() if engine.uses_model(n)}
    call_limit.verify(run, models)
    key, = engine.replay_locks(run) & models
    state = states[key]
    if (state['status'] != 'failed' or state['error'] not in ('prior_attempt', 'trial_stopped')
            or 'token' in state or type(state['attempts']) is not int or type(state['retries']) is not int
            or any(s['status'] == 'running' for s in states.values())):
        return False
    # Scope this check to one unresolved attempt followed only by local refusals.
    events = [e for e in run['events'] if e['node'] == key]
    starts = [e for e in events if e['event'] == 'started']
    if not starts or len(starts) != state['attempts'] or starts[-1]['versions'] != state['versions']:
        return False
    chain = [e for e in events if e['event'] in ('started', 'interrupted', 'error', 'retry')]
    count = summary['guardRefusals']
    if not 1 <= count <= engine.MAX_RETRIES or len(chain) < 2 + 3 * count:
        return False
    first, uncertain, *tail = chain[-(2 + 3 * count):]
    if (first['event'] != 'started' or uncertain['event'] not in ('error', 'interrupted')
            or uncertain['status'] != 'uncertain' or not count <= state['retries'] <= engine.MAX_RETRIES
            or state['retries'] > sum(e['event'] == 'retry' for e in events)
            or type(first['versions']) is not dict
            or (uncertain['event'] == 'error' and type(uncertain['error']) is not str)):
        return False
    for i in range(0, len(tail), 3):
        retry, start, failed = tail[i:i + 3]
        if (retry['event'] != 'retry' or retry['actor'] != 'local operator'
                or retry['graph'] != run['digest'] or (i == 0 and not retry['note'].strip())
                or start['event'] != 'started' or start['versions'] != first['versions']
                or failed['event'] != 'error' or failed['status'] != 'failed'
                or failed['error'] not in ('trial_stopped', 'prior_attempt')
                or failed.get('provenance') is not None or failed.get('evidence')):
            return False
    return tail[-1]['error'] == state['error']


def check(run, marker, descriptor, *, selection, challenge, now):
    """Compare checked raw records with a trusted, time-limited review challenge.

    Selection, challenge and integer seconds come from the host, independently of
    the descriptor. True only means this exact unbound pair was named. It does
    not authenticate the owner, consume the challenge or associate the records.
    """
    try:
        if (type(run) is not dict or type(selection) is not str
                or not re.fullmatch('[a-f0-9]{32}', selection) or selection != run['id']
                or not _fresh(challenge, now) or type(descriptor) is not dict
                or descriptor.keys() != _DESCRIPTOR or descriptor['intent'] != INTENT):
            return False
        return (descriptor['snapshotHash'] == challenge['snapshotHash'] == graph.digest(run)
                and descriptor['markerHash'] == challenge['markerHash'] == graph.digest(marker)
                and descriptor['reviewHash'] == graph.digest(['recovery-review-v1', INTENT,
                                                               selection, challenge])
                and _compound(run, marker))
    except (AttributeError, IndexError, KeyError, OverflowError, RecursionError, TypeError, ValueError):
        return False
