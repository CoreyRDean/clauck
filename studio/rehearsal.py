"""In-memory evaluation of supplied JSON only. Never create a run or a ticket."""
from graphlib import TopologicalSorter

import engine
import graph as spec
import plan_inspection as inspection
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
    # budget only after parsing, in _preview().
    if 'rawInputs' in data or 'rawSamples' in data:
        spec.require(len(spec.encode(data)) <= REQUEST_BYTES, 'Invalid request size')
    target = data.get('target')
    g, ranks = _prepare(data['graph'], target)
    inputs = data.get('inputs')
    samples = data.get('samples')
    if 'rawInputs' in data:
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
    return _preview(g, inputs, target, samples, ranks)


def _dependencies(plan, key):
    yield from plan.result_starts.get(key, ())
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
    elif kind == 'dynamic':
        if node['config']['generator'] == 'checklist':
            from dynamic_cycle import checklist_size
            count = checklist_size(node, next(iter(values.values())))
            decisions = 'one question' if count == 1 else f'{count} questions'
            return 'blocked', (f'The checklist fits in {count + 3} steps. '
                               f'Run to approve the plan and answer {decisions}. No decisions were recorded.')
        return 'blocked', 'Review the generated plan during a Studio run. No plan was generated.'
    elif kind == 'api':
        if spec.live_api(node):
            return 'blocked', 'Live API calls require approval in Studio. No request was sent.'
        import api_consent
        value = api_consent.sample(node, values)
    elif kind == 'program':
        return 'blocked', 'Scripts need permission in a live Studio run. No code was executed.'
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
    stopped = None
    for key in order:
        node = plan.nodes[key]
        if stopped is not None:
            states[key] = dict(status='cancelled', simulated=False, cause=stopped)
            continue
        active = plan.inputs(states, key)
        simulated = any(states[p]['simulated'] for p in parents[key])
        state = states[key] = dict(simulated=simulated)
        if active is False:
            state.update(status='skipped', reason='This branch was inactive.')
        elif active is None:
            source = next(p for p in parents[key] if states[p]['status'] not in engine.DONE)
            state.update(status='blocked', reason='Waiting for ' + plan.nodes[source]['label'] + '.',
                         cause=states[source].get('cause', source))
        elif node['kind'] == 'halt':
            stopped = key
            state.update(status='halted', reason=node['config']['reason'])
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
                             simulated=simulated or key in samples or node['kind'] == 'api')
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
        if key in plan.until and state['status'] in ('completed', 'failed'):
            active = plan.inputs(states, key)
            if active:
                port, = active[0]
                if port.startswith('pass'):
                    step['passNumber'] = int(port[4:])
                    if state['status'] == 'failed':
                        value = active[0][port]
                        size = len(spec.encode(value))
                        if size <= min(remaining, STEP_BYTES):
                            step['lastResult'] = value
                            remaining -= size
                        else:
                            step['lastResultOmitted'] = True
        if 'output' in state:
            if state['simulated']:
                step.update(status='simulated', reason='Uses the sample API response. No request was sent.'
                            if node['kind'] == 'api' else 'Uses supplied sample values.')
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
    if 'halted' in statuses:
        status = 'halted'
    elif 'failed' in statuses:
        status = 'failed'
    elif 'blocked' in statuses:
        status = 'blocked'
    elif target and states[target]['status'] == 'skipped':
        status = 'skipped'
    else:
        status = 'simulated' if simulated else 'completed'
    report = dict(mode='rehearsal', target=target, status=status, simulated=simulated, steps=steps)
    if status == 'halted':
        key = next(k for k,s in states.items() if s['status'] == 'halted')
        config = plan.nodes[key]['config']
        report['halt'] = dict(node=key, reason=config['reason'], mode=config.get('mode', 'soft'))
    return report


def _prepare(g, target):
    """An unwired Check elsewhere on the canvas cannot affect the selected step."""
    ranks = {}
    inspection.safe_numbers(g)
    if spec.slug(target) and type(g) is dict and type(g.get('nodes')) is list and type(g.get('edges')) is list:
        # Charge the original bytes before setting aside any unfinished steps.
        spec.require(len(spec.encode(g)) <= spec.LIMIT, 'Graph exceeds 2 MB')
        wired = {e[k] for e in g['edges'] if type(e) is dict
                 for k in ('from', 'to') if spec.slug(e.get(k))}
        isolated = [n for n in g['nodes'] if type(n) is dict and n.get('kind') == 'check'
                    and spec.slug(n.get('id')) and n['id'] != target and n['id'] not in wired]
        if isolated:
            for n in isolated:
                spec.shape(n.get('config'), 'op arg', n['id'] + ' config')
                spec.require(spec.string(n['config']['op']) and type(n['config']['arg']) is str,
                             n['id'] + ': check operation and argument')
            omitted = {id(n) for n in isolated}
            # Reserve the same IDs, coordinates and expanded node budget. These
            # stand-ins never reach input parsing, planning or execution.
            counted = [dict(n, kind='input', config={}) if id(n) in omitted else n for n in g['nodes']]
            spec.validate(dict(g, nodes=counted), step_ranks=ranks)
            return dict(g, nodes=[n for n in g['nodes'] if id(n) not in omitted]), ranks
    spec.validate(g, step_ranks=ranks, check_fields=target is None)
    return g, ranks


def preview(graph, inputs, *, target=None, samples=None, result_check=None):
    """Try all steps or one top-level step and its prerequisites without dispatch."""
    g, ranks = _prepare(graph, target)
    return _preview(g, inputs, target, samples, ranks, result_check=result_check)


def _preview(graph, inputs, target, samples, ranks, *, result_check=None):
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
    if target is not None:
        # Collapse repeated instances onto their pinned definitions. Include
        # enclosing Cycles, which can be bypassed by a named exit.
        scope = set()
        for key in parents:
            path = tuple(part.partition(':')[0] for part in key.split('/'))
            scope.update(path[:n] for n in range(1, len(path) + 1))
        spec.validate(graph, check_fields=True, field_scope=scope)
    states = _evaluate(plan, parents, order, inputs, samples)
    # Check the full value before the display limits omit large outputs.
    if result_check:
        key, validate = result_check
        state = states[key]
        if state['status'] == 'completed':
            try:
                validate(state['output'])
            except ValueError as error:
                states[key] = dict(status='failed', simulated=state['simulated'], reason=str(error)[:240])
    report = _report(plan, states, target)
    if result_check:
        # A Halt cancels later work but must not hide earlier failures inside pinned children.
        report['nestedFailures'] = [
            dict(id=k, label=plan.nodes[k]['label'], kind=plan.nodes[k]['kind'],
                 status='failed', reason=s['reason'], sources=[edge[0] for edge in plan.edges[k]])
            for k, s in states.items() if '/' in k and s['status'] == 'failed']
    # Reorder only visible rows, after execution and display budgets are settled.
    report['steps'].sort(key=lambda step: ranks[step['id']])
    return report
