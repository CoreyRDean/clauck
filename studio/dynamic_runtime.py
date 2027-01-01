"""Private, append-only Dynamic Cycle proposals. Only the engine owns dispatch."""
import copy
import re
import secrets

import builder_checks
import dynamic_cycle
import graph
from graph import require


_CHANGED = 'The generated plan or its approval changed. Inspect the original run.'
_REJECTED = 'Plan rejected. Start a new run to generate a different plan.'


def _composition(run, extra=None):
    # A generated definition is another pin beneath its actual invocation,
    # including each containing Repeat level. A name/version must be immutable.
    versions = {}

    def record(g, path):
        identity = (g['name'], g['version'])
        digest = graph.digest(g)
        require(versions.setdefault(identity, digest) == digest,
                'A Cycle name and version already identify different content. Choose a unique version.')
        require(len(path) < 8 and g['name'] not in path,
                'Generated Cycle is recursive or too deep. Use fewer nested Cycles.')
        for package in g['packages'].values():
            record(package, path + [g['name']])

    def ancestors(name):
        g = run['graph']
        result = [g['name']]
        for part in name.split('/')[:-1]:
            parent = next(n for n in g['nodes'] if n['id'] == part.split(':')[0])
            g = g['packages'][parent['config']['pin']]
            result.append(g['name'])
        return result

    record(run['graph'], [])
    definitions = dict(run['dynamic'])
    if extra:
        definitions[extra[0]] = extra[1]
    for name, proposal in definitions.items():
        record(proposal['graph'], ancestors(name))


def _review_type(plan, key):
    kind = plan.nodes[plan.edges[key][0][0]]['out']
    return kind if kind == plan.nodes[key]['out'] else None


def _material(run, plan, key, child, reply, token_hash, repairs, replacement=None, *, recorded=False):
    node = plan.nodes[key]
    current = plan.inputs(run['states'], key)
    require(current and current[1] == run['states'][key]['versions'], _CHANGED)
    values, versions = current
    value, = values.values()
    source = plan.edges[key][0][0]
    source_state = run['states'][source]
    require(source_state['version'] == graph.digest([
        run['id'], source, source_state['attempts'], source_state['versions'], value]), _CHANGED)
    info = dynamic_cycle.admit(node, plan.nodes[source]['out'], child, value=value, recorded=recorded)
    require('inference' not in info['effects'] or 'inference' in run['grants'],
            'The run does not permit generated model steps.')
    require('halt' not in info['effects'] or 'haltParent' in run['grants'],
            'A child Halt needs permission to stop the parent run.')
    info.update(versions=versions, inputDigest=graph.digest(value), tokenHash=token_hash)
    if replacement is not None:
        info['replacement'] = replacement
    if repairs:
        info['repairs'] = repairs
    candidate = graph.digest(['dynamic-v1', run['id'], run['digest'], run['events'][0]['request'],
                              key, info, graph.digest(reply)])
    return dict(info, candidate=candidate, graph=child, reply=reply)


DISCONNECTED = 'One connection has a missing source. Choose a source and preview the replacement.'


def _connect(draft, need, source):
    child = copy.deepcopy(draft)
    choice = {k:need[k] for k in ('target','port','missing')}
    builder_checks.reconnect({'nodes':[]}, child, dict(choice, source=source))
    return child


def _choices(draft):
    # Never propose an edit to a pin, a condition or a named outlet. A possible
    # source must also leave exactly one result at the root of this child.
    need = builder_checks.missing_source({'nodes':[]}, draft)
    if not need:
        return None
    ends = set(graph.interface(draft)[1])
    need['choices'] = [option for option in need['choices'] if len(ends - {option['id']}) == 1]
    return need if need['choices'] else None


def recoverable(reply, node, input_type):
    """Keep only a strict definition with one identifiable break. Never repair it here."""
    try:
        draft = graph.loads(reply['graph'])
        need = _choices(draft)
        if need:
            # Validate the entire structure through an example edit before
            # retaining the broken draft. A later choice is checked anew.
            child = _connect(draft, need, need['choices'][0]['id'])
            dynamic_cycle.admit(node, input_type, child)
            return draft
    except (TypeError, ValueError, KeyError, AttributeError, IndexError, RecursionError, OverflowError):
        pass
    return None


def connection(state, prior):
    if state.get('error') != DISCONNECTED:
        return None
    rejected = state.get('rejectedPlan')
    require(type(rejected) is dict and type(rejected.get('reply')) is dict
            and graph.digest(rejected['reply']) == prior['response'], _CHANGED)
    draft = graph.loads(rejected['reply']['graph'])
    require(graph.encode(draft) == graph.encode(rejected.get('graph')), _CHANGED)
    return _choices(draft)


def propose(run, plan, key, output, emit):
    """Called while committing the generator response. Never execute a proposed graph here."""
    state = run['states'][key]
    agent = plan.nodes[key]['config']['generator'] == 'agent'
    reply = output if agent else None
    child = None
    token = secrets.token_hex(16)
    try:
        repairs = []
        child = dynamic_cycle.decode(reply, repairs, review_type=_review_type(plan, key)) if agent else output
        entry = _material(run, plan, key, child, reply, graph.digest(token), repairs)
        _composition(run, (key, entry))
    except ValueError as exc:
        # Do not quote malformed, model-controlled strings in persisted errors.
        reason = (dynamic_cycle.rejection(reply) if child is None else str(exc))[:240]
        if child is None and agent and str(exc) == 'Unknown endpoint':
            source = plan.edges[key][0][0]
            child = recoverable(reply, plan.nodes[key], plan.nodes[source]['out'])
            if child is not None:
                reason = DISCONNECTED
        if child is not None:
            state['rejectedPlan'] = dict(graph=child, reply=reply)
        state.update(status='failed', error=reason)
        emit(run, 'error', key, attempt=state['attempts'], error=reason, status='failed', provenance=None)
        return
    run['dynamic'][key] = dict(entry, approved=False)
    state.update(status='waiting', candidate=entry['candidate'], token=token)
    emit(run, 'dynamic-proposed', key, **{k: entry[k] for k in ('candidate', 'pin', 'versions', 'tokenHash')})


def _declined_output(events, key, attempt):
    # A preflight failure, provider refusal, interrupted call, or rejected approval
    # must never be mistaken for a completed inference with an invalid child.
    relevant = [e for e in events if e['node'] == key]
    if len(relevant) < 2:
        return None
    result, error = relevant[-2:]
    if (result['event'] != 'inference' or result.get('role') != 'dynamic'
            or error['event'] != 'error' or error.get('status') != 'failed' or not error.get('error')
            or error.get('provenance') is not None or result.get('attempt') != attempt
            or error.get('attempt') != attempt or result['seq'] + 1 != error['seq']
            or not re.fullmatch('[0-9a-f]{64}', result.get('response', ''))):
        return None
    return dict(response=result['response'], failedAt=error['seq'], expected=events[-1]['seq'])


def repair_options(run, plan, key):
    """An affordance only. Recheck all conditions under lock at submission."""
    if (key not in plan.dynamic or key in run['dynamic']
            or plan.nodes[key]['config']['generator'] != 'agent'
            or run['states'][key]['status'] != 'failed' or run.get('needsBaseline')
            or run.get('needsRecovery') or run.get('workerSettling') or run.get('queuedWork')
            or run['status'] not in ('paused', 'failed', 'limited')
            or any(s['status'] in ('running','uncertain') for s in run['states'].values())
            or any(e.get('status') == 'uncertain' for e in run['events'])
            or run.get('halt')):
        return None
    state = run['states'][key]
    prior = _declined_output(run['events'], key, state['attempts'])
    if not prior or state.get('error') != run['events'][prior['failedAt']-1]['error']:
        return None

    options = dict(human=bool(_review_type(plan, key) and plan.nodes[key]['config']['maxSteps'] >= 2),
                   inputType=plan.nodes[plan.edges[key][0][0]]['out'])
    issue = connection(state, prior)
    if issue:
        options['connection'] = issue
    return options


def decide(run, plan, command, key, token, candidate, expected, ready):
    """Consume a decision once. The engine has excluded an active worker."""
    require(key in plan.dynamic and key in run['dynamic'] and type(expected) is int
            and expected == run['events'][-1]['seq'], 'Refresh the run and open the current plan.')
    state = run['states'][key]
    proposal = run['dynamic'][key]
    require(state['status'] == 'waiting' and not proposal['approved']
            and token == state['token'] and candidate == proposal['candidate'], _CHANGED)
    if command == 'dynamic-approve':
        # A pending plan may have been generated by an earlier Studio build.
        graph.validate(proposal['graph'], check_fields=True)
    del state['token']
    if command == 'dynamic-approve':
        proposal['approved'] = True
        plan._expand(key, proposal['graph'])
        for child in plan.nodes:
            if child.startswith(key + '/'):
                require(child not in run['states'], _CHANGED)
                run['states'][child] = ready()
        state['status'] = 'ready'
    else:
        require(command == 'dynamic-reject', _CHANGED)
        state.update(status='failed', error=_REJECTED)
    return dict(candidate=candidate, tokenHash=proposal['tokenHash'], expected=expected)


def _result(run, plan, key, output):
    node = plan.nodes[key]
    dynamic_cycle.validate_result(node, output)
    if node['config']['generator'] == 'checklist':
        value, = plan.inputs(run['states'], key)[0].values()
        require(graph.digest(value) == run['dynamic'][key]['inputDigest'] and output == value['draft'], _CHANGED)


def finish(run, plan, key, complete, emit):
    """Forward a verified child exit. This is not an additional generator attempt."""
    exit_key = plan.exits[key]
    result = run['states'][exit_key]
    # The exit can finish before a parallel stop check or a human decision.
    # Do not release the result to downstream work until the child settles.
    if any(state['status'] not in ('completed', 'skipped') for name, state in run['states'].items()
           if name.startswith(key + '/')):
        return False
    state = run['states'][key]
    try:
        require(result['status'] == 'completed', 'The generated result was skipped. Check the child route.')
        _result(run, plan, key, result['output'])
    except ValueError as exc:
        state.update(status='failed', error=str(exc)[:240])
        emit(run, 'error', key, error=state['error'], status='failed', attempt=state['attempts'], provenance=None)
    else:
        complete(run, key, result['output'])
        run['events'][-1].update(candidate=state['candidate'], resultVersion=result['version'])
    return True


def check_invalidation(run, affected, generators):
    for key in generators.intersection(affected):
        require(not run['states'][key]['attempts'],
                'This change would replace a generated plan. Start a new run instead.')
    for key in run['dynamic']:
        require(run['states'][key]['status'] != 'completed' or not any(
            child.startswith(key + '/') for child in affected),
            'A generated result has already been used. Start a new run instead.')


def resolve(run, plan):
    """Rebuild and verify a frozen overlay. Never generate or open an external resource."""
    try:
        require(plan.dynamic and type(run.get('dynamic')) is dict and
                run['dynamic'].keys() <= plan.dynamic, _CHANGED)
        graph.validate(run['graph'])
        require(run['digest'] == graph.digest(run['graph']) and 'reference' not in run, _CHANGED)
        permissions = graph.effects(run['graph'])
        if 'inference' in permissions and 'usageCredits' in run['grants']:
            permissions.append('usageCredits')
        require(run['grants'] == permissions, _CHANGED)
        for key, entry in run['dynamic'].items():
            child = entry['graph']
            repairs = []
            if plan.nodes[key]['config']['generator'] == 'agent':
                require(graph.encode(dynamic_cycle.decode(entry['reply'], repairs, review_type=_review_type(plan, key))) == graph.encode(child), _CHANGED)
            else:
                require(entry['reply'] is None, _CHANGED)
            item = _material(run, plan, key, child, entry['reply'], entry['tokenHash'], repairs,
                             entry.get('replacement'), recorded=True)
            require(type(entry['approved']) is bool and re.fullmatch('[0-9a-f]{64}', entry['tokenHash'])
                    and graph.encode(entry) == graph.encode(dict(item, approved=entry['approved'])), _CHANGED)
            if entry['approved']:
                plan._expand(key, child)
        _composition(run)
        plan._index()
        verify(run, plan)
    except (KeyError, TypeError, IndexError, StopIteration, AttributeError, RecursionError, OverflowError):
        raise ValueError(_CHANGED) from None


def verify(run, plan):
    """Check the order of generation, approval, every child event and result forwarding."""
    if not plan.dynamic:
        require('dynamic' not in run, _CHANGED)
        return
    require(run['states'].keys() == plan.nodes.keys() and len(plan.nodes) <= 256, _CHANGED)
    started, proposed, decided, approved, finished = set(), set(), set(), set(), set()
    replies, completed, settled = {}, {}, set()
    closed = False
    for seq, event in enumerate(run['events'], 1):
        key, op = event['node'], event['event']
        require(type(event['seq']) is int and event['seq'] == seq, _CHANGED)
        if op in ('halt', 'reject', 'cancel'):
            closed = True
        if key:
            require(key in plan.nodes, _CHANGED)
            if '/' in key:
                prefix = key
                while '/' in prefix:
                    prefix = prefix.rsplit('/', 1)[0]
                    if prefix in plan.dynamic:
                        require(prefix in approved, _CHANGED)
        if op in ('dynamic-proposed', 'dynamic-replaced', 'dynamic-approve', 'dynamic-reject'):
            require(not closed and key in run['dynamic'], _CHANGED)
        if op in ('completed', 'amend'):
            completed[key] = event['version']
            settled.add(key)
        elif op == 'skipped':
            settled.add(key)
        elif op == 'invalidated':
            completed.pop(key, None)
            settled.discard(key)
        if key not in plan.dynamic:
            continue
        state = run['states'][key]
        entry = run['dynamic'].get(key)
        if op == 'started':
            source, port, _ = plan.edges[key][0]
            require(not closed and key not in started and type(event['attempt']) is int
                    and event['attempt'] == 1 and source in completed
                    and event['versions'] == state['versions'] == {port: completed[source]}, _CHANGED)
            started.add(key)
        elif op == 'inference':
            node = plan.nodes[key]
            require(key in started and key not in replies and key not in proposed
                    and node['config']['generator'] == 'agent' and event['role'] == 'dynamic'
                    and event['configuration'] == graph.digest(node['config'])
                    and event['attempt'] == 1 and not event['provenance'].get('tools'), _CHANGED)
            replies[key] = event['response']
        elif op in ('dynamic-proposed', 'dynamic-replaced'):
            require(key in started and key not in proposed and all(
                event[k] == entry[k] for k in ('candidate', 'pin', 'versions', 'tokenHash')), _CHANGED)
            if op == 'dynamic-replaced':
                prior = _declined_output(run['events'][:seq-1], key, 1)
                require(prior and event['actor'] == 'local operator' and event['graph'] == run['digest']
                        and graph.encode(prior) == graph.encode(entry['replacement']) == graph.encode(event['replacement'])
                        and replies.get(key) == prior['response'] and entry['reply'] is not None, _CHANGED)
            else:
                require('replacement' not in entry and 'replacement' not in event
                        and (entry['reply'] is None or replies.get(key) == graph.digest(entry['reply'])), _CHANGED)
            proposed.add(key)
        elif op in ('dynamic-approve', 'dynamic-reject'):
            require(key in proposed and key not in decided and event['actor'] == 'local operator'
                    and event['candidate'] == entry['candidate'] and event['graph'] == run['digest']
                    and type(event['expected']) is int and event['expected'] == seq - 1
                    and event['tokenHash'] == entry['tokenHash'], _CHANGED)
            decided.add(key)
            if op == 'dynamic-approve':
                approved.add(key)
        elif op == 'completed':
            require(key in approved and key not in finished and state['status'] == 'completed', _CHANGED)
            require(all(k in settled for k in plan.nodes if k.startswith(key + '/')), _CHANGED)
            result = run['states'][plan.exits[key]]
            require(result['status'] == 'completed'
                    and event['resultVersion'] == result['version'] == completed.get(plan.exits[key])
                    and result['version'] == graph.digest([run['id'], plan.exits[key], result['attempts'],
                                                            result['versions'], result['output']])
                    and event['candidate'] == entry['candidate']
                    and graph.encode(state['output']) == graph.encode(result['output'])
                    and state['version'] == event['version'] == graph.digest([
                        run['id'], key, 1, state['versions'], state['output']]), _CHANGED)
            _result(run, plan, key, state['output'])
            finished.add(key)
        elif op in ('retry', 'retry-once', 'invalidated'):
            require(key not in started, _CHANGED)
    require(proposed == set(run['dynamic']) and approved == set(plan.exits), _CHANGED)
    for key in plan.dynamic:
        state = run['states'][key]
        require(type(state['attempts']) is int and state['attempts'] == int(key in started)
                and (state['status'] == 'completed') == (key in finished), _CHANGED)
        if key in proposed:
            entry = run['dynamic'][key]
            require(state['candidate'] == entry['candidate'] and entry['approved'] == (key in approved), _CHANGED)
            if key not in decided and not closed:
                require(state['status'] == 'waiting' and graph.digest(state['token']) == entry['tokenHash'], _CHANGED)
            else:
                require('token' not in state and (key in approved or state['status'] in ('failed', 'cancelled')), _CHANGED)
        elif key in started:
            require(state['status'] in ('running', 'failed', 'uncertain', 'cancelled'), _CHANGED)
