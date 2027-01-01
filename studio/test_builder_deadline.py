"""Simulate elapsed time after one fake turn/start. No live model or login."""
import json
from unittest import TestCase
from unittest.mock import patch

import builder
import codex_adapter as adapter
import examples
import graph
import test_foreground_access as synthetic


class BuilderDeadline(TestCase):
    def setUp(self):
        self.fixture = synthetic.ForegroundAccess()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.studio = self.fixture.host
        authorization = self.fixture.record()
        synthetic.access.test_once(self.studio, authorization)
        self.assertEqual(self.fixture.count(), 1)
        self.data = dict(graph=examples.library()[0], intent='Show a complete example.', mode='codex')

    def build(self, seconds, *, near_reset=False, before=False, choice=None):
        view = self.studio.request('build-preview', self.data, local_log=True)
        current = graph.loads(view['prompt'][len(builder.RULES):])['current']
        self.fixture.reply = dict(graph=json.dumps(current), summary='Synthetic', question='')
        rpc = adapter._Server.rpc
        elapsed = 0
        self.studio.long_calls._clock = lambda: elapsed
        self.notices = []

        def advance(server, method, params):
            nonlocal elapsed
            result = rpc(server, method, params)
            if near_reset and method == 'account/rateLimits/read':
                result['rateLimitsByLimitId']['codex']['primary']['resetsAt'] -= 300
            if method == ('initialize' if before else 'turn/start'):
                elapsed = seconds
                self.notices = self.studio.request('inbox', {}, local_log=True)['waitingCalls']
                if choice and self.notices:
                    row, = self.notices
                    data = {key: row[key] for key in ('id', 'node', 'nonce', 'attempt')}
                    self.studio.request('long-call', dict(data, choice='wait'), local_log=True)
                    self.studio.request('long-call', dict(data, choice=choice), local_log=True)
            return result

        with patch.object(adapter._Server, 'rpc', advance), patch.object(adapter, 'time', wraps=adapter.time) as clock:
            clock.monotonic.side_effect = lambda: 1000 + elapsed
            return self.studio.request('build', dict(self.data, confirmed=True, ticket=view['ticket'],
                                                     material=view['material']), local_log=True)

    def test_builder_accepts_slow_reply_once_after_ordinary_run_deadline(self):
        result = self.build(150)
        self.assertEqual(result['graph'], self.data['graph'])
        self.assertEqual(result['provenance']['elapsedMs'], 150000)
        self.assertEqual(self.fixture.count(), 2)
        self.fixture.check_closed()

    def test_builder_waits_for_operator_and_reply_without_a_cutoff(self):
        result = self.build(7200)
        self.assertEqual(result['graph'], self.data['graph'])
        self.assertEqual(result['provenance']['elapsedMs'], 7200000)
        self.assertEqual(self.fixture.count(), 2)
        row, = self.notices
        self.assertEqual((row['kind'],row['node'],row['seconds']),('builder','proposal',7200))
        self.assertNotIn(self.data['intent'], json.dumps(row))
        self.assertEqual(self.studio.long_calls.list(), [])
        self.fixture.check_closed()

    def test_retry_after_wait_keeps_pending_turn_and_does_not_replay(self):
        with self.assertRaises(adapter.AdapterError) as error:
            self.build(241, choice='retry')
        self.assertEqual(error.exception.code, 'cancelled')
        self.assertIs(error.exception.attempted, True)
        self.assertEqual(self.fixture.count(), 2)
        self.assertFalse(list(self.studio.proposals.iterdir()))
        self.assertEqual(self.studio.long_calls.list(), [])
        self.assertEqual(synthetic.access.view(self.studio)['phase'], 'sending')
        self.assertEqual(self.studio.bootstrap()['providerHold'], 'prior_attempt')
        self.fixture.check_closed()

    def test_near_reset_skips_deadline_but_checks_postflight(self):
        result = self.build(121, near_reset=True)
        self.assertEqual(result['graph'], self.data['graph'])
        self.assertEqual(self.fixture.count(), 2)
        self.assertEqual(synthetic.access.view(self.studio)['phase'], 'enabled')

    def test_browser_builder_can_wait_and_stop_without_native_privileges(self):
        self.studio.foreground = False
        def route(prompt, schema, *, cancel):
            now = 10
            self.studio.long_calls._clock = lambda: now
            cancel.studio_wait('sent')
            now += 1000
            notice, = self.studio.request('inbox', {}, local_log=True)['waitingCalls']
            self.assertNotIn('waitingCalls', self.studio.request('inbox', {}))
            data = {key: notice[key] for key in ('id', 'node', 'nonce', 'attempt')}
            with self.assertRaises(ValueError):
                self.studio.request('long-call', dict(data, choice='abort'))
            self.studio.request('long-call', dict(data, choice='wait'), local_log=True)
            self.assertFalse(cancel())
            self.studio.request('long-call', dict(data, choice='abort'), local_log=True)
            self.assertTrue(cancel())
            raise adapter.AdapterError('cancelled', attempted=True)

        with patch.object(self.studio, 'inference_route', return_value=route), self.assertRaises(adapter.AdapterError) as caught:
            self.build(0)
        self.assertTrue(caught.exception.attempted)
        self.assertEqual(self.studio.long_calls.list(), [])
        self.assertEqual(self.fixture.count(), 1)

    def test_startup_still_expires_before_dispatch(self):
        with self.assertRaises(adapter.AdapterError) as error:
            self.build(21, before=True)
        self.assertEqual(error.exception.code, 'timeout')
        self.assertIs(error.exception.attempted, False)
        self.assertEqual(self.fixture.count(), 1)
        self.assertEqual(synthetic.access.view(self.studio)['phase'], 'enabled')
        self.fixture.check_closed()
