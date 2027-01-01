"""Bounded what-if projection of a Studio graph. No dispatch, grants or saved state."""
import call_limit
import engine
import evidence_readiness
import gates
import graph
import inspection
import intake
import rehearsal


_UNKNOWN = object()
_REQUIRED = {'only-true', 'only-false'}


def _control(key, node):
    kind = node['kind']
    if kind == 'human':
        kind = 'answer' if engine.answer_gate(node) else 'approval'
    elif kind not in ('input', 'review') or (kind == 'input' and '/' in key):
        return None
    form = node['config'].get('form', {})
    fields = [dict(id=f['id'], kind=f['kind'], label=f['label'], required=f['required'],
                   options=[dict(label=o['label'], value=o['value']) for o in f['options']])
              for f in form.get('fields', [])]
    return dict(id=key, label=node['label'], kind=kind, fields=fields, out=node['out'],
                mode=form.get('mode', ''))


def _data(data):
    graph.require(type(data) is dict and 'graph' in data and data.keys() <=
                  {'graph', 'inputs', 'rawInputs', 'answers', 'samples', 'reviews', 'limit'}
                  and not ('inputs' in data and 'rawInputs' in data)
                  and len(graph.encode(data)) <= rehearsal.REQUEST_BYTES, 'Check the route request.')
    limit = data.get('limit')
    graph.require(limit is None or call_limit.valid(limit), call_limit.LIMIT_ERROR)
    g, _ = rehearsal._prepare(data['graph'], None)
    plan = engine._Plan(g)
    graph.require(len(plan.nodes) <= 256, 'Preview up to 256 expanded steps.')
    roots = graph.input_nodes(g)
    values = rehearsal._mapping(data.get('rawInputs', data.get('inputs', {})), 'inputs')
    graph.require(values.keys() <= roots.keys(), 'Check the sample input names.')
    if 'rawInputs' in data:
        values = inspection.parse_inputs(dict(nodes=[roots[k] for k in values]), values)
    for key, value in values.items():
        graph.require_input(roots[key], value)
    for name, kind in [('answers', 'human'), ('samples', 'agent'), ('reviews', 'review')]:
        for key, value in rehearsal._mapping(data.get(name, {}), name).items():
            node = plan.nodes.get(key)
            graph.require(node and node['kind'] == kind, 'Check the step IDs for ' + name + '.')
            if kind == 'agent':
                engine.validate_agent(node, value)
            elif engine.answer_gate(node):
                graph.require(type(value) is dict, key + ' needs a sample answer object.')
                form = node['config']['form']
                if form['fields']:
                    gates.answers(dict(form=form), value)
                else:
                    graph.require(1 <= len(value) <= gates.MAX_FIELDS and all(graph.slug(k) for k in value),
                                  'Use sample field names for the adaptive answer.')
                    gates._safe(value)
            else:
                graph.require(type(value) is bool, 'Use true or false for ' + key + '.')
    return plan, values


def _route(plan, states, key):
    """Never let a missing Boolean compare unequal to both true and false."""
    guard = plan.guard.get(key)
    if guard and states[guard]['status'] != 'completed':
        return plan.inputs(states, key)
    uncertain = False
    for source, _, when in plan.edges[key]:
        state = states[source]
        if state['status'] != 'completed':
            if state['status'] == 'skipped' and when in _REQUIRED:
                return False
            continue
        value = state['output']
        if when != 'always' and value is _UNKNOWN:
            uncertain = True
        elif when in _REQUIRED and value is not (when == 'only-true'):
            return False
        if key in plan.continue_if_unmatched and value is _UNKNOWN:
            uncertain = True
    return None if uncertain else plan.inputs(states, key)


def _value(plan, key, values, inputs, data, collections):
    """Return action, explanation, result. Unknown data can flow on unconditional wires."""
    node = plan.nodes[key]
    kind, config = node['kind'], node['config']
    unknown = any(v is _UNKNOWN for v in values.values())
    samples = data.get('samples', {})
    if not unknown:
        graph.check_aggregate(values)
    if kind == 'halt':
        return 'halt', 'This branch requests a stop.', _UNKNOWN
    if kind == 'human':
        form = config.get('form')
        if form and not unknown:
            # A guided layout is generated live. Check its fixed fields only.
            if form['mode'] != 'adaptive':
                gates.prepare(dict(form, mode='manual'), values)
        answers = data.get('answers', {})
        if key not in answers:
            return 'hold', 'Wait for a new answer.' if form else 'Wait for approval of this exact output.', _UNKNOWN
        if form:
            message = ('Sample answer only. Live questions can differ.' if form['mode'] == 'adaptive'
                       else 'Resume with the sample answers.')
            return 'resume', message, answers[key]
        if answers[key] is False:
            return 'halt', 'Sample rejection stops the run.', _UNKNOWN
        return 'resume', 'Sample approval forwards this exact input unchanged.', engine.candidate_value(node, values)
    if kind == 'review':
        if not data.get('reviews', {}).get(key, True):
            return 'failed', 'Sample review failed. Revise or recheck before continuing.', _UNKNOWN
        return 'run', 'Assume all criteria pass. Forward the same artifact.', engine.reviewed(values)
    if kind == 'agent':
        if key in samples:
            return 'run', 'Use the supplied sample output.', samples[key]
        return 'run', 'Assume success. The output is unknown.', _UNKNOWN
    if kind in ('program', 'api'):
        if kind == 'program' or graph.live_api(node):
            return 'hold', 'Requires live permission. No code or request ran.', _UNKNOWN
    if kind == 'dynamic':
        return 'hold', 'A generated plan needs review. Its route is unknown.', _UNKNOWN
    if kind == 'input' and '/' not in key and key not in inputs:
        return 'run', 'Assume a valid input. Supply a sample to test its value.', _UNKNOWN
    if unknown:
        if kind == 'check' and config.get('op') == 'sources':
            return 'run', 'Assume the source inventory passes. No document was opened or verified.', _UNKNOWN
        if kind == 'check' or key in plan.until or key in plan.continue_if_unmatched:
            return 'unknown', 'An unknown value determines whether this step passes.', _UNKNOWN
        return 'run', 'Assume the operation succeeds. Its result is unknown.', _UNKNOWN
    status, value = rehearsal._compute(plan, key, node, values, inputs, samples, collections)
    if status == 'blocked':
        return 'hold', 'Needs a live decision.', _UNKNOWN
    return 'run', 'Use the sample API reply.' if kind == 'api' else 'Evaluate locally.', value


def _explain(plan, key, step, states, warn):
    """Describe the wire predicate separately from the name of the receiving port."""
    edges = plan.edges[key]
    missing = []
    matched = []
    inactive = []
    for source, port, when in edges:
        state = states[source]
        value = state['output']
        if port in _REQUIRED and port != when:
            warn(key, '“' + port + '” is a port name. The condition from ' + source + ' is ' + when +
                 '. Check which value should be required.')
        elif when == 'always' and value is False and port in step['ports']:
            warn(key, 'False from ' + source + ' is data here. This wire has no branch condition.')
        if state['status'] == 'blocked':
            missing.append(source)
        elif state['status'] == 'skipped':
            inactive.append(source + ' skipped')
        elif when == 'always':
            continue
        elif value is _UNKNOWN:
            missing.append(source)
        elif value is (when in ('true', 'only-true')):
            matched.append(source + ' matched ' + when)
        else:
            inactive.append(source + ' was ' + str(value).lower() + ' on ' + when)
            if len(edges) > 1 and when in ('true', 'false') and step['ports']:
                warn(key, 'The ' + when + ' branch from ' + source +
                     ' is inactive. Another input keeps this step active. Use only-' + when + ' if required.')
    if step['status'] == 'skip' and inactive:
        step['reason'] = 'Inactive input. ' + ', '.join(inactive[:3]) + '.'
    elif step['status'] == 'unknown' and missing:
        step['reason'] = 'Waiting for ' + ', '.join(missing[:3]) + '.'
    elif step['ports']:
        if matched:
            step['reason'] += ' Condition met. ' + ', '.join(matched[:3]) + '.'
        if inactive:
            step['reason'] += ' Inactive inputs. ' + ', '.join(inactive[:3]) + '.'


def _unused_choices(plan, warn):
    # Report only absence of downstream conditional wires. A value may still
    # inform a prompt or a local operation, neither of which guarantees a route.
    gates_used = {source for edges in plan.edges.values() for source, _, when in edges if when != 'always'}
    for key, node in plan.nodes.items():
        if node['kind'] == 'input' and '/' not in key and node['out'] == 'boolean':
            if not plan.affected(key).intersection(gates_used):
                warn(key, 'No downstream wire branches on a condition. This input can still change the data.')
        elif engine.answer_gate(node):
            fields = node['config']['form']['fields']
            if any(f['kind'] in ('toggle', 'choice', 'multiple') for f in fields):
                if not plan.affected(key).intersection(gates_used):
                    warn(key, 'No downstream wire branches on a condition. Answers may change the content only.')


def _budget(plan, steps, limit):
    costs = {step['id']: step['attempts'] for step in steps}
    base = sum(costs.values())
    criteria = sum(step['attempts'] for step in steps if step['kind'] == 'review')
    targets = {plan.targets[s['id']] for s in steps if s['id'] in plan.targets
               and s['status'] in ('run', 'hold', 'resume', 'failed')}
    revision = max((sum(costs.get(k, 0) for k in plan.affected(t)) for t in targets), default=0)
    return dict(base=base, criteria=criteria, retryLimit=engine.MAX_RETRIES, revisionLimit=engine.MAX_REVISIONS,
                revision=revision, headroom=None if limit is None else limit - base, limit=limit)


def request(data):
    """Project one scenario. Keys for nested controls use expanded engine paths."""
    plan, inputs = _data(data)
    parents, order = rehearsal._order(plan, None)
    collections = intake.collection_inputs(plan)
    states, steps, controls, warnings = {}, [], [], []
    remaining = rehearsal.WORK_BYTES
    display = rehearsal.DISPLAY_BYTES
    stopped = None

    def warn(key, message):
        if len(warnings) < 100:
            warnings.append(dict(id=key, message=message))

    for key in order:
        node = plan.nodes[key]
        kind, config = node['kind'], node['config']
        control = _control(key, node)
        if control:
            display -= len(graph.encode(control))
            graph.require(display >= 0, 'Route display too large. Reduce the form size.')
            controls.append(control)
        step = dict(id=key, label=node['label'], kind=kind, attempts=0, ports=[],
                    join=len(plan.edges[key]) > 1, simulated=any(states[p]['simulated'] for p in parents[key]))
        steps.append(step)
        value = _UNKNOWN
        if stopped:
            status, reason = 'stopped', 'Preview stopped at ' + stopped + '.'
        else:
            active = _route(plan, states, key)
            if active is False:
                status, reason = 'skip', 'An input route is inactive or a stop condition matched.'
            elif active is None:
                reason = 'Waiting for a decision, result or branch value.'
                status = 'unknown'
            else:
                values, versions = active
                step['ports'] = list(versions)
                if engine.uses_model(node):
                    step['attempts'] = len(config['criteria']) if kind == 'review' else 1
                try:
                    status, reason, value = _value(plan, key, values, inputs, data, collections)
                    if value is not _UNKNOWN:
                        size = len(graph.encode(value))
                        remaining -= size
                        graph.require(size <= graph.LIMIT, 'Output too large.')
                except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
                    status, reason, value = 'failed', 'Check sample types, required fields and conditions.', _UNKNOWN
                graph.require(remaining >= 0, 'Use smaller samples for this route.')
                if status == 'halt':
                    stopped = key
                if kind in ('agent', 'review', 'human', 'api', 'dynamic', 'program') or value is _UNKNOWN:
                    step['simulated'] = True
                if type(value) is bool:
                    step['boolean'] = value
        step.update(status=status, reason=reason)
        _explain(plan, key, step, states, warn)
        state = 'completed' if status in ('run', 'resume') else 'skipped' if status == 'skip' else 'blocked'
        states[key] = dict(status=state, simulated=step['simulated'], output=value, version=key)

    _unused_choices(plan, warn)
    evidence_readiness.scenario_resources(plan, steps, collections)
    attempts = _budget(plan, steps, data.get('limit'))
    notes = [
        'Local scenario only. Samples and assumed successes do not test model quality or grant access.',
        'The order follows dependencies. Steps shown after a hold can run only if their own inputs are ready.',
        'Unknown steps have no attempt estimate. A missing input assumes valid data, never a Boolean choice.',
        'Each review criterion uses one model attempt. Tool calls and provider retries are separate.',
        'Revision shows the largest single target rerun on this route. A new result can change the route.',
        'Assumed checks and generated forms can fail in a live run. No tool or service permissions were tested.',
        'Normal retry limits apply per step and revision limits per target. Extra attempts need separate decisions.',
        'Sample approvals never authorize a run. Changed inputs, expired decisions and revised artifacts need fresh review.'
    ]
    if stopped:
        notes.append('This is a dependency order. Parallel steps may already be running at a stop.')
    if attempts['headroom'] is not None and attempts['headroom'] < 0:
        notes.append('The proposed limit cannot cover this route. Counts show demand before the limit pauses work.')
    if len(warnings) == 100:
        notes.append('Only the first 100 warnings are shown.')
    result = dict(steps=steps, controls=controls, warnings=warnings, attempts=attempts, notes=notes)
    graph.require(len(graph.encode(result)) <= rehearsal.DISPLAY_BYTES, 'Route display too large. Reduce the form size.')
    return result
