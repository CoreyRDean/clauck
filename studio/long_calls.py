"""Transient foreground turn notices. Decisions never create or replay a turn."""
from contextlib import contextmanager
import secrets
import threading
import time


_NOTICE_SECONDS = 120
_STALE = 'This call changed or ended. Refresh the inbox to see its latest status.'


class _Watch:
    def __init__(self, manager, run_id, node, label, attempt, builder):
        self.builder = builder
        self._manager = manager
        self.id = run_id
        self.node = node
        self.label = label
        self.attempt = attempt
        self.nonce = secrets.token_hex(16)
        self._sent = self._progress = None
        self._stop = threading.Event()
        self.waiting = self.checking = False
        self.stopping = ''

    def cancelled(self):
        return self._stop.is_set()

    def signal(self, state):
        """The transport reports phases only. Never retain frames or message text."""
        owner = self._manager
        with owner._lock:
            if owner._active.get(self.nonce) is not self or self.checking:
                return
            if state == 'checking':
                self.checking = True
            elif state == 'sent' and self._sent is None:
                self._sent = self._progress = owner._clock()
            elif state == 'progress' and self._sent is not None and not self.stopping:
                self._progress = owner._clock()

    def _stop_once(self, choice):
        if not self.stopping:
            self.stopping = choice
            self.waiting = False
            self._stop.set()

    def _visible(self, now):
        return self._sent is not None and now - self._sent >= _NOTICE_SECONDS

    def _row(self, now):
        return dict(id=self.id, node=self.node, label=self.label, attempt=self.attempt,
                    nonce=self.nonce, seconds=int(now - self._sent),
                    quietSeconds=int(now - self._progress), waiting=self.waiting,
                    stopping=self.stopping, checking=self.checking,
                    **({'kind': 'builder'} if self.builder else {}))


class Manager:
    """One Studio window. A fresh nonce distinguishes even identical run/step attempts."""
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._active = {}
        self._closed = False

    @contextmanager
    def track(self, run_id, node, label, attempt, *, builder=False):
        watch = _Watch(self, run_id, node, label, attempt, builder)
        with self._lock:
            if self._closed:
                watch._stop_once('abort')
            else:
                self._active[watch.nonce] = watch
        try:
            yield watch
        finally:
            with self._lock:
                self._active.pop(watch.nonce, None)

    def list(self):
        with self._lock:
            now = self._clock()
            return [w._row(now) for w in self._active.values() if w._visible(now)]

    def request(self, data):
        if (type(data) is not dict or data.keys() != {'id', 'node', 'attempt', 'nonce', 'choice'}
                or any(type(data[k]) is not str for k in ('id', 'node', 'nonce', 'choice'))
                or type(data['attempt']) is not int or data['choice'] not in ('wait', 'abort', 'retry')):
            raise ValueError('Select the current call and choose wait, abort or retry.')
        with self._lock:
            watch = self._active.get(data['nonce'])
            now = self._clock()
            if (self._closed or watch is None or not watch._visible(now)
                    or (watch.id, watch.node, watch.attempt) != (data['id'], data['node'], data['attempt'])):
                raise ValueError(_STALE)
            choice = data['choice']
            if watch.checking:
                raise ValueError('Studio is checking the outcome. Wait for the result before taking action.')
            if watch.stopping and choice != watch.stopping:
                raise ValueError('This call is already stopping. Check the outcome before taking action.')
            if choice == 'wait':
                watch.waiting = True
            else:
                watch._stop_once(choice)
            return dict(call=watch._row(now))

    def close(self):
        """Also cover a worker entering track after the window starts shutting down."""
        with self._lock:
            self._closed = True
            for watch in self._active.values():
                watch._stop_once('abort')
