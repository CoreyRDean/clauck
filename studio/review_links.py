"""Current, direct draft-to-reader links. No prompts, notes or grants are exported."""
import evidence_scope
import graph

METHOD = 'direct-context-v1'
GUIDE = ('Use studioReview as Studio journal evidence of data flow. Version IDs identify distinct '
         'step outputs. Compare supportingInputVersion with artifactVersion, not supportingVersion. '
         'draftOnly means the recorded Studio request matched just the reader task, output schema '
         'and this one draft, without tools or other run context. It cannot prove independent '
         'reasoning or provider isolation. A review exception is not a pass. Assess the content and '
         'all unresolved findings. A draft precedes its own review and cannot certify it.\n')


def path(plan, review):
    """Only one dedicated Agent input directly from the actual artifact producer."""
    if plan.nodes[review]['kind'] != 'review':
        return
    ports = {name:src for src, name, _ in plan.edges[review]}
    target = plan.targets.get(review)
    reader = ports.get('context')
    if (not reader or not target or set(ports) != {'artifact', 'context'} or
            ports['artifact'] != target or plan.nodes[reader]['kind'] != 'agent'
            or len(plan.edges[reader]) != 1 or plan.edges[reader][0][0] != target):
        return
    return target, reader


def _empty(plan, reader):
    access = plan.nodes[reader]['config'].get('access')
    return (access is not None and access.get('tools') == [] and access.get('instructions') == []
            and not access.get('mcp'))


def choice(plan, review, target, reader):
    return path(plan, review) == (target, reader) and _empty(plan, reader)


def _current(snapshot, plan, key):
    state = snapshot['states'][key]
    active = plan.inputs(snapshot['states'], key)
    return (state.get('status') == 'completed' and active and active[1] == state['versions']
            and state['version'] == graph.digest([snapshot['id'], key, state['attempts'],
                                                  active[1], state['output']]))


def _receipt(snapshot, plan, key):
    """The wire digest, not a user field or the mere presence of a graph edge."""
    import engine
    state = snapshot['states'][key]
    if 'editedByOperator' in state or state.get('feedback') or state.get('reviewContext'):
        return
    tail = (event for event in reversed(snapshot['events'])
            if event.get('node') == key and event['event'] != evidence_scope.VISIT)
    end, call = next(tail, {}), next(tail, {})
    start = next((e for e in tail if e['event'] == 'started'), {})
    if (end.get('event') != 'completed' or end.get('version') != state['version']
            or call.get('event') != 'inference' or call.get('role') != 'agent'
            or start.get('versions') != state['versions']
            or start.get('attempt') != state['attempts'] or call.get('attempt') != state['attempts']
            or call.get('configuration') != graph.digest(plan.nodes[key]['config'])
            or call.get('response') != graph.digest(state['output'])):
        return
    meta = call['provenance']
    access = plan.nodes[key]['config'].get('access')
    expected = graph.digest(list(engine._request(plan.nodes[key], {}, plan.inputs(snapshot['states'], key)[0])))
    only = (_empty(plan, key) and not any(start.get(k) for k in ('workTools','referenceMode'))
            and not any(call.get(k) for k in ('mcpCalls','evidence'))
            and not meta.get('tools') and not meta.get('mcpTools') and expected == call['request']
            and engine.access_binding(expected, expected, access) == call.get('accessBinding'))
    return dict(draftOnly=only, supportingRequestSHA256=call['request'],
                simulated=bool(meta.get('synthetic') or meta.get('simulated')))


def link(snapshot, plan, review, versions):
    """Require the same phase and a fresh producer result, even for identical content."""
    route = path(plan, review)
    if not route or not snapshot.get('id'):
        return
    target, reader = route
    states = snapshot['states']
    author, context = states[target], states[reader]
    if (not _current(snapshot, plan, target) or not _current(snapshot, plan, reader)
            or versions != {'artifact':author['version'], 'context':context['version']}
            or list(context['versions'].values()) != [author['version']]
            or not plan.inputs(states, review) or plan.inputs(states, review)[1] != versions):
        return
    proof = _receipt(snapshot, plan, reader)
    if not proof:
        return
    return dict(artifactVersion=author['version'], artifactSHA256=graph.digest(author['output']),
                supportingVersion=context['version'], supportingSHA256=graph.digest(context['output']),
                supportingInputVersion=next(iter(context['versions'].values())), **proof)


def option(snapshot, plan, key, target):
    """Offer a narrower context on the next revision only. Do not change reader access."""
    states = snapshot['states']
    found = []
    for name in sorted(plan.contributors(states, key)):
        route = path(plan, name)
        if not route or route[0] != target:
            continue
        reader = route[1]
        if (not _empty(plan, reader) or evidence_scope.packet(snapshot, plan, reader)
                or not link(snapshot, plan, name, states[name].get('versions'))):
            continue
        found.append(dict(review=name, reader=reader))
    return found[0] if len(found) == 1 else None


def selected(snapshot, plan, key):
    if plan.nodes[key]['kind'] != 'agent' or len(plan.edges[key]) != 1:
        return False
    target = plan.edges[key][0][0]
    source = snapshot['states'][target]
    feedback = source.get('feedback')
    if not feedback or 'editedByOperator' in source:
        return False
    scoped = feedback[-1].get('repair', {}).get('draftReader')
    return bool(scoped and scoped['reader'] == key and choice(plan, scoped['review'], target, key))


def applies(snapshot, plan, key):
    if not snapshot.get('id'):
        return False
    kind = plan.nodes[key]['kind']
    if kind == 'review':
        return bool(path(plan, key))
    return kind == 'agent' and (selected(snapshot, plan, key) or any(
        path(plan, src) for src, _, _ in plan.edges[key]))


def request(snapshot, plan, key, values):
    """A downstream Agent must actually receive both the Review and its reader output."""
    import engine
    active = plan.inputs(snapshot['states'], key)
    if not active or graph.digest(values) != graph.digest(active[0]):
        return []
    if plan.nodes[key]['kind'] == 'review':
        receipt = link(snapshot, plan, key, active[1])
        return [receipt] if receipt else []
    ports = {src:port for src, port, _ in plan.edges[key] if port in active[1]}
    results = []
    for name, port in sorted(ports.items()):
        route = path(plan, name)
        if not route or route[1] not in ports or not _current(snapshot, plan, name):
            continue
        review = snapshot['states'][name]
        receipt = link(snapshot, plan, name, review['versions'])
        if (not receipt or review.get('target_version') != receipt['artifactVersion']
                or graph.digest(review['output']) != receipt['artifactSHA256']):
            continue
        rows = review.get('reviews', [])
        if (len(rows) != len(plan.nodes[name]['config']['criteria']) or any(
                r['version'] != receipt['artifactVersion'] or r.get('supportingVersion') != receipt['supportingVersion']
                or r['criterion'] != criterion for r, criterion in zip(rows, plan.nodes[name]['config']['criteria']))):
            continue
        failed = [i for i, r in enumerate(rows, 1) if not r['pass']]
        if bool(failed) != engine.has_review_exception(snapshot, name, review):
            continue
        results.append(dict(receipt, artifactPort=port, supportingPort=ports[route[1]],
                            reviewVersion=review['version'], failedCriteriaForwarded=failed))
        if len(results) == 8:
            break
    return results
