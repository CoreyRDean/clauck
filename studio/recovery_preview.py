"""Read-only projection of an operator-selected, already checked engine snapshot."""
import re

import engine


def _binding(marker):
    # Even a verified v1 marker has no occurrence or attempt binding.
    if (type(marker) is dict and marker.keys() == {'version', 'id', 'at', 'status'}
            and type(marker['version']) is int and marker['version'] == 1
            and type(marker['at']) is int and 0 < marker['at'] < 10**11
            and type(marker['id']) is str and re.fullmatch('[a-f0-9]{32}', marker['id'])
            and marker['status'] == 'pending'):
        return 'unbound'
    return 'unavailable'


def _counts(run):
    events = run['events']
    if type(events) is not list or not events or events[0]['event'] != 'created':
        raise ValueError
    plan = engine._Plan(run['graph'])
    engine.check_failure_events(run, plan)
    models = {key for key, node in plan.nodes.items() if engine.uses_model(node)}
    locked = engine.replay_locks(run) & models
    starts, active, unresolved, refusals = {}, set(), {}, {}
    for seq, event in enumerate(events, 1):
        key, kind = event['node'], event['event']
        if (type(event['seq']) is not int or event['seq'] != seq or type(kind) is not str
                or type(key) is not str or (key and key not in plan.nodes)):
            raise ValueError
        if key not in models:
            continue
        if kind == 'started':
            starts[key] = starts.get(key, 0) + 1
            if key in active or type(event['attempt']) is not int or event['attempt'] != starts[key]:
                raise ValueError
            active.add(key)
        elif kind in ('completed', 'assessed', 'waiting'):
            active.discard(key)
            unresolved.pop(key, None)
            refusals.pop(key, None)
        elif kind in ('error', 'interrupted'):
            # Legacy interruptions may omit the attempt number.
            if kind == 'error' or 'attempt' in event:
                if type(event['attempt']) is not int or event['attempt'] != starts[key]:
                    raise ValueError
            active.remove(key)
            if event.get('status') == 'uncertain':
                unresolved[key] = unresolved.get(key, 0) + 1
            elif (kind == 'error' and key in unresolved and event.get('status') == 'failed'
                  and event.get('error') in ('prior_attempt', 'trial_stopped')):
                refusals[key] = refusals.get(key, 0) + 1
    return dict(candidate=bool(locked), reason='candidate' if locked else 'no_candidate',
                revision=len(events), attempts=sum(starts.values()),
                uncertainFailures=sum(unresolved[k] for k in locked),
                guardRefusals=sum(refusals[k] for k in locked))


def preview(run, hold=None):
    """Count local model starts and unresolved compound failures, never provider sends.

    Supply a checked raw run and optionally a checked pending marker. No marker
    identifies a run by time. Neither a missing marker nor a refusal resolves history.
    """
    try:
        summary = _counts(run)
    except (AttributeError, IndexError, KeyError, RecursionError, TypeError, ValueError, OverflowError):
        summary = dict(candidate=False, reason='invalid_record', revision=None, attempts=None,
                       uncertainFailures=None, guardRefusals=None)
    return dict(summary, disposition='unknown', holdBinding=_binding(hold))
