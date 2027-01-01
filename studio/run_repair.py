"""A single operator-approved correction to an idle, tracked run.

Only the authenticated local window can offer this. A repair never grants
permissions, increases model budgets, reuses approvals, or changes the graph.
"""
from copy import deepcopy

import audit
import engine
import foreground_access
import graph
import privacy
import provider_review
import source_checks
import review_rounds
import review_links
import review_recheck
import trial_state
from graph import require


def _verified(run, plan, key):
    state = run['states'][key]
    active = plan.inputs(run['states'], key)
    return (state['status'] == 'completed' and active and state['versions'] == active[1]
            and state['version'] == graph.digest([run['id'], key, state['attempts'],
                                                 active[1], state['output']]))


def _scope(run, key, expected):
    require(type(expected) is int and expected == run['events'][-1]['seq'],
            'This run changed. Open the current step and review it again.')
    require(run['status'] in ('failed', 'paused') and not run.get('needsRecovery')
            and not run.get('needsBaseline') and 'callHold' not in run,
            'Pause at a saved step or choose a failed run. No work changed.')
    require(not engine.replay_locks(run) and all(
        s['status'] not in ('running', 'uncertain') for s in run['states'].values()),
        'An attempt is active or unconfirmed. Review it before making a correction.')
    engine._binding(run)
    plan = engine._Plan.for_run(run)
    require(type(key) is str and key in plan.nodes, 'Choose an existing step.')
    state = run['states'][key]
    target = key
    if state.get('denied') and state['status'] == 'failed':
        target = plan.targets.get(key)
        require(target in plan.nodes and target in plan.contributors(run['states'], key)
                and plan.nodes[target]['kind'] == 'agent' and state.get('token'),
                'There is no active author for this check. Edit its input or start a new run.')
    require(engine.editable(plan.nodes[target]) and _verified(run, plan, target),
            'Choose a completed draft or a text action. Decisions and checks must run again.')
    source = run['states'][target]
    if target != key and plan.nodes[key]['kind'] == 'review':
        require(state.get('target_version') == source['version']
                and len(state['reviews']) == len(plan.nodes[key]['config']['criteria'])
                and all(r['version'] == source['version'] for r in state['reviews'])
                and any(not r['pass'] for r in state['reviews']),
                'The findings do not match this draft. Refresh before continuing.')
    affected = plan.affected(target)
    if plan.dynamic:
        import dynamic_runtime
        dynamic_runtime.check_invalidation(run, affected, plan.dynamic)
    require(all(run['states'][k]['status'] != 'waiting' for k in affected),
            'A person is reviewing this branch. Finish that decision first. Their draft stays private.')
    return plan, target, affected


def _streaks(run, key):
    """Track each consecutive failed criterion even if its neighbors change."""
    def failures(state):
        if state['status'] == 'failed' and state.get('denied'):
            return {r['criterion'] for r in state.get('reviews', []) if not r['pass']}
        return set()

    current = failures(run['states'][key])
    if any(e['event'] == 'recheck' and e['node'] == key for e in run['events']):
        groups = review_rounds.history(run, key)
        if groups and groups[-1] == run['states'][key].get('reviews'):
            counts = {name: 0 for name in current}
            for group in reversed(groups):
                current.intersection_update(r['criterion'] for r in group if not r['pass'])
                for name in current:
                    counts[name] += 1
            return counts
    counts = {name: 1 for name in current}
    for event in reversed(run['events']):
        if not current:
            break
        if event['node'] != key or event['event'] != 'invalidated':
            continue
        previous = event['previous']
        if previous['status'] == 'ready' and not previous.get('reviews'):
            continue  # Another edit before a review ran.
        current.intersection_update(failures(previous))
        for name in current:
            counts[name] += 1
    return counts


def _previous_failed(run, key):
    return max(_streaks(run, key).values(), default=0)


def _coverage(records):
    """Count unique returned bytes, even if a search and a read overlap."""
    spans = {}
    searches = passages = 0
    for record in records:
        if 'error' in record or record['tool'] not in ('read_source', 'search_sources'):
            continue
        search = record['tool'] == 'search_sources'
        searches += search
        for row in record['results']:
            if row['end'] > row['start']:
                spans.setdefault(row['id'], []).append((row['start'], row['end']))
                passages += search
    size = 0
    for ranges in spans.values():
        limit = 0
        for start, end in sorted(ranges):
            size += max(0, end - max(start, limit))
            limit = max(limit, end)
    return dict(documents=len(spans), bytes=size, searches=searches, passages=passages)


def _reference_usage(run, plan, target, coverage=None):
    """Count all requests, but attribute document reads only to a bound response."""
    if 'reference' not in run or plan.nodes[target]['kind'] != 'agent':
        return 0, None
    source = run['states'][target]
    events = [e for e in run['events'] if e['node'] == target]
    # Earlier protocols kept only the final evidence, without checkpoints.
    checkpoints = [e for e in events if e['event'] == 'reference']
    attempts = {e['attempt'] for e in checkpoints if type(e.get('attempt')) is int}
    total = len(checkpoints) + sum(len(e['evidence']) for e in events
                                   if type(e.get('evidence')) is list and type(e.get('attempt')) is int
                                   and e['attempt'] not in attempts)
    if 'editedByOperator' in source:
        return total, None
    try:
        audit.reference_trace(run, plan)
        started = [e for e in events if e['event'] == 'started' and e['attempt'] == source['attempts']]
        completed, inference = events[-1], events[-2]
        if (len(started) == 1 and started[0]['versions'] == source['versions']
                and completed['event'] == 'completed' and completed['version'] == source['version']
                and inference['event'] == 'inference' and inference['attempt'] == source['attempts']
                and inference['response'] == graph.digest(source['output'])):
            if coverage is not None:
                coverage.update(_coverage(inference['evidence']))
            return total, sum(r['tool'] == 'read_source' and 'error' not in r
                              and r['results'][0]['end'] > r['results'][0]['start']
                              for r in inference['evidence'])
    except (AttributeError, KeyError, IndexError, TypeError, ValueError):
        pass  # Missing or inconsistent evidence cannot establish zero reads.
    return total, None


def _dependency_fix(run, key, plan, target):
    node = plan.nodes[key]
    if (target == key or node['kind'] != 'script' or node['config']['op'] != 'dependencies'
            or plan.nodes[target]['kind'] != 'agent' or len(plan.edges[key]) != 1
            or plan.edges[key][0][0] != target):
        return
    import dependencies
    source = run['states'][target]
    try:
        proposal = dependencies.repair(source['output'], node['config']['arg'])
        if proposal:
            value, changes = proposal
            engine.corrected(run['id'], target, plan.nodes[target], source, value, '')
            graph.compute(node, {plan.edges[key][0][1]:value})
            privacy.screen(value)
            return dict(raw=graph.encode(value).decode(), changes=changes,
                        tasks=len({c['task'] for c in changes}))
    except (ValueError, TypeError, UnicodeError, RecursionError):
        return


def _reference_fix(run, key, plan, target):
    """Preview one exact text correction. Never change observed evidence, links or decisions."""
    node = plan.nodes[key]
    if target == key or node['kind'] != 'check' or node['config']['op'] != 'coverage_v1':
        return
    states = run['states']
    links = {port: source for source, port, _ in plan.edges[key]}
    owner = links['approved']
    active = plan.inputs(states, key)
    if (not active or states[key].get('versions') != active[1] or target != links['draft']
            or not _verified(run, plan, owner) or not _verified(run, plan, target)
            or states[target]['versions'].get(plan.coverage[target]) != states[owner]['version']):
        return
    approved = active[0]['approved']
    draft = deepcopy(active[0]['draft'])
    change = None
    try:
        if 'terms' in approved:
            terms = {r['id']: r['text'] for r in approved['terms']}
            lines = draft['document'].splitlines(keepends=True)
            for i, line in enumerate(lines):
                if not line.startswith('['):
                    continue
                marker, sep, value = line[1:].partition('] ')
                if not sep or marker not in terms:
                    return
                before = value.splitlines()[0] if value else ''
                after = terms[marker]
                if before != after:
                    if change:
                        return
                    change = ('terms', marker, 'text', before, after)
                    lines[i] = '[' + marker + '] ' + after + value[len(before):]
            draft['document'] = ''.join(lines)
        else:
            for group, field in [('requirements','text'), ('tests','expected')]:
                expected = {r['id']:r[field] for r in approved[group]}
                for row in draft[group]:
                    before, after = row[field], expected[row['id']]
                    if before != after:
                        if change:
                            return
                        change = (group, row['id'], field, before, after)
                        row[field] = after
        if not change:
            return
        group, entry, field, before, after = change
        engine.corrected(run['id'], target, plan.nodes[target], states[target], draft, '')
        graph.compute(node, dict(approved=approved, draft=draft))
        privacy.screen(draft)
        return dict(group=group, entry=entry, field=field, before=before, after=after,
                    owner=owner, version=states[owner]['version'], raw=graph.encode(draft).decode())
    except (KeyError, ValueError, TypeError, UnicodeError, RecursionError):
        return


def _rounds_at_check(run, key, target):
    count = 1
    for f in reversed(run['states'][target].get('feedback', [])):
        if f['node'] != key:
            break
        count += 1
    return count


def _excerpt(text, limit):
    if not isinstance(text, str):
        text = graph.encode(text).decode()
    return text if len(text) <= limit else text[:limit] + ' … [excerpt]'


def _text_approval(run, plan, owner, target, check_seq):
    """Require the same plain approval on both the author and Check."""
    states, events = run['states'], run['events']
    gate, approved = plan.nodes[owner], states[owner]
    if (engine.answer_gate(gate) or not _verified(run, plan, owner)
            or target in plan.contributors(states, owner)
            or not any(src == owner and port in states[target]['versions']
                       for src, port, _ in plan.edges[target])):
        return
    expected = approved['output']
    if expected != engine.candidate_value(gate, plan.inputs(states, owner)[0]):
        return
    receipts = [e for e in events if e['node'] == owner and e['event'] in ('approve', 'respond')
                and e.get('version') == approved['version']]
    if len(receipts) != 1:
        return
    event = receipts[0]
    seq = event.get('seq')
    waiting = next((e for e in reversed(events) if e['node'] == owner and e['event'] == 'waiting'), {})
    author_start = next((e for e in reversed(events) if e['node'] == target and e['event'] == 'started'), {})
    if (event['event'] != 'approve' or event.get('actor') != 'local operator'
            or event.get('graph') != run['digest'] or type(seq) is not int or not 1 < seq <= len(events)
            or events[seq-1] != event or events[seq-2]['event'] != 'completed'
            or events[seq-2]['node'] != owner or events[seq-2].get('version') != approved['version']
            or waiting.get('candidate') != graph.digest(expected)
            or waiting.get('versions') != approved['versions']
            or author_start.get('versions') != states[target]['versions']
            or author_start.get('attempt') != states[target]['attempts']
            or not 0 < waiting.get('seq', 0) < seq < author_start.get('seq', 0) < check_seq):
        return
    return dict(node=owner, label=gate['label'], version=approved['version'], seq=seq)


def _text_difference(run, plan, key, target):
    """Display only. Compare full values from this failed attempt, never excerpts."""
    states, events = run['states'], run['events']
    node, state = plan.nodes[key], states[key]
    op = node['config'].get('op')
    if (node['kind'] != 'check' or op not in ('equals', 'equals_input')
            or plan.targets.get(key) != target or plan.nodes[target]['kind'] != 'agent'
            or state['status'] != 'failed' or not state.get('denied')
            or state.get('error') != (node['label'] + ' failed')[:240]):
        return
    active = plan.inputs(states, key)
    if (not active or active[1] != state['versions'] or len(active[0]) != (1 if op == 'equals' else 2)
            or not all(isinstance(v, str) for v in active[0].values())
            or graph._compare(node, active[0]) or not _verified(run, plan, target)):
        return
    attempt = [e for e in events if e['node'] == key and e.get('attempt') == state['attempts']
               and e['event'] in ('started', 'error')]
    if ([e['event'] for e in attempt] != ['started', 'error']
            or attempt[0].get('versions') != active[1] or attempt[1].get('error') != state['error']):
        return
    sources = [src for src, port, _ in plan.edges[key] if port in active[1]]
    expected, approval = node['config']['arg'], None
    if op == 'equals_input':
        owners = [src for src in sources if plan.nodes[src]['kind'] == 'human']
        if len(owners) != 1:
            return
        owner = owners[0]
        approval = _text_approval(run, plan, owner, target, attempt[0]['seq'])
        if not approval:
            return
        expected = states[owner]['output']
        sources.remove(owner)
    if len(sources) != 1:
        return
    source, = sources
    field = ''
    if source != target:
        step = plan.nodes[source]
        if (step['kind'] != 'script' or step['config']['op'] != 'field'
                or [src for src, _, _ in plan.edges[source]] != [target]
                or not _verified(run, plan, source)):
            return
        field = step['config']['arg']
        if states[target]['output'].get(field) != states[source]['output']:
            return
    actual = states[source]['output']
    offset = next((i for i, (a, b) in enumerate(zip(expected, actual)) if a != b),
                  min(len(expected), len(actual)))
    start = max(0, offset - 32)

    def snippet(text):
        return dict(length=len(text), start=start, text=text[start:offset + 33])

    return dict(op=op, offset=offset, expected=snippet(expected), actual=snippet(actual),
                field=field, approval=approval)


def _explain_check(run, plan, key, target):
    """Resolve a current, failed comparison through direct field projections only."""
    node = plan.nodes[key]
    config = node['config']
    if target == key or node['kind'] != 'check' or config['op'] not in graph.TEXT_RULES:
        return
    states = run['states']
    active = plan.inputs(states, key)
    if not active or active[1] != states[key]['versions'] or len(active[0]) != 1:
        return
    actual = next(iter(active[0].values()))
    if not isinstance(actual, str) or graph._compare(node, active[0]):
        return
    info = dict(actual=_excerpt(actual, 500), rule=graph.TEXT_RULES[config['op']],
                expected=_excerpt(config['arg'], 500), count=_rounds_at_check(run, key, target),
                rows=[], exceptions=[], version='', field='', origin='', link=None)
    current, route = key, []
    while len(plan.edges[current]) == 1 and len(route) <= 8:
        name = plan.edges[current][0][0]
        if not _verified(run, plan, name):
            return info
        source, step = states[name], plan.nodes[name]
        if step['kind'] == 'agent':
            break
        if (step['kind'] != 'script' or step['config']['op'] != 'field'
                or graph.encode(source['output']) != graph.encode(graph.compute(
                    step, plan.inputs(states, name)[0]))):
            return info
        route.insert(0, step['config']['arg'])
        current = name
    else:
        return info
    if target not in plan.contributors(states, name):
        return info
    info.update(origin=step['label'], field='.'.join(route), version=source['version'])
    if name != target and isinstance(source['output'], dict):
        rows = [dict(field=field, value=_excerpt(val, 3200)) for field, val in source['output'].items()
                if (not route or field != route[0]) and isinstance(val, str) and val.strip()]
        # Prefer an actionable reason over a title or revision label. Never invent one.
        def rank(row):
            concept = row['field'].lower()
            for i, words in enumerate((('limit','repair','fix','reason','correction','action','unresolved','missing'),
                                       ('failure','issue','defect','finding','gap','feedback'),
                                       ('check','conflict','error','discrepancy'))):
                if any(w in concept for w in words):
                    return i
            return 3
        info['rows'] = sorted(rows, key=rank)[:10]
        info['omitted'] = len(rows) - len(info['rows'])
    accepted = []
    for review, port, _ in plan.edges[name]:
        if (port not in source['versions'] or plan.nodes[review]['kind'] != 'review'
                or plan.targets.get(review) != target or review in accepted or not _verified(run, plan, review)):
            continue
        state = states[review]
        if (state.get('target_version') != states[target]['version']
                or graph.digest(state['output']) != graph.digest(states[target]['output'])):
            continue
        accepted.append(review)
        linked = review_links.link(run, plan, review, state['versions'])
        if linked:
            path = review_links.path(plan, review)
            if any(src == path[1] and p in source['versions'] for src,p,_ in plan.edges[name]):
                info['link'] = linked
        if engine.has_review_exception(run, review, state):
            for i, row in enumerate(state['reviews'], 1):
                if (row['pass'] is False and row['version'] == states[target]['version']
                        and row.get('supportingVersion') == state['versions'].get('context')):
                    info['exceptions'].append(dict(label=plan.nodes[review]['label'], number=i,
                        criterion=_excerpt(row['criterion'], 500), feedback=_excerpt(row['feedback'], 2100),
                        evidence=_excerpt(row['evidence'], 500)))
    return info


def _reader_option(run, plan, key, target):
    if key == target or run.get('protocol') not in (2, 3, 4):
        return
    choice = review_links.option(run, plan, key, target)
    if choice:
        return dict(choice=choice, label=plan.nodes[choice['reader']]['label'],
                    review=plan.nodes[choice['review']]['label'],
                    receipt=review_links.link(run, plan, choice['review'],
                                              run['states'][choice['review']]['versions']))


def _local_review(run, key, plan, target, affected):
    """Direct, unconditional checks of the same version that an edit invalidates."""
    if key != target and plan.nodes[key]['kind'] != 'review':
        return None
    states = run['states']
    version = states[target]['version']
    reviews = []
    # Model the same invalidation used by an edit. A reader or other pending
    # predecessor means this is a later review, never an immediate allowance.
    after = {k: engine._ready() if k in affected and k != target else s
             for k, s in states.items()}
    for name, node in plan.nodes.items():
        if (name not in affected or node['kind'] != 'review' or plan.targets.get(name) != target
                or not any(t == target and when == 'always' for t, _, when in plan.edges[name])):
            continue
        inputs = plan.inputs(after, name)
        if not inputs or engine.reviewed(inputs[1]) != version:
            continue
        rows = states[name].get('reviews', [])
        settled = (states[name]['status'] == 'completed' or states[name].get('denied'))
        if not settled or not all(r['version'] == version for r in rows):
            rows = []
        changes, previous = review_rounds.changes(run, name, rows)
        reviews.append(dict(id=name, label=node['label'], checks=len(node['config']['criteria']),
                            changes=changes, previous=previous, rows=rows if name != key else []))
    if not reviews or key != target and not any(r['id'] == key for r in reviews):
        return None
    checks = sum(r['checks'] for r in reviews)
    budget = run.get('callBudget')
    left = budget['maximum'] - budget['used'] if budget else None
    # A spending decision always goes through the ordinary limit hold. Do
    # not predict a hold across a human decision or another ready branch.
    names = {r['id'] for r in reviews}
    ask = (left == 0 and run['status'] == 'failed' and run.get('protocol') == 4
           and not engine.evidence_scope.holds(run) and engine.caps.valid(budget['maximum']+checks)
           and all(states[k]['status'] in engine.DONE for k in plan.nodes if k not in affected)
           and not any(k not in names and after[k]['status'] == 'ready' and plan.inputs(after, k)
                       for k in plan.nodes))
    return dict(reviews=reviews, checks=checks, short=max(0, checks-left) if budget else None,
                canAsk=ask)


def _saved_review_checks(run):
    """Display only. Match an amendment and hold made in one local correction."""
    try:
        events, states = run['events'], run['states']
        edit, limit = events[-2:]
        hold = run['callHold']
        if (run.get('protocol') != 4 or run['status'] != 'limited' or 'usageCredits' in run['grants']
                or edit['event'] != 'amend' or limit['event'] != 'limited'
                or edit['actor'] != 'local operator' or edit['graph'] != run['digest']
                or edit['status'] != 'ready' or limit['node'] != hold['node']
                or limit['hold'] != graph.digest(hold['token'])
                or limit['maximum'] != run['callBudget']['maximum']):
            return
        target = edit['node']
        plan = engine._Plan.for_run(run)
        affected = plan.affected(target)
        start = len(events) - len(affected) - 2
        if (start < 1 or events[start-1].get('status') != 'failed'
                or any(type(e['seq']) is not int or e['seq'] != i
                       for i, e in enumerate(events[start-1:], start))):
            return
        # Reconstruct only the invalidated states, without rerunning any step.
        prior = states.copy()
        for key, event in zip(sorted(affected), events[start:-2]):
            if event['event'] != 'invalidated' or event['target'] != target or event['node'] != key:
                return
            old = prior[key] = event['previous']
            if key != target and states[key] != dict(status='ready', attempts=old['attempts'],
                                                      retries=old['retries'], revisions=old['revisions']):
                return
        before = dict(run, states=prior, events=events[:start], status='failed')
        del before['callHold']
        draft = states[target]
        corrected = engine.corrected(run['id'], target, plan.nodes[target], prior[target],
                                     draft['output'], draft.get('reviewContext', ''))
        if (engine._status(before) != 'failed' or not _verified(before, plan, target)
                or edit['previousVersion'] != prior[target]['version'] or edit['version'] != draft['version']
                or graph.digest(draft) != edit['correction'] or graph.digest(corrected) != edit['correction']):
            return
        group = _local_review(before, target, plan, target, affected)
        if not group or not group['canAsk'] or group['reviews'][0]['id'] != hold['node']:
            return
        # The only runnable steps must still be exactly those direct reviews.
        ready = {k for k in plan.nodes if states[k]['status'] == 'ready' and plan.inputs(states, k)}
        if ready == {r['id'] for r in group['reviews']}:
            return group['checks']
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        return None


def display_hints(result):
    """Add local recovery hints only after the window checks for errors."""
    if (result['status'] not in ('waiting', 'cancelled', 'limited')
            or result['providerHold'] not in ('', 'busy')
            or any(result.get(name) for name in (
                'workerSettling', 'workerActive', 'queuedWork', 'needsRecovery', 'needsBaseline',
                'forkParent', 'forkPending', 'forkWarning', 'recoveryReview', 'replayBlocked'))):
        return
    if result['status'] == 'limited':
        checks = _saved_review_checks(result)
        if checks:
            result['savedReviewChecks'] = checks
    else:
        import evidence_scope
        if evidence_scope.setup_only(result):
            result['setupCorrection'] = True


def _view(run, key, plan, target, affected):
    states = run['states']
    state, source = states[key], states[target]
    steps = [dict(id=k, label=n['label'], kind=n['kind'], status=states[k]['status'],
                  turns=(len(n['config']['criteria']) if n['kind'] == 'review'
                         else int(engine.uses_model(n))))
             for k, n in plan.nodes.items() if k in affected]
    reference = bool(run.get('reference') and plan.nodes[target]['kind'] == 'agent')
    coverage = {}
    reads, current_reads = _reference_usage(run, plan, target, coverage)
    reviews = state.get('reviews', [])
    streaks = _streaks(run, key)
    comparison, recoverable = review_rounds.comparison(run, key, target)
    review = target != key and plan.nodes[key]['kind'] == 'review'
    stage = review_rounds.stage(plan.nodes[target], plan.inputs(states, target)[0],
                                plan.nodes[key]['config']['criteria']) if review else None
    seen = {r['criterion'] for f in source.get('feedback', []) if f['node'] == key
            for r in f['findings']}
    return dict(id=run['id'], node=key, target=target, snapshot=graph.digest(run),
                expected=run['events'][-1]['seq'], label=plan.nodes[key]['label'],
                author=plan.nodes[target]['label'], out=plan.nodes[target]['out'],
                version=source['version'], raw=graph.encode(source['output']).decode(),
                reviews=reviews, problem=state.get('error', ''), revisions=source['revisions'],
                readerCalls=int(bool(review and review_links.path(plan, key))),
                textDifference=_text_difference(run, plan, key, target),
                checkDetail=_explain_check(run, plan, key, target), draftReader=_reader_option(run, plan, key, target),
                denied=target != key, extra=target != key and source['revisions'] >= engine.MAX_REVISIONS,
                repeated=sum(not r['pass'] and r['criterion'] in seen for r in reviews),
                kept=sum(k not in affected and s['status'] == 'completed' for k, s in states.items()),
                affected=steps, budget=run.get('callBudget'), grants=run['grants'],
                exception=(engine.review_exception(run, key, state, run['events'][-1]['seq'])
                           if target != key and plan.nodes[key]['kind'] == 'review' else None),
                approvedEdit=_reference_fix(run, key, plan, target),
                dependencyRepair=_dependency_fix(run, key, plan, target), reference=reference,
                authorTools=(plan.nodes[target]['config'].get('access', {}).get(
                    'tools', ['list_sources', 'search_sources', 'read_source']) if reference else []),
                authorInstructions=plan.nodes[target]['config'].get('prompt', '') if reference else '',
                currentCoverage=coverage or None, reads=reads, currentReads=current_reads,
                previousReceipt=bool(source.get('reviewContext')),
                localReview=_local_review(run, key, plan, target, affected),
                comparison=comparison, restoreReceipt=reference and recoverable,
                stage=stage, recheck=review and run.get('protocol') in (2, 3, 4),
                previousFailed=max(streaks.values(), default=0),
                streaks=[streaks.get(item['criterion'], 0) for item in reviews],
                paused=run['status'] == 'paused')


def _measure(prompt, schema, size):
    privacy.screen([prompt, schema])
    count = len(prompt.encode())
    require(len(graph.encode(schema)) <= graph.SCHEMA_LIMIT,
            'This output schema is too large. Simplify the output fields in an editable copy.')
    require(count <= graph.LIMIT,
            f'This request uses {count:,} bytes, above the 2 MB message size. '
            'Save a local edit or use a smaller starting input.')
    if size is None:
        require(count <= 65536, 'Review this request over 64 KiB in Studio before sending it.')
        return
    size['bytes'] = max(size['bytes'], count)
    size['count'] += int(count > 65536)
    size['bindings'].append(graph.digest([prompt, schema]))


def _check_size(run, plan, target, mode, size=None, grant=None):
    states = run['states']
    if mode == 'revise':
        active = plan.inputs(states, target)
        requests = [(target, active[0], states[target])]
    else:
        requests = []
        for name in sorted(plan.affected(target) - {target}):
            node = plan.nodes[name]
            if not engine.uses_model(node):
                continue
            active = plan.inputs(states, name)
            if not active:
                continue
            if node['kind'] == 'review':
                author = plan.targets[name]
                for i in range(len(node['config']['criteria'])):
                    requests.append((name, active[0], dict(versions=active[1], reviews=[None]*i,
                                                          target_version=states[author]['version'])))
            else:
                requests.append((name, active[0], states[name]))
    for key, values, attempt in requests:
        prompt, schema = engine.model_request(run, plan, key, values, attempt)
        if grant is not None and 'access' in plan.nodes[key]['config']:
            prompt = grant.prepare(run, key, prompt)
        _measure(prompt, schema, size)


def _validate_review(run, key, plan, target):
    state = run['states'][key]
    active = plan.inputs(run['states'], key)
    version = run['states'][target]['version']
    require(active and active[1] == state['versions'] and engine.reviewed(active[1]) == version
            and graph.digest(engine.reviewed(active[0])) == graph.digest(run['states'][target]['output']),
            'The draft or its supporting inputs changed.')
    last = next(e for e in reversed(run['events']) if e['node'] == key)
    history = review_rounds.history(run, key)
    require(history and last['event'] == 'denied' and last['version'] == version
            and graph.encode(history[-1]) == graph.encode(state['reviews'])
            and len(run['events']) == run['events'][-1]['seq']
            and all(r['criterion'] == c and type(r['pass']) is bool
                    and r.get('supportingVersion') == (active[1].get('context') if len(active[1]) == 2 else None)
                    and r.get('reportDigest') == state.get('report', {}).get('digest')
                    and r['feedback'].strip() and r['evidence'].strip()
                    and engine.quoted(r['evidence'], engine.reviewed(active[0]))
                    for r, c in zip(history[-1], plan.nodes[key]['config']['criteria'])),
            'The recorded review is incomplete or changed. Refresh this step.')
    return active[0]


def _recheck(run, data, plan, key, target, receipt, size=None):
    require(key != target and plan.nodes[key]['kind'] == 'review' and not data['raw']
            and 'pauseBeforeReview' not in data and run.get('protocol') in (2, 3, 4),
            'Choose an unchanged draft with failed review findings.')
    values = _validate_review(run, key, plan, target)
    state = run['states'][key]
    seq = data['expected'] + 1
    decision = review_rounds.begin(run, key, seq, data['version'], state['versions'],
                                   state['reviews'], data['note'], receipt)
    for i in decision['remaining']:
        following = dict(state, recheck=dict(decision, remaining=[i]))
        prompt, schema = engine.model_request(run, plan, key, values, following)
        _measure(prompt, schema, size)
    for field in ('error', 'denied', 'token'):
        state.pop(field, None)
    state.update(status='ready', recheck=decision)
    engine._event(run, 'recheck', key, version=data['version'], decision=decision,
                  actor='local operator', graph=run['digest'])
    run.pop('nextStep', None)
    if run['status'] != 'paused':
        run['status'] = engine._status(run)
    return run


def _reconcile(run, data, plan, key, target, size, grant):
    require(data['confirmed'] is True and data['extra'] is False
            and data['version'] == run['states'][target]['version']
            and all(data[f] == '' for f in ('raw','note','query','proof'))
            and not set(data).intersection(('pauseBeforeReview','repeatConfirmed','sourceRequests',
                                             'exception','draftReader')),
            'Confirm a comparison of the unchanged draft and recorded correction only.')
    offer = review_recheck.offer(run, plan, key)
    require(offer and data.get('correction') == offer['ticket'],
            'This comparison is unavailable or has already run. Review the current findings.')
    decision = offer['decision']
    name = decision['audit']
    engine._require_replay_safe(run, plan, set(decision['scope']))
    for _ in engine._invalidate(run, name, decision['scope']):
        pass
    engine._event(run, 'reconcile', key, actor='local operator', graph=run['digest'],
                  version=data['version'], decision=decision)
    run.pop('nextStep', None)
    if run['status'] != 'paused':
        run['status'] = engine._status(run)
    _check_size(run, plan, name, 'revise', size, grant)
    return run


def _accept_findings(run, data, plan, key, target):
    """Release this draft only. Preserve every original verdict and future decision."""
    state = run['states'][key]
    require(plan.nodes[key]['kind'] == 'review' and key != target and state.get('denied')
            and not any(data[f] != '' for f in ('raw', 'note', 'query', 'proof'))
            and not any(f in data for f in ('repeatConfirmed', 'pauseBeforeReview'))
            and run['states'][target]['version'] == data['version']
            and data['extra'] is False and data['confirmed'] is True,
            'Review the failed checks and confirm the unchanged draft.')
    decision = engine.review_exception(run, key, state, data['expected'])
    require(decision['failed'] and graph.encode(data.get('exception')) == graph.encode(decision),
            'Confirm exactly which failed checks to keep with this draft.')
    values = _validate_review(run, key, plan, target)
    state['reviewException'] = decision
    for field in ('error', 'denied', 'token'):
        state.pop(field, None)
    engine._event(run, 'review-exception', key, version=data['version'], decision=decision,
                  actor='local operator', graph=run['digest'])
    engine._complete(run, key, deepcopy(engine.reviewed(values)))
    run.pop('nextStep', None)
    if run['status'] != 'paused':
        run['status'] = engine._status(run)
    return run


def _passage(original, patch):
    """Resolve one literal replacement on an already verified operator version."""
    graph.shape(patch, 'field before after', 'Passage')
    field, before, after = patch['field'], patch['before'], patch['after']
    require(all(type(part) is str for part in (field, before, after))
            and before and before != after and '\r' not in before and '\r' not in after,
            'Choose an exact passage and a different replacement.')
    if type(original) is str:
        require(not field and '\r' not in original, 'Choose the exact text draft.')
        text = original
    else:
        require(type(original) is dict and type(original.get(field)) is str,
                'Choose a text field in the current draft.')
        text = original[field]
    at = text.find(before)
    require(at >= 0 and text.find(before, at + 1) == -1,
            'The passage must match exactly once in the saved version.')
    result = text[:at] + after + text[at+len(before):]
    return result if type(original) is str else {**original, field: result}


def _change(run, data, receipt, size=None, grant=None):
    """Prepare a complete successor in memory before taking a write lock."""
    key, mode, note = data['node'], data['mode'], data['note']
    plan, target, affected = _scope(run, key, data['expected'])
    if 'passage' in data:
        require(mode == 'edit' and data['raw'] == '', 'Choose a single passage or a full edit.')
    if 'reviewLimit' in data:
        group = _local_review(run, key, plan, target, affected)
        require(data['reviewLimit'] is True and mode == 'edit' and not data.get('pauseBeforeReview')
                and group and group['canAsk'], 'Review the current draft and remaining attempts first.')
    if mode == 'reconcile':
        return _reconcile(run, data, plan, key, target, size, grant)
    require('correction' not in data, 'Choose the recorded comparison only.')
    if 'sourceRequests' in data:
        import evidence_requests
        require(mode == 'revise', 'Review sources with the revision instructions.')
        known = evidence_requests.hints(note, context=evidence_requests.owner(run, plan))['suggestions']
    if 'draftReader' in data:
        offer = _reader_option(run, plan, key, target)
        require(mode == 'revise' and offer and data['draftReader'] == offer['choice'],
                'The reader or draft changed. Check the current review before sending.')
    if mode == 'exception':
        return _accept_findings(run, data, plan, key, target)
    require('exception' not in data and mode in ('revise', 'edit', 'recheck') and data['confirmed'] is True,
            'Confirm a correction or a single revision.')
    require(type(note) is str and len(note) <= 4000 and type(data['raw']) is str,
            'Use up to 4,000 characters for the note.')
    require(type(data.get('repeatConfirmed', False)) is bool
            and type(data.get('pauseBeforeReview', False)) is bool
            and (mode == 'edit' or not data.get('pauseBeforeReview')),
            'Confirm the revision or choose to pause after an edit.')
    privacy.screen(note)
    source = run['states'][target]
    version = source['version']
    require(data['version'] == version, 'The selected draft changed.')
    paused = run['status'] == 'paused'
    extra = mode == 'revise' and source['revisions'] >= engine.MAX_REVISIONS
    require(data['extra'] is extra, 'Review and allow one more revision of this exact draft.')
    fields = dict(actor='local operator', graph=run['digest'], note=note)
    if receipt:
        require(plan.nodes[target]['kind'] == 'agent' and 'reference' in run,
                'Choose a draft that has selected documents.')
    if mode == 'recheck':
        return _recheck(run, data, plan, key, target, receipt, size)
    if mode == 'revise':
        require(key != target and not data['raw'], 'Choose a failed review to send back its findings.')
        if not run['states'][key].get('reviews') and not note.strip():
            note = fields['note'] = 'Correct the failed check. ' + run['states'][key]['error'][:1500]
        repair = dict(version=version, extra=extra, localCheck=receipt)
        if 'draftReader' in data:
            repair['draftReader'] = data['draftReader']
        engine.Engine._revise(run, plan, key, note, repair=repair)
        fields.update(repair=graph.digest(repair), extra=extra, version=None, expiresAt=None)
    else:
        value = (_passage(source['output'], data['passage'])
                 if 'passage' in data else graph.loads(data['raw']))
        privacy.screen(value)
        corrected = engine.corrected(run['id'], target, plan.nodes[target], source, value, receipt)
        import evidence_scope
        require(not evidence_scope.citations(run, target, value),
                'Keep the required source citations in this draft or review the scope in Evidence.')
        if data.get('pauseBeforeReview') and not paused:
            paused = True
            run.pop('singleDispatch', None)
            engine._event(run, 'pause', '', status='paused', actor='local operator',
                          graph=run['digest'], note='', version=None, expiresAt=None)
        for _ in engine._invalidate(run, target, affected):
            pass
        run['states'][target] = corrected
        fields.update(previousVersion=version, version=corrected['version'],
                      correction=graph.digest(corrected))
    run.pop('nextStep', None)
    run['status'] = 'paused' if paused else engine._status(run)
    engine._event(run, 'revise' if mode == 'revise' else 'amend',
                  key if mode == 'revise' else target, status=run['status'], **fields)
    if 'sourceRequests' in data:
        evidence_requests.reserve(run, plan, data['sourceRequests'], known=known, after=target)
    if not (paused and mode == 'edit'):
        _check_size(run, plan, target, mode, size, grant)
    if data.get('reviewLimit'):
        # Create a normal hold in the same local write as the edit. No
        # scheduled work and no limit increase until an explicit extension.
        engine.refresh_evidence_limit(run, plan)
        require(run.get('callHold', {}).get('node') in {r['id'] for r in group['reviews']},
                'The next review changed. Refresh the run before saving.')
        run['status'] = engine._status(run)
    return run


def _access(studio, run):
    """Describe this occurrence now. Never issue a grant or probe an account."""
    if 'inference' not in run['grants']:
        return 'ready'
    if 'usageCredits' in run['grants'] or getattr(studio.invoke, 'credits', False):
        return 'credits'
    if getattr(studio, 'provider_error', ''):
        return 'unavailable'
    if run['id'] in studio.active or studio.selecting:
        return 'busy'
    if studio.foreground and trial_state.separated():
        selected = foreground_access.view(studio, key=run['id'], run=run)
        if selected and selected.get('phase') == 'enabled':
            return 'ready'
        if studio.active or studio.builds:
            return 'busy'
        view = foreground_access.view(studio)
        phase = (view or {}).get('phase')
        if phase == 'sending':
            return 'interruption'
        if phase == 'enabled' and not selected:
            return 'unverified'
        return 'unavailable'
    reason = provider_review.reason(studio)
    return ('review' if reason == 'prior_attempt' else
            'busy' if reason == 'busy' else 'unavailable' if reason else 'ready')


def _authorization(studio, run):
    if 'inference' not in run['grants']:
        return None
    studio.inference_route()
    token = foreground_access.token(studio, run['id'], run)
    if token is None:
        require(not (studio.foreground and trial_state.separated()) and not provider_review.reason(studio),
                'Model requests are on hold. Review Settings first. This draft has not changed.')
    require('usageCredits' not in run['grants'] and not getattr(studio.invoke, 'credits', False),
            'This correction requires the included-only route. Review model access before continuing.')
    return token


def _check_tools(studio, data):
    # The window can change tool access without advancing the saved run.
    # A revision binds to the settings the person reviewed, never to a grant
    # supplied by the request. Older clients send no tool comparison.
    if 'workRevision' in data:
        actual = getattr(studio.work_grants.get(data['id']), 'revision', None)
        require(data['workRevision'] == actual,
                'Agent tools changed. Review the latest settings before sending the revision.')


def request(studio, op, data):
    fields = 'id node expected'
    if op != 'repair-preview':
        fields += ' snapshot query'
    if op in ('repair-apply', 'repair-measure'):
        fields += ' version mode note raw extra confirmed proof'
        if op == 'repair-apply' and 'largeRequest' in data:
            fields += ' largeRequest'
        for field in ('repeatConfirmed', 'pauseBeforeReview', 'reviewLimit', 'passage', 'exception', 'sourceRequests', 'draftReader', 'correction', 'workRevision'):
            if type(data) is dict and field in data:
                fields += ' ' + field
    graph.shape(data, fields, 'Run correction')
    key = data['id']
    run = studio.engine.peek(key, activity=True)
    scope = _scope(run, data['node'], data['expected'])
    if op == 'repair-preview':
        view = dict(_view(run, data['node'], *scope), access=_access(studio, run),
                    canMeasure=True, canQueue=not studio.selecting and hasattr(studio, 'turns'))
        if view['checkDetail'] and view['checkDetail']['link']:
            view['historyCompared'] = review_recheck.compared(run['events'], data['node'], view['version'])
            offer = review_recheck.offer(run, scope[0], data['node'])
            if offer:
                view['correction'] = {k:v for k,v in offer.items() if k != 'decision'}
        # Show the cost of sending an unchanged draft before the operator acts.
        # The normal measure and apply checks still bind the actual payload.
        if view['denied'] and view['access'] in ('ready', 'busy'):
            direct = dict(data, version=view['version'], mode='revise', extra=view['extra'],
                          confirmed=True, note='', raw='')
            size = dict(bytes=0, count=0, bindings=[])
            try:
                _change(deepcopy(run), direct, '', size, studio.agent_grants.get(key))
            except ValueError:
                # An unavailable revision must not hide manual editing or a recheck.
                pass
            else:
                if size['count'] == 1:
                    view['defaultRevisionBytes'] = size['bytes']
        return view
    require(graph.digest(run) == data['snapshot'], 'The run has changed. Review the current draft.')
    require(type(data['query']) is str, 'Use a text search.')
    require(op == 'repair-sources' or (op in ('repair-apply', 'repair-measure') and type(data['proof']) is str),
            'Choose a correction.')
    receipt = ''
    complete = same = False
    if op == 'repair-sources' or data['proof']:
        # Recompute from this run. The window cannot assert completeness or freshness.
        result = source_checks.inspect_sources(studio.home, run, data['query'])
        receipt = result['text']
        complete = (result['controlPassed'] and result['receiptHashes'] == 'full'
                    and result['receiptRows'] == result['count'] > 0)
        latest = run['states'][data['node']].get('reviews', [])
        _, prior_checks = review_rounds.evidence(run, data['node'], scope[1])
        same = any(not row['pass'] and prior_checks.get(row.get('recheckedAt')) == receipt
                   for row in latest) or run['states'][scope[1]].get('reviewContext') == receipt
        if op == 'repair-sources':
            # Only preselect the measured section if this exact inventory and both
            # controls were previously supplied here. Never recover old excerpts.
            plain = 'No search requested. No excerpts included.'
            matches = (complete and not data['query'] and receipt.endswith(plain)
                       and any(entry.startswith(receipt[:-len(plain)])
                               for entry in review_rounds.attached(run)))
            return dict(result, proof=graph.digest(result), complete=complete, sameReceipt=same,
                        verifiedPrior=matches)
        require(graph.digest(result) == data['proof'], 'Sources changed. Check the originals again.')
    else:
        require(not data['query'], 'Check your sources first or clear the search.')
    size = dict(bytes=0, count=0, bindings=[])
    updated = _change(deepcopy(run), data, receipt, size, studio.agent_grants.get(key))
    content = {k:v for k,v in data.items() if k != 'largeRequest'}
    binding = graph.digest(['larger-correction-v1', content, size.pop('bindings')])
    if op == 'repair-measure':
        with studio.mutex:
            _check_tools(studio, data)
        return dict(size, receiptBytes=len(receipt.encode()),
                    ticket=binding if size['count'] else '')
    if size['count']:
        require(data.get('largeRequest') == binding,
                f"Review the full {size['bytes']:,}-byte request over 64 KiB before sending it.")
    else:
        require('largeRequest' not in data, 'The request changed. Review the current size.')
    if data.get('reviewLimit'):
        held = dict(node=updated['callHold']['node'], expected=updated['events'][-1]['seq'],
                    checks=_local_review(run, data['node'], *scope)['checks'])
    with studio.mutex:
        require(not studio.stopping and not studio.selecting and key not in studio.active,
                'Studio is busy. Wait for the current step to settle before correcting it.')
        if data.get('reviewLimit'):
            require(not studio.turns.for_run(key),
                    'This run already has queued work. Open Inbox to review it.')
        _check_tools(studio, data)
        manual = _authorization(studio, run)
        if data['mode'] in ('revise', 'recheck') and _previous_failed(run, data['node']) > 1:
            note = bool(data['note'].strip())
            informed = complete and (not same or note) if 'reference' in run else note
            require(informed or data.get('repeatConfirmed') is True,
                    'The same checks failed again. Review the evidence or confirm another attempt.')
        if (data['mode'] == 'revise' and scope[0].nodes[data['node']]['kind'] == 'check'
                and scope[0].nodes[data['node']]['config']['op'] in graph.TEXT_RULES
                and _rounds_at_check(run, data['node'], scope[1]) > 1):
            require(data['note'].strip() or data.get('draftReader') or data.get('repeatConfirmed') is True,
                    'This check failed again. Add findings or confirm another attempt.')
        path = studio.engine._path(key)
        with engine._lock(path.with_suffix('.worker'), wait=False) as idle:
            require(idle, 'This run is active. Pause it before correcting a step.')
            with studio.engine._edit(path) as current:
                require(not current.get('needsBaseline') and graph.digest(current) == data['snapshot'],
                        'This run changed. Open the step and check your changes again.')
                current.clear()
                current.update(updated)
        studio.errors.pop(key, None)
        studio.inbox.cache.clear()
        if data.get('reviewLimit'):
            return dict(id=key, target=scope[1], paused=False, reviewLimit=held)
        if updated['status'] != 'paused' and updated['status'] not in engine.FINAL:
            try:
                studio.schedule(key, False, updated['events'][-1]['seq'], manual=manual)
            except RuntimeError:
                # The journal already contains the correction. Never invite
                # a second submission or retry a dispatch on the user's behalf.
                return dict(id=key, target=scope[1], paused=False, queueFailed=True)
    return dict(id=key, target=scope[1], paused=updated['status']=='paused')
