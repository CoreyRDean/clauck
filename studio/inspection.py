"""Read-only views of an immutable plan, proposed inputs and decision evidence."""
import base64
import math

import engine
import graph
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
    return dict(turns=sum(x['turns'] for x in calls), calls=calls, gates=gates,
                expanded=len(plan.nodes), revisions=engine.MAX_REVISIONS, retries=engine.MAX_RETRIES)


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
    checks, bundles, requested = [], [], None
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
            checks.extend(dict(r, node=key) for r in records)
        if definition['kind'] == 'script' and definition['config']['op'] == 'bundle':
            info = entry['output']
            expected, raw = packet.bundle(plan.inputs(states, key)[0])
            graph.require(graph.digest(info) == graph.digest(expected), 'Bundle was changed')
            if download == key:
                requested = dict(data=base64.b64encode(raw).decode(), sha256=info['sha256'])
            bundles.append(dict(node=key, sha256=info['sha256'], bytes=info['bytes']))
    if requested is not None:
        return requested
    graph.require(download is None, 'No such bundle in this decision')
    definition = plan.nodes[node]
    return dict(digest=graph.digest(candidate), graphDigest=run['digest'], checks=checks,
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
