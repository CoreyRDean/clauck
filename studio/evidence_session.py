"""Window-only source review. Durable observations never become durable capabilities."""
from contextlib import contextmanager
import secrets
import threading
import time

import engine
import evidence_reader as reader
import evidence_report as report
import evidence_requests as requests
import evidence_scope as scope
import graph
import privacy
from graph import require


_STALE = 'This run changed. Review the current decisions before applying this source.'
_EXPIRED = 'This private preview expired or was used. Open Evidence and confirm the source again.'
_BUSY = 'A step is active. Pause this run at a checkpoint before changing its decisions.'


def _prior(run, source):
    require(type(source) is str, 'Choose a source.')
    row = scope.latest(run).get(source)
    require(not source or row, _STALE)
    return row


def _target(plan, target):
    return next((row for row in report.targets(plan) if row['key'] == target), None)


def _changed(run, old):
    return old['seq'] != len(run['events']) or old['digest'] != run['digest']


def _usable(studio, run):
    reason = report.admit(studio, run)
    require(not reason, reason)
    require(run.get('protocol') in (3, 4), 'Start a new run to review evidence with this journal format.')


def _current(studio, state):
    run = studio.engine.peek(state['id'], activity=True)
    require(not _changed(run, state), _STALE)
    _usable(studio, run)


def _note(value, required=False):
    require(type(value) is str and len(value.encode()) <= 1200 and (not required or value.strip()),
            'Describe the limit or resolution in up to 1200 bytes.')
    privacy.screen(value)
    return value.strip()


def _visit(studio, state, step, detail, *, version=''):
    key = state['id']
    with studio.engine._edit(studio.engine._path(key)) as run:
        require(not run.get('needsBaseline') and run['digest'] == state['digest'], _STALE)
        if step == 'opening':
            _usable(studio, run)
            require(not _changed(run, state), _STALE)
        require(sum(e['event'] == scope.VISIT for e in run['events']) < 512, 'Inspection limit reached.')
        # A late result must never change a reviewed or replaced branch.
        if step != 'opening' and run['status'] in engine.FINAL:
            raise ValueError('This run ended during inspection. Its accepted result is unchanged.')
        row = state['row']
        engine._event(run, scope.VISIT, state['target'], actor='local operator', visit=state['visit'],
                      step=step, source=row['source'], origin=row['origin'], kind=row['kind'],
                      version=version, detail=detail[:1600])
        event = run['events'][-1]
        event['binding'] = scope.commitment(run, event)
        scope.verify(run, engine._Plan.for_run(run))
        # A receipt can arrive after another decision. Preserve the observation,
        # but never roll the preview forward over that intervening decision.
        if state['seq'] + 1 == event['seq']:
            state['seq'] = event['seq']
        else:
            state['stale'] = True
    studio.inbox.cache.clear()


def _open(studio, state):
    row, address = state['row'], state['address']
    _visit(studio, state, 'opening', row['title'] + ' · ' + row['scope'])
    try:
        index = reader.inventory(row, address, lambda:studio.stopping)
        digest = reader.summary(index)
        privacy.screen([digest, index['entries']])
        require(digest['available'], 'No readable text. Choose a specific original or supply reviewed text.')
    except (OSError, ValueError) as error:
        message = str(error) if isinstance(error, ValueError) and not isinstance(error, UnicodeError) else (
            'Cannot open this source. Check its path, version and file access.')
        _visit(studio, state, 'failed', message)
        raise ValueError(message) from None
    _visit(studio, state, 'opened', f"{digest['available']} available of {digest['total']} · "
           f"{digest['bytes']} text bytes. " + ' '.join(digest['omissions']), version=index['version'])
    require(not state.get('stale'), _STALE)
    state.update(index=index, reads=0, phase='locate', passage=None)
    return dict(digest, entries=index['entries'], omissions=index['omissions'] or digest['omissions'])


def _locate(studio, state, data):
    index, row = state['index'], state['row']
    limit = 12 if row['depth'] == 'deep' else 3
    require(state['reads'] < limit, 'This inspection reached its limit. Narrow the source or start a new inspection.')
    state['reads'] += 1
    result = reader.locate(row, state['address'], index, data['name'], data['term'], data['offset'], data['size'])
    p, s = result['passage'], result['search']
    message = f"Inspected {s['scanned']} of {s['eligible']} items. "
    if p:
        message += scope.inspection_detail(p)
        require(len(message) <= 1600, 'This location is too long for an exact receipt. Choose a shorter path.')
    else:
        message += 'No matching text in this scope.'
    _visit(studio, state, 'inspected', message, version=index['version'])
    state.update(passage=p, omissions=result['omissions'])
    return dict(result, remaining=limit-state['reads'])


def _propose(studio, run, plan, data):
    graph.shape(data, 'verb id seq target source purpose spec', 'Source proposal')
    require(type(data['seq']) is int and data['seq'] == len(run['events']), _STALE)
    _usable(studio, run)
    target, purpose = data['target'], data['purpose']
    audience = _target(plan, target)
    require(audience, 'Choose an authored Agent as the destination.')
    prior = _prior(run, data['source'])
    require(not prior or prior['node'] == target, 'Use the original destination for this correction.')
    require(purpose in ('inspect', 'requested', 'declined', 'deferred', 'exception', 'resolve'),
            'Select an inspection or an evidence decision.')
    if purpose == 'inspect':
        row, address, access = reader.spec(data['spec'], prior)
    elif prior:
        require(data['spec'] is None, 'Review the recorded source before changing its status.')
        if purpose == 'resolve':
            require(prior['stage'] == 'conflict', 'Review the current conflict.')
        row, address, access = prior, '', 'This decision does not open anything.'
    else:
        require(purpose in ('requested', 'declined', 'deferred'), 'Review the missing source first.')
        spec = data['spec']
        graph.shape(spec, 'kind locator ref excluded depth required', 'Requested source')
        require(type(spec['locator']) is str and spec['kind'] in scope.KINDS
                and 0 < len(spec['locator'].encode()) <= 1024 and spec['locator'].isprintable()
                and type(spec['ref']) is str and type(spec['excluded']) is list
                and len(spec['excluded']) <= 24 and all(type(n) is str for n in spec['excluded'])
                and spec['depth'] in ('light', 'deep') and type(spec['required']) is bool,
                'Review the source and its limits.')
        privacy.screen(spec)
        if spec['locator'].startswith(('http:', 'https:')):
            require(not any(x in spec['locator'] for x in ('?', '#', '@')), 'Remove private URL parameters.')
        row = requests.description(spec['kind'], spec['locator'], spec['ref'], spec['excluded'])
        row.update(depth=spec['depth'], required=spec['required'])
        address, access = '', 'No file or page will open.'
    if purpose == 'inspect' or not prior:
        requests.protect_exclusions(run, row)
        if row['kind'] == 'repo':
            for mention in requests.hints(requests.owner(run, plan))['suggestions']:
                if mention['origin'] == row['origin'] and mention['kind'] == 'repo':
                    require(set(mention['excluded']) <= set(row['excluded']),
                            'Keep the excluded refs from the original request.')
    row = dict(row, source=data['source'] or 'E-' + secrets.token_hex(6))
    impact = report.impact(run, plan, target)
    return dict(id=run['id'], seq=len(run['events']), digest=run['digest'], target=target,
                row=row, purpose=purpose, phase='approve', visit=secrets.token_hex(12),
                address=address, prior=prior['binding'] if prior else '', impact=impact), dict(
                source=row['source'], destination=audience, title=row['title'], scope=row['scope'],
                address=address if row['kind'] != 'text' else '', origin=row['origin'],
                required=row['required'], depth=row['depth'], access=access, impact=impact,
                version=prior['version'] if prior else '', purpose=purpose)


def _apply(studio, state, data):
    key, target = state['id'], state['target']
    row, purpose = state['row'], state['purpose']
    stage = data['stage']
    require((purpose == 'inspect' and stage in ('checked', 'conflict') and state.get('passage'))
            or (purpose != 'inspect' and stage == purpose), 'Inspect a passage or record a decision first.')
    reason = _note(data['reason'], stage in ('conflict', 'exception', 'resolve'))
    claim = _note(data['claim'])
    changes = dict(explanation=reason)
    if stage in ('checked', 'conflict'):
        reader.verify(row, state['address'], state['index'], state['passage'])
        changes.update(version=state['index']['version'], passage=state['passage'], claim=claim,
                       omissions=state['omissions'], inspected=state['visit'])
    elif stage == 'resolve':
        stage = 'checked'
        changes.update({name:row[name] for name in ('version', 'passage', 'omissions', 'claim', 'inspected')})
    path = studio.engine._path(key)
    with studio.mutex:
        require(not studio.selecting and key not in studio.active, _BUSY)
        with engine._lock(path.with_suffix('.worker'), wait=False) as idle:
            require(idle, _BUSY)
            with studio.engine._edit(path) as run:
                _usable(studio, run)
                require(not _changed(run, state) and not any(
                    s['status'] == 'running' for s in run['states'].values()), _STALE)
                plan = engine._Plan.for_run(run)
                previous = scope.latest(run).get(row['source'])
                require((previous['binding'] if previous else '') == state['prior'], _STALE)
                impact = report.impact(run, plan, target)
                require(impact == state['impact'], _STALE)
                engine._require_replay_safe(run, plan, set(impact['possible']))
                event = requests.append(run, plan, target, row, stage, reset=impact['invalidates'], **changes)
                require(len(graph.encode(scope.packet(run, plan, target))) <= 96 * 1024,
                        'This step has 96 KiB of evidence. Replace a previous passage or choose a smaller excerpt.')
                engine.refresh_evidence_limit(run, plan)
                if run['status'] != 'paused':
                    run['status'] = engine._status(run)
                    if (run['status'] in ('failed','waiting') and target not in scope.holds(run)
                            and plan.inputs(run['states'], target)):
                        run['status'] = 'ready'
                result = dict(id=key, status=run['status'], seq=len(run['events']),
                              source=row['source'], unresolved=scope.unresolved(event))
        studio.inbox.cache.clear()
        studio.errors.pop(key, None)
    return result


class _Selection:
    def prepare(self, paths):
        require(len(paths) == 1, 'Choose one original or folder at a time.')
        privacy.screen(paths[0])
        return paths[0]


class Desk:
    """A short-lived, window-local capability. Consumed before any external action."""
    def __init__(self):
        self.sessions = {}
        self.lock = threading.Lock()

    def _save(self, item):
        now = time.monotonic()
        ticket = secrets.token_hex(24)
        with self.lock:
            if len(self.sessions) >= 8:
                del self.sessions[next(iter(self.sessions))]
            self.sessions[ticket] = (now + 600, item)
        return ticket

    def _take(self, data):
        token = data.get('ticket')
        require(type(token) is str, _EXPIRED)
        with self.lock:
            found = self.sessions.pop(token, None)
        require(found and found[0] > time.monotonic() and found[1]['id'] == data['id'], _EXPIRED)
        return found[1]

    def handle(self, studio, data):
        verb = data.get('verb')
        if verb == 'preflight':
            return report.preflight(data)
        key = data.get('id')
        require(type(key) is str, 'Open a saved run.')
        if verb == 'selection':
            graph.shape(data, 'verb id ticket', 'Select evidence')
            _usable(studio, studio.engine.peek(key, activity=True))
            address = studio.picker.preview(dict(ticket=data['ticket']), _Selection())
            return dict(choice=self._save(dict(id=key, phase='selection', path=address)),
                        name=address.rsplit('/',1)[-1], kind=requests.kind_for(address))
        if verb in ('view', 'hints', 'propose'):
            run = studio.engine.peek(key, activity=True)
            plan = engine._Plan.for_run(run)
            if verb == 'view':
                graph.shape(data, 'verb id', 'Run evidence')
                return report.view(studio, run, plan)
            if verb == 'hints':
                revision = data.get('revision') is True
                graph.shape(data, 'verb id node values' + (' revision' if revision else ''), 'Check source requests')
                node = data['node']
                require(node in plan.nodes and (node in plan.targets if revision else engine.answer_gate(plan.nodes[node])),
                        'Review this response in its form.')
                after = plan.targets[node] if revision else node
                targets = report.targets(plan, run, after=after)
                if revision:
                    for target in targets:
                        if target['downstream']:
                            target['status'] = 'ready'  # Preview the reset performed by a revision.
                return dict(requests.followup(run, plan, data['values']), targets=targets)
            selection = None
            if 'choice' in data:
                selection = self._take(dict(id=key, ticket=data['choice']))
                require(selection['phase']=='selection' and data['purpose']=='inspect', _EXPIRED)
                data = data.copy()
                data.pop('choice')
                data['spec'] = dict(data['spec'], locator=selection['path'])
            state, proposal = _propose(studio, run, plan, data)
            if selection:
                proposal['address'] = ''
            return dict(proposal, ticket=self._save(state))
        if verb == 'close':
            graph.shape(data, 'id verb ticket', 'Close')
            self._take(data)
            return {}
        require(verb in ('open', 'locate', 'apply'), 'Choose an evidence action.')
        state = self._take(data)
        if verb == 'open':
            graph.shape(data, 'id verb ticket confirmed', 'Open a source')
            require(state['phase'] == 'approve' and state['purpose'] == 'inspect'
                    and data['confirmed'] is True, 'Confirm this exact inspection first.')
            return dict(_open(studio, state), ticket=self._save(state))
        if verb == 'locate':
            graph.shape(data, 'id verb ticket name term offset size', 'Find a passage')
            require(state['phase'] == 'locate', 'Open this source first.')
            _current(studio, state)
            try:
                result = _locate(studio, state, data)
            except (ValueError, OSError) as error:
                message = str(error) if isinstance(error, ValueError) and not isinstance(error, UnicodeError) else (
                    'This text is unavailable. Check access and version.')
                _visit(studio, state, 'failed', message, version=state['index']['version'])
                raise ValueError(message) from None
            require(not state.get('stale'), _STALE)
            return dict(result, ticket=self._save(state))
        graph.shape(data, 'id verb ticket confirmed reason stage claim', 'Change evidence')
        require(data['confirmed'] is True, 'Confirm this exact change first.')
        _current(studio, state)
        return _apply(studio, state, data)
