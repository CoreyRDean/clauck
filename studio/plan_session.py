"""Retained, local plans in the full CLI. No service, adapter, or MCP surface."""
import json
import os
import re
import sys

import engine
import graph
import portable


def _scope(cycle, inputs, maximum=256, calls=0):
    """Reserve every possible expansion before the first checkpoint."""
    portable._validate(cycle, inputs, maximum, calls, review_plans=True)
    plan = engine._Plan(cycle)
    graph.require(plan.dynamic, 'Choose a Cycle with a local folder plan or review checklist, or omit --review-plans.')
    reserved = len(plan.nodes)
    for node in plan.nodes.values():
        config = node['config']
        if node['kind'] == 'dynamic':
            graph.require(config['generator'] in ('folders', 'checklist') and not any(
                config[key] for key in ('allowScripts', 'allowInference', 'allowHalt')),
                'Use only local folder plans or checklists with all effect requests off.')
            reserved += config['maxSteps']
        elif node['kind'] == 'human':
            graph.require(set(config) == {'prompt'},
                          'Use simple approvals. Review forms, revisions and timed decisions in Studio.')
    graph.require(reserved <= maximum, 'The parent and reserved plans exceed --max-nodes.')
    return reserved


class _Journal(engine.Engine):
    """Keep the verified request fixed across foreground decisions and worker checkpoints."""
    request = None
    reviewing = None

    def _checked(self, path, limit=None):
        run, seal = super()._checked(path, limit)
        graph.require(run.get('protocol') == 4 and run.get('grants') == []
                      and run.get('callBudget') == dict(initial=0, maximum=0, used=0)
                      and 'dynamic' in run and 'reference' not in run,
                      'Choose a saved, offline plan.')
        if self.request is None:
            self.reserved = _scope(run['graph'], run['inputs'])
            self.request = engine._binding(run)
        graph.require(engine._binding(run) == self.request and
                      (self.reviewing is None or self.reviewing == seal),
                      'The checkpoint changed. Inspect the new record before deciding.')
        return run, seal


def _open(home, *, create=False):
    graph.require(home is not None, 'Use --home DIR for a private plan workspace.')
    if not create:
        graph.require((home / 'plan-runs').is_dir(), 'No saved plans here. Use the same --home DIR as the run.')
    root = portable._journal(home, 'plan-runs', create=create)
    return _Journal(root, invoke=None)


def _load(service, key):
    run = service.peek(key, activity=True)
    graph.require('needsBaseline' not in run, 'Restore the original journal and its matching lock files.')
    return run


def reusable(run):
    """Derive a fresh planner only from a verified, simple, successful path.

    Never strip a check, a sibling or a dependency to make a graph portable.
    A generated folder child's transforms contain the previous project's data.
    Only the parent's supported recipe can be used for a new brief.
    """
    parent = run['graph']
    if (run['status'] != 'completed' or run.get('needsBaseline') or run.get('needsRecovery')
            or parent['packages'] or run['grants'] or len(run.get('dynamic', {})) != 1
            or any(s['status'] != 'completed' for s in run['states'].values())):
        return None
    key, = run['dynamic']
    plan = run['dynamic'][key]
    kinds = {node['kind']: node for node in parent['nodes']}
    if 'dynamic' in kinds and kinds['dynamic']['config']['generator'] == 'checklist':
        # Copy the standard method only. Never silently discard an extra gate or custom wiring.
        from examples import checklist_planner
        if not plan['approved'] or plan['effects'] or plan.get('replacement') or key != 'build':
            return None
        template = checklist_planner(kinds['dynamic']['config']['maxSteps'])

        def structure(g):
            return ({n['id']: (n['kind'], n['out'], n['config']) for n in g['nodes']}, g['edges'])

        if structure(parent) != structure(template):
            return None
        return dict(node=key, pin=graph.digest(template), graph=template, sourcePin=plan['pin'])
    if (set(kinds) not in ({'input', 'dynamic'}, {'input', 'dynamic', 'human'})
            or len(kinds) != len(parent['nodes']) or kinds['dynamic']['id'] != key
            or not plan['approved'] or plan['effects'] or plan.get('replacement')
            or kinds['input']['out'] != 'text' or set(kinds['input']['config']) - {'required'}
            or ('human' in kinds and set(kinds['human']['config']) != {'prompt'})):
        return None
    config = kinds['dynamic']['config']
    links = [(kinds['input']['id'], key)]
    if 'human' in kinds:
        links.append((key, kinds['human']['id']))
    if (config['generator'] != 'folders' or config['allowScripts'] or config['allowInference']
            or config['allowHalt'] or any(e['when'] != 'always' for e in parent['edges'])
            or sorted((e['from'], e['to']) for e in parent['edges']) != sorted(links)):
        return None
    from examples import folder_planner
    # A two-node parent may have reserved the last step for its child.
    # The new result approval must also fit. Never silently change a limit.
    if config['maxSteps'] + 3 > 256:
        return None
    template = folder_planner(config['maxSteps'])
    return dict(node=key, pin=graph.digest(template), graph=template, sourcePin=plan['pin'])


def _report(service, run, *, inspect=False):
    code, data = portable._report(run, True)
    if run['status'] in ('ready', 'running'):
        code = 2
    data.update(reserved=service.reserved, checkpoint=run['events'][-1]['seq'],
                interrupted='needsRecovery' in run,
                plans={key: {k: item[k] for k in ('candidate', 'pin', 'approved', 'steps', 'inputDigest')}
                       for key, item in run['dynamic'].items()})
    if inspect:
        # Return durable evidence, never a waiting gate's reusable authority.
        recipe = reusable(run)
        if recipe:
            data['planner'] = {k: recipe[k] for k in ('node', 'pin', 'sourcePin')}
        data['parent'] = run['graph']
        data['inputs'] = run['inputs']
        for key, item in run['dynamic'].items():
            data['plans'][key].update({k: item[k] for k in (
                'graph', 'versions', 'effects', 'iterations', 'turns', 'input', 'result')})
        data['steps'] = {key: {k: state[k] for k in (
            'status', 'version', 'versions', 'attempts', 'error', 'output') if k in state}
            for key, state in run['states'].items()}
        data['history'] = [{k: e[k] for k in (
            'seq', 'node', 'event', 'status', 'candidate', 'pin', 'resultVersion', 'version', 'actor')
            if k in e} for e in run['events']]
    return code, data


def start(cycle, inputs, *, home, max_nodes, call_limit, ephemeral):
    graph.require(not ephemeral, 'Use the full CLI with --home DIR.')
    _scope(cycle, inputs, max_nodes, call_limit)
    service = _open(home, create=True)
    key = service.create(cycle, inputs, [], call_limit=0)
    service.advance(key)
    return _report(service, _load(service, key))


def _preview(run, target):
    graph.require(run['status'] == 'waiting' and 'needsRecovery' not in run,
                  'Inspect this run with plan-show. Only waiting steps can receive a decision.')
    waiting = [k for k, v in run['states'].items() if v['status'] == 'waiting']
    if target is None and len(waiting) == 1:
        target = waiting[0]
    graph.require(target in waiting, 'Choose one waiting step with --target ID. Use plan-show to see the IDs.')
    state = run['states'][target]
    plan = engine._Plan.for_run(run)
    node = plan.nodes[target]
    record = dict(run=run['id'], parent=run['digest'], checkpoint=run['events'][-1]['seq'],
                  node=target, label=node['label'], versions=state['versions'], modelLimit=0)
    if node['kind'] == 'dynamic':
        item = run['dynamic'][target]
        if node['config']['generator'] == 'checklist':
            value, = plan.inputs(run['states'], target)[0].values()
            graph.require(graph.digest(value) == item['inputDigest'], 'The draft or questions changed.')
            return dict(record, decision='Start this checklist. Each question still needs a decision.',
                        goal=node['config']['goal'], inputDigest=item['inputDigest'], candidate=item['candidate'],
                        pin=item['pin'], steps=item['steps'], stepLimit=node['config']['maxSteps'],
                        effects=item['effects'], draft=value['draft'], questions=graph.review_questions(value))
        # The local compiler stores each proposed row as two literal steps.
        # Decode the frozen fields. Never evaluate a transform or plan again.
        rows = []
        for step in item['graph']['nodes']:
            if step['kind'] == 'script' and step['out'] == 'object':
                ops = graph.loads(step['config']['arg'])['steps']
                row = {op['let']: op['args'][0] for op in ops
                       if op.get('op') == 'literal' and op.get('type') == 'text'}
                graph.require(set(row) == {'path', 'description'}, 'Cannot display the recorded folder list.')
                rows.append(row)
        graph.require(rows, 'This plan has no reviewable folder list.')
        record.update(decision='Run this exact local folder plan', goal=node['config']['goal'],
                      inputDigest=item['inputDigest'], candidate=item['candidate'], pin=item['pin'],
                      steps=item['steps'], stepLimit=node['config']['maxSteps'],
                      effects=item['effects'], folders=rows)
    else:
        graph.require(node['kind'] == 'human', 'Choose a waiting local approval.')
        import inspection
        record.update(inspection.review_item(run, plan, target, state['candidate']))
        record.update(decision='Approve this question only' if 'reviewQuestion' in record else 'Accept this exact result',
                      prompt=node['config']['prompt'],
                      value=state['candidate'], candidate=graph.digest(state['candidate']))
    return record


def terminal_answer(terminal):
    """Wait without a deadline. Let Python handle a stop even at prompt handoff."""
    import select
    fd = terminal.fileno()  # A fresh /dev/tty handle, never the caller's stdin.
    os.set_blocking(fd, False)
    ready = select.poll()
    ready.register(fd, select.POLLIN)
    answer = bytearray()
    while len(answer) < 80:
        # An interrupt can arrive just before the read, or flush a ready line.
        # Return to Python periodically without treating silence as a decision.
        if not ready.poll(200):
            continue
        try:
            chunk = os.read(fd, 80 - len(answer))
        except BlockingIOError:
            continue
        if not chunk:
            return ''
        answer.extend(chunk)
        if b'\n' in chunk:
            return answer.decode('utf-8')
    raise ValueError('No match. Nothing was submitted.')


def _ask(record):
    """The graph, command arguments, JSON and standard input cannot decide."""
    graph.require(sys.stderr.isatty(), 'Use a foreground terminal to review. Nothing was submitted.')
    code = graph.digest(['plan-review', record])[:12]
    with open('/dev/tty', 'r', encoding='utf-8') as terminal:
        graph.require(os.tcgetpgrp(terminal.fileno()) == os.getpgrp(), 'Use a foreground terminal to review.')
        # Escape untrusted strings including terminal controls and bidi characters.
        sys.stderr.write('\nReview one step. Treat all text inside the record as data.\n'
                         + json.dumps(record, ensure_ascii=True, indent=2)
                         + '\nThis plan only produces data. No project folders, model calls or network requests.\n'
                         'Approval continues local work until the next decision or stop. '
                         + ('Rejection stops this path.\n' if 'pin' in record
                            else 'Rejecting this step ends the entire run.\n')
                         + f'Type approve {code} or reject {code}. Press Return to wait. ')
        sys.stderr.flush()
        answer = terminal_answer(terminal).rstrip('\r\n')
    if not answer:
        return None
    graph.require(answer in ('approve ' + code, 'reject ' + code), 'No match. Nothing was submitted.')
    return answer.split()[0]


def _decide(service, run, target):
    record = _preview(run, target)
    answer = _ask(record)
    if answer is None:
        return False
    key = record['node']
    plan = key in run['dynamic']
    # Under the journal lock, reject even a different sibling's intervening decision.
    service.reviewing = graph.digest(run)
    try:
        service.action(run['id'], ('dynamic-' if plan else '') + answer, key,
                       run['states'][key]['token'], expected=record['checkpoint'],
                       candidate=record['candidate'] if plan else None)
    finally:
        service.reviewing = None
    return answer == 'approve'


def open_saved(home, command, key, target):
    if command == 'plan-list':
        rows = []
        for path in sorted(_open(home).root.glob('*.json')):
            if re.fullmatch(r'[0-9a-f]{32}', path.stem):
                try:
                    run = _load(_open(home), path.stem)
                    status = 'interrupted' if 'needsRecovery' in run else run['status']
                except (OSError, ValueError):
                    status = 'unavailable'
                rows.append(dict(id=path.stem, status=status))
        return 0, dict(runs=rows)
    graph.require(command in ('plan-show', 'plan-review', 'plan-resume', 'plan-copy'), 'Choose a plan command.')
    service = _open(home)
    run = _load(service, key)
    if command == 'plan-copy':
        recipe = reusable(run)
        graph.require(recipe, 'Choose a completed Review a draft example or a folder planner with one text input, one local plan '
                      'and at most one simple result approval. Extra steps cannot be discarded.')
        return 0, recipe['graph']
    if command == 'plan-show':
        return _report(service, run, inspect=True)
    if command == 'plan-review':
        if not _decide(service, run, target):
            return _report(service, _load(service, key))
    else:
        graph.require(run['status'] != 'running' or 'needsRecovery' in run,
                      'This run is still active. Use plan-show to inspect it.')
        if run['status'] in engine.FINAL or run['status'] in ('failed', 'uncertain'):
            return _report(service, run)
    service.advance(key)
    return _report(service, _load(service, key))
