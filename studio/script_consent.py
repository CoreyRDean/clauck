"""A live Studio window can release one exact Script or API call attempt.

The journal records what was requested and approved, never a reusable grant.
The scheduler, prompt tools and evidence reader have no execution entry point.
"""
import secrets
import time

import engine
import halts
import foreground_access
import graph
from graph import require
import inspection
import local_script
import privacy


def _view(run, data, kind):
    label = 'API call' if kind == 'api' else 'Script'
    key = data['node']
    seq = run['events'][-1]['seq']
    require(type(data['expected']) is int and data['expected'] == seq
            and run['status'] in ('waiting', 'failed')
            and not run.get('needsBaseline') and not run.get('needsRecovery')
            and 'callHold' not in run and not engine.replay_locks(run)
            and not any(s['status'] in ('running', 'uncertain') for s in run['states'].values()),
            f'Finish or resume this checkpoint and review the {label} again.')
    plan = engine._Plan.for_run(run)
    require(type(key) is str and key in plan.nodes and plan.nodes[key]['kind'] == kind,
            f'Choose a waiting {label}.')
    node, state = plan.nodes[key], run['states'][key]
    require(state['status'] == 'waiting' and state.get('token') and state['token'] == data['token'],
            f'This {label} request has changed.')
    active = plan.inputs(run['states'], key)
    require(active and active[1] == state['versions'], f'{label} inputs changed.')
    values, versions = active
    graph.check_aggregate(values)
    for source, port, _ in plan.edges[key]:
        if port in versions:
            prior = run['states'][source]
            require(versions[port] == graph.digest([run['id'], source, prior['attempts'],
                                                   prior['versions'], prior['output']]),
                    f'{label} input version changed.')
    attempt = state['attempts'] + 1
    if kind == 'api':
        import api_consent
        require(graph.live_api(node), 'A sample cannot request live approval.')
        candidate, expanded, reason = api_consent.proposal(run, key, node, attempt, versions, values)
        require(candidate, reason)
        details = dict(request=expanded, fields=node['config']['fields'],
                       bodyJSON=graph.encode(expanded['body']).decode() if expanded['body'] is not None else '')
    else:
        candidate = engine.program_candidate(run, key, node, attempt, versions)
        config = node['config']
        local_script.validate(node, {p: local_script._TYPES.get(type(v)) for p, v in values.items()})
        raw, argv = local_script._parameters(config, values)
        import script_readiness
        problem = script_readiness.problem(node)
        details = dict(language=config['language'], source=config['source'], timeout=config['timeout'],
                       maxBytes=config['maxBytes'], stdin=raw.decode('utf-8'), argv=argv)
        if problem:
            details['destination'] = problem
    event = next((e for e in reversed(run['events']) if e['node'] == key), None)
    require(event and event['event'] == 'waiting' and event['versions'] == versions
            and event['candidate'] == candidate, f'Check the original {label} request.')
    view = dict(id=run['id'], node=key, expected=seq, token=state['token'], attempt=attempt,
                graph=run['digest'], versions=versions, label=node['label'], out=node['out'],
                material=graph.digest([candidate, seq]), **details)
    return view, node, values


def _claim(studio, path, data, ticket, kind):
    """Leave the write lock only after committing the decision and start together."""
    with studio.engine._edit(path) as run:
        view, node, values = _view(run, data, kind)
        require(not studio.stopping and ticket[0] > time.monotonic()
                and ticket[1] == graph.digest(view) and view['material'] == data['material'],
                'This preview expired or changed. Review the step again.')
        key = data['node']
        state = run['states'][key]
        state.update(status='running', attempts=view['attempt'])
        del state['token']
        run['status'] = 'running'
        if run.pop('nextStep', False):
            run['singleDispatch'] = True
        engine._event(run, 'started', key, attempt=state['attempts'], versions=state['versions'],
                      criterion=None, actor='local operator', expected=view['expected'],
                      approval=view['material'])
    return node, values, view['attempt']


def _execute(studio, path, data, ticket, kind, secret):
    key = data['node']
    node, values, attempt = _claim(studio, path, data, ticket, kind)

    def cancelled():
        with studio.engine._edit(path) as current:
            return studio.stopping or halts.stopped(current, key)

    uncertain = False
    if kind == 'api':
        import api_consent
        output, error, uncertain = api_consent.send(node, values, cancelled, secret)
    else:
        error = None
        try:
            output = local_script.invoke(node, values, cancelled)
            require(graph.matches(output, node['out']) and len(graph.encode(output)) <= graph.LIMIT,
                    'Script · Check the output type and size.')
            inspection.safe_numbers(output)
            privacy.screen(output)
        except ValueError as exc:
            error = str(exc)[:240]
            try:
                privacy.screen(error)
            except privacy.Sensitive:
                error = 'Script · Sensitive output was withheld.'
    with studio.engine._edit(path) as run:
        state = run['states'][key]
        if 'halt' in run:
            halts.settle(run, key, node, result=output if error is None else None,
                         error=error, known=error is None)
            return None
        if run['status'] in engine.FINAL:
            return None
        require(not run.get('needsBaseline') and state['status'] == 'running'
                and state['attempts'] == attempt, 'The approved checkpoint changed.')
        if error is not None:
            state.update(status='uncertain' if uncertain else 'failed', error=error)
            if uncertain:
                state['token'] = secrets.token_hex(16)
            engine._event(run, 'error', key, error=error, status=state['status'], attempt=attempt)
        else:
            engine._complete(run, key, output)
            receipt = 'apiResult' if kind == 'api' else 'scriptResult'
            run['events'][-1][receipt] = graph.digest([data['material'], state['version']])
            halts.check(run, engine._Plan.for_run(run))
            if 'halt' in run:
                return None
        step = run.pop('singleDispatch', False)
        if run['status'] != 'paused':
            status = engine._status(run)
            run['status'] = 'paused' if step and status != 'completed' else status
            engine._event(run, 'settled', status=run['status'])
        if error is None and run['status'] not in engine.FINAL | {'paused', 'uncertain'}:
            return run['events'][-1]['seq'], 'inference' in run['grants']


def _worker(studio, data, ticket, *, kind='program', secret=''):
    rid = data['id']
    try:
        path = studio.engine._path(rid)
        with engine._lock(path.with_suffix('.worker'), wait=False) as idle:
            require(idle, 'The run is busy.')
            continuation = _execute(studio, path, data, ticket, kind, secret)
        with studio.mutex:
            studio.errors.pop(rid, None)
            if continuation is not None and not studio.stopping:
                # Reuse the normal route and original grants. This approval
                # cannot authorize a model, another request, or a later run.
                expected, inference = continuation
                manual = foreground_access.token(studio, rid) if inference else None
                studio.schedule(rid, False, expected, manual=manual)
    except Exception as exc:
        label = 'API' if kind == 'api' else 'Script'
        studio.errors[rid] = f'{label} worker stopped. Inspect the saved checkpoint. ' + type(exc).__name__
    finally:
        with studio.mutex:
            studio._drained(rid)


def request(studio, op, data):
    """Called only by the authenticated local window dispatcher."""
    require(op in ('program-preview', 'program-run', 'api-preview', 'api-run'), 'Choose a review operation.')
    kind, action = op.split('-')
    preview = action == 'preview'
    label = 'API call' if kind == 'api' else 'Script'
    data = dict(data)
    secret = data.pop('secret', '') if op == 'api-run' else ''
    graph.shape(data, 'id node token expected' + ('' if preview else ' ticket material confirmed'), label)
    rid = data['id']
    with studio.mutex:
        require(not studio.stopping and not studio.selecting and type(rid) is str and rid not in studio.active,
                f'Wait for this run to settle, then review the {label}.')
        run = studio.engine.peek(rid, activity=True)
        view, node, _ = _view(run, data, kind)
        now = time.monotonic()
        tickets = studio.api_previews if kind == 'api' else studio.program_previews
        if preview:
            if len(tickets) >= 32:
                del tickets[next(iter(tickets))]
            token = secrets.token_hex(32)
            tickets[token] = (now + 300, graph.digest(view))
            return dict(view, ticket=token)
        if kind == 'api':
            import api_call
            api_call.validate_secret(node, secret)
        require(data['confirmed'] is True and type(data['ticket']) is str,
                'Confirm sending this request once.' if kind == 'api' else
                'Confirm running the displayed code once as your Mac user.')
        ticket = tickets.pop(data['ticket'], None)
        require(ticket and ticket[0] > now and ticket[1] == graph.digest(view)
                and view['material'] == data['material'], f'Review the current {label} and inputs again.')
        if kind == 'program' and view.get('destination'):
            raise ValueError(view['destination']['message'])
        studio.active[rid] = 1
        try:
            if kind == 'api':
                studio.pool.submit(_worker, studio, data, ticket, kind=kind, secret=secret)
            else:
                studio.pool.submit(_worker, studio, data, ticket)
        except RuntimeError:
            studio._drained(rid)
            raise ValueError(f'Studio is closing. Review this {label} again after opening it.') from None
    return dict(id=rid, node=data['node'])
