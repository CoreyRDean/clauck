"""Check local journal consistency without dispatching any work.

This cross-checks redundant facts in trusted local records. It does not
authenticate a human or provider or detect a wholesale journal rewrite.
"""
from collections import defaultdict, deque
import re

import engine
import evidence_scope
import graph
import call_limit
import review_rounds
import review_links


def check(condition, message):
    if not condition:
        raise ValueError('Journal mismatch. ' + message)


def digest(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value)


def reference_evidence(records, work=None):
    """Check one reader's receipts without opening the original sources."""

    check(type(records) is list and len(records) <= (work['calls'] if work else 12), 'Invalid source call count')
    remaining = work['kib'] * 1024 if work else 32768
    sizes, spans = {}, {}
    for index, record in enumerate(records):
        check(type(record) is dict, 'Invalid source record')
        tool, count = record.get('tool'), record.get('bytes')
        check(tool in ('list_sources', 'read_source', 'search_sources', 'unknown')
              and type(count) is int and 0 <= count <= remaining and remaining,
              'Invalid source tool or byte count')
        if count == 0:
            check(record.keys() == {'tool', 'bytes', 'error'} and record['error'] == 'Budget exhausted.'
                  and index == len(records) - 1 and remaining < len(b'{"error": "Source request rejected."}'),
                  'Invalid source budget stop')
            continue
        remaining -= count
        fields = {'tool', 'bytes', 'sha256'}
        check(digest(record.get('sha256')), 'Invalid source response digest')
        if 'error' in record:
            error = record['error']
            check(record.keys() == fields | {'error'} and
                  (error == 'Source request rejected.' or
                   error == 'Use a smaller limit.' and tool != 'unknown'), 'Invalid source error')
            reply = ('{"error": "' + error + '"}').encode()
            check(count == len(reply) and record['sha256'] == graph._digest_bytes(reply),
                  'Changed source error')
            continue
        rows = record.get('results')
        if tool == 'search_sources':
            fields.add('query_sha256')
            check(digest(record.get('query_sha256')), 'Invalid source query digest')
        check(tool != 'unknown' and record.keys() == fields | {'results'} and
              type(rows) is list and len(rows) <= 16 and (tool != 'read_source' or len(rows) == 1),
              'Invalid source results')
        seen = set()
        minimum = 0
        for row in rows:
            key = row.get('id') if type(row) is dict else None
            check(type(key) is str and re.fullmatch(r'S[1-8]/[^\\:\x00-\x1f\x7f]+', key)
                  and all(part not in ('', '.', '..') for part in key.split('/')) and key not in seen,
                  'Invalid or duplicate source ID')
            seen.add(key)
            minimum += len(key.encode())
            if tool == 'list_sources':
                size = row.get('bytes')
                check(row.keys() == {'id', 'bytes'} and type(size) is int and
                      0 <= size <= 16 * 1024**2 and sizes.setdefault(key, size) == size,
                      'Invalid source size')
                continue
            start, end = row.get('start'), row.get('end')
            limit = 512 if tool == 'search_sources' else 8192
            check(row.keys() == {'id', 'start', 'end', 'sha256'} and digest(row['sha256'])
                  and type(start) is int and type(end) is int and 0 <= start <= end <= 16 * 1024**2
                  and end - start <= limit and spans.setdefault((key, start, end), row['sha256']) == row['sha256'],
                  'Invalid source span')
            minimum += end - start
        check(minimum <= count, 'Source results exceed response size')
    for key, start, end in spans:
        check(key not in sizes or end <= sizes[key] and (start < end or end == sizes[key]),
              'Source span exceeds listed size')


def reference_trace(run, plan):
    """Check prepared source replies, including those in unfinished journals."""
    active, work = {}, {}
    agents = engine.work_agents(plan)
    stopped = False
    for e in run['events']:
        name, key = e['event'], e['node']
        eligible = key in plan.nodes and engine.uses_references(run, plan, key)
        if name in ('cancel', 'reject'):
            stopped = True
        count = engine.search_count(e)
        if 'workTools' in e or 'workBinding' in e and name != 'work-tool':
            check(name == 'started' and key in agents and key not in work and not stopped,
                  'Unbound Agent permissions')
            policy = engine.work_policy(e['workTools'], attempt=True)
            check((engine.work_names(policy) or eligible)
                  and e.get('workBinding') == engine.work_binding(run, key, e['attempt'], policy, 0, None),
                  'Changed Agent permissions')
            check('research' not in policy or count is not None, 'Missing Agent search approval')
            work[key] = [policy, e['attempt'], 0, 0, 0, count, False, 0]
        current = work.get(key)
        policy = current[0] if current else None
        if name == 'work-tool':
            check(current is not None and not stopped and set(e) ==
                  {'seq','event','time','node','record','ordinal','attempt','workBinding'},
                  'Unbound Agent tool')
            record = e['record']
            fields = {'tool','ok','arguments','response','bytes'}
            check(type(record) is dict and fields <= record.keys(), 'Invalid tool record')
            if 'research' in policy:
                if record['tool'] == 'open_task':
                    check(not current[6] and record['ok'] and record['arguments'] == graph.digest({})
                          and type(record['bytes']) is int and 0 < record['bytes'] <= 3 * graph.LIMIT,
                          'Invalid private task handoff')
                    current[6] = True
                elif record['tool'] == 'search_web':
                    current[7] += 1
                    fields.add('search')
                    if record['ok']:
                        fields.add('publicQuery')
                        check(record['bytes'] and engine.public_reply(record), 'Incorrect public query')
                    else:
                        check(record.get('search') in ('blocked', 'unconfirmed'), 'Invalid search outcome')
                    if record['search'] != 'blocked':
                        check(not current[6] and current[7] <= policy['research']['limit'],
                              'Search outside the public phase')
                else:
                    check(current[6], 'Private tool before the search ended')
            check(set(record) == fields and record['tool'] in engine.work_names(policy)
                  and type(record['ok']) is bool
                  and (record['tool'] != 'search_web' or not record['ok'] or current[5] != 0
                       or 'research' in policy)
                  and digest(record['arguments']) and digest(record['response'])
                  and type(record['bytes']) is int and record['bytes'] >= 0
                  and type(e['attempt']) is int and e['attempt'] == current[1]
                  and type(e['ordinal']) is int and e['ordinal'] == current[2] + 1
                  and e['workBinding'] == engine.work_binding(run, key, current[1], policy, e['ordinal'], record),
                  'Incorrect Agent tool receipt')
            current[2] += 1
        if current and name in ('work-tool', 'reference'):
            current[3] += 1
            if name != 'work-tool' or e['record']['tool'] != 'open_task':
                current[4] += e['record']['bytes']
            check(current[3] <= policy['calls'] and current[4] <= policy['kib'] * 1024,
                  'Exceeded Agent tool budget')
        if current and 'research' in policy and name in ('reference','inference'):
            check(current[6], 'Missing private assignment')
        if current and name in ('inference','error','interrupted'):
            work.pop(key)
        if 'referenceMode' in e:
            check(eligible and name == 'started' and e['referenceMode'] == engine.REFERENCE_MODE,
                  'Unexpected source checkpoint mode')
        if eligible and name == 'started':
            check(key not in active and not stopped, 'Duplicate or cancelled source attempt')
            active[key] = (e['attempt'], e.get('referenceMode'), [])
        if name == 'reference':
            check(not stopped and key in active and e.keys() == {
                'seq', 'time', 'node', 'event', 'attempt', 'ordinal', 'record', 'evidenceDigest'},
                'Unbound source checkpoint')
            attempt, mode, prefix = active[key]
            check(mode and type(e['attempt']) is int and e['attempt'] == attempt
                  and type(e['ordinal']) is int and e['ordinal'] == len(prefix) + 1,
                  'Source checkpoint out of order')
            prefix.append(e['record'])
            reference_evidence(prefix, policy)
            if 'access' in plan.nodes[key]['config']:
                check(e['record']['tool'] in plan.nodes[key]['config']['access']['tools'],
                      'Unselected reference tool')
            check(engine.reference_record(run, key, attempt, prefix, mode)['evidenceDigest'] ==
                  e['evidenceDigest'], 'Changed source checkpoint')
            continue
        referenced = eligible and name in ('inference', 'error', 'interrupted')
        if referenced:
            check(key in active, 'Unbound source result')
            attempt, mode, prefix = active.pop(key)
            # A legacy interrupted attempt did not record its reader state.
            referenced = name != 'interrupted' or mode is not None
        if referenced:
            records = e['evidence']
            reference_evidence(records, policy)
            if 'access' in plan.nodes[key]['config']:
                check(mode == engine.REFERENCE_MODE and all(
                    record['tool'] in plan.nodes[key]['config']['access']['tools'] for record in records),
                    'Unselected reference tool')
            check(type(e['attempt']) is int and e['attempt'] == attempt
                  and (mode is None or records == prefix)
                  and engine.reference_record(run, key, attempt, records, mode)['evidenceDigest']
                  == e['evidenceDigest'], 'Changed source evidence')
        else:
            check('evidence' not in e and 'evidenceDigest' not in e, 'Unexpected source evidence')
        if name in ('inference', 'error') and e.get('provenance') is not None:
            mcp = bool(plan.nodes[key]['config'].get('access', {}).get('mcp'))
            if current:
                check(e['attempt'] == current[1] and
                      (not current[3] or e['provenance'].get('attempted') is not False), 'Invalid tool attempt')
            check(e['provenance'].get('tools', False) is (referenced or mcp or current is not None)
                  and e['provenance'].get('mcpTools', False) is mcp, 'Incorrect reference access')
            if mcp and name == 'inference':
                allowed = {(s['server'], t['name']) for s in plan.nodes[key]['config']['access']['mcp']
                           for t in s['tools']}
                receipts = set()
                calls = e.get('mcpCalls')
                check(type(calls) is list and e.get('mcpBinding') == graph.digest([
                    run['id'], key, e['attempt'], e['accessBinding'], calls]) and
                    'usageCredits' not in run['grants'], 'Incorrect MCP evidence')
                for call in calls:
                    check(type(call) is dict and set(call) == {'server','name','receipt','arguments','result'}
                          and (call['server'], call['name']) in allowed and digest(call['arguments'])
                          and digest(call['result']) and re.fullmatch('[0-9a-f]{64}-[0-9a-f]{64}',call['receipt'])
                          and call['receipt'] not in receipts, 'Invalid MCP receipt')
                    receipts.add(call['receipt'])
            else:
                check('mcpCalls' not in e and 'mcpBinding' not in e, 'Unexpected MCP evidence')
            if referenced and records:
                check(e['provenance'].get('attempted') is not False, 'Source calls without an attempt')


def permission(metadata, grants):
    check(type(metadata) is dict and engine._provenance(metadata) == metadata, 'Invalid inference metadata')
    check(not metadata.get('creditsAllowed') or 'usageCredits' in grants, 'Unapproved credit use')


def receipt(event, response, node, request, seen, strict, *, rejected=None, work=False):
    p = event['provenance']
    if strict or 'response' in event:
        check(event['role'] == node['kind'] and event['configuration'] == graph.digest(node['config'])
              and event['response'] == (graph.digest(response) if rejected is None else rejected)
              and re.fullmatch('[0-9a-f]{64}', event['request']), 'Wrong inference result or configuration')
        if strict:
            access = node['config'].get('access')
            if access is not None:
                check(event.get('accessBinding') == engine.access_binding(request, event['request'], access),
                      'Wrong Agent request or access selection')
            else:
                check('accessBinding' not in event and event['request'] == request, 'Wrong prompt or schema')
    allow_credits = p.get('creditsAllowed', False)
    if p.get('adapter') == 'codex':
        check(p.get('outcome') == 'completed' and p.get('includedCheck') is (not allow_credits) and
              p.get('tools') is ('evidence' in event or p.get('mcpTools', False) or work) and p.get('ephemeral') is True and
              p.get('structured') is True and p.get('auth') == 'chatgpt',
              'Incomplete Codex receipt')
        if strict:
            check('callDigest' in p and 'outputDigest' in p, 'Missing Codex identifiers')
    if 'callDigest' in p:
        check(p['callDigest'] not in seen, 'Duplicate inference receipt')
        seen.add(p['callDigest'])


def trace(run, plan, *, require_allowance=False, workspace_reserve=None):
    """Check the order and bindings of every completed or superseded attempt."""
    try:
        engine.check_replacements(run)
        _trace(run, plan)
        engine.check_allowance_events(run, required=require_allowance or workspace_reserve is not None)
        if workspace_reserve is not None:
            # An included receipt can also come from a trial or an unselected
            # adapter. Only accept explicit workspace policy for this review.
            check(type(workspace_reserve) is int and 0 <= workspace_reserve <= 99,
                  'Invalid expected reserve')
            for event in run['events']:
                if event['event'] == 'inference':
                    info = event['provenance']
                    check(info.get('guardedTrial') is False and info.get('creditsAllowed') is False
                          and info.get('available') is True and info['reservePercent'] == workspace_reserve
                          and not any(k in run or k in event for k in ('mock', 'synthetic', 'simulated')),
                          'Missing or inconsistent workspace allowance policy')
    except (IndexError, KeyError, TypeError, AttributeError, StopIteration) as exc:
        raise ValueError('Malformed journal evidence') from exc


def _trace(run, plan):
    events = run['events']
    check(len(graph.encode(run['inputs'])) <= graph.LIMIT, 'Inputs exceed 2 MB')
    roots = graph.input_nodes(run['graph'])
    check(type(run['inputs']) is dict and run['inputs'].keys() == roots.keys(), 'Incorrect input names')
    for key, node in roots.items():
        graph.require_input(node, run['inputs'][key])
    expected = graph.effects(run['graph'])
    if 'inference' in expected and 'usageCredits' in run['grants']:
        expected.append('usageCredits')
    check(run['grants'] == expected, 'Grant mismatch')
    strict = run.get('protocol') in (2, 3, 4)
    check(type(run.get('protocol', 1)) is int and run.get('protocol', 1) in (1, 2, 3, 4) and re.fullmatch('[0-9a-f]{32}', run['id']),
          'Unknown journal version or occurrence')
    if run.get('protocol', 1) < 3:
        check(not call_limit.has_api(run['graph']), 'API calls require a bound request.')
    if plan.scoped:
        import plan_inspection
        check(strict and ('reference' in run or not plan_inspection.requires_originals(plan, run['inputs'])),
              'Invalid Agent access')
    call_limit.verify(run, {k for k,n in plan.nodes.items() if engine.uses_model(n)})
    created = events[0]
    check(created['event'] == 'created' and created['digest'] == run['digest']
          and not created['node'] and created.get('protocol') == run.get('protocol'), 'Wrong creation')
    if strict:
        check(created['occurrence'] == run['id'], 'Wrong occurrence')
    if strict or 'request' in created:
        check(type(created['step']) is bool and created['request'] == call_limit.request(
            run['graph'], run['inputs'], run['grants'], created['step'], created.get('callLimit'), run.get('reference'),
            created.get('initialEvidence')),
              'Wrong run request')
    if 'reference' in run:
        check('inference' in expected, 'Reference without inference')
    engine.check_failure_events(run, plan)
    reference_trace(run, plan)
    evidence_scope.verify(run, plan)
    # An invalidation holds the previous state, including its exact output. The
    # last state of each node resides in the current snapshot.
    prepared = {}
    phases = defaultdict(deque)
    for e in events:
        if e['event'] == 'invalidated':
            phases[e['node']].append(e['previous'])
    for key, state in run['states'].items():
        phases[key].append(state)
    shadow = {key: engine._ready() for key in plan.nodes}
    attempts, retries, revisions = defaultdict(int), defaultdict(int), defaultdict(int)
    running, inferred, waiting, done, reports = {}, {}, {}, {}, {}
    assessed = defaultdict(list)
    followups = {}
    used = set()
    invalidated, candidates, reviews_started = {}, {}, set()
    revision_targets = set()
    measured = {}
    paused = False
    reserved = set()
    # Generated branches do not exist before the operator approves them.
    # A generated Halt changes the reservation rule from that event onward.
    # Corrections made before generation only invalidate the nodes that
    # already existed. Restore each branch at its recorded approval.
    historical = engine._Plan(run['graph']) if plan.dynamic else plan
    approved_plans = set()
    retry_history = engine._RetryHistory()
    for index, e in enumerate(events, 1):
        name, key = e['event'], e['node']
        if index > 1:
            retry_history.observe(events[index - 2])
        check(type(e['seq']) is int and e['seq'] == index and
              type(e['time']) in (int, float), 'Sequence or timestamp')
        if name in ('reference', 'work-tool'):
            if name == 'work-tool' and e['record']['tool'] == 'open_task' and strict:
                check(prepared.pop((key, e['attempt']), None) == (e['record']['bytes'], e['record']['response']),
                      'Changed private assignment')
            continue  # Other fields checked by reference_trace, including interrupted attempts.
        if index == 1:
            continue
        if name in ('approve', 'respond', 'revise', 'amend', 'retry', 'retry-once', 'refresh', 'pause', 'resume'):
            check(e['graph'] == run['digest'] and e['actor'] == 'local operator'
                  and type(e['note']) is str, 'Decision scope or actor')
        if name == 'extend':
            check(run.get('protocol') == 4 and not paused and type(e['note']) is str,
                  'Unexpected extension')
            continue
        if name in ('settled', 'recovered', 'pause', 'resume'):
            check(not key, 'Unexpected node on run event')
            if name == 'recovered':
                check(not paused and e['status'] != 'paused', 'Recovery cannot grant a pause')
            if name == 'pause':
                check(e['status'] == 'paused', 'Missing pause')
            if name == 'resume':
                check(paused and e['status'] != 'paused', 'Resume without pause')
            paused = e['status'] == 'paused'
            continue
        check(key in plan.nodes, 'Unknown node')
        node, snapshot = plan.nodes[key], phases[key][0]
        kind = node['kind']
        manual = kind == 'program' or graph.live_api(node)
        if 'reviewException' in snapshot:
            check(kind == 'review' and snapshot['status'] == 'completed', 'Unexpected review exception')
        if strict and name in ('waiting', 'refresh'):
            lifetime = node['config'].get('expiresAfter')
            deadline = e.get('expiresAt')
            # The engine samples the clock for the deadline before logging the event.
            check(deadline is None if lifetime is None else
                  type(deadline) in (int, float) and deadline <= e['time'] + lifetime,
                  'Decision deadline does not match the gate')
        if name == 'limited':
            check(run.get('protocol') == 4 and not paused and not running and
                  shadow[key]['status'] == 'ready' and plan.inputs(shadow,key),
                  'Unexpected model limit hold')
        elif name == 'recheck':
            check(strict and kind == 'review' and shadow[key].get('denied')
                  and shadow[key]['status'] == 'failed' and key not in followups
                  and not running and not inferred and not invalidated and not reserved
                  and e['actor'] == 'local operator' and e['graph'] == run['digest']
                  and not any(s['status'] == 'uncertain' for s in shadow.values()),
                  'Invalid review follow-up')
            active = plan.inputs(shadow, key)
            check(active and active[1] == shadow[key]['versions']
                  and engine.reviewed(active[1]) == e['version'] == snapshot['target_version'],
                  'Changed review inputs')
            decision = e['decision']
            expected = review_rounds.begin(run, key, index, e['version'], active[1],
                                           assessed[key], decision['note'], decision['localCheck'])
            check(graph.encode(decision) == graph.encode(expected), 'Changed review selection or evidence')
            followups[key] = expected
            shadow[key] = dict(status='ready', versions=active[1])
        elif name == 'invalidated':
            check(snapshot.get('recheck') == followups.pop(key, None), 'Incomplete follow-up history')
            check(key not in running and key not in invalidated and
                  all(type(snapshot[f]) is int for f in ('attempts', 'retries', 'revisions')) and
                  snapshot['attempts'] == attempts[key] and
                  snapshot['retries'] == retries[key] and snapshot['revisions'] == revisions[key] and
                  snapshot.get('report', {}).get('digest') == reports.get(key) and
                  snapshot.get('reviews', []) == assessed[key] and
                  snapshot['status'] == shadow[key]['status'], 'Invalid superseded state')
            if strict and key in waiting:
                check(snapshot.get('expiresAt') == waiting[key], 'Changed waiting deadline')
            revision_targets.add(e['target'])
            invalidated[key] = phases[key].popleft()
            measured.pop(key, None)
            shadow[key] = engine._ready()
            assessed[key] = []
            waiting.pop(key, None)
            candidates.pop(key, None)
            reviews_started.discard(key)
            reports.pop(key, None)
            done.pop(key, None)
        elif name == evidence_scope.VISIT:
            check(key in historical.nodes and kind == 'agent', 'Unknown investigation step')
        elif name == evidence_scope.EVENT:
            scope = historical.affected(key)
            check(kind == 'agent' and key in historical.nodes and not scope.intersection(running)
                  and not scope.intersection(reserved), 'Evidence changed during an attempt')
            if e['invalidates']:
                check(revision_targets == {key} and invalidated.keys() == scope and
                      not any(s['status'] in ('running', 'uncertain') for s in invalidated.values()),
                      'Incomplete evidence correction')
                for affected, prior in invalidated.items():
                    pending = prior.get('feedback') and prior['status'] in ('failed', 'ready')
                    following = phases[affected][0]
                    check(following.get('feedback') == (prior.get('feedback') if pending else None) and
                          following.get('reviewContext') == (prior.get('reviewContext') if pending else None),
                          'Source correction changed outstanding revision instructions')
                    if pending and 'reviewContext' in prior:
                        measured[affected] = prior['reviewContext']
                revision_targets.clear()
                invalidated.clear()
            else:
                check(not invalidated and shadow[key]['status'] == 'ready',
                      'Changed evidence needs a new decision')
        elif name == 'amend':
            check(revision_targets == {key} and invalidated.keys() == historical.affected(key)
                  and not running and not any(s['status'] in ('running', 'uncertain', 'waiting')
                                              for s in invalidated.values()),
                  'Incomplete correction')
            prior = invalidated[key]
            check(not evidence_scope.citations(dict(events=events[:index]), key, snapshot['output']),
                  'Missing evidence citation in operator correction')
            corrected = engine.corrected(run['id'], key, node, prior, snapshot['output'],
                                         snapshot.get('reviewContext', ''))
            check(prior['version'] == e['previousVersion'] and snapshot['version'] == e['version']
                  and graph.digest(snapshot) == e['correction'] == graph.digest(corrected)
                  and ('reviewContext' not in snapshot or 'reference' in run and kind == 'agent'),
                  'Operator correction changed')
            shadow[key] = snapshot
            done[key] = snapshot['version']
            revision_targets.clear()
            invalidated.clear()
        elif name == 'reconcile':
            import review_recheck
            prior = dict(run, states=dict(shadow, **invalidated), events=events[:index-1-len(invalidated)])
            offer = review_recheck.offer(prior, historical, key)
            check(strict and kind == 'check' and not running and not inferred and not reserved
                  and offer and invalidated.keys() == set(offer['decision']['scope'])
                  and revision_targets == {offer['decision']['audit']}
                  and e['actor'] == 'local operator' and e['graph'] == run['digest']
                  and e['version'] == offer['decision']['draft']
                  and graph.encode(e['decision']) == graph.encode(offer['decision']),
                  'Changed comparison or correction record')
            revision_targets.clear()
            invalidated.clear()
        elif name == 'revise':
            target = plan.targets[key]
            check(revision_targets == {target}, 'Revision target changed')
            revision_targets.clear()
            check(invalidated.keys() == historical.affected(target) and
                  invalidated[key]['status'] in ('waiting', 'failed') and
                  invalidated[target]['status'] == 'completed', 'Incomplete revision')
            expires = invalidated[key].get('expiresAt')
            check(not strict or expires is None or e['time'] < expires, 'Revision at or after deadline')
            revisions[target] += 1
            future = phases[target][0]
            feedback = future['feedback'][-1]
            if 'extraRevision' in e:
                check('repair' not in e and 'repair' not in feedback and 'reviewContext' not in future
                      and revisions[target] > engine.MAX_REVISIONS and e['note'].strip()
                      and kind == 'human' and invalidated[key]['status'] == 'waiting'
                      and e['extraRevision'] == engine.revision_offer(
                          run, key, invalidated[key], target, invalidated[target]),
                      'Extra revision confirmation changed')
            elif 'repair' in e:
                repair = feedback['repair']
                extra = revisions[target] > engine.MAX_REVISIONS
                check(plan.nodes[target]['kind'] == 'agent' and invalidated[key].get('denied')
                      and invalidated[key]['status'] == 'failed' and not running
                      and not any(s['status'] in ('uncertain', 'waiting') for s in invalidated.values())
                      and (repair.keys() == {'version', 'extra', 'localCheck'} or (
                          repair.keys() == {'version', 'extra', 'localCheck', 'draftReader'}
                          and repair['draftReader'] is not None and repair['draftReader'] == review_links.option(
                              dict(run, states=dict(shadow, **invalidated), events=events[:index-1-len(invalidated)]),
                              historical, key, target)))
                      and repair['version'] == invalidated[target]['version']
                      and e['repair'] == graph.digest(repair) and e['extra'] is extra and repair['extra'] is extra
                      and type(repair['localCheck']) is str and len(repair['localCheck'].encode()) <= 12000
                      and (not repair['localCheck'] or 'reference' in run)
                      and future.get('reviewContext', '') == repair['localCheck']
                      and graph.digest(future['feedback'][:-1]) == graph.digest(invalidated[target].get('feedback', [])),
                      'One-time revision changed')
                if repair['localCheck']:
                    measured[target] = repair['localCheck']
            else:
                check(revisions[target] <= engine.MAX_REVISIONS and 'repair' not in feedback
                      and 'reviewContext' not in future, 'Revision budget exceeded')
            check(feedback['note'] == e['note'] and feedback['node'] == key and
                  feedback['previous'] == invalidated[target]['output'] and
                  feedback['version'] == invalidated[target]['version'] and
                  feedback['findings'] == [r for r in invalidated[key].get('reviews', []) if not r['pass']],
                  'Revision feedback changed')
            invalidated.clear()
        elif name == 'reserved':
            active = plan.inputs(shadow, key)
            check(historical.halts and not paused and not manual and kind != 'halt' and key not in reserved
                  and shadow[key]['status'] == 'ready' and active and e['versions'] == active[1],
                  'Invalid or duplicate worker reservation')
            reserved.add(key)
        elif name == 'released':
            check(key in reserved, 'Unknown worker reservation')
            reserved.remove(key)
        elif name == 'started':
            if historical.halts and not manual:
                check(key in reserved, 'No worker reservation')
                reserved.remove(key)
            if manual:
                check(not paused and not running and shadow[key]['status'] == 'waiting' and key in waiting
                      and e['actor'] == 'local operator' and type(e['expected']) is int
                      and e['expected'] == index - 1
                      and e['approval'] == graph.digest([candidates[key], index - 1]),
                      'Missing or changed local approval')
                waiting.pop(key)
                candidates.pop(key)
                shadow[key]['status'] = 'ready'
            else:
                check('approval' not in e, 'Unexpected local approval')
            check(not paused and shadow[key]['status'] == 'ready' and not invalidated, 'Attempt out of order')
            if created.get('initialEvidence') and kind == 'agent' and not attempts[key]:
                import initial_evidence
                initial = initial_evidence.for_author(created['initialEvidence'], plan, key, shadow, e['versions'])
                if initial:
                    measured[key] = initial
            check('editedByOperator' not in snapshot and
                  ('reviewContext' in snapshot) == (key in measured) and
                  snapshot.get('reviewContext') == measured.get(key),
                  'Unrecorded operator edit or local source receipt')
            active = plan.inputs(shadow, key)
            if kind=='review':
                check(snapshot.get('report', {}).get('digest') == reports.get(key),
                      'Missing external evidence at review')
                reviews_started.add(key)
            if 'dynamicMethod' in e:
                import dynamic_cycle
                check(kind == 'dynamic' and engine.uses_model(node) and e['dynamicMethod'] == dynamic_cycle.METHOD,
                      'Unknown generator method')
            if 'inputMethod' in e:
                check(kind in ('agent', 'review') and e['inputMethod'] == engine.INPUT_METHOD
                      and engine.input_guide(run, plan, key), 'Unknown input method')
            if 'reviewMethod' in e:
                check(kind == 'review' and e['reviewMethod'] == review_rounds.METHOD,
                      'Unknown review method')
            check(key not in followups or 'reviewMethod' in e, 'Missing recheck method')
            attempt_data = dict(snapshot, reviews=assessed[key])
            attempt_data.pop('recheck', None)
            if key in followups:
                attempt_data['recheck'] = followups[key]
            attempts[key] += 1
            check(active and e['versions'] == active[1] and type(e['attempt']) is int
                  and e['attempt'] == attempts[key] and
                  e['criterion'] == (review_rounds.index(attempt_data) if kind == 'review' else None),
                  'Attempt number, ports or criterion')
            if node['config'].get('needs'):
                import plan_inspection
                tool_states = plan_inspection.matches(node, engine.uses_references(run, plan, key),
                                                  e.get('workTools'), e.get('publicSearchCount', 0))
                check(not plan_inspection.first_missing(node, tool_states), 'Missing required Agent setup')
            shadow[key] = dict(status='running', versions=e['versions'])
            request = None
            if strict and engine.uses_model(node):
                snapshot_for_request = dict(id=run['id'], digest=run['digest'], protocol=run.get('protocol'),
                                            states=shadow, events=events[:index])
                selected = engine.correction_selection(snapshot_for_request['events'], key) if kind == 'agent' else None
                if selected:
                    import review_recheck
                    check(e.get('correctionMethod') == review_recheck.METHOD and 'workTools' not in e
                          and selected['decision']['attempt'] == attempts[key] and 'linkMethod' in e,
                          'Wrong comparison attempt or permissions')
                else:
                    check('correctionMethod' not in e, 'Unexpected correction history')
                if 'linkMethod' in e:
                    check(e['linkMethod'] == review_links.METHOD and review_links.applies(snapshot_for_request, plan, key),
                          'Invalid supporting evidence method')
                if review_links.selected(snapshot_for_request, plan, key):
                    check('linkMethod' in e, 'Missing draft-only reader decision')
                if 'reference' in run:
                    snapshot_for_request['reference'] = run['reference']
                prompt, schema = engine.model_request(snapshot_for_request, plan, key, active[0], attempt_data,
                                                       scoped='reviewMethod' in e, indexed='inputMethod' in e,
                                                       compact='dynamicMethod' in e, linked='linkMethod' in e)
                request = graph.digest([prompt, schema])
                if 'research' in e.get('workTools', {}):
                    raw = engine.private_assignment(prompt, schema)
                    prepared[key, e['attempt']] = (len(raw), graph._digest_bytes(raw))
            running[key] = (e, request)
        elif name == 'skipped':
            check(shadow[key]['status'] == 'ready' and plan.inputs(shadow, key) is False,
                  'Incorrect branch')
            shadow[key] = dict(status='skipped')
        elif name == 'interrupted' or name == 'error':
            if key in inferred:
                # Older releases kept just the digest of the rejected reply.
                # Only a separate operator proposal can use this failure path.
                replacement = run.get('dynamic', {}).get(key, {}).get('replacement')
                check(kind == 'dynamic' and name == 'error' and key in running
                      and replacement and replacement['failedAt'] == index and e['status'] == 'failed'
                      and e['provenance'] is None and inferred[key]['seq'] == index-1,
                      'Unexpected rejected proposal')
                receipt(inferred.pop(key), None, node, running[key][1], used, strict,
                        rejected=replacement['response'])
            check(key in running, 'Unexpected failed attempt')
            running.pop(key)
            if name == 'interrupted':
                check(e['status'] == ('uncertain' if manual or engine.uses_model(node) else 'ready'),
                      'Incorrect recovery')
                shadow[key] = dict(status=e['status'])
            else:
                check(type(e['attempt']) is int and e['attempt'] == attempts[key], 'Wrong failed attempt')
                if e.get('provenance') is not None:
                    permission(e['provenance'], run['grants'])
                outcome = e['status'] if strict else e.get('status', 'failed')
                check(outcome == 'failed' or (outcome == 'uncertain' and (engine.uses_model(node) or graph.live_api(node))),
                      'Wrong failure status')
                if kind in ('script','check') and node['config'].get('target'):
                    denied = plan.targets[key] in plan.contributors(shadow,key)
                    shadow[key] = dict(status=outcome, denied=denied)
                else:
                    shadow[key] = dict(status=outcome)
        elif name in ('retry', 'retry-once'):
            if shadow[key]['status'] == 'uncertain':
                check(e['note'].strip(), 'Missing duplicate cost acknowledgment')
            check(shadow[key]['status'] in ('failed', 'uncertain') and
                  not shadow[key].get('denied') and not shadow[key].get('inputIssue'), 'Retry without failure')
            if name == 'retry-once':
                failure = retry_history.failures.get(key)
                check(retries[key] >= engine.MAX_RETRIES and not retry_history.held
                      and shadow[key]['status'] == 'failed'
                      and not any(s['status'] == 'uncertain' for s in shadow.values())
                      and failure and type(e.get('attempt')) is int
                      and failure['attempt'] == e['attempt'] == attempts[key]
                      and engine._retry_confirmation(e.get('confirmation'), run['id'], key, index - 1),
                      'Unconfirmed extra retry or unsettled failure')
            else:
                check(retries[key] < engine.MAX_RETRIES, 'Retry budget exceeded')
            retries[key] += 1
            shadow[key] = engine._ready()
        elif name == 'report':
            report = snapshot['report']
            check(paused and kind == 'review' and key not in reviews_started and key not in reports
                  and shadow[key]['status'] == 'ready' and done.get(plan.targets[key]) == e['version']
                  and type(report['text']) is str and report['text'].strip()
                  and len(report['text'].encode('utf-8')) <= 12000
                  and e['actor'] == 'local operator' and e['version'] == report['version']
                  and report['digest'] == e['digest'] == graph.digest(report['text']),
                  'Missing or stale external evidence')
            reports[key] = e['digest']
        elif name == 'inference':
            permission(e['provenance'], run['grants'])
            check(engine.uses_model(node) and key in running and key not in inferred
                  and e['attempt'] == attempts[key], 'Unbound inference')
            if run.get('protocol') in (3, 4) and e['provenance'].get('adapter') == 'codex':
                check(e['provenance'].get('outputDigest') == e.get('response'),
                      'Codex output digest does not match the recorded response')
            inferred[key] = e
        elif name == 'assessed':
            item = e['assessment']
            start, request = running.pop(key)
            j = start['criterion']
            check(('recheckedAt' in item) == (key in followups) and
                  item.get('recheckedAt') == followups.get(key, {}).get('seq'),
                  'Unbound follow-up result')
            check(kind == 'review' and type(j) is int and 0 <= j < len(node['config']['criteria'])
                  and type(item['pass']) is bool and
                  item['attempt'] == start['attempt'] and
                  node['config']['criteria'][j] == item['criterion'] and
                  item['version'] == snapshot['target_version'] == engine.reviewed(start['versions'])
                  and item.get('supportingVersion') == (start['versions']['context'] if len(start['versions'])==2 else None)
                  and item.get('reportDigest') == reports.get(key) and
                  item['feedback'].strip() and item['evidence'].strip() and
                  engine.quoted(item['evidence'], shadow[plan.targets[key]]['output']),
                  'Unbound assessment')
            response = {f: item[f] for f in ('pass', 'evidence', 'feedback')}
            check(len(graph.encode(response)) <= graph.LIMIT, 'Review response exceeds 2 MB')
            receipt(inferred.pop(key), response, node, request, used, strict)
            if key in followups:
                state = dict(reviews=assessed[key], recheck=followups.pop(key))
                review_rounds.record(state, item)
                if 'recheck' in state:
                    followups[key] = state['recheck']
            else:
                assessed[key].append(item)
            shadow[key] = dict(status='ready', versions=start['versions'])
        elif name == 'denied':
            check(kind == 'review' and key not in followups and shadow[key]['status'] == 'ready'
                  and len(assessed[key]) == len(node['config']['criteria']) and
                  any(not r['pass'] for r in assessed[key]) and
                  e['version'] == snapshot['target_version'], 'Unsupported denial')
            shadow[key] = dict(status='failed', denied=True, versions=shadow[key]['versions'])
        elif name == 'review-exception':
            check(kind == 'review' and shadow[key]['status'] == 'failed' and shadow[key].get('denied')
                  and not invalidated and not running and not inferred and not reserved
                  and engine.has_review_exception(run, key, snapshot)
                  and snapshot['reviewException']['seq'] == index
                  and snapshot['reviews'] == assessed[key] and not snapshot.get('denied')
                  and not snapshot.get('token') and not snapshot.get('error'),
                  'Unbound review exception')
            shadow[key]['reviewException'] = snapshot['reviewException']
        elif name == 'dynamic-replaced':
            entry = run['dynamic'][key]
            prior = entry['replacement']
            active = plan.inputs(shadow, key)
            check(kind == 'dynamic' and shadow[key]['status'] == 'failed' and key not in waiting
                  and key not in approved_plans and key not in inferred and key not in running
                  and e['actor'] == 'local operator' and e['graph'] == run['digest']
                  and active and active[1] == e['versions'] == entry['versions']
                  and prior == e['replacement'] and prior['expected'] == index-1
                  and events[prior['failedAt']-1]['node'] == key and e['candidate'] == entry['candidate'],
                  'Different operator plan or inputs')
            waiting[key] = None
            shadow[key] = dict(status='waiting', versions=e['versions'])
        elif name == 'dynamic-proposed':
            check(kind == 'dynamic' and key in running and shadow[key]['status'] == 'running'
                  and key not in waiting and key not in approved_plans, 'Unexpected generated Cycle')
            start, request = running.pop(key)
            entry = run['dynamic'][key]
            check(e['candidate'] == entry['candidate'] and start['versions'] == e['versions'],
                  'Different generated plan or inputs')
            if engine.uses_model(node):
                receipt(inferred.pop(key), entry['reply'], node, request, used, strict)
            waiting[key] = None
            shadow[key] = dict(status='waiting', versions=e['versions'])
        elif name == 'dynamic-approve':
            check(kind == 'dynamic' and key in waiting and run['dynamic'][key]['approved']
                  and e['actor'] == 'local operator' and e['candidate'] == run['dynamic'][key]['candidate'],
                  'Missing generated plan approval')
            waiting.pop(key)
            approved_plans.add(key)
            historical._expand(key, run['dynamic'][key]['graph'])
            historical._index()
            shadow[key]['status'] = 'ready'
        elif name == 'api-input-error':
            import api_consent
            active = plan.inputs(shadow, key)
            check(graph.live_api(node) and not paused and shadow[key]['status'] == 'ready' and active
                  and e['status'] == 'failed' and e['versions'] == active[1] and e['error']
                  and e['error'] == api_consent.proposal(
                      run, key, node, attempts[key]+1, active[1], active[0])[2],
                  'Invalid API input failure')
            shadow[key] = dict(status='failed', inputIssue=True)
        elif name == 'model-input-error':
            active = plan.inputs(shadow, key)
            state = dict(snapshot, reviews=assessed[key], attempts=attempts[key])
            state.pop('recheck', None)
            if key in followups:
                state['recheck'] = followups[key]
            # Replay from the reviewed byte count, never by reopening private skills.
            extra = e['instructionBytes']
            pins = node['config'].get('access',{}).get('instructions',[])
            base = len(engine.instruction_prefix([dict(id=p["id"],text="") for p in pins]).encode())
            check(type(extra) is int and (base <= extra <= base + 6*65536 if pins else extra == 0)
                  and engine.uses_model(node) and not paused and shadow[key]['status']=='ready' and active
                  and e['status']=='failed' and e['versions']==active[1] and e['error']
                  and e['error']==engine.model_input_error(dict(run,states=shadow,events=events[:index-1]),
                                                          plan,key,*active,state,extra), 'Invalid model input failure')
            shadow[key] = dict(status='failed', inputIssue=True)
        elif name == 'script-input-error':
            active = plan.inputs(shadow, key)
            check(kind == 'program' and not paused and shadow[key]['status'] == 'ready' and active
                  and type(e['argMax']) is int and 0 < e['argMax'] <= 2**31 - 1
                  and e['status'] == 'failed' and e['versions'] == active[1] and e['error']
                  and e['error'] == engine.program_input_error(node, active[0], e['argMax']),
                  'Invalid Script input failure')
            shadow[key] = dict(status='failed', inputIssue=True)
        elif name == 'waiting' and manual:
            active = plan.inputs(shadow, key)
            check(not paused and shadow[key]['status'] == 'ready' and active and e['versions'] == active[1],
                  'Changed local request inputs')
            if kind == 'api':
                import api_consent
                candidate, _, _ = api_consent.proposal(run, key, node, attempts[key]+1, active[1], active[0])
            else:
                candidate = engine.program_candidate(run, key, node, attempts[key]+1, active[1])
            check(candidate and e['candidate'] == candidate, 'Changed local request')
            waiting[key] = None
            candidates[key] = e['candidate']
            shadow[key] = dict(status='waiting', versions=e['versions'])
        elif name == 'waiting':
            start, request = running.pop(key)
            view = snapshot.get('formEvidence', snapshot.get('candidate'))
            design = view['design'] if engine.answer_gate(node) else None
            candidate = engine.candidate_value(node, plan.inputs(shadow, key)[0], design)
            if engine.answer_gate(node):
                check(graph.digest(view) == graph.digest(candidate), 'Wrong decision form')
            if engine.uses_model(node):
                receipt(inferred.pop(key), design, node, request, used, strict)
            check(kind == 'human' and start['versions'] == e['versions'] and
                  (not strict or e['candidate'] == graph.digest(candidate)), 'Wrong waiting candidate')
            candidates[key] = graph.digest(candidate)
            if 'candidate' in snapshot:
                check(candidates[key] == graph.digest(snapshot['candidate']), 'Changed old candidate')
            waiting[key] = e.get('expiresAt')
            shadow[key] = dict(status='waiting', versions=e['versions'])
        elif name == 'refresh':
            check(key in waiting and waiting[key] is not None and e['time'] >= waiting[key],
                  'Refresh of a current or missing decision')
            waiting[key] = e.get('expiresAt', snapshot.get('expiresAt'))
        elif name == 'completed':
            output = snapshot['output']
            check(len(graph.encode(output)) <= graph.LIMIT, 'Output exceeds 2 MB')
            check(key not in done and snapshot['status'] == 'completed' and
                  snapshot['version'] == e['version'] == graph.digest(
                      [run['id'], key, attempts[key], shadow[key]['versions'], output]),
                  'Wrong completion')
            check(snapshot['versions']==shadow[key]['versions'] and graph.matches(output,node['out']),
                  'Replay mismatch in versions or output type')
            # A nested input can fail validation. Check only completed attempts,
            # including earlier outputs superseded by revisions.
            if kind == 'input' and '/' in key:
                graph.require_input(node, output)
            if kind not in ('agent','human','program','api'):
                values = plan.inputs(shadow,key)[0]
                if kind=='input' and '/' not in key:
                    expected = run['inputs'][key]
                elif kind in ('script','check','loop'):
                    expected = graph.compute(node,values)
                elif kind=='review':
                    expected = engine.reviewed(values)
                elif kind=='dynamic':
                    result = shadow[plan.exits[key]]
                    check(key in approved_plans and result['status']=='completed' and
                          e['resultVersion'] == result['version'], 'Missing generated result')
                    expected = result['output']
                else:
                    expected = plan.forward(key, values)
                check(graph.digest(output)==graph.digest(expected),'Replay mismatch at '+key)
            if kind == 'review':
                passed = all(r['pass'] for r in assessed[key])
                check(key not in followups and len(assessed[key]) == len(node['config']['criteria']) and
                      ((passed and 'reviewException' not in snapshot and shadow[key]['status'] == 'ready')
                       or (not passed and 'reviewException' in shadow[key] and
                           shadow[key]['reviewException'] == snapshot.get('reviewException'))),
                      'Incomplete review or missing operator decision')
            elif kind == 'dynamic':
                approved_plans.remove(key)
            elif kind == 'human':
                check(key in waiting, 'No human decision')
                if not engine.answer_gate(node):
                    check(graph.digest(output)==candidates[key],'Approval differs from waiting candidate')
            else:
                start, request = running.pop(key)
                if kind == 'program':
                    check(e['scriptResult'] == graph.digest([start['approval'], e['version']]),
                          'Changed Script result')
                if kind == 'api':
                    import api_consent
                    api_consent.verify(node, output)
                    if manual:
                        check(e['apiResult'] == graph.digest([start['approval'], e['version']]),
                              'Changed API result')
                    else:
                        expected = api_consent.sample(node, plan.inputs(shadow, key)[0])
                        check('apiResult' not in e and graph.digest(output) == graph.digest(expected),
                              'Changed API sample')
                if kind == 'agent':
                    engine.validate_agent(node, output)
                    check(not evidence_scope.citations(dict(events=events[:index]), key, output),
                          'Missing evidence citation')
                    receipt(inferred.pop(key), output, node, request, used, strict, work="workTools" in start)
            done[key] = e['version']
            if kind != 'human':
                shadow[key] = snapshot
        elif name in ('approve', 'respond'):
            check((name == 'respond') == engine.answer_gate(node), 'Wrong decision type')
            if name == 'respond':
                import gates
                held = snapshot['formEvidence']
                check(e['candidate'] == graph.digest(held) and e['answers'] == graph.digest(
                      gates.answers(held, snapshot['output'])), 'Unbound response')
            candidates.pop(key)
            expires = waiting.pop(key)
            check(kind == 'human' and done[key] == e['version'] and
                  (not strict or expires == e['expiresAt'] == snapshot.get('expiresAt')) and
                  (expires is None or e['time'] < expires), 'Expired or changed decision')
            shadow[key] = snapshot
        else:
            raise ValueError('Unexpected journal event')
    check(not (approved_plans or invalidated or waiting or running or inferred or reserved or followups), 'Unresolved attempts')
    for key, state in run['states'].items():
        check(len(phases[key]) == 1 and 'recheck' not in state and state['status'] == shadow[key]['status'] and
              (state['status'] == 'skipped' or done[key] == state['version']) and
              state['attempts'] == attempts[key] and state['retries'] == retries[key] and
              state['revisions'] == revisions[key] and state.get('reviews', []) == assessed[key] and
              state.get('report', {}).get('digest') == reports.get(key), 'Incomplete history for ' + key)
