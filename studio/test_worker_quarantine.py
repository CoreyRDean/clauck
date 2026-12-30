"""A local worker start and a model turn are separate admission boundaries."""
from contextlib import ExitStack
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

import app
import bridge
import codex_adapter as adapter
from examples import cycle, node
import graph
import retention
import trial_state


class WorkerQuarantine(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.guard = self.root / 'guard'
        self.stack.enter_context(patch.object(trial_state, 'STORE', self.guard))
        lock = self.root / 'adapter'
        lock.touch(mode=0o600)
        self.stack.enter_context(patch.object(adapter, '__file__', str(lock)))
        for module, name in ((adapter, '_process'), (adapter, '_probe'), (adapter._Server, 'send'),
                             (trial_state.Ledger, 'begin')):
            blocked = self.stack.enter_context(patch.object(module, name, side_effect=AssertionError(name)))
            self.addCleanup(blocked.assert_not_called)
        self.host = self.window()

    def window(self):
        host = app.Studio(self.root / 'workspace', invoke=adapter.GuardedTrial())
        self.addCleanup(host.stop)
        return host

    def quarantine(self):
        self.guard.mkdir(mode=0o700)
        lock = self.guard / 'guarded-turn.lock'
        lock.touch(mode=0o600)
        old = dict(version=1, id='a'*32, at=1700000000, status='pending')
        marker = dict(old, version=2, status='quarantined_unknown',
                      sourceDigest=graph.digest(old), decisionDigest='b'*64)
        retention.commit(lock, trial_state.BINDING, graph.digest(marker),
                         lambda: retention.atomic(lock.with_suffix('.json'), graph.encode(marker)), new=True)
        return marker

    def enqueue(self):
        timers = self.host.workspace.schedules
        timers.clock = lambda: 60
        g = cycle('Fixture', [node('text','Text','input',0),
            node('work','Label','agent',1,out='object',prompt='Label',fields=['value'])], [('text','work')])
        self.host.request('schedule-enroll', dict(id='demo', revision=1, graph=g, inputs={'text':'test'},
                          grants=['inference'], callLimit=1, step=False, confirmed=True, automatic=True,
                          rule=dict(type='cron', cron='* * * * *')))
        timers.clock = lambda: 120
        timers.poll()
        row, = self.host.request('schedule-list', {})['schedules']
        return row['occurrence']

    def test_hold_after_model_start_still_prevents_transport(self):
        engine = self.host.engine
        authorize = engine.authorize
        seen = []

        def after_start(grants):
            # The engine has committed its started event but has not invoked the adapter.
            seen.append(self.quarantine())
            authorize(grants)

        with patch.object(engine, 'authorize', after_start):
            key = self.enqueue()
            self.host.wait_for_work()
        self.assertFalse(self.host.errors)
        run = engine.peek(key)
        self.assertEqual(seen, [trial_state.inspect_pending()])
        self.assertEqual(run['callBudget']['used'], 1)
        self.assertEqual(run['states']['work']['error'], 'prior_attempt')
        failure, = [e['failure'] for e in run['events'] if e['event']=='error']
        self.assertIs(failure['attempted'], False)
        self.assertEqual(failure['phase'], 'preflight')
        self.assertFalse(any(e['event']=='inference' for e in run['events']))

    def test_cli_continues_a_submitted_run_under_hold(self):
        host, other = self.host, self.window()
        queued, release = Event(), Event()
        advance = host.advance

        def delayed(*args):
            queued.set()
            release.wait(10)
            advance(*args)

        with patch.object(host, 'advance', delayed):
            try:
                key = self.enqueue()
                self.assertTrue(queued.wait(3))
                initial = other.engine.peek(key)
                self.assertEqual((initial['status'], initial['callBudget']['used']), ('ready', 0))
                marker = self.quarantine()
                command = dict(id=key, command='continue', expected=1)
                mcp = bridge.Session(other.home, actor='mcp')
                mcp.studio = other
                with self.assertRaisesRegex(ValueError, 'Resume inference from Studio'):
                    mcp.call('action', command)
                self.assertEqual(other.engine.peek(key), initial)
                cli = bridge.Session(other.home, actor='cli')
                cli.studio = other
                self.assertEqual(cli.call('action', command), dict(id=key))
                settled = other.engine.peek(key)
            finally:
                release.set()
                host.wait_for_work()
        self.assertFalse(host.errors or other.errors)
        self.assertEqual(host.engine.peek(key), settled)
        self.assertEqual(settled['status'], 'paused')
        self.assertEqual(settled['events'][-1]['reason'], 'provider_hold')
        self.assertEqual(settled['states']['text']['status'], 'completed')
        self.assertEqual(settled['states']['work']['attempts'], 0)
        self.assertEqual(settled['callBudget']['used'], 0)
        self.assertEqual(trial_state.inspect_pending(), marker)


if __name__ == '__main__':
    unittest.main()
