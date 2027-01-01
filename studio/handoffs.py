"""Keep agent recommendations separate from the human decision and its draft."""
import time

import graph
import inspection
from proposals import Handoffs


def check(engine, args):
    """Compare with a verified snapshot. Only the normal decision flow can act."""
    run = engine.peek(args['id'])
    graph.require(not run.get('needsBaseline'), 'Reconcile this run in Studio first.')
    view = inspection.decision(run, args['node'], args['token'])
    graph.require(view['expiresAt'] is None or view['expiresAt'] > time.time(),
                  'The decision expired. Open the inbox in Studio.')
    allowed = {'reject', 'respond' if view['isForm'] else 'approve'}
    if view['canRevise']:
        allowed.add('revise')
    graph.require(args['command'] in allowed, 'Check the available choices for this decision.')


def request(studio, op, data):
    store = Handoffs(studio.home)
    if op == 'handoff-submit':
        fields = {'id', 'node', 'token', 'command', 'note'}
        graph.require(data.keys() == fields and all(type(v) is str for v in data.values()),
                      'Supply the decision ID, node, token, suggested command and note.')
        check(studio.engine, data)
        return store.submit('action', data)
    if op == 'handoff-list':
        graph.require(not data, 'List handoffs without arguments.')
        result = store.list()
        # Index entries describe stored advice. Only open verifies the current decision.
        for item in result['items']:
            item['status'] = 'unchecked'
        return result
    graph.require(op == 'handoff-open' and data.keys() == {'receipt'},
                  'Open a handoff with its receipt.')
    record = store.open(data['receipt'])
    try:
        check(studio.engine, record['arguments'])
    except (OSError, ValueError):
        record['status'] = 'unavailable'
    return record


def attach(home, data, view):
    """A damaged suggestion store must not block the operator."""
    try:
        items = Handoffs(home).matching(data['id'], data['node'], data['token'])
    except (OSError, ValueError):
        view['handoffWarning'] = True
    else:
        if items:
            view['handoffs'] = items
    return view
