"""Check local journal consistency without dispatching any work.

This cross-checks redundant facts in trusted local records. It does not
authenticate a human or provider or detect a wholesale journal rewrite.
"""
from collections import defaultdict, deque
import re

import engine
import graph
import call_limit


def check(condition, message):
    if not condition:
        raise ValueError('Journal mismatch. ' + message)


def reference_evidence(records):
    """Check one reader's receipts without opening the original sources."""
    def digest(value):
        return type(value) is str and re.fullmatch('[0-9a-f]{64}', value)

    check(type(records) is list and len(records) <= 12, 'Invalid source call count')
    remaining = 32768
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
    active = {}
    stopped = False
    for e in run['events']:
        name, key = e['event'], e['node']
        eligible = 'reference' in run and key in plan.nodes and engine.uses_model(plan.nodes[key])
        if name in ('cancel', 'reject'):
            stopped = True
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
            reference_evidence(prefix)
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
            reference_evidence(records)
            check(type(e['attempt']) is int and e['attempt'] == attempt
                  and (mode is None or records == prefix)
                  and engine.reference_record(run, key, attempt, records, mode)['evidenceDigest']
                  == e['evidenceDigest'], 'Changed source evidence')
        else:
            check('evidence' not in e and 'evidenceDigest' not in e, 'Unexpected source evidence')
        if name in ('inference', 'error') and e.get('provenance') is not None:
            check(e['provenance'].get('tools', False) is referenced, 'Incorrect reference access')
            if referenced and records:
                check(e['provenance'].get('attempted') is not False, 'Source calls without an attempt')


def permission(metadata, grants):
    check(type(metadata) is dict and engine._provenance(metadata) == metadata, 'Invalid inference metadata')
    check(not metadata.get('creditsAllowed') or 'usageCredits' in grants, 'Unapproved credit use')


def receipt(event, response, node, request, seen, strict):
    p = event['provenance']
    if strict or 'response' in event:
        check(event['role'] == node['kind'] and event['configuration'] == graph.digest(node['config'])
              and event['response'] == graph.digest(response)
              and re.fullmatch('[0-9a-f]{64}', event['request']), 'Wrong inference result or configuration')
        if strict:
            check(event['request'] == request, 'Wrong prompt or schema')
    allow_credits = p.get('creditsAllowed', False)
    if p.get('adapter') == 'codex':
        check(p.get('outcome') == 'completed' and p.get('includedCheck') is (not allow_credits) and
              p.get('tools') is ('evidence' in event) and p.get('ephemeral') is True and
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
    call_limit.verify(run, {k for k,n in plan.nodes.items() if engine.uses_model(n)})
    created = events[0]
    check(created['event'] == 'created' and created['digest'] == run['digest']
          and not created['node'] and created.get('protocol') == run.get('protocol'), 'Wrong creation')
    if strict:
        check(created['occurrence'] == run['id'], 'Wrong occurrence')
    if strict or 'request' in created:
        check(type(created['step']) is bool and created['request'] == call_limit.request(
            run['graph'], run['inputs'], run['grants'], created['step'], created.get('callLimit'), run.get('reference')),
              'Wrong run request')
    if 'reference' in run:
        check('inference' in expected, 'Reference without inference')
    engine.check_failure_events(run, plan)
    reference_trace(run, plan)
    # An invalidation holds the previous state, including its exact output. The
    # last state of each node resides in the current snapshot.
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
    used = set()
    invalidated, candidates, reviews_started = {}, {}, set()
    revision_targets = set()
    paused = False
    for index, e in enumerate(events, 1):
        name, key = e['event'], e['node']
        check(type(e['seq']) is int and e['seq'] == index and
              type(e['time']) in (int, float), 'Sequence or timestamp')
        if name == 'reference':
            continue  # Checked by reference_trace, including interrupted attempts.
        if index == 1:
            continue
        if name in ('approve', 'respond', 'revise', 'retry', 'refresh', 'pause', 'resume'):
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
        elif name == 'invalidated':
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
            shadow[key] = engine._ready()
            assessed[key] = []
            waiting.pop(key, None)
            candidates.pop(key, None)
            reviews_started.discard(key)
            reports.pop(key, None)
            done.pop(key, None)
        elif name == 'revise':
            target = plan.targets[key]
            check(revision_targets == {target}, 'Revision target changed')
            revision_targets.clear()
            check(invalidated.keys() == plan.affected(target) and
                  invalidated[key]['status'] in ('waiting', 'failed') and
                  invalidated[target]['status'] == 'completed', 'Incomplete revision')
            expires = invalidated[key].get('expiresAt')
            check(not strict or expires is None or e['time'] < expires, 'Revision at or after deadline')
            revisions[target] += 1
            check(revisions[target] <= engine.MAX_REVISIONS, 'Revision budget exceeded')
            feedback = phases[target][0]['feedback'][-1]
            check(feedback['note'] == e['note'] and feedback['node'] == key and
                  feedback['previous'] == invalidated[target]['output'] and
                  feedback['version'] == invalidated[target]['version'] and
                  feedback['findings'] == [r for r in invalidated[key].get('reviews', []) if not r['pass']],
                  'Revision feedback changed')
            invalidated.clear()
        elif name == 'started':
            check(not paused and shadow[key]['status'] == 'ready' and not invalidated, 'Attempt out of order')
            active = plan.inputs(shadow, key)
            if kind=='review':
                check(snapshot.get('report', {}).get('digest') == reports.get(key),
                      'Missing external evidence at review')
                reviews_started.add(key)
            attempts[key] += 1
            check(active and e['versions'] == active[1] and e['attempt'] == attempts[key] and
                  e['criterion'] == (len(assessed[key]) if kind == 'review' else None),
                  'Attempt number, ports or criterion')
            shadow[key] = dict(status='running', versions=e['versions'])
            request = None
            if strict and engine.uses_model(node):
                data = dict(snapshot, reviews=assessed[key])
                prompt, schema = engine.model_request(dict(states=shadow, events=events[:index]),
                                                       plan, key, active[0], data)
                request = graph.digest([prompt, schema])
            running[key] = (e, request)
        elif name == 'skipped':
            check(shadow[key]['status'] == 'ready' and plan.inputs(shadow, key) is False,
                  'Incorrect branch')
            shadow[key] = dict(status='skipped')
        elif name == 'interrupted' or name == 'error':
            check(key in running and key not in inferred, 'Unexpected failed attempt')
            running.pop(key)
            if name == 'interrupted':
                check(e['status'] == ('uncertain' if engine.uses_model(node) else 'ready'),
                      'Incorrect recovery')
                shadow[key] = dict(status=e['status'])
            else:
                check(e['attempt'] == attempts[key], 'Wrong failed attempt')
                if e.get('provenance') is not None:
                    permission(e['provenance'], run['grants'])
                outcome = e['status'] if strict else e.get('status', 'failed')
                check(outcome == 'failed' or (outcome == 'uncertain' and engine.uses_model(node)),
                      'Wrong failure status')
                if kind in ('script','check') and node['config'].get('target'):
                    denied = plan.targets[key] in plan.contributors(shadow,key)
                    shadow[key] = dict(status=outcome, denied=denied)
                else:
                    shadow[key] = dict(status=outcome)
        elif name == 'retry':
            if shadow[key]['status'] == 'uncertain':
                check(e['note'].strip(), 'Missing duplicate cost acknowledgment')
            check(shadow[key]['status'] in ('failed', 'uncertain') and
                  not shadow[key].get('denied'), 'Retry without failure')
            retries[key] += 1
            check(retries[key] <= engine.MAX_RETRIES, 'Retry budget exceeded')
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
            j = len(assessed[key])
            check(kind == 'review' and type(item['pass']) is bool and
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
            assessed[key].append(item)
            shadow[key] = dict(status='ready', versions=start['versions'])
        elif name == 'denied':
            check(kind == 'review' and len(assessed[key]) == len(node['config']['criteria']) and
                  any(not r['pass'] for r in assessed[key]) and
                  e['version'] == snapshot['target_version'], 'Unsupported denial')
            shadow[key] = dict(status='failed', denied=True)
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
            if kind not in ('agent','human'):
                values = plan.inputs(shadow,key)[0]
                if kind=='input' and '/' not in key:
                    expected = run['inputs'][key]
                elif kind in ('script','check','loop'):
                    expected = graph.compute(node,values)
                elif kind=='review':
                    expected = engine.reviewed(values)
                else:
                    expected = plan.forward(key, values)
                check(graph.digest(output)==graph.digest(expected),'Replay mismatch at '+key)
            if kind == 'review':
                check(len(assessed[key]) == len(node['config']['criteria']) and
                      all(r['pass'] for r in assessed[key]), 'Incomplete review')
            elif kind == 'human':
                check(key in waiting, 'No human decision')
                if not engine.answer_gate(node):
                    check(graph.digest(output)==candidates[key],'Approval differs from waiting candidate')
            else:
                _, request = running.pop(key)
                if kind == 'agent':
                    engine.validate_agent(node, output)
                    receipt(inferred.pop(key), output, node, request, used, strict)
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
    check(not (invalidated or waiting or running or inferred), 'Unresolved attempts')
    for key, state in run['states'].items():
        check(len(phases[key]) == 1 and state['status'] == shadow[key]['status'] and
              (state['status'] == 'skipped' or done[key] == state['version']) and
              state['attempts'] == attempts[key] and state['retries'] == retries[key] and
              state['revisions'] == revisions[key] and state.get('reviews', []) == assessed[key] and
              state.get('report', {}).get('digest') == reports.get(key), 'Incomplete history for ' + key)
