"""Offline turn watch tests using a manual clock and concurrent decisions."""
from concurrent.futures import ThreadPoolExecutor
import threading
import unittest

import long_calls


class LongCalls(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.manager = long_calls.Manager(clock=lambda: self.now)

    def track(self, node='draft'):
        return self.manager.track('a'*32, node, 'Synthetic step', 1)

    def data(self, watch, choice='wait'):
        return dict(id='a'*32, node=watch.node, attempt=1, nonce=watch.nonce, choice=choice)

    def test_visibility_begins_at_120_after_send_not_setup_or_progress(self):
        with self.track() as watch:
            self.now = 700
            watch.signal('progress')
            self.assertEqual(self.manager.list(), [])
            watch.signal('sent')
            self.now += 119.99
            self.assertEqual(self.manager.list(), [])
            with self.assertRaises(ValueError):
                self.manager.request(self.data(watch))
            watch.signal('sent')
            self.now = 820
            self.assertEqual(self.manager.list(), [dict(id='a'*32, node='draft',
                label='Synthetic step', attempt=1, nonce=watch.nonce, seconds=120,
                quietSeconds=120, waiting=False, stopping='', checking=False)])
            watch.signal('progress')
            self.now += 720
            row, = self.manager.list()
            self.assertEqual((row['seconds'],row['quietSeconds']), (840,720))
            self.assertFalse(watch.cancelled())
            row['waiting'] = True
            self.assertFalse(self.manager.list()[0]['waiting'])
        self.assertEqual(self.manager.list(), [])

    def test_wait_stays_actionable_and_never_restarts_the_timer(self):
        with self.track() as watch:
            watch.signal('sent')
            self.now = 120
            for _ in range(2):
                answer = self.manager.request(self.data(watch))
                self.assertTrue(answer['call']['waiting'])
                self.assertFalse(watch.cancelled())
            self.now = 600
            answer = self.manager.request(self.data(watch,'retry'))
            self.assertEqual(answer['call']['seconds'],600)
            self.assertEqual(answer['call']['stopping'],'retry')
            self.assertFalse(answer['call']['waiting'])
            self.assertTrue(watch.cancelled())
            self.assertEqual(self.manager.request(self.data(watch,'retry')),answer)
            for choice in ('abort','wait'):
                with self.assertRaises(ValueError):
                    self.manager.request(self.data(watch,choice))
        self.assertEqual(watch.stopping,'retry')
        self.assertEqual(self.manager.list(),[])

    def test_checking_disables_actions_and_late_signals(self):
        with self.track() as watch:
            watch.signal('sent')
            self.now = 121
            watch.signal('checking')
            watch.signal('progress')
            watch.signal('sent')
            for choice in ('wait','abort','retry'):
                with self.assertRaisesRegex(ValueError,'checking'):
                    self.manager.request(self.data(watch,choice))
            row, = self.manager.list()
            self.assertTrue(row['checking'])
            self.assertEqual(row['quietSeconds'],121)
            self.assertFalse(watch.cancelled())

    def test_invalid_stale_and_reused_identifiers(self):
        with self.track() as previous:
            previous.signal('sent')
            self.now = 150
            stale = self.data(previous,'abort')
        with self.track() as watch:
            watch.signal('sent')
            self.now += 150
            data = self.data(watch,'retry')
            for invalid in (None, [], {}, stale, dict(data, nonce=[]), dict(data, extra=True),
                            dict(data, choice='restart'), dict(data, attempt=True), dict(data, attempt=1.0),
                            dict(data, id='b'*32), dict(data, node='other'), dict(data, attempt=2)):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    self.manager.request(invalid)
            previous.signal('checking')
            self.assertFalse(self.manager.list()[0]['checking'])
            self.assertFalse(watch.cancelled())

    def test_competing_stops_are_atomic_and_do_not_affect_another_call(self):
        with self.track() as watch, self.track('review') as other:
            for current in (watch,other):
                current.signal('sent')
            self.now = 600
            barrier = threading.Barrier(2,timeout=5)
            def choose(choice):
                barrier.wait()
                try:
                    return self.manager.request(self.data(watch,choice))['call']['stopping']
                except ValueError:
                    return None
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(choose,['abort','retry']))
            self.assertEqual(results.count(None),1)
            self.assertIn(watch.stopping,('abort','retry'))
            self.assertIn(watch.stopping,results)
            self.assertTrue(watch.cancelled())
            self.assertFalse(other.cancelled())

    def test_close_cancels_current_and_late_workers(self):
        with self.track() as watch, self.track('setup') as early:
            watch.signal('sent')
            self.now = 600
            self.manager.request(self.data(watch))
            self.manager.close()
            self.manager.close()
            with self.assertRaises(ValueError):
                self.manager.request(self.data(watch,'retry'))
            for call in (watch,early):
                self.assertTrue(call.cancelled())
                self.assertEqual(call.stopping,'abort')
            with self.track('late') as late:
                self.assertTrue(late.cancelled())
        self.assertEqual(self.manager.list(),[])

    def test_exception_removes_call_and_invalidates_old_controls(self):
        with self.assertRaises(RuntimeError):
            with self.track() as watch:
                watch.signal('sent')
                self.now = 120
                raise RuntimeError('fixture')
        self.assertEqual(self.manager.list(),[])
        with self.assertRaises(ValueError):
            self.manager.request(self.data(watch,'abort'))


if __name__ == '__main__':
    unittest.main()
