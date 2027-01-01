"""Necessary conditions for an output. Never evaluate a workflow to check a route."""
import re

import graph


def required_ports(node):
    """Only named dependencies veto their step in addition to only-true/false."""
    if node['kind'] == 'api':
        import api_call
        return api_call.required_ports(node)
    if node['kind'] == 'program':
        c = node['config']
        return set(c['argv']) | ({c['stdin']} - {'@none', '@all'})
    return set()


def routes(plan, values, conflicts=None):
    """Overapproximate possible data parents. Unknown is never impossible.

    No script, test, model or expression evaluation. Only follow actual Boolean
    inputs through direct pin forwarding. Required wires veto other data.
    """
    alias = {}
    remaining = set(plan.nodes)
    parents, conditional, blocked, known, needs = {}, set(), set(), {}, {}
    while remaining:
        before = len(remaining)
        for key in sorted(remaining):
            wires = plan.edges[key]
            guard = plan.guard.get(key)
            if guard in remaining or any(src in remaining for src, _, _ in wires):
                continue
            remaining.remove(key)
            active, definite, branches = set(), set(), []
            node = plan.nodes[key]
            mandatory = required_ports(node)
            if node['kind'] == 'check' and node['config']['op'] in ('text_receipt', 'coverage_v1'):
                mandatory = {port for _, port, _ in wires}
            cause = None
            required = set(needs.get(guard, ()))
            impossible = guard in blocked
            uncertain = guard in conditional or key in plan.continue_if_unmatched
            for src, port, when in wires:
                gated = when.startswith('only-') or port in mandatory
                flag = alias.get(src, src)
                expected = when in ('true', 'only-true')
                if (src in blocked or (when != 'always' and
                        (known.get(src, expected) != expected or (flag, not expected) in needs[src]))):
                    if gated and conflicts is not None:
                        cause = conflicts.get(src) or cause or (key, flag)
                    impossible |= gated
                    continue
                facts = needs[src] if when == 'always' else needs[src] | {(flag, expected)}
                if gated:
                    required.update(facts)
                branches.append(facts)
                active.add(src)
                if src in conditional or (when != 'always' and src not in known):
                    uncertain |= gated
                else:
                    definite.add(src)
            # A destination needs all gates, plus anything common to every
            # possible activating input. An optional wire alone is not a gate.
            if branches:
                required.update(set.intersection(*branches))
            needs[key] = required
            conflict = min((flag for flag, choice in required if choice and (flag, False) in required), default=None)
            if conflict:
                cause = (key, conflict)
                impossible = True
            parents[key] = active
            if impossible or (wires and not active):
                blocked.add(key)
                if conflicts is not None:
                    prior = {conflicts.get(src) for src, _, _ in wires}
                    if guard in blocked:
                        cause = conflicts.get(guard)
                    elif not cause and len(prior) == 1:
                        cause = prior.pop()
                    conflicts[key] = cause or (key, None)
            elif uncertain or (wires and not definite):
                conditional.add(key)
            if node['kind'] == 'script' and node['config']['op'] == 'template':
                # A wire can activate the template without contributing its content.
                used = set(re.findall(r'\{([\w-]+)\}', node['config']['arg']))
                parents[key] = {src for src, port, _ in wires if port in used and src in active}
            if node['out'] == 'boolean':
                if not wires and node['kind'] == 'input' and type(values.get(key)) is bool:
                    known[key] = values[key]
                elif len(wires) == 1 and (node['kind'] in ('input', 'cycle', 'repeat') or
                                          node['kind'] == 'script' and node['config']['op'] == 'identity'):
                    src = wires[0][0]
                    # The same Boolean can travel under a different child input
                    # name. Never equate two independent tests of the same text.
                    alias[key] = alias.get(src, src)
                    if src in known:
                        known[key] = known[src]
        if len(remaining) == before:
            raise ValueError('Invalid dependency order')
    return parents, conditional, blocked, needs


def has_check(g):
    return (any(n['kind'] == 'check' and n['config']['op'] in ('result', 'text_receipt', 'coverage_v1') for n in g['nodes'])
            or any(has_check(child) for child in g['packages'].values()))


def missing(plan):
    """Report only contradictions, independent of any choice of input values.

    A parent may skip a whole child, including the result obligation. Multiple
    entry children owe a result when at least one entry runs. A deliberate halt
    can also end the plan early. Rehearsal and pure local runs stay available.
    """
    checks = [key for key, n in plan.nodes.items() if n['kind'] == 'check' and n['config']['op'] in ('result', 'text_receipt', 'coverage_v1')]
    if not checks:
        return []
    import engine
    conflicts = {}
    _, conditional, blocked, _ = routes(plan, {}, conflicts)
    effect = any(engine.uses_model(n) or n['kind'] == 'program' or graph.live_api(n)
                 or (n['kind'] == 'dynamic' and n['config']['allowInference'])
                 for n in plan.nodes.values())
    rows = []
    for key in checks:
        source = plan.edges[key][0][0]
        if plan.nodes[key]['config']['op'] in ('text_receipt', 'coverage_v1'):
            source = next((src for src, _, _ in plan.edges[key] if src in blocked), key)
        parent = plan.guard.get(key)
        starts = set(plan.result_starts.get(key, ()))
        if source not in blocked or parent in blocked or (starts and starts <= blocked):
            continue
        optional = bool(plan.halts or parent in conditional or (starts and not starts - conditional - blocked))
        at, flag = conflicts[source]
        reason = (at + ' requires ' + flag + ' to be both true and false.' if flag else
                  'No active input can reach ' + at + '.')
        rows.append(dict(node=key, source=source, conflict=at, flag=flag, conditional=optional,
                         blocked=effect and not optional, message=reason,
                         fix='Review the conditions feeding ' + at + '. Keep the required check on ' + key + '.'))
    return rows
