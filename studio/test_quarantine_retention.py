"""Interrupt real local commits inside disposable fixture directories only."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import graph
import retention
import trial_state as state


class Interrupted(Exception):
    pass


class QuarantineRetention(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = patch.object(state, 'STORE', Path(tmp.name))
        store.start()
        self.addCleanup(store.stop)
        self.lock = state.STORE / 'guarded-turn.lock'
        self.path = self.lock.with_suffix('.json')
        self.head = self.lock.with_suffix('.head')
        self.lock.touch(mode=0o600, exist_ok=False)
        self.prior = dict(version=1, id='a'*32, at=1700000000, status='pending')
        self.marker = dict(self.prior, version=2, status='quarantined_unknown',
                           sourceDigest=graph.digest(self.prior),
                           decisionDigest=graph.digest('synthetic unknown decision'))
        self.write(self.prior, new=True)

    def write(self, entry, *, new=False):
        retention.commit(self.lock, state.BINDING, graph.digest(entry),
                         lambda: retention.atomic(self.path, graph.encode(entry)), new=new)

    def stop_after(self, n):
        # Let the real replace and both fsyncs finish before cutting the commit.
        saved = retention.atomic
        writes = []

        def cut(path, data):
            saved(path, data)
            writes.append(path)
            if len(writes) == n:
                raise Interrupted

        with patch.object(retention, 'atomic', cut), self.assertRaises(Interrupted):
            self.write(self.marker)
        self.assertEqual(writes, [self.head, self.path, self.head][:n])

    def snapshot(self):
        return [(p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                for p in (self.lock, self.path, self.head)]

    def unavailable(self):
        before = self.snapshot()
        for inspect in (state.inspect_pending, state.automatic_inference_blocked):
            with self.assertRaisesRegex(state.StateError, '^trial_storage$'):
                inspect()
        for _ in range(2):
            with self.assertRaisesRegex(state.StateError, '^trial_storage$'):
                with state.locked():
                    self.fail('An ordinary writer could open an unsettled guard')
        self.assertEqual(self.snapshot(), before)

    def test_stop_after_prepare_leaves_old_marker_inaccessible(self):
        self.stop_after(1)
        self.assertEqual(self.path.read_bytes(), graph.encode(self.prior))
        self.unavailable()

    def test_stop_after_marker_leaves_new_marker_inaccessible(self):
        self.stop_after(2)
        self.assertEqual(self.path.read_bytes(), graph.encode(self.marker))
        self.unavailable()

    def test_stop_after_final_head_retains_unknown_across_ordinary_routes(self):
        self.stop_after(3)
        before = self.snapshot()
        self.assertEqual(state.inspect_pending(), self.marker)
        self.assertTrue(state.automatic_inference_blocked())
        for method, args in [('begin', ()), ('require_clear', ()), ('cancel_unsent', ()),
                             ('finish', ()), ('acknowledge', (self.prior,)),
                             ('acknowledge', (self.marker,))]:
            with self.subTest(method=method), self.assertRaises(state.StateError):
                with state.locked() as ledger:
                    ledger._reserved = self.marker['id']
                    getattr(ledger, method)(*args)
        self.assertEqual(self.snapshot(), before)

    def test_torn_files_and_stale_marker(self):
        self.write(self.marker)
        for path in (self.lock, self.head, self.path):
            raw = path.read_bytes()
            with self.subTest(path=path.suffix):
                path.write_bytes(raw[:-1])
                self.unavailable()
                path.write_bytes(raw)
        self.path.write_bytes(graph.encode(self.prior))
        self.unavailable()

    def test_invalid_digests_with_consistent_head(self):
        for change in (dict(decisionDigest='bad'), dict(sourceDigest='0'*64)):
            self.write(dict(self.marker, **change))
            self.unavailable()
