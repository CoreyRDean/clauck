"""Read-only projections. Distinguish a requested source, a span and a supported judgment."""
import agent_access
import engine
import evidence_history
import evidence_readiness
import evidence_requests as requests
import evidence_scope as scope
import graph
import public_research
from graph import require


def targets(plan, run=None, after=''):
    eligible = plan.affected(after) if after else set(plan.nodes)
    result = []
    for key, n in plan.nodes.items():
        if n['kind'] != 'agent' or any(key.startswith(p + '/') for p in plan.dynamic):
            continue
        review = [k for k, t in plan.targets.items() if t == key and plan.nodes[k]['kind'] == 'review']
        result.append(dict(key=key, label=n['label'], reviewers=review,
                           status=run['states'][key]['status'] if run else 'ready', downstream=key in eligible))
    return sorted(result, key=lambda row: (not row['downstream'], row['status'] != 'ready'))


def impact(run, plan, target):
    states = run['states']
    affected = plan.affected(target)
    current = states[target]
    if plan.dynamic:
        import dynamic_runtime
        dynamic_runtime.check_invalidation(run, affected, plan.dynamic)
    require(not any(s['status'] == 'uncertain' for s in states.values()) and not engine.replay_locks(run),
            'Check the unknown outcome before changing evidence. No request was repeated.')
    require(not any(states[k].get('error') == 'service_policy' for k in affected),
            'The provider blocked a request on this branch. Edit the graph before trying again.')
    require(current['status'] != 'skipped' and plan.inputs(states, target) is not False,
            'This branch is skipped. Choose an Agent on the active path.')
    changed, approvals, effects, passed = [], [], [], []
    for name in sorted(affected):
        state, node = states[name], plan.nodes[name]
        if state['status'] == 'ready' and not state.get('attempts'):
            continue
        label = dict(key=name, label=node['label'], status=state['status'], version=state.get('version', ''))
        changed.append(label)
        if node['kind'] in ('human', 'program') or graph.live_api(node) or state.get('reviewException'):
            approvals.append(label)
        if node['kind'] == 'review':
            passed.append(label)
        if node['kind'] == 'program' or graph.live_api(node) or node['config'].get('access', {}).get('mcp'):
            effects.append(label)
    # A request on a clean destination leaves previous decisions alone.
    budget = run.get('callBudget')
    calls = sum(len(plan.nodes[k]['config']['criteria']) if plan.nodes[k]['kind'] == 'review'
                else int(engine.uses_model(plan.nodes[k])) for k in affected)
    return dict(affected=changed, approvals=approvals, reviews=passed, effects=effects,
                calls=calls, remaining=budget['maximum'] - budget['used'] if budget else None,
                retained=[k for k, s in states.items() if s['status'] == 'completed' and k not in affected],
                possible=sorted(affected), invalidates=current['status'] != 'ready' or
                bool(changed and any(s['status'] != 'ready' for k, s in states.items() if k in affected)))


def admit(studio, run):
    if run['status'] in engine.FINAL:
        return 'This run has ended. Its decisions remain bound to the reviewed versions. Start a new run to change evidence.'
    if run.get('needsBaseline') or run.get('needsRecovery') or run.get('halt'):
        return 'Reconcile the saved checkpoint before changing evidence.'
    if engine.replay_locks(run) or any(s['status'] == 'uncertain' for s in run['states'].values()):
        return 'Resolve the interrupted attempt before changing evidence. Nothing was repeated.'
    if run['id'] in studio.active or any(s['status'] == 'running' for s in run['states'].values()):
        return 'A step is active. Pause at a checkpoint before changing evidence.'
    if studio.stopping or studio.turns.for_run(run['id']):
        return 'Finish or remove the queued action before changing evidence.'
    return ''


def readiness(g, plan, inputs, grants, policy, reference, budget, suggestions, terms=None, research=None):
    result = evidence_readiness.inspect(g, inputs=inputs, grants=grants, policy=policy, reference=reference,
                                        budget=budget, requests=suggestions, terms=terms, research=research)
    if research:
        result['research'] = research
    if policy and policy.get('web') and terms == 0 and not research and (
            any(kind != 'original' for kind in result['researchNeeds'].values()) or
            any(item.get('kind') == 'search' for item in suggestions or () if type(item) is dict)):
        result['findings'].insert(0, dict(code='no_terms', level='warning', node='',
            message='Exa is selected, but no public terms were approved.',
            fix='Use supplied material or allow Agents to choose searches for a public topic in Agent tools.'))
    result.update(terms=terms, policy=policy, budget=budget, originals=bool(reference), targets=targets(plan))
    return result


def preflight(data):
    graph.shape(data, 'verb graph inputs grants policy reference budget terms' +
                (' research' if 'research' in data else ''), 'Source preflight')
    g = graph.validate(data['graph'])
    plan = engine._Plan(g)
    require(type(data['inputs']) is dict and type(data['reference']) is bool
            and (data['grants'] is None or type(data['grants']) is list)
            and (data['terms'] is None or type(data['terms']) is int and data['terms'] >= 0),
            'Review the run settings.')
    policy = engine.work_policy(data['policy']) if data['policy'] else None
    research = data.get('research')
    if 'research' in data:
        # Advisory only. The topic and suggested terms stay in the sheet until consent.
        graph.shape(research, 'agents limit', 'Public search plan')
        keys = {public_research.path(k) for k in engine.work_agents(plan)}
        selected = research['agents']
        require(policy and policy['web'] and type(research['limit']) is int
                and 1 <= research['limit'] < policy['calls'] and type(selected) is list and selected
                and all(type(k) is str and k in keys for k in selected)
                and len(set(selected)) == len(selected), 'Review the public search plan.')
    budget = data['budget']
    if budget is not None:
        graph.shape(budget, 'maximum used', 'Model attempts')
        require(all(type(n) is int and n >= 0 for n in budget.values()), 'Check the attempt allowance.')
    input_values = dict(data['inputs'])
    for key, node in graph.input_nodes(g).items():
        if node['out'] == 'boolean' and type(input_values.get(key)) is str:
            value = input_values[key].strip(' \t\n\r')
            if value in ('true', 'false'):
                input_values[key] = value == 'true'
    sources = requests.source_inputs(plan, input_values)
    hints = requests.hints(sources)
    view = readiness(g, plan, input_values, data['grants'], policy, data['reference'],
                     budget, hints['suggestions'], data['terms'], research)
    import capability_preview
    capability_preview.preflight(g, plan, view, input_values, policy, data['terms'], research,
                                 data['reference'], budget, data['grants'] is None)
    if len(sources) < len(input_values):
        view['destinations'] = sorted(input_values.keys() - sources.keys())
    return dict(hints, readiness=view)


def citations(value, marker):
    result = []
    todo = [('$', value)]
    while todo and len(result) < 12:
        path, part = todo.pop()
        if type(part) is dict:
            todo.extend((path + '.' + k, v) for k, v in part.items())
        elif type(part) is list:
            todo.extend((f'{path}[{i}]', v) for i, v in enumerate(part))
        elif type(part) is str and marker in part:
            offset = part.index(marker)
            result.append(dict(field=path, text=part[max(0,offset-260):offset+len(marker)+100],
                               clipped=len(part) > offset + len(marker) + 100 or offset > 260))
    return result


def _shared(row, rows):
    passage = row['passage']
    return [other['source'] for other in rows if other != row and (
        row['origin'] == other['origin'] or
        row['version'] and row['version'] == other['version'] or
        passage and other['passage'] and (passage['contentHash'] == other['passage']['contentHash']
                                          or passage['digest'] == other['passage']['digest']))]


def comparisons(run, rows):
    """Show only the active contributors to this decision, never notes or unrelated branches."""
    comparisons = []
    for row in rows:
        state = run['states'][row['node']]
        item = {k: row[k] for k in ('node', 'source', 'stage', 'claim', 'version', 'passage', 'omissions')}
        comparisons.append(dict(item, output=state.get('version'), shared=_shared(row, rows),
                                cited=citations(state.get('output'), '[' + row['source'] + ']')))
    return comparisons


def provenance(run, plan):
    states = run['states']
    rows = scope.latest(run)
    result = []
    for key, row in rows.items():
        target = row['node']
        state = states[target]
        siblings = _shared(row, rows.values())
        reviews, decisions = [], []
        for name in sorted(plan.affected(target) - {target}):
            s = states[name]
            n = plan.nodes[name]
            if n['kind'] == 'review' and plan.targets.get(name) == target:
                reviews.append(dict(node=name, status=s['status'], manual=bool(s.get('reviewException')),
                    checks=[dict(passed=c['pass'], feedback=c.get('feedback', ''), evidence=c.get('evidence', ''),
                                 version=c.get('version')) for c in s.get('reviews', [])]))
            if n['kind'] == 'human' and s['status'] in ('completed', 'waiting') and (
                    target in plan.contributors(states, name)):
                decisions.append(dict(node=name, status=s['status'], version=s.get('version'),
                                      candidate=graph.digest(s['candidate']) if 'candidate' in s else None))
        result.append(dict(row, unresolved=scope.unresolved(row), shared=siblings, decisions=decisions,
                           output=state.get('version'), reviews=reviews, status=state['status'],
                           cited=citations(state.get('output'), '[' + key + ']')))
    return result


def view(studio, run, plan):
    hints = requests.hints(requests.owner(run, plan))
    seen = scope.latest(run)
    proposals = [s for s in hints['suggestions'] if not any(s['origin'] == v['origin'] for v in run['events']
                                                            if v['event'] == scope.EVENT)]
    grant = studio.work_grants.get(run['id'])
    settings = getattr(grant, 'research', None)
    research = dict(agents=sorted(settings['agents']), limit=settings['limit']) if settings else None
    ready = readiness(run['graph'], plan, run['inputs'], run['grants'], grant.policy if grant else None,
                      'reference' in run, run.get('callBudget'), proposals + [
                          dict(kind=r['kind'], target=r['node'], depth=r['depth']) for r in seen.values()],
                      len(grant.terms) if grant else 0, research)
    ready['targets'] = targets(plan, run)
    if graph.has_access(run['graph']) and not agent_access.connected(studio, run) and run['status'] not in engine.FINAL:
        ready['findings'].insert(0, dict(code='disconnected', level='gap', node='',
            message='The current window has no connected Agent access.',
            fix='Review Agent access before continuing. Reading an excerpt cannot reconnect tools.'))
    history = [e for e in run['events'] if e['event'] in (scope.VISIT, scope.EVENT)]
    sources = provenance(run, plan)
    by_origin = {s['origin']: s for s in hints['suggestions']}
    for row in sources:
        hint = by_origin.get(row['origin'])
        if hint and hint['kind'] == row['kind']:
            row.update(locator=hint['locator'], choices=hint['choices'], risk=hint['risk'])
    return dict(id=run['id'], seq=len(run['events']), name=run['graph']['name'], status=run['status'],
                lock=admit(studio, run), active=run['id'] in studio.active, readiness=ready,
                suggestions=proposals, hidden=hints['hidden'], sources=sources, history=history,
                activity=evidence_history.summarize(run), exceptions=[e['node'] for e in run['events']
                                                                     if e['event'] == 'review-exception'])
