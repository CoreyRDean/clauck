"""Read-only views of an immutable plan, proposed inputs and decision evidence."""
import base64

import audit
import engine
import graph
import intake
import packet
from plan_inspection import safe_numbers, parse_inputs, plan_report, summary


def originals(run, plan, contributors):
    result = []
    for key, n in plan.nodes.items():
        if key not in contributors or n['kind'] != 'input' or '/' in key:
            continue
        state, value = run['states'][key], run['inputs'][key]
        sha = graph.digest(value)
        graph.require(state['status']=='completed' and graph.digest(state['output'])==sha
                      and state['version']==graph.digest([run['id'], key, state['attempts'], {}, value]),
                      'Original input changed')
        collection = False
        if type(value) is dict and 'inventoryText' in value:
            try:
                intake.check_sources(value)
                collection = True
            except (TypeError,ValueError):
                pass
        result.append(dict(key=key, label=n['label'], version=state['version'], digest=sha,
                           collection=collection, value=value))
    return result


def activity(run):
    """Compact list item computed from the same checkpoint as the inbox."""
    states = list(run['states'].values())
    return dict(id=run['id'], name=run['graph']['name'], status=run['status'],
                version=run['graph']['version'], digest=run['digest'], total=len(states),
                done=sum(s['status'] in engine.DONE for s in states),
                active=sum(s['status']=='running' for s in states), seq=run['events'][-1]['seq'],
                recovery=bool(run.get('needsRecovery')), baseline=bool(run.get('needsBaseline')),
                when=run['events'][-1]['time'], **({'halt': run['halt']} if 'halt' in run else {}))


_OLD_INSTRUCTION_ERROR = ("Cannot use these Agent instructions. Reload the catalog and "
                          "review a new run with a prompt under 64 KiB.")


def _saved_revision(run, plan, key, state):
    """Identify a legacy, locally rejected revision without changing the saved record."""
    access = plan.nodes[key]['config'].get('access')
    if (state['status'] != 'failed' or state.get('error') != _OLD_INSTRUCTION_ERROR
            or not state.get('feedback') or access is None or access.get('instructions')):
        return None
    failure = next((event for event in reversed(run['events']) if event['event'] == 'error'
                    and event.get('node') == key and event.get('attempt') == state['attempts']), None)
    if not failure or failure.get('provenance') or failure.get('error') != _OLD_INSTRUCTION_ERROR:
        return None
    try:
        active = plan.inputs(run['states'], key)
        if not active or active[1] != state.get('versions'):
            return None
        prompt, schema = engine.model_request(run, plan, key, active[0], state)
        size = len(prompt.encode())
        if 65536 < size <= graph.LIMIT and len(graph.encode(schema)) <= 65536:
            return size
    except (KeyError, TypeError, ValueError):
        return None


def trace(run, plan):
    """Reference values by key and version. Never substitute another attempt's input."""
    details, states = {}, run['states']
    dispatch = {(e['node'], e['attempt']):e for e in run['events'] if e['event']=='started'}
    valid = {key for key, s in states.items() if s['status']=='completed' and 'output' in s and
             s.get('version') == graph.digest([run['id'], key, s['attempts'], s['versions'], s['output']])}
    for order, (key, node) in enumerate(plan.nodes.items()):
        s = states[key]
        item = dict(kind=node['kind'], label=node['label'], ports=[], order=order)
        details[key] = item
        if node['kind']=='review':
            item.update(criteria=len(node['config']['criteria']))
        if key in plan.guard:
            item.update(guard=plan.guard[key])
        if node['kind']=='input' and key in run['inputs']:
            item['supplied'] = True
        if s['status']=='completed':
            item['verified'] = key in valid
        recorded = s.get('versions')
        started = dispatch.get((key, s['attempts']))
        bound = started is not None and recorded == started.get('versions')
        if bound and node['kind'] == 'agent' and s['status'] == 'failed':
            size = _saved_revision(run, plan, key, s)
            if size:
                item['revisionBytes'] = size
        if (node['kind']=='program' or graph.live_api(node)) and (s['status']=='waiting' or s.get('inputIssue')):
            pending = plan.inputs(states, key)
            bound = bool(pending and pending[1] == recorded)
        prospective = plan.inputs(states, key) if s['status']=='ready' else None
        if s['status']=='ready':
            item['eligible'] = ('blocked' if prospective is None else
                                'inactive' if prospective is False else 'ready')
        for source, port, condition in plan.edges[key]:
            src = states[source]
            wire = dict(source=source, port=port, condition=condition)
            item['ports'].append(wire)
            if recorded is not None:
                pin = recorded.get(port)
                if not bound:
                    wire['use'] = 'unavailable'
                elif pin is None:
                    wire['use'] = 'inactive'
                elif pin != src.get('version') or source not in valid:
                    wire.update(use='unavailable', version=pin)
                else:
                    wire.update(version=pin, use='prior' if s['status']=='ready' else 'used')
                    if (key in plan.until and port.startswith('pass') and
                            s['status'] in ('completed', 'failed')):
                        # Point to the actual journal value. A failed loop does
                        # not publish a usable output to downstream steps.
                        item['loopResult'] = dict(number=int(port[4:]), source=source, version=pin,
                                                  matched=graph.stop_matches(plan.until[key], src['output']))
            elif prospective and port in prospective[1]:
                wire.update(version=prospective[1][port], use='next' if source in valid else 'unavailable')
            elif prospective is False or s['status']=='skipped':
                wire['use'] = 'inactive'
            else:
                wire['use'] = 'waiting' if s['status']=='ready' else 'unused'
            if s['status'] == 'failed' and node['kind'] == 'check' and node['config']['op'] == 'result':
                if wire['use'] == 'inactive' and src['status'] == 'skipped':
                    item['missingResult'] = 'skipped'
                elif wire['use'] == 'used' and graph.empty_result(src['output']):
                    item['missingResult'] = 'empty'
        if node['kind'] == 'check':
            item['checkRule'] = node['config']['op']
            if (item['checkRule'] == 'coverage_v1' and key in valid and bound
                    and all(w['use'] == 'used' for w in item['ports'])):
                import requirement_check
                values = {w['port']: states[w['source']]['output'] for w in item['ports']}
                try:
                    counts = requirement_check.compare(values)
                except ValueError:
                    pass
                else:
                    if values['draft'] == s['output']:
                        item['coverage'] = counts
            if item['checkRule'] == 'coverage_v1' and s['status'] == 'completed':
                item['verified'] = 'coverage' in item
            if item['checkRule'] == 'text_receipt':
                item['receiptName'] = node['config']['arg']
                if key in valid and bound and all(w['use'] == 'used' for w in item['ports']):
                    values = {w['port']: states[w['source']]['output'] for w in item['ports']}
                    try:
                        text = graph.text_receipt(values, item['receiptName'])
                    except ValueError:
                        pass
                    else:
                        if text == s['output']:
                            item['textSHA256'] = graph._digest_bytes(text.encode())
        if 'loopResult' in item:
            item['ports'].sort(key=lambda wire: wire['use'] != 'used')
    return details


def _reference_calls(records, work=None):
    """Project prepared replies without query text, file contents or hashes."""
    audit.reference_evidence(records, work)
    calls = []
    for ordinal, record in enumerate(records, 1):
        fields = ('id', 'bytes') if record['tool'] == 'list_sources' else ('id', 'start', 'end')
        calls.append(dict(ordinal=ordinal, tool=record['tool'], failed='error' in record,
                          results=[{k: item[k] for k in fields} for item in record.get('results', [])]))
    return calls


def timeline(events, *, local_tools=False):
    """Project checkpoint facts. Do not repeat prior artifacts, free text or approval tokens."""
    log = []
    prepared, budgets = {}, {}
    for event in events:
        row = {k:event[k] for k in ('seq','time','event','node','attempt','status','version','maximum',
                                   'criterion','previousLimit','add') if k in event}
        if event['event'] in ('halt', 'halt-hard', 'halt-ack', 'halt-result'):
            row.update({k:event[k] for k in ('halt','mode','reason','active','reserved','unresolved','pending')
                        if k in event})
        if event['event'] == 'error' and ('failure' in event or 'failureDigest' in event):
            try:
                row['failure'] = engine.failure_details(events[0].get('occurrence'), event)
            except ValueError:
                row['failureUnavailable'] = True
        if event['event'] == 'started' and 'workTools' in event:
            try:
                policy = engine.work_policy(event['workTools'], attempt=True)
                budgets[event['node'],event['attempt']] = policy
                row['webEnabled'] = policy['web']
                if local_tools:
                    row['folderEnabled'] = policy['files']
                if 'research' in policy:
                    row['agentSearchLimit'] = policy['research']['limit']
                count = engine.search_count(event)
                if count is not None:
                    row['publicSearchCount'] = count
            except (KeyError, TypeError, ValueError):
                row['sourceUnavailable'] = True
        if event['event'] == 'work-tool':
            # Send only the operation and its outcome to the activity view.
            record = event.get('record')
            if (type(record) is dict and type(record.get('tool')) is str
                    and record.get('tool') in engine.work_names(dict(files=True, web=True, research=True))
                    and type(record.get('ok')) is bool and type(record.get('bytes')) is int):
                row['record'] = {k:record[k] for k in ('tool','ok','bytes')}
                if ('research' in budgets.get((event.get('node'), event.get('attempt')), {})
                        and record['tool'] == 'search_web'):
                    if record.get('search') in ('blocked', 'unconfirmed'):
                        row['record']['search'] = record['search']
                    elif engine.public_reply(record):
                        row['record']['publicQuery'] = record['publicQuery']
            else:
                row['workUnavailable'] = True
        if event['event']=='recheck':
            row.update(checks=[i + 1 for i in event['decision']['remaining']])
        if event['event']=='assessed':
            a = event['assessment']
            row.update(attempt=a['attempt'], passed=a['pass'], version=a['version'])
        if event['event']=='inference':
            info = event.get('provenance', {})
            row.update({k:info[k] for k in ('adapter','elapsedMs','model','simulated','synthetic',
                                             'includedCheck','creditsAllowed','reservePercent','outcome') if k in info})
        # Preserve one row per event. New journals repeat the prepared replies
        # in the terminal receipt. Older ones have only the terminal receipt.
        if event['event'] == 'reference' or ('evidence' in event and
                                              event['event'] in ('inference', 'error', 'interrupted')):
            key = event['node'], event.get('attempt')
            try:
                if event['event'] == 'reference':
                    records = prepared.setdefault(key, [])
                    graph.require(event['ordinal'] == len(records) + 1,
                                  'Unexpected reference call')
                    records.append(event['record'])
                    row['sourceCalls'] = _reference_calls(records, budgets.get(key))[-1:]
                else:
                    records = event['evidence']
                    if key in prepared:
                        graph.require(prepared.pop(key) == records, 'Source records changed')
                    else:
                        row['sourceCalls'] = _reference_calls(records, budgets.get(key))
            except (KeyError, TypeError, ValueError):
                row['sourceUnavailable'] = True
        log.append(row)
    return log


def roadmaps(run, plan, contributors=None):
    """Build interactive views only from current, reproducible projections."""
    result = []
    remaining = graph.LIMIT
    states = run['states']
    for key, definition in plan.nodes.items():
        if contributors is not None and key not in contributors:
            continue
        state = states[key]
        if (definition['kind'] != 'script' or definition['config']['op'] != 'dependencies'
                or state['status'] != 'completed'):
            continue
        values, versions = plan.inputs(states, key)
        projection = graph.compute(definition, values)
        version = graph.digest([run['id'], key, state['attempts'], versions, projection])
        graph.require(versions == state['versions'] and version == state['version']
                      and graph.digest(projection) == graph.digest(state['output']),
                      'The task projection has changed')
        source = next(iter(values.values()))
        tasks = source[definition['config']['arg']]
        entry = dict(node=key, label=definition['label'], version=version)
        # Cap extra data from fan-out, leaving full evidence available in the journal.
        size = len(graph.encode(tasks)) + len(graph.encode(projection))
        if size <= remaining:
            entry.update(tasks=tasks, projection=projection)
            remaining -= size
        else:
            entry.update(omitted=True)
        result.append(entry)
    return result


def previous_candidate(run, node):
    # Compare the most recent candidate a person could have reviewed.
    # Preserve the exact previous data, including expired and unanswered drafts.
    for event in reversed(run['events']):
        if event['event'] == 'invalidated' and event['node'] == node:
            state = event['previous']
            if 'candidate' in state:
                prior = state['candidate']
            elif 'formEvidence' in state:
                prior = state['formEvidence']
            elif state['status'] == 'completed':
                prior = state['output']
            else:
                continue
            action = next((e for e in run['events'][event['seq']:] if e['event'] in ('revise','amend')),None)
            # Two waiting occurrences may contain identical bytes. Do not
            # inherit an older wait when this occurrence had none.
            marker = next((e for e in reversed(run['events'])
                           if e['seq'] < event['seq'] and e.get('node') == node
                           and e['event'] in ('waiting','invalidated')), None)
            occurrence = marker['seq'] if marker and marker['event'] == 'waiting' else None
            return dict(value=prior, digest=graph.digest(prior), oldStatus=state['status'],
                        occurrence=occurrence, versions=state.get('versions', {}),
                        note=action['note'] if action and action['node']==node else '',
                        target=event['target'])
    return None


def review_item(run, plan, key, value):
    """Identify the question by its position in a verified local checklist, never by prompt text."""
    parent, _, name = key.rpartition('/')
    if parent in plan.dynamic and plan.nodes[parent]['config']['generator'] == 'checklist':
        graph.require(graph.digest(value) == run['dynamic'][parent]['inputDigest'],
                      'This review no longer matches the original input.')
    else:
        if not name.startswith('review') or type(value) is not dict or set(value) != {'draft', 'questions'}:
            return {}
        # In a named copy or pinned instance suppress no changed prompts.
        import dynamic_cycle
        scope = run['graph']
        for part in key.split('/')[:-1]:
            instance = next(n for n in scope['nodes'] if n['id'] == part.split(':')[0])
            if instance['kind'] == 'dynamic':
                return {}
            scope = scope['packages'][instance['config']['pin']]
        if not dynamic_cycle.fixed_checklist(scope):
            return {}
    rows = graph.review_questions(value)
    number = int(name[len('review'):])
    graph.require(1 <= number <= len(rows), 'This question is missing.')
    return dict(reviewQuestion=dict(number=number, total=len(rows), text=rows[number - 1]))


def decision(run, node, token, download=None):
    """Read only the active candidate and checks contributing to this decision."""
    plan = engine._Plan.for_run(run)
    states = run['states']
    state = states.get(node, {})
    graph.require(run['status'] not in engine.FINAL and state.get('status') == 'waiting' and state.get('token') == token and token
                  and plan.nodes[node]['kind'] == 'human', 'Decision has changed. Refresh the run.')
    values, versions = plan.inputs(states, node)
    candidate = state['candidate']
    definition = plan.nodes[node]
    is_form = engine.answer_gate(definition)
    design = candidate['design'] if is_form else None
    graph.require(versions == state['versions'] and
                  graph.digest(candidate) == graph.digest(engine.candidate_value(definition, values, design)),
                  'The candidate differs from its source')
    contributors = plan.contributors(states, node)
    checks, bundles, support, requested = [], [], [], None
    for key, definition in plan.nodes.items():
        if key not in contributors:
            continue
        entry = states[key]
        if definition['kind'] == 'review':
            records = entry.get('reviews', [])
            exception = engine.has_review_exception(run, key, entry)
            graph.require(entry['status'] == 'completed' and
                          [r['criterion'] for r in records] == definition['config']['criteria'] and
                          all((r['pass'] is True or (exception and r['pass'] is False))
                              and r['version'] == states[plan.targets[key]]['version']
                              for r in records), 'Missing or stale assessment')
            extra = None
            if len(entry['versions'])==2:
                active, pins = plan.inputs(states,key)
                graph.require(pins==entry['versions'] and
                              all(r.get('supportingVersion')==pins['context'] for r in records),
                              'Changed supporting evidence')
                extra = active['context']
            checks.extend(dict(r, node=key, **({'exception': True} if not r['pass'] else {}))
                          for r in records)
            if extra is not None:
                support.append(dict(node=key, version=entry['versions']['context'], value=extra))
        if definition['kind'] == 'script' and definition['config']['op'] in ('bundle','documents'):
            info = entry['output']
            incoming = plan.inputs(states,key)[0]
            if definition['config']['op'] == 'documents':
                expected, raw = packet.documents(incoming,definition['config']['arg'])
            else:
                expected, raw = packet.bundle(incoming)
            graph.require(graph.digest(info) == graph.digest(expected), 'Bundle was changed')
            if download == key:
                requested = dict(data=base64.b64encode(raw).decode(), sha256=info['sha256'])
            bundles.append(dict(node=key, sha256=info['sha256'], bytes=info['bytes']))
    if requested is not None:
        return requested
    graph.require(download is None, 'No such bundle in this decision')
    definition = plan.nodes[node]
    target = plan.targets.get(node)
    extra = {}
    if target in contributors and states[target]['revisions'] >= engine.MAX_REVISIONS:
        extra = dict(extraRevision=engine.revision_offer(run, node, state, target, states[target]),
                     revisionCount=states[target]['revisions'])
    extra.update(review_item(run, plan, node, candidate))
    return dict(digest=graph.digest(candidate), graphDigest=run['digest'], checks=checks, support=support,
                roadmaps=roadmaps(run, plan, contributors),
                originals=originals(run, plan, contributors), previous=previous_candidate(run, node),
                occurrence=next(e['seq'] for e in reversed(run['events'])
                                if e['event']=='waiting' and e['node']==node),
                bundles=bundles, prompt=definition['config']['prompt'],
                label=definition['label'], isForm=is_form, expiresAt=state.get('expiresAt'),
                downstream=[dict(node=k,label=plan.nodes[k]['label'],kind=plan.nodes[k]['kind'],
                                 inference=engine.uses_model(plan.nodes[k]))
                            for k in sorted(plan.children[node])],
                possibleCalls=[dict(node=k,label=plan.nodes[k]['label'],kind=plan.nodes[k]['kind'])
                               for k in sorted(plan.affected(node)-{node})
                               if engine.uses_model(plan.nodes[k])],
                canRevise=(node in plan.targets and plan.targets[node] in contributors
                           and states[plan.targets[node]]['revisions'] < engine.MAX_REVISIONS),
                # A gate can show a transformed result while a revision goes
                # to a different, earlier output. Match the actual values before
                # suggesting a positional correction to that producer.
                targetIsCandidate=(not is_form and target in contributors
                                   and states[target]['status'] == 'completed'
                                   and engine._json(states[target]['output']) == engine._json(candidate)),
                targetLabel=plan.nodes[target]['label'] if target in contributors else '',
                target=target, candidate=candidate, versions=versions, **extra)


def bundles(run, selected=None, *, each_gate=False):
    """Offer a private final copy only if a human approved the entire archive."""
    graph.require(run['status']=='completed', 'Finish the run before saving the final archive')
    plan = engine._Plan.for_run(run)
    states = run['states']
    available, found = [], set()

    def contains(value, info):
        if type(value) is dict:
            if value.get('sha256')==info['sha256'] and graph.digest(value)==graph.digest(info):
                return True
            return any(contains(v,info) for v in value.values())
        return type(value) is list and any(contains(v,info) for v in value)

    for event in run['events']:
        if event['event']!='approve':
            continue
        gate = event['node']
        state = states[gate]
        if (state['status']!='completed' or state['version']!=event['version']
                or plan.nodes[gate]['kind']!='human' or engine.answer_gate(plan.nodes[gate])):
            continue
        for key in sorted(plan.contributors(states,gate)-found):
            node = plan.nodes[key]
            op = node['config'].get('op')
            if node['kind']!='script' or op not in ('bundle','documents'):
                continue
            info = states[key]['output']
            if not contains(state['output'],info):
                continue
            entry = dict(node=key,gate=gate,sha256=info['sha256'],bytes=info['bytes'])
            if not each_gate:
                found.add(key)
            if selected is None:
                available.append(entry)
            elif entry==selected:
                # Verify the event sequence and all versions before recomputing.
                packet.evidence(run)
                incoming = plan.inputs(states,key)[0]
                actual, raw = (packet.documents(incoming,node['config']['arg'])
                               if op=='documents' else packet.bundle(incoming))
                graph.require(graph.digest(info)==graph.digest(actual), 'Changed bundle')
                return dict(entry,data=base64.b64encode(raw).decode())
    graph.require(selected is None,'No matching approved archive')
    return available
