"""Operator-selected upper bound on model steps admitted by the scheduler.

One durable reservation per attempt, even on a preflight failure. This local
count cannot determine billing, tokens or retries inside the provider.
"""
import re

import graph

MAX = 100000


def valid(n):
    return type(n) is int and 0 <= n <= MAX


def request(g, inputs, grants, step, initial=None, reference=None):
    parts = [g, inputs, sorted(grants), step]
    if initial is not None:
        graph.require(valid(initial), 'Use an integer attempt limit from 0 to 100000')
        parts.append(dict(callLimit=initial))
    if reference is not None:
        graph.require(type(reference) is str and re.fullmatch('[0-9a-f]{64}', reference),
                      'Invalid reference receipt')
        parts.append(dict(reference=reference))
    return graph.digest(parts)


def verify(run, models):
    """Reconstruct the cap and charges before advancing or replaying a run."""
    try:
        _verify(run, models)
    except (AttributeError, KeyError, TypeError, IndexError) as exc:
        raise ValueError('Incomplete model attempt ledger') from exc


def _verify(run, models):
    created = run['events'][0]
    reference = run.get('reference')
    if 'reference' in run:
        graph.require(reference is not None and run.get('protocol') in (3, 4),
                      'Invalid reference receipt')
    if run.get('protocol') != 4:
        graph.require(not {'callBudget', 'callHold'} & run.keys() and 'callLimit' not in created
                      and created.get('protocol') != 4, 'Unexpected model attempt limit')
        if run.get('protocol') == 3 and (reference is not None or 'request' in created):
            graph.require(created['request'] == request(run['graph'], run['inputs'], run['grants'],
                                                        created['step'], reference=reference),
                          'Changed run request')
        return
    maximum = initial = created['callLimit']
    graph.require(valid(initial) and created['protocol'] == 4 and created['event'] == 'created'
                  and created['request'] == request(run['graph'], run['inputs'], run['grants'],
                                                    created['step'], initial, reference),
                  'Changed model attempt limit or reference receipt')
    used, current = 0, None
    attempts = dict.fromkeys(models, 0)
    issued = set()
    for e in run['events']:
        name = e['event']
        if name == 'started' and e['node'] in models:
            used += 1
            attempts[e['node']] += 1
            graph.require(valid(e['attempt']) and e['attempt'] == attempts[e['node']],
                          'Invalid model attempt sequence')
            graph.require(used <= maximum and current is None, 'Model attempt over limit')
        elif name == 'limited':
            graph.require(current is None and used == maximum and e['node'] in models
                          and e['maximum'] == maximum and valid(e['maximum'])
                          and re.fullmatch('[0-9a-f]{64}', e['hold']) and e['hold'] not in issued,
                          'Invalid or repeated model hold')
            issued.add(e['hold'])
            current = (e['node'], e['hold'])
        elif name == 'extend':
            graph.require(current and current[1] == e['hold'] and not e['node']
                          and e['actor'] == 'local operator' and e['graph'] == run['digest']
                          and valid(e['previous']) and maximum == e['previous']
                          and valid(e['add']) and e['add'] > 0 and valid(e['maximum'])
                          and e['maximum'] == maximum + e['add'], 'Invalid model limit extension')
            maximum, current = e['maximum'], None
        elif name in ('approve','respond','revise','retry','cancel','reject'):
            current = None
    expected = dict(initial=initial, maximum=maximum, used=used)
    graph.require(graph.encode(run['callBudget']) == graph.encode(expected) and
                  all(valid(run['states'][k]['attempts']) and run['states'][k]['attempts'] == n
                      for k, n in attempts.items()), 'Model attempt count mismatch')
    if current:
        hold = run['callHold']
        graph.require(re.fullmatch('[0-9a-f]{32}', hold['token']) and
                      current == (hold['node'], graph.digest(hold['token'])), 'Stale model hold')
    else:
        graph.require('callHold' not in run and run['status'] != 'limited', 'Missing model hold')
