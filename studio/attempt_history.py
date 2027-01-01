"""Local attempt history. Checking current instruction files is a separate request."""
from collections import Counter

import audit
import engine
import graph
import inspection


def request(studio, data, *, guidance=False):
    graph.shape(data, 'id seq digest node' if guidance else 'id seq digest', 'Model attempts')
    run = studio.engine.peek(data['id'])
    graph.require('inference' in run['grants'] and not run.get('needsBaseline')
                  and data['digest'] == run['digest'] and type(data['seq']) is int
                  and data['seq'] == run['events'][-1]['seq'],
                  'The run changed. Refresh the run and open Model attempts again.')
    if guidance:
        return _guidance(studio.home, run, data['node'])
    try:
        return describe(run)
    except (KeyError, TypeError, AttributeError, IndexError, ValueError):
        raise ValueError('Studio could not match these attempts to their records. Inspect the run log.') from None


def _guidance(home, run, key):
    # Resolve pins only from the recorded graph. This check neither issues a
    # review ticket nor returns the file contents, names or current digests.
    import agent_catalog
    plan = engine._Plan.for_run(run)
    graph.require(type(key) is str and key in plan.nodes and plan.nodes[key]['kind'] == 'agent'
                  and run['states'][key]['attempts'] > 0, 'Choose a recorded Agent attempt.')
    pins = plan.nodes[key]['config'].get('access', {}).get('instructions')
    graph.require(pins, 'This Agent has no selected instructions.')
    matches = []
    for pin in pins:
        try:
            agent_catalog.preview(home, pin['id'], pin['digest'])
        except ValueError:
            matches.append(False)
        else:
            matches.append(True)
    return dict(node=key, seq=run['events'][-1]['seq'], matches=matches)


def _replies(row, event):
    calls = row['calls']
    for call in event.get('sourceCalls', []):
        name = call['tool']
        calls[name] += 1
        if call['failed']:
            calls['failed'] += 1
        elif name == 'read_source' and any(r['end'] > r['start'] for r in call['results']):
            calls['originals'] += 1
    if event['event'] == 'work-tool':
        record = event['record']
        name = record['tool']
        if name == 'open_task':
            row['closedWeb'] = True
            return  # Private assignment delivery is not a search.
        calls[name] += 1
        if record['ok'] and record['bytes'] > 0:
            if name == 'search_web':
                calls['searches'] += 1
            elif name == 'read_file':
                calls['files'] += 1
        else:
            calls['failed'] += 1
            if record.get('search') in ('blocked', 'unconfirmed'):
                calls[record['search']] += 1


def _response(row, raw, config):
    row['received'] = True
    info = raw.get('provenance', {})
    row['simulated'] = bool(info.get('synthetic') or info.get('simulated'))
    access = config.get('access')
    if access is None:
        return
    graph.require(raw['role'] == 'agent' and raw['configuration'] == graph.digest(config)
                  and audit.digest(raw.get('accessBinding')) and audit.digest(raw.get('request')),
                  'Unmatched Agent selection.')
    row['selectionRecorded'] = True
    # Only return indexes into the pinned selection. Never send receipt IDs,
    # arguments, tool output, or an untrusted name taken from a receipt.
    if access.get('mcp'):
        indexes = [(server['server'], t['name']) for server in access['mcp'] for t in server['tools']]
        counts = Counter((c['server'], c['name']) for c in raw['mcpCalls'])
        row['returns'] = [counts[name] for name in indexes]


def describe(run):
    plan = engine._Plan.for_run(run)
    models = {k: n for k, n in plan.nodes.items() if engine.uses_model(n)}
    # Check tool bindings even on unfinished runs. Checking the complete
    # instruction bindings needs the replayable history of a completed run.
    audit.reference_trace(run, plan)
    checked = False
    if run['status'] == 'completed' and graph.has_access(run['graph']) and run.get('protocol') in (2, 3, 4):
        audit.trace(run, plan)
        checked = True
    events = run['events']
    log = inspection.timeline(events, local_tools=True)
    rows, last, next_kind, follow = [], {}, {}, {}
    totals = Counter()
    for raw, event in zip(events, log):
        key, op = event['node'], event['event']
        if op == 'revise':
            next_kind[plan.targets.get(key)] = 'revision'
        if key not in models:
            continue
        role = models[key]['kind']
        if op == 'invalidated':
            follow.pop(key, None)
            next_kind.pop(key, None)
        elif op in ('retry', 'retry-once'):
            next_kind[key] = 'retry'
        elif op == 'recheck':
            follow[key] = set(event['checks'])
        elif op == 'started':
            totals[key] += 1
            graph.require(event['attempt'] == totals[key], 'Unmatched attempt.')
            criterion = event.get('criterion')
            check = criterion + 1 if criterion is not None else None
            kind = next_kind.pop(key, None)
            if role == 'review':
                kind = kind or ('recheck' if check in follow.get(key, ()) else 'check')
            elif raw.get('correctionMethod'):
                kind = kind or 'comparison'
            row = dict(node=key, attempt=event['attempt'], start=event['seq'], role=role,
                       kind=kind or ('first' if totals[key] == 1 else 'repeat'),
                       outcome='started', calls=Counter(), received=False)
            if check is not None:
                row['check'] = check
            if raw.get('referenceMode') == engine.REFERENCE_MODE:
                row['reader'] = True
            for field in ('webEnabled', 'folderEnabled', 'agentSearchLimit', 'publicSearchCount'):
                if field in event:
                    row[field] = event[field]
            last[key] = row
            rows.append(row)
        if op not in ('work-tool', 'reference', 'inference', 'assessed', 'error', 'interrupted'):
            continue
        row = last.get(key)
        # A reserved step stopped before entry need not have a start.
        if not row and op == 'interrupted' and event.get('attempt') is None:
            continue
        graph.require(row and event.get('attempt', row['attempt']) == row['attempt']
                      and not (event.get('sourceUnavailable') or event.get('workUnavailable')),
                      'Incomplete tool records.')
        _replies(row, event)
        if op == 'inference':
            graph.require(not row['received'], 'Duplicate model reply.')
            _response(row, raw, models[key]['config'])
            row['outcome'] = 'reply'
        elif op == 'assessed':
            row['outcome'] = 'passed' if event['passed'] else 'failed'
            follow.get(key, set()).discard(row['check'])
        elif op in ('error', 'interrupted'):
            row['outcome'] = 'uncertain' if raw.get('status') == 'uncertain' else 'stopped'
            if str(raw.get('error', '')).startswith('Studio could not verify the Agent resources'):
                row['outcome'] = 'resources'
            info = raw.get('provenance') or {}
            row['simulated'] = bool(info.get('synthetic') or info.get('simulated'))

    graph.require(run.get('callBudget', {}).get('used', len(rows)) == len(rows)
                  and all(run['states'][k]['attempts'] == totals[k] for k in models),
                  'Model counts changed.')
    tools = Counter()
    for row in rows:
        tools.update(row['calls'])
        tools['returns'] += sum(row.get('returns', ()))
    return dict(id=run['id'], digest=run['digest'], seq=events[-1]['seq'], checked=checked,
                used=len(rows), roles=Counter(r['role'] for r in rows), kinds=Counter(r['kind'] for r in rows),
                received=sum(r['received'] for r in rows), simulated=sum(bool(r.get('simulated')) for r in rows),
                tools=tools, attempts=rows)
