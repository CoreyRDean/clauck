"""Window-only admission for confirmed run operations and guarded model batches.

No durable permission is created here. Only the existing request handler can
admit an operation. Never run a command again after it reaches that handler.
"""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
import secrets
import threading

import codex_adapter
import foreground_access
import graph
import provider
import trial_state


QUEUE_WARNING = 64 * 1024 * 1024
CONTINUE = frozenset(('step', 'resume', 'continue', 'extend', 'retry', 'retry-once',
                      'approve', 'respond', 'revise', 'dynamic-approve'))
_CHANGED = 'The run changed. Review the latest checkpoint before trying again.'
_ACCESS = 'Access changed or could not be verified. Review the run and Codex settings.'


@dataclass(eq=False)
class Entry:
    key: str
    label: str
    manual: object
    state: str = 'queued'
    ticket: str = ''
    operation: str = ''
    payload: object = None
    digest: str = ''
    checkpoint: str = ''
    route: object = None
    policy: object = None
    separate: bool = False
    error: str = ''


def _shared_busy():
    """A positively identified writer is transient. No other error is."""
    try:
        trial_state.inspect_pending()
    except trial_state.StateError as exc:
        return str(exc) == 'busy'
    return False


class Window:
    def __init__(self, studio):
        self.host = studio
        self.cv = studio.changed
        self.pending = []
        self.owner = None
        self.jobs = {}
        self.worker = None
        self.last_manual = None

    def guarded(self):
        return isinstance(self.host.invoke, codex_adapter.GuardedTrial)

    def _generation(self):
        # A ticket is evidence of which policy was visible during contention.
        # It never replaces the fresh authorization required at dispatch.
        if self.owner and self.owner.manual:
            return self.owner.manual
        return self.last_manual

    def _busy(self):
        return self.owner is not None or bool(self.pending) or self.guarded() and _shared_busy()

    def busy(self):
        with self.cv:
            return self._busy()

    def outstanding(self):
        with self.cv:
            return any(x.state != 'attention' for x in self.jobs.values())

    def rows(self):
        with self.cv:
            return [dict(id=j.key, ticket=j.ticket, label=j.label, operation=j.operation,
                         state=j.state, message=j.error, position=self._position(j))
                    for j in self.jobs.values()]

    def _position(self, entry):
        return self.pending.index(entry) + 1 if entry in self.pending else 0

    def for_run(self, key):
        with self.cv:
            if key in self.jobs:
                e = self.jobs[key]
                return dict(label=e.label, state=e.state, ticket=e.ticket, position=self._position(e))
            for e in self.pending:
                if e.key == key:
                    return dict(label=e.label, state='waiting', position=self._position(e))
            return None

    def manage(self, op, data):
        graph.shape(data, 'id ticket', 'Queued work')
        with self.cv:
            job = self.jobs.get(data['id'])
            graph.require(job and job.ticket == data['ticket'], 'This item changed. Refresh the inbox.')
            if op == 'queue-inspect':
                # Explicit local request only. Inbox polling never sees inputs or notes.
                return dict(operation=job.operation, data=deepcopy(job.payload), state=job.state)
            graph.require(job.state in ('queued', 'attention'),
                          'This request has started. Open the run to pause or stop it.')
            if job in self.pending:
                self.pending.remove(job)
            self.jobs.pop(job.key)
            self.cv.notify_all()
            return dict(id=job.key, removed=True)

    def _take(self, entry):
        self.owner = entry
        if entry.manual:
            self.last_manual = entry.manual
        entry.state = 'dispatching'

    def _release(self, entry):
        with self.cv:
            if self.owner is entry:
                self.owner = None
            if entry in self.pending:
                self.pending.remove(entry)
            self.cv.notify_all()

    @contextmanager
    def turn(self, key='', manual=None, *, probe=False):
        """Fair slot before a batch. No run edit lock while waiting for access."""
        e = Entry(key, 'Model step' if key else 'Builder', manual)
        try:
            with self.cv:
                if probe and self._busy():
                    raise codex_adapter.AdapterError('busy')
                self.pending.append(e)
                while not self.host.stopping:
                    if (self.pending[0] is e and self.owner is None
                            and (not self.guarded() or not _shared_busy())):
                        self.pending.pop(0)
                        self._take(e)
                        break
                    self.cv.wait(.35)
                admitted = self.owner is e
            yield admitted
        finally:
            self._release(e)

    def submit(self, op, data, *, confirmed_bytes=None):
        """Bind one confirmed window command. Bypass the queue for local graphs."""
        h = self.host
        graph.require(op in ('start', 'action', 'repair-apply'), 'Unknown run operation.')
        graph.require(op != 'repair-apply' or 'reviewLimit' not in data,
                      'Save this edit in the current window to review the limit.')
        if op == 'action' and data.get('command') not in CONTINUE:
            return h.request(op, data, local_log=True)
        key = data.get('occurrence' if op == 'start' else 'id')
        h.engine._path(key)  # Validate the occurrence ID before it can enter the queue.
        if op == 'start':
            definition = graph.validate(data['graph'])
            effects = graph.effects(definition)
            if 'inference' not in effects:
                return h.request(op, data, local_log=True)
            name, label, checkpoint = definition['name'], 'Start', ''
            graph.require('inference' in data.get('grants', []), 'Review required permissions.')
        else:
            current = h.engine.peek(key, activity=True)
            if 'inference' not in current['grants']:
                return h.request(op, data, local_log=True)
            name = current['graph']['name']
            label = data.get('command') if op == 'action' else {
                'revise': 'Revision', 'recheck': 'Recheck', 'reconcile': 'Compare with history', 'exception': 'Keep draft',
                'edit': 'Save edit'}.get(data.get('mode'))
            checkpoint = graph.digest(current)
            graph.require(label and (op != 'repair-apply' or
                          data.get('snapshot') == checkpoint and data.get('confirmed') is True),
                          'Review the current draft first.')
            if 'expected' in data:
                graph.require(data['expected'] == current['events'][-1]['seq'], _CHANGED)
        digest = graph.digest([op, data])
        with self.cv:
            graph.require(not h.stopping and not h.selecting, 'Studio is closing or changing providers.')
            prior = self.jobs.get(key)
            if prior:
                graph.require(prior.digest == digest and prior.state != 'attention',
                              'This run already has queued work. Open Inbox to review it.')
                return self._accepted(prior)
            if not self.guarded() and not self.owner and key not in h.active:
                direct = True
            else:
                direct = False
                separate = h.foreground and trial_state.separated()
                busy = self._busy() or (op == 'repair-apply' and key in h.active)
                manual = (self._generation() if busy else None) if separate else None
                if separate and not manual:
                    manual = foreground_access.token(h)
                e = Entry(key, str(label).capitalize() + ' · ' + name, manual, ticket=secrets.token_hex(16),
                          operation=op, payload=deepcopy(data), digest=digest, checkpoint=checkpoint,
                          route=h.invoke, policy=h.provider_info(), separate=separate)
                if busy:
                    # Report the total before accepting a large in-memory queue.
                    # No admission or call has happened when sending this estimate.
                    size = sum(len(graph.encode(j.payload)) for j in self.jobs.values()) + len(graph.encode(data))
                    if size > QUEUE_WARNING and (type(confirmed_bytes) is not int or confirmed_bytes < size):
                        return dict(queueWarning=size)
                    self.jobs[key] = e
                    self.pending.append(e)
                    if not self.worker:
                        self.worker = threading.Thread(target=self._pump, name='Studio queue', daemon=True)
                        self.worker.start()
                    self.cv.notify_all()
                    return self._accepted(e)
                self._take(e)
        if direct:
            return h.request(op, data, local_log=True)
        try:
            return h.request(op, data, local_log=True)
        finally:
            self._release(e)

    @staticmethod
    def _accepted(entry):
        return dict(id=entry.key, queued=True, ticket=entry.ticket)

    def _dispatch(self, e):
        h = self.host
        with self.cv:
            graph.require(not h.stopping and not h.selecting and h.invoke is e.route
                          and h.provider_info() == e.policy and e.separate == (h.foreground and trial_state.separated()),
                          _ACCESS)
            if isinstance(h.invoke, provider.Selected):
                h.invoke.require_current()
            if e.operation == 'start':
                graph.require(not h.engine._path(e.key).exists(), _CHANGED)
                current = None
            else:
                current = h.engine.peek(e.key, activity=True)
                graph.require(graph.digest(current) == e.checkpoint and not current.get('needsRecovery')
                              and not current.get('needsBaseline'), _CHANGED)
            if e.separate:
                graph.require(e.manual and foreground_access.token(
                    h, e.key if current else None, current) == e.manual, _ACCESS)
            else:
                graph.require(h.model_ready(), _ACCESS)
            graph.require(graph.digest([e.operation, e.payload]) == e.digest, _CHANGED)
            # Execute at most once. The usual handler still owns receipt checks,
            # one-use grants, exact versions, consent, journal locks and budgets.
            result = h.request(e.operation, e.payload, local_log=True)
            graph.require(not result.get('queueFailed'),
                          'The correction is saved. Open the run and choose Continue.')

    def _pump(self):
        while True:
            with self.cv:
                if self.host.stopping or not any(e.operation for e in self.pending):
                    self.worker = None
                    self.cv.notify_all()
                    return
                e = self.pending[0]
                if (not e.operation or self.owner or self.guarded() and _shared_busy()):
                    self.cv.wait(.35)
                    continue
                if e.key in self.host.active:
                    # Do not block a worker that itself needs the next slot.
                    self.pending.append(self.pending.pop(0))
                    self.cv.notify_all()
                    self.cv.wait(.15)
                    continue
                self.pending.pop(0)
                self._take(e)
            try:
                self._dispatch(e)
            except Exception as exc:
                with self.cv:
                    e.error = (str(exc)[:300] if type(exc) is ValueError else
                               'Could not confirm this request. Check the run before trying again.')
                    e.state = 'attention'
            else:
                with self.cv:
                    self.jobs.pop(e.key, None)
            finally:
                self._release(e)

    def closing(self):
        with self.cv:
            self.pending[:] = [e for e in self.pending if not e.operation]
            self.jobs.clear()
            self.cv.notify_all()
            return self.worker
