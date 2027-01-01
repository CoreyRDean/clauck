"""Portable input checks and plan descriptions. No access to a saved run."""
import math

import engine
import graph
import intake
import script_readiness
import result_routes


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
    nodes = graph.input_nodes(g)
    graph.require(type(raw) is dict and raw.keys() == nodes.keys(), 'Check the input names')
    values = {}
    for key, node in nodes.items():
        text = raw[key]
        graph.require(type(text) is str, 'Expected input text')
        try:
            values[key] = text if node['out'] == 'text' else safe_numbers(graph.loads(text))
        except (ValueError, RecursionError) as exc:
            raise ValueError('Invalid JSON in ' + key + '. ' + str(exc)[:160]) from None
        graph.require_input(node, values[key])
    return values


def plan_report(g):
    """Describe an already validated graph. No workspace or account is needed."""
    return dict(digest=graph.digest(g), effects=graph.effects(g), plan=summary(g))


def summary(g):
    plan = engine._Plan(g)
    destinations = script_readiness.destinations(plan)
    missing = result_routes.missing(plan)
    calls = []
    apis = [key for key, node in plan.nodes.items() if graph.live_api(node)]
    gates = []
    for key, node in plan.nodes.items():
        if engine.uses_model(node):
            calls.append(dict(node=key, kind='canvas' if node['kind']=='human' else node['kind'],
                              turns=len(node['config']['criteria']) if node['kind'] == 'review' else 1))
        if node['kind'] == 'human':
            gates.append(dict(node=key, prompt=node['config']['prompt'],
                              mode=node['config'].get('form',{}).get('mode','approval')))
    return dict(collections=intake.collection_inputs(plan), turns=sum(x['turns'] for x in calls), calls=calls, gates=gates,
                inputAliases=graph.input_aliases(g), expanded=len(plan.nodes),
                programs=[key for key, node in plan.nodes.items() if node['kind'] == 'program'],
                **({'apis': apis} if apis else {}),
                **({'resultRoutes': missing} if missing else {}),
                **({'destinations': destinations} if destinations else {}),
                halts=[dict(node=key, mode=plan.nodes[key]['config'].get('mode', 'soft'),
                            reason=plan.nodes[key]['config']['reason']) for key in plan.halts],
                revisions=engine.MAX_REVISIONS, retries=engine.MAX_RETRIES)


def check_start(g):
    """Apply to new work only, after matching any existing occurrence."""
    script_readiness.check_start(g)
    if any(n['config'].get('needs') for n in g['nodes']) or g['packages']:
        require_resources(engine._Plan(g), design=True)
    if result_routes.has_check(g):
        for row in result_routes.missing(engine._Plan(g)):
            if row['blocked']:
                missing = (' needs the text and receipt together' if row['source'] == row['node'] else
                           ' cannot receive ' + row['source'])
                raise ValueError(row['node'] + missing + '. ' + row['message'] + ' ' + row['fix'])


def run_flags(data):
    """Only actual Boolean inputs can prove that a reader cannot run."""
    raw = data.get('rawInputs')
    if raw is None:
        return data.get('inputs') if type(data.get('inputs')) is dict else {}
    return {k: v.strip() == 'true' for k, v in (raw if type(raw) is dict else {}).items()
            if type(v) is str and v.strip() in ('true', 'false')}


def requires_originals(plan, inputs):
    readers = {k for k, n in plan.nodes.items() if n['config'].get('access', {}).get('tools')}
    return bool(readers and readers - result_routes.routes(plan, inputs)[2])


def matches(node, originals, policy, terms, *, design=False):
    """An exact selection is still only eligibility. Never read a file or contact a provider."""
    access = node['config'].get('access')
    policy = policy or {}
    def state(name):
        if name in graph.REFERENCE_TOOLS:
            if access is not None and name not in access['tools']:
                return 'restricted'
            if not originals:
                return 'input' if design else 'originals'
        elif name in graph.RUN_TOOLS:
            if not graph.run_tools(access):
                return 'restricted'
            if not design:
                if name == 'working_files':
                    if not policy.get('files'):
                        return 'files'
                elif not policy.get('web') or not policy.get('research') and (
                        name == 'choose_searches' or not terms):
                    return 'topic' if name == 'choose_searches' else 'search'
        else:
            return 'unsupported'
        return 'eligible' if design else 'selected'

    result = {k:state(k) for k in node['config'].get('needs', {})}
    # Each distinct operation costs at least one tool call. A public topic
    # additionally requires open_task. Avoid counting unused optional tools.
    if not design and policy and graph.run_tools(access):
        required = [k for k in result if node['config']['needs'][k] == 'required' and result[k] == 'selected']
        if len(required) + int(bool(policy.get('research'))) > policy['calls']:
            for k in required:
                result[k] = 'budget'
    return result


def first_missing(node, states):
    return next((k for k in sorted(states) if node['config']['needs'][k] == 'required' and
                 states[k] not in ('eligible', 'selected')), None)


def resources(plan, inputs=None, *, policy=None, terms=0, research=None, reference=False, design=False):
    if not any(n['config'].get('needs') for n in plan.nodes.values()):
        return []
    _, conditional, skipped, _ = result_routes.routes(plan, inputs or {})
    if design:
        reference = not plan.dynamic and '' in intake.collection_inputs(plan).values()
    rows = []
    for key, node in plan.nodes.items():
        needs = node['config'].get('needs')
        if not needs:
            continue
        settings = policy or {}
        if research:
            import re
            eligible = re.sub(r':\d+/', '/', key) in research['agents']
            settings = dict(settings, web=eligible and settings.get('web'), research=eligible)
        states = matches(node, reference, settings, terms, design=design)
        route = 'skipped' if key in skipped else 'conditional' if key in conditional else 'active'
        rows.append(dict(node=key, route=route, states=states, levels=needs,
                         missing=first_missing(node, states) if route != 'skipped' else None))
    return rows


def require_resources(plan, inputs=None, *, unattended=False, **options):
    for row in resources(plan, inputs, **options):
        if row['missing'] and unattended:
            raise ValueError(row['node'] + ' requires ' + graph.NEEDS[row['missing']] +
                             '. Schedules cannot grant Agent tools. Run this workflow manually in Studio.')
        if row['route'] == 'active' and row['missing']:
            raise ValueError(row['node'] + ' requires ' + graph.NEEDS[row['missing']] +
                             '. Review the Agent requirements and run settings. Nothing started.')
