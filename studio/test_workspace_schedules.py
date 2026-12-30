"""Window timer checks with a synthetic clock and disposable Studio home."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import examples


class WindowSchedules(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.now = 60
        self.model = Mock(side_effect=AssertionError('No model calls'))
        self.open()
        self.config = dict(id='a', revision=1, graph=examples.library()[0],
                           inputs={'title': ' Test '}, grants=[], step=False,
                           rule=dict(type='cron', cron='* * * * *'), confirmed=True)

    def open(self):
        self.studio = app.Studio(self.home, invoke=self.model)
        self.addCleanup(self.studio.stop)
        self.workspace = self.studio.workspace
        self.service = self.workspace.schedules
        self.service.clock = lambda: self.now
        self.service.processes = Mock(return_value=[])

    def poll(self):
        with patch.object(self.workspace.halt, 'wait', side_effect=[False, True]):
            self.workspace._check()
        self.studio.wait_for_work()
        self.assertEqual(self.workspace.warning, '')

    def rows(self):
        return {r['id']: r for r in self.studio.request('schedule-list', {})['schedules']}

    def enroll(self, **kwargs):
        self.studio.request('schedule-enroll', dict(self.config, **kwargs))

    def files(self):
        return {p.name: (p.stat().st_mtime_ns, p.read_bytes())
                for p in self.home.rglob('*') if p.is_file()}

    def test_preview_and_unapproved_requests_leave_no_state(self):
        before = self.files()
        self.assertEqual(self.rows(), {})
        self.poll()
        for change in [dict(confirmed=False), dict(automatic=1),
                       dict(automatic=True, rule=dict(type='manual'))]:
            with self.assertRaises(ValueError):
                self.enroll(**change)
        preview = self.studio.request('schedule-preview', dict(cron='* * * * *', timezone='UTC'))
        self.assertEqual(self.files(), before)
        self.assertEqual(preview['next'], [120, 180, 240])

    def test_existing_rows_stay_dormant(self):
        self.enroll()
        self.enroll(id='b', rule=dict(type='process_starts', match='Sample'))
        self.service.processes.reset_mock()
        before = self.files()
        self.now = 120
        self.poll()
        self.service.processes.assert_not_called()
        self.assertEqual(self.files(), before)
        self.assertFalse(self.rows()['a']['automatic'])

    def test_automatic_is_revision_scoped(self):
        self.enroll(automatic=True)
        self.enroll(id='b')
        before = self.rows()['b']
        self.now = 120
        self.studio.selecting = True
        self.poll()
        self.assertFalse(self.rows()['a']['occurrence'])
        self.studio.selecting = False
        self.poll()
        self.poll()
        self.assertEqual(self.rows()['a']['status'], 'completed')
        self.assertEqual(self.rows()['b'], before)
        self.studio.stop()
        self.open()
        self.poll()
        self.assertEqual(len(list(self.studio.runs.glob('*.json'))), 1)
        self.enroll(revision=2, expected=self.rows()['a']['checkpoint'])
        with self.assertRaises(ValueError):
            self.enroll(revision=2, automatic=True)
        self.now = 180
        self.poll()
        self.assertIsNone(self.rows()['a']['occurrence'])

    def test_review_rejects_new_rows_and_replacement_during_tick(self):
        self.enroll()
        expected = {'a': self.rows()['a']['checkpoint']}
        self.enroll(id='b')
        self.now = 120
        with self.assertRaises(ValueError):
            self.studio.request('schedule-tick', dict(confirmed=True, expected=expected))
        self.assertIsNone(self.rows()['a']['occurrence'])
        expected['b'] = self.rows()['b']['checkpoint']
        dispatch = self.service.dispatch

        def replace(key, step):
            dispatch(key, step)
            self.enroll(id='b', revision=2, expected=expected['b'])
        self.service.dispatch = replace
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.studio.request('schedule-tick', dict(confirmed=True, expected=expected))
        self.studio.wait_for_work()
        self.assertIsNone(self.rows()['b']['occurrence'])

    def test_tick_and_timer_share_one_occurrence(self):
        self.enroll(automatic=True)
        self.now = 120
        with ThreadPoolExecutor(2) as pool:
            a = pool.submit(self.poll)
            b = pool.submit(self.studio.request, 'schedule-tick', dict(confirmed=True))
            a.result()
            b.result()
        self.studio.wait_for_work()
        self.assertEqual(len(list(self.studio.runs.glob('*.json'))), 1)
        self.model.assert_not_called()

    @patch('trial_state.automatic_inference_blocked', return_value=False, create=True)
    def test_provider_change_blocks_before_reservation(self, guard):
        g = examples.cycle('Summary', [examples.node('title', 'Title', 'input', 0),
            examples.node('agent', 'Summary', 'agent', 1, out='object',
                          prompt='Summarize', fields=['summary'])], [('title', 'agent')])
        info = dict(configured=False, credits=False, reason='')
        with patch.object(self.studio, 'provider_info', return_value=info):
            before = self.files()
            with self.assertRaisesRegex(ValueError, 'Choose a provider'):
                self.enroll(automatic=True, graph=g, grants=['inference'], callLimit=1)
            self.assertEqual(self.files(), before)
            info['configured'] = True
            self.enroll(automatic=True, graph=g, grants=['inference'], callLimit=1)
            before = self.files()
            self.now = 120
            info['credits'] = True
            with self.assertRaisesRegex(ValueError, 'credit'):
                self.service.poll()
            self.assertEqual(self.files(), before)
            self.model.assert_not_called()
            guard.assert_called()

    def test_replacement_between_scan_and_admission_revokes_timer(self):
        self.enroll(automatic=True)
        self.enroll(id='b', automatic=True)
        expected = self.rows()['b']['checkpoint']
        dispatch = self.service.dispatch

        def replace(key, step):
            dispatch(key, step)
            self.now = 90  # Simulate a writer with an earlier clock.
            self.enroll(id='b', revision=2, expected=expected,
                        rule=dict(type='process_starts', match='Sample'))
            self.service.processes.reset_mock()
            self.now = 120
        self.service.dispatch = replace
        self.now = 120
        self.poll()
        self.assertFalse(self.rows()['b']['automatic'])
        self.assertIsNone(self.rows()['b']['occurrence'])
        self.service.processes.assert_not_called()

    def test_upstream_uses_reviewed_revision_without_writing_parent(self):
        self.enroll(rule=dict(type='manual'))
        rule = dict(type='upstream', id='a', revision=1)
        self.enroll(rule=dict(type='manual'), revision=2, expected=self.rows()['a']['checkpoint'])
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.enroll(id='b', automatic=True, rule=rule)
        self.enroll(id='b', automatic=True, rule=dict(rule, revision=2))
        dispatch = self.service.dispatch
        self.service.dispatch = lambda *_: None
        occurrence, = self.studio.request('schedule-fire', dict(
            confirmed=True, id='a', expected=self.rows()['a']['checkpoint']))['admitted']
        self.service.dispatch = dispatch
        self.studio.engine.advance(occurrence)
        before = self.rows()['a']
        self.now = 120
        self.poll()
        self.assertEqual(self.rows()['a'], before)
        self.assertIsNotNone(self.rows()['b']['occurrence'])

    def test_manual_fire_occupies_timer_slot_until_run_finishes(self):
        self.enroll(automatic=True)
        self.service.dispatch = lambda *_: None
        occurrence, = self.studio.request('schedule-fire', dict(
            id='a', confirmed=True, expected=self.rows()['a']['checkpoint']))['admitted']
        self.now = 120
        self.poll()
        row = self.rows()['a']
        self.assertEqual(row['events'][-1]['reason'], 'busy')
        self.assertEqual(row['occurrence'], occurrence)
        self.studio.engine.advance(occurrence)
        self.poll()
        self.assertEqual(self.rows()['a']['status'], 'completed')
        self.assertEqual(len(list(self.studio.runs.glob('*.json'))), 1)

    def test_lost_acknowledgement_stops_checks_and_restart_cannot_repeat(self):
        self.enroll(automatic=True)
        self.now = 120
        self.service.dispatch = Mock(side_effect=RuntimeError('Lost response'))
        with patch.object(self.workspace.halt, 'wait', side_effect=[False, True]):
            self.workspace._check()
        self.assertTrue(self.studio.request('schedule-list', {})['warning'])
        row = self.rows()['a']
        self.assertEqual(row['status'], 'admitted')
        self.studio.stop()
        self.open()
        self.now = 180
        self.poll()
        self.assertEqual(self.rows()['a']['occurrence'], row['occurrence'])
        self.assertEqual(self.studio.engine.peek(row['occurrence'])['status'], 'ready')
        self.assertEqual(len(list(self.studio.runs.glob('*.json'))), 1)
