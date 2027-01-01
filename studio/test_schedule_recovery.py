"""Exercise schedule recovery with private Studio homes and synthetic inputs."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

import engine
import examples
import graph
import schedules


class ScheduleRecovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.model = Mock(side_effect=AssertionError('Unexpected model attempt'))
        self.engine = engine.Engine(self.home / 'runs', self.model)
        self.config = dict(id='source', revision=1, graph=examples.library()[0],
                           inputs={'title': '  Example\n'}, grants=[], step=False,
                           rule=dict(type='manual'))

    def request(self, op, now=60, dispatch=None, **params):
        service = schedules.Schedules(self.home, self.engine, clock=lambda: now, dispatch=dispatch)
        return service.request('schedule' + op, dict(confirmed=True, **params))

    def row(self, key='source'):
        rows = schedules.Schedules(self.home, self.engine).request('scheduleList', {})['schedules']
        return next(row for row in rows if row['id'] == key)

    def control(self, op, key='source', **kwargs):
        return self.request(op, id=key, expected=self.row(key)['checkpoint'], **kwargs)

    def enroll_model(self):
        g = examples.cycle('Summary', [examples.node('title', 'Title', 'input', 0),
            examples.node('agent', 'Summary', 'agent', 1, out='object',
                          prompt='Summarize', fields=['summary'])], [('title', 'agent')])
        self.config.update(graph=g, grants=['inference'], callLimit=1,
                           rule=dict(type='cron', cron='* * * * *'))
        self.request('Enroll', **self.config)

    def test_terminal_without_retained_evidence_cannot_trigger_child(self):
        self.request('Enroll', **self.config)
        self.request('Enroll', **dict(self.config, id='child', rule=dict(type='upstream', id='source')))
        key, = self.control('Fire', dispatch=lambda *_: None)['admitted']
        self.engine.advance(key)
        self.assertEqual(self.engine.peek(key)['status'], 'completed')
        for ext in ('.lock', '.head'):
            (self.engine.root / (key + ext)).unlink()
        with self.assertRaises((ValueError, OSError)):
            self.request('Tick', now=120)
        with self.assertRaises((ValueError, OSError)):
            self.control('Inspect')
        self.assertTrue(self.row()['running'])
        self.assertIsNone(self.row('child')['occurrence'])

    def test_completed_before_enrollment_but_inspected_after(self):
        self.request('Enroll', **self.config)

        def lost_ack(key, step):
            self.engine.advance(key, step=step, expected=1)
            raise RuntimeError('Lost dispatch response')

        with self.assertRaisesRegex(RuntimeError, 'Lost dispatch'):
            self.control('Fire', dispatch=lost_ack)
        self.request('Enroll', **dict(self.config, id='child', rule=dict(type='upstream', id='source')))
        self.assertEqual(self.row()['status'], 'admitted')
        self.assertFalse(self.request('Tick', now=61)['admitted'])
        self.control('Inspect', now=62)
        self.assertEqual(self.row()['status'], 'completed')
        self.assertFalse(self.request('Tick', now=120)['admitted'])
        self.control('Fire', now=121)
        self.assertEqual(len(self.request('Tick', now=122)['admitted']), 1)

    def test_completion_during_pause_cannot_reappear_after_resume(self):
        self.request('Enroll', **self.config)
        self.control('Fire')
        self.request('Enroll', **dict(self.config, id='child', rule=dict(type='upstream', id='source')))
        self.control('Pause', 'child')

        def delayed_ack(key, step):
            self.engine.advance(key, step=step, expected=1)
            self.control('Resume', 'child', now=62)
            self.assertFalse(self.request('Tick', now=63)['admitted'])

        self.control('Fire', now=61, dispatch=delayed_ack)
        self.assertFalse(self.request('Tick', now=64)['admitted'])
        self.control('Fire', now=65)
        self.assertEqual(len(self.request('Tick', now=66)['admitted']), 1)

    def test_exit_in_model_and_concurrent_restart(self):
        self.enroll_model()
        code = """
import os, sys
from pathlib import Path
import engine, schedules
home = Path(sys.argv[1])
def interrupted(*args, **kwargs):
    os._exit(77)
service = schedules.Schedules(home, engine.Engine(home / 'runs', interrupted), clock=lambda: 120)
service.request('scheduleTick', {'confirmed': True})
"""
        proc = subprocess.run([sys.executable, '-B', '-c', code, str(self.home)],
                              cwd=Path(__file__).parent, timeout=15)
        self.assertEqual(proc.returncode, 77)
        key = self.row()['occurrence']
        self.assertEqual(self.row()['status'], 'admitted')
        self.assertEqual(self.engine.peek(key)['status'], 'running')
        with ThreadPoolExecutor(4) as pool:
            def tick(now):
                return self.request('Tick', now=now)['admitted']
            self.assertEqual(list(pool.map(tick, [120, 180, 180, 120])), [[], [], [], []])
        self.control('Inspect', now=181)
        self.assertEqual(self.row()['status'], 'uncertain')
        self.assertFalse(self.request('Tick', now=240)['admitted'])
        with self.assertRaises(ValueError):
            self.control('Fire', now=241)
        run = self.engine.peek(key)
        self.assertEqual(run['inputs'], self.config['inputs'])
        self.assertEqual(run['grants'], ['inference'])
        self.assertEqual(run['callBudget'], dict(initial=1, maximum=1, used=1))
        self.assertEqual(sum(e['event'] == 'admitted' for e in self.row()['events']), 1)
        self.model.assert_not_called()

    def test_same_revision_rejects_a_changed_request(self):
        self.enroll_model()
        loaded = self.row()
        for difference in (dict(inputs={'title': 'Example'}), dict(step=True), dict(callLimit=2),
                           dict(grants=['inference', 'usageCredits']),
                           dict(graph=dict(self.config['graph'], name='Renamed'))):
            with self.subTest(change=list(difference)), self.assertRaises(ValueError):
                self.request('Enroll', **dict(self.config, **difference))
            self.assertEqual(self.row(), loaded)
        self.assertEqual(loaded['inputDigest'], graph.digest(self.config['inputs']))
        self.assertEqual(loaded['pin'], graph.digest(self.config['graph']))
        self.model.assert_not_called()

    def test_conflicting_grant_never_recovered_or_dispatched(self):
        self.enroll_model()
        key = graph.digest(['studio-slot', 'source', 120])[:32]
        self.engine.create_once(self.config['graph'], self.config['inputs'],
                                ['inference', 'usageCredits'], key, call_limit=1)
        before = self.engine.peek(key)
        with self.assertRaises(ValueError):
            self.request('Tick', now=120)
        with self.assertRaises(ValueError):
            self.control('Inspect')
        self.assertFalse(self.request('Tick', now=180)['admitted'])
        self.assertEqual(self.engine.peek(key), before)
        self.model.assert_not_called()
