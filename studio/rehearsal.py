"""In-memory evaluation of supplied JSON only. Never create a run or a ticket."""
from graphlib import TopologicalSorter

import engine
import graph as spec
import inspection
import intake


# Expanded graphs can repeat a large value many times. Bound both work and UI data.
WORK_BYTES = 8_000_000
DISPLAY_BYTES = 1_000_000
STEP_BYTES = 128 * 1024
REQUEST_BYTES = 4_100_000  # Same envelope limit as the HTTP handler.


def _mapping(value, name, *, raw=False):
    spec.require(type(value) is dict and all(type(k) is str for k in value),
                 'Supply ' + name + ' as a JSON object.')
    if not raw:
        spec.require(len(spec.encode(value)) <= spec.LIMIT, name + ' exceeds 2 MB.')
    return inspection.safe_numbers(value)


def request(data):
    """Adapter for the local editor. Raw fields use the normal Studio JSON parser."""
    spec.require(type(data) is dict and 'graph' in data and
                 data.keys() <= {'graph', 'inputs', 'rawInputs', 'target', 'samples', 'rawSamples'},
                 'Check the rehearsal request.')
    spec.require(('inputs' in data) != ('rawInputs' in data), 'Choose one input format.')
    spec.require(not ('samples' in data and 'rawSamples' in data), 'Choose one sample format.')
    # Raw JSON fields are escaped in the envelope. Charge the 2 MB input
    # budget only after parsing, in preview().
    if 'rawInputs' in data or 'rawSamples' in data:
        spec.require(len(spec.encode(data)) <= REQUEST_BYTES, 'Invalid request size')
    g = data['graph']
    inputs = data.get('inputs')
    samples = data.get('samples')
    if 'rawInputs' in data:
        spec.validate(g)
        raw = _mapping(data['rawInputs'], 'inputs', raw=True)
        # A single step can be tried without unrelated inputs.
        subset = [n for key, n in spec.input_nodes(g).items() if key in raw]
        inputs = inspection.parse_inputs({'nodes': subset}, raw)
    if 'rawSamples' in data:
        samples = {}
        for key, text in _mapping(data['rawSamples'], 'samples', raw=True).items():
            spec.require(type(text) is str, 'Enter a sample as JSON text.')
            try:
                samples[key] = spec.loads(text)
            except (ValueError, RecursionError):
                raise ValueError('Check the sample JSON for ' + key[:48] + '.') from None
    return preview(g, inputs, target=data.get('target'), samples=samples)


def _dependencies(plan, key):
    if key in plan.guard:
        yield plan.guard[key]
    for source, _, _ in plan.edges[key]:
        yield source


def _order(plan, target):
    # Follow expanded edges so a named outlet never evaluates other child exits.
    pending = [target] if target else list(plan.nodes)
    parents = {}
    while pending:
        key = pending.pop()
        if key not in parents:
            parents[key] = tuple(_dependencies(plan, key))
            pending.extend(parents[key])
    return parents, TopologicalSorter(parents).static_order()


def _compute(plan, key, node, values, inputs, samples, collections):
    kind = node['kind']
    spec.check_aggregate(values)
    if kind == 'input':
        if '/' not in key and key not in inputs:
            return 'blocked', 'Supply a sample input.'
        value = plan.forward(key, values) if '/' in key else inputs[key]
        spec.require_input(node, value)
        if collections.get(key):
            intake.check_sources(value, collections[key])
    elif kind in ('cycle', 'repeat'):
        value = plan.forward(key, values)
    elif kind in ('script', 'check', 'loop'):
        value = spec.compute(node, values)
    elif kind == 'agent':
        if key not in samples:
            return 'blocked', 'This step needs an agent. No model was called.'
        value = samples[key]
    elif kind == 'review':
        return 'blocked', 'Agent review is unavailable in rehearsal.'
    elif kind == 'human':
        return 'blocked', 'A person must decide during a real run.'
    else:
        return 'blocked', 'This step cannot be rehearsed.'
    spec.require(spec.matches(value, node['out']), 'Unexpected output type.')
    return 'completed', inspection.safe_numbers(value)


def _evaluate(plan, parents, order, inputs, samples):
    states = {}
    collections = intake.collection_inputs(plan)
    remaining = WORK_BYTES
    for key in order:
        node = plan.nodes[key]
        active = plan.inputs(states, key)
        simulated = any(states[p]['simulated'] for p in parents[key])
        state = states[key] = dict(simulated=simulated)
        if active is False:
            state.update(status='skipped', reason='This branch was inactive.')
        elif active is None:
            source = next(p for p in parents[key] if states[p]['status'] not in engine.DONE)
            state.update(status='blocked', reason='Waiting for ' + plan.nodes[source]['label'] + '.',
                         cause=states[source].get('cause', source))
        elif remaining <= 0:
            state.update(status='blocked', reason='Use smaller samples or try one step.')
        else:
            values, _ = active
            try:
                status, value = _compute(plan, key, node, values, inputs, samples, collections)
                if status == 'blocked':
                    state.update(status=status, reason=value)
                    continue
                size = len(spec.encode(value))
                spec.require(size <= spec.LIMIT, 'Output exceeds 2 MB.')
                remaining -= size
                if remaining < 0:
                    state.update(status='blocked', reason='Use smaller samples or try one step.')
                    continue
                # Plan.inputs reads versions. They stay local to this evaluation.
                state.update(status='completed', version=key, output=value, outputBytes=size,
                             simulated=simulated or key in samples)
            except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
                message = str(exc)[:240] if isinstance(exc, ValueError) else ''
                state.update(status='failed', reason=message or 'Check this step and its input.')
    return states


def _report(plan, states, target):
    steps = []
    remaining = DISPLAY_BYTES
    for key, node in plan.nodes.items():
        if '/' in key or key not in states:
            continue
        state = states[key]
        step = dict(id=key, label=node['label'], kind=node['kind'],
                    status=state['status'], simulated=state['simulated'])
        steps.append(step)
        if 'output' in state:
            if state['simulated']:
                step.update(status='simulated', reason='Uses a supplied agent sample.')
            size = step['outputBytes'] = state['outputBytes']
            if size <= min(remaining, STEP_BYTES):
                step['output'] = state['output']
                remaining -= size
            else:
                step.update(outputOmitted=True, reason='Output too large to display. Try smaller samples.')
        else:
            cause = state.get('cause')
            if cause:
                step['reason'] = plan.nodes[cause]['label'] + ' · ' + states[cause]['reason']
            else:
                step['reason'] = state['reason']
    simulated = any(s['simulated'] for s in states.values())
    statuses = {s['status'] for s in states.values()}
    if 'failed' in statuses:
        status = 'failed'
    elif 'blocked' in statuses:
        status = 'blocked'
    elif target and states[target]['status'] == 'skipped':
        status = 'skipped'
    else:
        status = 'simulated' if simulated else 'completed'
    return dict(mode='rehearsal', target=target, status=status, simulated=simulated, steps=steps)


def preview(graph, inputs, *, target=None, samples=None):
    """Try all steps or one top-level step and its prerequisites without dispatch."""
    ranks = {}
    spec.validate(inspection.safe_numbers(graph), step_ranks=ranks)
    roots = spec.input_nodes(graph)
    _mapping(inputs, 'inputs')
    spec.require(inputs.keys() <= roots.keys(), 'Check the input names.')
    nodes = {n['id']: n for n in graph['nodes']}
    spec.require(target is None or type(target) is str and target in nodes, 'Choose a step in this Cycle.')
    samples = _mapping({} if samples is None else samples, 'samples')
    for key, sample in samples.items():
        spec.require(key in nodes and nodes[key]['kind'] == 'agent', 'Use samples only for agent steps.')
        engine.validate_agent(nodes[key], sample)
    plan = engine._Plan(graph)
    parents, order = _order(plan, target)
    states = _evaluate(plan, parents, order, inputs, samples)
    report = _report(plan, states, target)
    # Reorder only visible rows, after execution and display budgets are settled.
    report['steps'].sort(key=lambda step: ranks[step['id']])
    return report
