"""Private Studio schedules. A tick samples rules but never retries an admission.

Use one retained journal for the schedule graph and its cursors. Reserve each
slot before creating the run. Release the lock before queueing or advancing it.
A stopped caller leaves the affected schedule on hold for operator inspection.
"""
import fcntl
import os
from pathlib import Path
import re
import stat
import time
from contextlib import contextmanager

import call_limit
import clock_rules
import engine
import events
import graph
import inspection
import intake
import local_services
import plan_inspection
import privacy
import retention
import trial_state
from graph import require


# Admission callbacks can defer a transient conflict (False) or require
# explicit resumption after an uncertain provider turn.
PAUSE_FOR_REVIEW = object()
_STORE = graph.digest(['studio-schedules', 1])
_CONTROLS = {'schedulePause', 'scheduleResume', 'scheduleRetire', 'scheduleInspect',
             'scheduleFire'}


def _automatic_permission(config):
    """Consult the user-wide guard even if this workspace missed the original hold."""
    if config.get('automatic') is not True or 'inference' not in config['grants']:
        return None
    inspect = getattr(trial_state, 'automatic_inference_blocked', None)
    if not callable(inspect):
        return PAUSE_FOR_REVIEW
    try:
        return None if inspect() is False else PAUSE_FOR_REVIEW
    except trial_state.StateError as exc:
        return False if str(exc) == 'busy' else PAUSE_FOR_REVIEW
    except OSError:
        return PAUSE_FOR_REVIEW


def _id(key):
    require(type(key) is str and re.fullmatch(r'[A-Za-z0-9_-]{1,64}', key),
            'Use 1 to 64 letters, digits, underscores or hyphens for the schedule ID')
    return key


def _next(rule, cursor):
    if rule['type'] == 'cron':
        return clock_rules.occurrences(rule['cron'], cursor, rule.get('timezone', 'UTC'), 1)[0]


def _configuration(data, now):
    require(('rawInputs' in data) != ('inputs' in data), 'Select one input format')
    fields = 'id revision graph grants rule confirmed step '
    fields += 'rawInputs' if 'rawInputs' in data else 'inputs'
    graph.shape(data, fields + ''.join(' ' + k for k in ('expected', 'callLimit', 'automatic') if k in data),
                'Schedule')
    key = _id(data['id'])
    revision, rule, step = data['revision'], data['rule'], data['step']
    require(type(revision) is int and 1 <= revision <= 9007199254740991, 'Invalid revision')
    require(type(step) is bool, 'Choose a Boolean step mode')
    require(type(rule) is dict and type(rule.get('type')) is str, 'Choose a rule')
    kind = rule['type']
    automatic = data.get('automatic', False)
    require(type(automatic) is bool and not (automatic and kind == 'manual'),
            'Only event and time rules can use automatic checks')
    if kind == 'manual':
        graph.shape(rule, 'type', 'Manual rule')
    elif kind == 'cron':
        graph.shape(rule, 'type cron' + (' timezone' if 'timezone' in rule else ''), 'Cron rule')
        _next(rule, now)
    elif kind == 'upstream':
        if automatic or 'revision' in rule:
            require(type(rule.get('revision')) is int and rule['revision'] > 0,
                    'Review the upstream schedule revision')
        graph.shape(rule, 'type id revision' if 'revision' in rule else 'type id', 'Upstream rule')
        require(_id(rule['id']) != key, 'Select another schedule')
    else:
        events.validate(rule)
    g = graph.validate(data['graph'], check_fields=True)
    require(not graph.has_access(g), 'Agent access requires a manual run in Studio.')
    require(not graph.has_dynamic(g), 'Dynamic Cycles need a person to approve each generated plan in Studio.')
    require(not graph.has_program(g), 'Scripts require approval in Studio and cannot be scheduled.')
    require(not graph.has_api(g, live=True), 'Live API calls require approval in Studio and cannot be scheduled.')
    inputs = (inspection.parse_inputs(g, data['rawInputs']) if 'rawInputs' in data
              else inspection.safe_numbers(data['inputs']))
    roots = graph.input_nodes(g)
    require(type(inputs) is dict and inputs.keys() == roots.keys(), 'Check input names and types')
    for name, node in roots.items():
        graph.require_input(node, inputs[name], type_error='Check input names and types')
    require(len(graph.encode(inputs)) <= 2_000_000, 'Inputs exceed 2 MB')
    grants, limit = data['grants'], data.get('callLimit')
    required = graph.effects(g)
    require(grants == required or ('inference' in required and grants == required + ['usageCredits']),
            'Review the exact permissions for this Cycle')
    if 'inference' in required:
        require(call_limit.valid(limit), call_limit.LIMIT_ERROR)
        privacy.screen([g, inputs])
    else:
        require(limit is None, 'Only model runs use an attempt limit')
    for name, expected in intake.collection_inputs(engine._Plan(g)).items():
        if expected or 'inference' in required:
            intake.check_sources(inputs[name], expected)
    return dict(id=key, revision=revision, graph=g, pin=graph.digest(g), rule=rule, inputs=inputs,
                **({'automatic': True} if automatic else {}),
                grants=grants, step=step, callLimit=limit,
                request=call_limit.request(g, inputs, grants, step, limit))


def _check_launch(config):
    """Check new admissions before persisting a slot. A schedule has no interactive tool grant."""
    g = config['graph']
    plan_inspection.check_start(g)
    plan_inspection.require_resources(engine._Plan(g), config['inputs'], unattended=True)


def _event(row, now, event, **extra):
    log = row['events']
    log.append(dict(seq=len(log) + 1, event=event, time=now,
                    revision=row['config']['revision'], **extra))


def _checkpoint(row):
    # Polling alone must not invalidate a review. Bind the configuration and
    # every control, reservation, admission and observed run transition.
    return graph.digest([row['config'], row['events']])


def _enabled(row):
    return not row['paused'] and not row['retired'] and row['config']['rule']['type'] != 'manual'


def _summary(row):
    c = row['config']
    return dict(id=c['id'], revision=c['revision'], name=c['graph']['name'],
                version=c['graph']['version'], pin=c['pin'], rule=c['rule'],
                inputDigest=graph.digest(c['inputs']), grants=c['grants'], step=c['step'],
                automatic=c.get('automatic', False), callLimit=c['callLimit'],
                paused=row['paused'], retired=row['retired'],
                cursor=row['cursor'], next=None if row['paused'] else _next(c['rule'], row['cursor']),
                occurrence=row['occurrence'], status=row['status'], running=row['running'],
                sourceAvailable=row['sourceAvailable'], checkpoint=_checkpoint(row),
                events=row['events'][-20:])


def _private(info):
    require(info.st_uid == os.getuid() and not info.st_mode & 0o077 and
            stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'Check private schedule files')


class Schedules:
    def __init__(self, home, service, *, dispatch=None, clock=time.time, processes=events.process_sample,
                 authorize=None):
        self.path = Path(home) / 'schedules.json'
        self.lock = self.path.with_suffix('.lock')
        self.engine = service
        self.dispatch = dispatch
        self.authorize = authorize
        self.clock = clock
        self.processes = processes

    @contextmanager
    def _locked(self, *, read=False, create=False):
        home = self.path.parent.lstat()
        require(stat.S_ISDIR(home.st_mode) and home.st_uid == os.getuid() and not home.st_mode & 0o077,
                'Choose a private Studio directory')
        flags = os.O_NOFOLLOW | os.O_NONBLOCK
        if not os.path.lexists(self.lock):
            require(not os.path.lexists(self.path) and not os.path.lexists(self.lock.with_suffix('.head')),
                    'Missing schedule lock')
            if not create:
                yield {}
                return
        fd = os.open(self.lock, flags | (os.O_RDONLY if read else os.O_RDWR | os.O_CREAT), 0o600)
        try:
            _private(os.fstat(fd))
            fcntl.flock(fd, fcntl.LOCK_SH if read else fcntl.LOCK_EX)
            require(os.path.samestat(os.fstat(fd), self.lock.lstat()), 'Schedule lock changed')
            if not os.path.lexists(self.path):
                retention.unused(self.lock)
                yield {}
                return
            with os.fdopen(os.open(self.path, flags | os.O_RDONLY), 'rb') as stream:
                _private(os.fstat(stream.fileno()))
                doc = graph.loads(stream.read())
            graph.shape(doc, 'format checksum schedules', 'Schedule journal')
            checksum = doc.pop('checksum')
            require(type(doc['format']) is int and doc['format'] == 1 and checksum == graph.digest(doc)
                    and type(doc['schedules']) is dict and doc['schedules'], 'Invalid schedule checkpoint')
            retention.verify(self.lock, _STORE, checksum, reconcile=not read)
            yield doc['schedules']
        finally:
            os.close(fd)

    def _save(self, rows, *, new=False):
        doc = dict(format=1, schedules=rows)
        checksum = graph.digest(doc)
        raw = graph.encode(dict(doc, checksum=checksum))
        retention.commit(self.lock, _STORE, checksum, lambda: retention.atomic(self.path, raw), new=new)

    def review(self):
        """Expose counts only. Polling cursors do not invalidate an operator review."""
        with self._locked(read=True) as rows:
            current = [row for row in rows.values() if not row['retired']]
            automatic = [row for row in current if _enabled(row) and row['config'].get('automatic')]
            counts = dict(total=len(current), paused=sum(row['paused'] for row in current),
                          automatic=len(automatic), busy=sum(row['running'] for row in automatic),
                          models=sum('inference' in row['config']['grants'] for row in automatic),
                          credits=sum('usageCredits' in row['config']['grants'] for row in automatic))
            return counts, graph.digest({k: _checkpoint(r) for k, r in rows.items()})

    def reset_triggers(self, review):
        """While the switch is off, exclude elapsed time, pending events and prior successes."""
        with self._locked() as rows:
            require(review == graph.digest({k: _checkpoint(r) for k, r in rows.items()}),
                    'Schedules changed. Review them again.')
            now = int(self.clock())
            require(now >= 0, 'Invalid system clock')
            changed = False
            for row in rows.values():
                if _enabled(row):
                    self._sample(rows, row, now, baseline=True)
                    row['cursor'] = max(row['cursor'], now)
                    changed = True
            if changed:
                self._save(rows)

    def _sample(self, rows, row, now, *, baseline=False):
        rule = row['config']['rule']
        kind = rule['type']
        if kind in ('manual', 'cron'):
            return None
        if kind == 'upstream':
            parent = rows[rule['id']]
            row['sourceAvailable'] = (row['parentRevision'] == parent['config']['revision']
                                      and not parent['retired'])
            if not row['sourceAvailable']:
                return None
            # The upstream worker may have finished since its last tick.
            # In particular, do not deliver paused or pre-enrollment completions.
            # Read the upstream result without changing another schedule's checkpoint.
            parent = dict(parent, events=list(parent['events']))
            self._observe(parent, now)
            previous = row['sample']
            row['sample'] = parent['success']
            if baseline:
                # A lost acknowledgement can hide a completed run until a
                # later inspection. Exclude that result without clearing its hold.
                row.pop('excludeSuccess', None)
                if parent['running'] and self._verify(parent)['status'] == 'completed':
                    row['excludeSuccess'] = parent['occurrence']
                return None
            if row['sample'] != previous and row['sample'] != row.get('excludeSuccess'):
                return row['sample']
            return None
        previous = None if baseline else row['sample']
        sample, hits = events.probe(rule, previous, now,
                                    self.processes() if kind == 'process_starts' else None)
        row['sourceAvailable'] = sample is not previous
        row['sample'] = sample
        return hits[0] if hits else None

    def _enroll(self, c, expected, now):
        key = c['id']
        create = c['revision'] == 1 and expected is None and c['rule']['type'] != 'upstream'
        with local_services.access(self.path.parent), self._locked(create=create) as rows:
            old = rows.get(key)
            if old and old['config']['revision'] == c['revision']:
                require(graph.digest(old['config']) == graph.digest(c), 'Schedule revision conflicts')
                return
            if old:
                require(expected == _checkpoint(old) and c['revision'] == old['config']['revision'] + 1,
                        'Refresh the schedule before replacing it')
                require(not old['running'], 'Resolve the previous run first')
            else:
                require(c['revision'] == 1 and expected is None, 'Start with revision 1')
            _check_launch(c)
            require(_automatic_permission(c) is None,
                    'Automatic model runs are on hold. Review Codex in Studio before enabling this schedule.')
            row = dict(config=c, events=old['events'] if old else [], paused=False, retired=False,
                       occurrence=None, status='idle', running=False, sourceAvailable=None,
                       cursor=max(now, old['cursor'] if old else now), sample=None, success=None)
            if c['rule']['type'] == 'upstream':
                parent = c['rule']['id']
                require(parent in rows and not rows[parent]['retired'], 'Choose an active upstream schedule')
                row['parentRevision'] = rows[parent]['config']['revision']
                require(c['rule'].get('revision', row['parentRevision']) == row['parentRevision'],
                        'Upstream schedule changed. Review it again')
                while True:
                    require(parent != key, 'Schedule dependency cycle')
                    rule = rows[parent]['config']['rule']
                    if rule['type'] != 'upstream':
                        break
                    parent = rule['id']
            self._sample(rows, row, now, baseline=True)
            _event(row, now, 'enrolled', pin=c['pin'], request=c['request'], rule=c['rule'],
                   automatic=c.get('automatic', False),
                   parentRevision=row.get('parentRevision'))
            new = not rows
            rows[key] = row
            self._save(rows, new=new)

    def _verify(self, row, *, inspect=False):
        key, c = row['occurrence'], row['config']
        if inspect:
            # Recovery can change a run. Verify its binding before recovery too.
            self._verify(row)
        run = self.engine.read(key) if inspect else self.engine.peek(key)
        first = run['events'][0]
        require(first['event'] == 'created' and first['seq'] == 1 and
                first.get('occurrence') == key == run['id'] and first['digest'] == c['pin'] and
                first.get('request') == c['request'] and first.get('step') is c['step'] and
                first.get('callLimit') == c['callLimit'] and 'needsBaseline' not in run,
                'Inspect the run and reconcile its original request')
        if run['status'] in engine.FINAL:
            # Engine permits viewing historical, untracked final journals.
            # A schedule needs retained evidence before it can release a slot.
            lock = self.engine.root / (key + '.lock')
            with os.fdopen(os.open(lock, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
                fd = stream.fileno()
                _private(os.fstat(fd))
                fcntl.flock(fd, fcntl.LOCK_SH)
                require(os.path.samestat(os.fstat(fd), lock.lstat()), 'Run lock changed')
                retention.verify(lock, c['request'], graph.digest(run), reconcile=False)
        return run

    def _observe(self, row, now, *, inspect=False):
        if not row['running']:
            return
        if not inspect and row['status'] in ('reserved', 'duplicate', 'admitted'):
            return
        run = self._verify(row, inspect=inspect)
        status = run['status']
        draining = bool(run.get('halt', {}).get('pending'))
        if row['status'] != status or inspect or (status == 'halted' and not draining):
            row.update(status=status, running=status not in engine.FINAL or draining)
            _event(row, now, 'inspected' if inspect else 'observed',
                   occurrence=row['occurrence'], status=status)
            if status == 'completed':
                row['success'] = row['occurrence']

    def _due(self, rows, row, now):
        rule, cursor = row['config']['rule'], row['cursor']
        if now <= cursor or row['paused'] or rule['type'] == 'manual':
            return None
        row['cursor'] = now
        if rule['type'] == 'cron':
            zone = rule.get('timezone', 'UTC')
            stamp = clock_rules.latest(rule['cron'], cursor, now, zone)
            if stamp is None:
                return None
            first = _next(rule, cursor)
            if first < stamp:
                _event(row, now, 'skipped', reason='coalesced', first=first, before=stamp)
            return dict(instant=stamp)
        hit = self._sample(rows, row, now)
        if hit:
            return dict(instant=now, trigger=hit)

    def _permission(self, config):
        permission = _automatic_permission(config)
        if permission is None and self.authorize:
            permission = self.authorize(config['grants'])
        return permission

    def _admit(self, rows, row, now, slot, generation):
        c = row['config']
        require(not graph.has_access(c['graph']), 'Agent access requires a manual run in Studio.')
        require(not graph.has_dynamic(c['graph']), 'Review the generated Cycle in Studio.')
        require(not graph.has_program(c['graph']), 'Scripts cannot run on a schedule.')
        require(not graph.has_api(c['graph'], live=True), 'Live API calls cannot run on a schedule.')
        _check_launch(c)
        permission = self._permission(c)
        if permission is False or permission is PAUSE_FOR_REVIEW:
            require('manual' not in slot, 'Provider on hold. Review Codex in Studio before running.')
            if permission is PAUSE_FOR_REVIEW:
                # Persist the ordinary pause under the same lock as the due
                # check. Older readers also skip this row until Resume.
                row['paused'] = True
                _event(row, now, 'paused', reason='provider_hold', instant=slot['instant'])
                self._save(rows)
            return None
        identity = (['studio-manual', c['id'], slot['manual']] if 'manual' in slot else
                    ['studio-slot', c['id'], slot['instant']])
        key = graph.digest(identity)[:32]
        require(not any(e.get('occurrence') == key for item in rows.values() for e in item['events']),
                'Schedule occurrence already exists')
        row.update(occurrence=key, status='reserved', running=True, serviceGeneration=generation)
        _event(row, now, 'reserved', occurrence=key, request=c['request'], **slot)
        self._save(rows)
        actual, fresh = self.engine.create_once(c['graph'], c['inputs'], c['grants'], key,
                                                step=c['step'], call_limit=c['callLimit'])
        require(actual == key and type(fresh) is bool, 'Unexpected run identity')
        run = self._verify(row)
        require(not fresh or len(run['events']) == 1, 'Run changed before admission')
        row['status'] = 'admitted' if fresh else 'duplicate'
        _event(row, now, row['status'], occurrence=key)
        self._save(rows)
        if fresh:
            return key, c['step']

    def _change(self, op, key, expected, now):
        with local_services.access(self.path.parent) as state, self._locked() as rows:
            if not state['scheduler']:
                if op == 'automatic':
                    return
                require(op not in ('scheduleTick', 'scheduleFire'), 'The scheduler is off. Open Services in Studio.')
            require(key in rows, 'Unknown schedule')
            row = rows[key]
            if op == 'automatic':
                # Recheck under the write lock after any concurrent amendment.
                if not _enabled(row) or row['config'].get('automatic') is not True:
                    return
            elif op != 'scheduleTick' or expected is not None:
                require(expected == _checkpoint(row), 'Schedule changed. Refresh before continuing')
            before = (len(row['events']), row['cursor'])
            if op == 'scheduleInspect':
                require(row['running'], 'No unresolved run to inspect')
                self._observe(row, now, inspect=True)
            elif op in ('schedulePause', 'scheduleRetire', 'scheduleResume'):
                require(not row['retired'], 'This schedule is retired')
                if op == 'scheduleResume':
                    require(row['paused'], 'Schedule is already enabled')
                    require(_automatic_permission(row['config']) is None,
                            'Automatic model runs are on hold. Review Codex in Studio before resuming.')
                    if self.authorize and 'inference' in row['config']['grants']:
                        permission = self.authorize(row['config']['grants'])
                        require(permission is not False and permission is not PAUSE_FOR_REVIEW,
                                'Provider on hold. Review Codex in Studio before resuming.')
                    row.update(paused=False, cursor=max(now, row['cursor']))
                    self._sample(rows, row, now, baseline=True)
                    _event(row, now, 'resumed')
                else:
                    require(not row['paused'] or op == 'scheduleRetire', 'Schedule is already paused')
                    row.update(paused=True, retired=op == 'scheduleRetire')
                    _event(row, now, 'retired' if row['retired'] else 'paused')
            elif op == 'scheduleFire':
                require(not row['paused'] and not row['running'], 'Schedule is paused or busy')
                return self._admit(rows, row, now, dict(instant=now, manual=expected), state['generation'])
            else:
                self._observe(row, now)
                slot = self._due(rows, row, now)
                if slot:
                    if row['running']:
                        _event(row, now, 'skipped', reason='busy', **slot)
                    else:
                        return self._admit(rows, row, now, slot, state['generation'])
            if (len(row['events']), row['cursor']) != before:
                self._save(rows)

    def _dispatch(self, key, occurrence, step):
        with local_services.access(self.path.parent) as state:
            if state['scheduler']:
                self._handoff(key, occurrence, step, state['generation'])

    def _handoff(self, key, occurrence, step, generation):
        # Admission and handoff are separate. A guard can change between them.
        # Leave the original run ready for inspection, never queue it on Resume.
        with self._locked() as rows:
            row = rows[key]
            if (row.get('serviceGeneration', 0) != generation or row['occurrence'] != occurrence or row['status'] != 'admitted'
                    or row['paused'] or row['config']['step'] is not step):
                return
            if 'inference' in row['config']['grants']:
                permission = self._permission(row['config'])
                if permission is False or permission is PAUSE_FOR_REVIEW:
                    run = self._verify(row)
                    if run['status'] != 'ready' or len(run['events']) != 1:
                        return
                    row['status'] = 'ready'
                    row['paused'] = permission is PAUSE_FOR_REVIEW
                    _event(row, int(self.clock()), 'paused' if row['paused'] else 'blocked',
                           reason='provider_hold' if row['paused'] else 'provider_busy',
                           occurrence=occurrence)
                    self._save(rows)
                    return
        # An exception or process exit here leaves an admission for inspection.
        if self.dispatch is None:
            self.engine.advance(occurrence, step=step, expected=1)
        else:
            self.dispatch(occurrence, step)
        with self._locked() as rows:
            row = rows[key]
            if row['occurrence'] == occurrence and row['status'] == 'admitted':
                now = int(self.clock())
                row['status'] = 'dispatched'
                _event(row, now, 'dispatched', occurrence=occurrence)
                self._observe(row, now)
                self._save(rows)

    def poll(self):
        """Check only schedules with an explicit window grant."""
        with local_services.access(self.path.parent) as state:
            if not state['scheduler']:
                return
        now = int(self.clock())
        require(now >= 0, 'Invalid system clock')
        with self._locked(read=True) as rows:
            keys = [key for key, row in rows.items()
                    if _enabled(row) and row['config'].get('automatic') is True]
        for key in keys:
            admission = self._change('automatic', key, None, now)
            if admission:
                self._dispatch(key, *admission)

    def request(self, op, data):
        require(type(data) is dict, 'Expected schedule request')
        now = int(self.clock())
        require(now >= 0, 'Invalid system clock')
        admitted = []
        if op in ('scheduleTick', 'scheduleFire'):
            with local_services.access(self.path.parent) as state:
                require(state['scheduler'], 'The scheduler is off. Open Services in Studio.')
        if op == 'scheduleList':
            graph.shape(data, '', 'List schedules')
        else:
            require(data.get('confirmed') is True, 'Review and confirm this schedule action')
            if op == 'scheduleEnroll':
                config = _configuration(data, now)
                self._enroll(config, data.get('expected'), now)
            else:
                if op == 'scheduleTick':
                    reviewed = 'expected' in data
                    graph.shape(data, 'confirmed expected' if reviewed else 'confirmed', 'Check schedules')
                    with self._locked(read=True) as rows:
                        keys = list(rows)
                        if reviewed:
                            snapshot = {k: _checkpoint(r) for k, r in rows.items() if _enabled(r)}
                            require(data['expected'] == snapshot, 'Schedules changed. Review them again')
                            keys = list(snapshot)
                else:
                    require(op in _CONTROLS, 'Unknown schedule action')
                    graph.shape(data, 'id expected confirmed', 'Change schedule')
                    keys = [_id(data['id'])]
                for key in keys:
                    expected = data.get('expected')
                    if op == 'scheduleTick' and expected is not None:
                        expected = expected[key]
                    admission = self._change(op, key, expected, now)
                    if admission:
                        occurrence, step = admission
                        self._dispatch(key, occurrence, step)
                        admitted.append(occurrence)
        with self._locked(read=True) as rows:
            return dict(schedules=[_summary(r) for r in rows.values()], admitted=admitted)
