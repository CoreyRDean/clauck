"""Two callers can share an occurrence, but only one can dispatch it."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import tempfile
from threading import Barrier
import unittest

import engine
import examples
import graph
import schedules


class OccurrenceRaces(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.runs = engine.Engine(self.home / 'runs', None)
        self.source = examples.library()[0]
        self.inputs = {'title': 'test'}
        self.now = 60
        self.service = schedules.Schedules(self.home, self.runs, clock=lambda: self.now)

    def race(self, first, second):
        gate = Barrier(2, timeout=10)

        def attempt(action):
            gate.wait()
            return action()

        with ThreadPoolExecutor(2) as pool:
            return list(pool.map(attempt, [first, second]))

    def enroll(self, rule):
        request = dict(id='notes', revision=1, graph=self.source, inputs=self.inputs,
                       grants=[], step=False, callLimit=None, rule=rule, confirmed=True)
        return self.service.request('scheduleEnroll', request)['schedules'][0]['checkpoint']

    def test_competing_manual_and_tick_share_occurrence(self):
        self.enroll(dict(type='cron', cron='* * * * *', timezone='UTC'))
        self.now = 120
        key = graph.digest(['studio-slot', 'notes', self.now])[:32]

        def manual():
            _, created = self.runs.create_once(self.source, self.inputs, [], key)
            if created:
                self.runs.advance(key, expected=1)
            return [key] if created else []

        def tick():
            return self.service.request('scheduleTick', dict(confirmed=True))['admitted']

        self.assertCountEqual(self.race(manual, tick), [[key], []])
        self.assertEqual(manual(), [])
        self.assertEqual(tick(), [])
        self.assertEqual(self.runs.peek(key)['status'], 'completed')
        self.assertEqual(sum(e['event'] == 'created' for e in self.runs.peek(key)['events']), 1)

    def test_competing_manual_fire_rejects_stale_checkpoint(self):
        checkpoint = self.enroll(dict(type='manual'))
        request = dict(id='notes', expected=checkpoint, confirmed=True)

        def fire():
            try:
                return self.service.request('scheduleFire', request)['admitted']
            except ValueError as error:
                self.assertIn('Schedule changed', str(error))
                return []

        key = graph.digest(['studio-manual', 'notes', checkpoint])[:32]
        self.assertCountEqual(self.race(fire, fire), [[key], []])
        self.assertEqual(fire(), [])
        self.assertEqual(self.runs.peek(key)['status'], 'completed')

    def test_duplicate_checks_journal_before_acknowledgment(self):
        key = 'a' * 32
        args = self.source, self.inputs, [], key
        self.assertEqual(self.runs.create_once(*args), (key, True))
        alias = self.home / 'alias'
        os.link(self.home / 'runs' / (key + '.json'), alias)
        with self.assertRaises(ValueError):
            self.runs.peek(key)
        with self.assertRaises(ValueError):
            self.runs.create_once(*args)
        alias.unlink()
        self.assertEqual(self.runs.create_once(*args), (key, False))
        self.assertEqual(len(self.runs.peek(key)['events']), 1)
