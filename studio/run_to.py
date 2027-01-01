"""Prepare a fresh top-level dependency slice. No run, provider or workspace access."""
from copy import deepcopy

import engine
import graph
import plan_inspection as inspection


def _closure(target, dependencies):
    keep, pending = set(), [target]
    while pending:
        key = pending.pop()
        if key not in keep:
            keep.add(key)
            pending.extend(dependencies[key])
    return keep


def plan(data):
    graph.shape(data, 'graph target', 'Run to here')
    source = graph.validate(data['graph'])
    target = data['target']
    parents = {n['id']: [] for n in source['nodes']}
    graph.require(graph.slug(target) and target in parents, 'Choose a top-level step in this Cycle.')
    for edge in source['edges']:
        parents[edge['to']].append(edge['from'])
    keep = _closure(target, parents)
    nodes = [n for n in source['nodes'] if n['id'] in keep]
    pins = {n['config']['pin'] for n in nodes if n['kind'] in ('cycle', 'repeat')}
    original = graph.digest(source)
    suffix = ' · Through ' + target + ' · ' + original[:12]
    scoped = graph.validate(deepcopy(dict(
        source, name=source['name'][:120-len(suffix)] + suffix, nodes=nodes,
        edges=[e for e in source['edges'] if e['to'] in keep],
        packages={p: g for p, g in source['packages'].items() if p in pins})), check_fields=True)

    # A named exit can bypass its container. Never run an entire pinned child
    # for one exit when it would also execute unrelated steps or decisions.
    expanded = engine._Plan(scoped)
    dependencies = {k: [src for src, _, _ in edges] for k, edges in expanded.edges.items()}
    for key, guard in expanded.guard.items():
        dependencies[key].append(guard)
    required = _closure(target, dependencies)
    # Named outlets bypass a bookkeeping container even for a single exit.
    extra = expanded.nodes.keys() - required
    graph.require(all(expanded.nodes[k]['kind'] == 'cycle' and
                      required.issuperset(dependencies[k]) for k in extra),
                  'This output would also run other steps inside a pinned Cycle. '
                  'Rehearse this step or run the full Cycle.')
    return dict(graph=scoped, target=target, originalDigest=original, digest=graph.digest(scoped),
                effects=graph.effects(scoped), plan=inspection.summary(scoped))
