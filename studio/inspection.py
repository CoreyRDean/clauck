"""Read-only views of an immutable plan, proposed inputs and decision evidence."""
import base64
import math

import engine
import graph
import intake
import packet


def safe_numbers(value):
    if isinstance(value, dict):
        for part in value.values():
            safe_numbers(part)
    elif isinstance(value, list):
        for part in value:
            safe_numbers(part)
    elif type(value) in (float, int):
        graph.require(abs(value) <= 9007199254740991 and math.isfinite(value),
                      'Use text for numbers outside the browser safe range')
    return value


def parse_inputs(g, raw):
    nodes = {n['id']: n['out'] for n in g['nodes'] if n['kind'] == 'input'}
    graph.require(type(raw) is dict and raw.keys() == nodes.keys(), 'Check the input names')
    values = {}
    for key, kind in nodes.items():
        text = raw[key]
        graph.require(type(text) is str, 'Expected input text')
        try:
            values[key] = text if kind == 'text' else safe_numbers(graph.loads(text))
        except (ValueError, RecursionError) as exc:
            raise ValueError('Invalid JSON in ' + key + '. ' + str(exc)[:160]) from None
        graph.require(graph.matches(values[key], kind), key + ' requires ' + kind)
    return values


def summary(g):
    plan = engine._Plan(g)
    calls = []
    gates = []
    for key, node in plan.nodes.items():
        if engine.uses_model(node):
            calls.append(dict(node=key, kind='canvas' if node['kind']=='human' else node['kind'],
                              turns=len(node['config']['criteria']) if node['kind'] == 'review' else 1))
        if node['kind'] == 'human':
            gates.append(dict(node=key, prompt=node['config']['prompt'],
                              mode=node['config'].get('form',{}).get('mode','approval')))
    return dict(collections=intake.collection_inputs(plan), turns=sum(x['turns'] for x in calls), calls=calls, gates=gates,
                expanded=len(plan.nodes), revisions=engine.MAX_REVISIONS, retries=engine.MAX_RETRIES)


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
            action = next((e for e in run['events'][event['seq']:] if e['event']=='revise'),None)
            return dict(value=prior, digest=graph.digest(prior), oldStatus=state['status'],
                        note=action['note'] if action and action['node']==node else '',
                        target=event['target'])
    return None


def decision(run, node, token, download=None):
    """Read only the active candidate and checks contributing to this decision."""
    plan = engine._Plan(run['graph'])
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
            graph.require(entry['status'] == 'completed' and
                          [r['criterion'] for r in records] == definition['config']['criteria'] and
                          all(r['pass'] is True and r['version'] == states[plan.targets[key]]['version']
                              for r in records), 'Missing or stale assessment')
            extra = None
            if len(entry['versions'])==2:
                active, pins = plan.inputs(states,key)
                graph.require(pins==entry['versions'] and
                              all(r.get('supportingVersion')==pins['context'] for r in records),
                              'Changed supporting evidence')
                extra = active['context']
            checks.extend(dict(r, node=key) for r in records)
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
                target=plan.targets.get(node), candidate=candidate, versions=versions)


def bundles(run, selected=None, *, each_gate=False):
    """Offer a private final copy only if a human approved the entire archive."""
    graph.require(run['status']=='completed', 'Finish the run before saving the final archive')
    plan = engine._Plan(run['graph'])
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
