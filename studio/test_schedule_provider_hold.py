"""Exercise schedule admission with in-memory receipts, timers and journals."""
from contextlib import nullcontext
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import codex_adapter
from examples import cycle, node
import provider
import schedules
import trial_state
import workspace


def row(key, grants):
    task = (node('task','Draft','agent',1,out='object',prompt='Draft',fields=['text']) if grants
            else node('task','Clean','script',1,op='trim',arg=''))
    g = cycle(key,[node('brief','Input','input',0),task],[('brief','task')])
    config = schedules._configuration(dict(id=key, revision=1, grants=grants, step=False,
        inputs={'brief':'Sample'}, graph=g, callLimit=1 if grants else None, automatic=True,
        confirmed=True, rule=dict(type='cron', cron='* * * * *')), 60)
    return dict(config=config, cursor=60, events=[], running=False, paused=False, retired=False,
                status='idle', occurrence=None, sourceAvailable=None)


class ScheduleProviderHold(unittest.TestCase):
    def setUp(self):
        self.now = 120
        guard = patch.object(trial_state, 'automatic_inference_blocked', return_value=False, create=True)
        self.guard = guard.start()
        self.addCleanup(guard.stop)
        self.rows = {'model': row('model', ['inference']), 'local': row('local', [])}
        self.receipt = object.__new__(trial_state.Ledger)
        self.receipt.record = dict(version=1, status='pending', at=100, id='a' * 32)
        self.lock = self.stub(trial_state, 'inspect_pending', side_effect=self.receipt.pending)
        process = self.stub(codex_adapter, '_process', side_effect=AssertionError('Unexpected process'))
        self.addCleanup(process.assert_not_called)
        self.stub(provider, '_preference', return_value=None)
        self.stub(provider.Selected, 'require_current', side_effect=codex_adapter.AdapterError('provider_changed'))
        route = provider.Selected('unused', dict(version=2, reserve=0, credits=False))
        self.open_root(route, 'unused')

    def open_root(self, route, root):
        host = SimpleNamespace(invoke=route, review_nonce='test', home=root, engine=Mock(),
                               provider_info=lambda: dict(configured=True, revision='test', reason='', credits=False))
        self.service = service = workspace.Workspace(host, 'unused').schedules
        service.clock = lambda: self.now
        service._locked = lambda **kw: nullcontext(deepcopy(self.rows))
        service._save = lambda rows, **kw: setattr(self, 'rows', deepcopy(rows))
        service._verify = lambda row: dict(events=[{}])
        service.engine.create_once.side_effect = lambda graph, inputs, grants, key, **kw: (key, True)
        service._dispatch = Mock()

    def stub(self, target, name, **opts):
        change = patch.object(target, name, **opts)
        self.addCleanup(change.stop)
        return change.start()

    def test_two_roots_miss_original_hold_but_cannot_start_model_schedules(self):
        # The transient receipt is gone before either root is opened.
        self.receipt.record['status'] = 'acknowledged'
        self.guard.return_value = True
        for root, action in [('first', 'automatic'), ('second', 'scheduleTick')]:
            with self.subTest(root=root):
                self.rows = {'model': row('model', ['inference']), 'local': row('local', [])}
                self.open_root(provider.Selected(root, dict(version=2, reserve=0, credits=False)), root)
                self.assertIsNone(self.service._change(action, 'model', None, 240))
                model = self.rows['model']
                self.assertTrue(model['paused'])
                self.assertIsNone(model['occurrence'])
                self.assertEqual([(e['event'], e['reason']) for e in model['events']],
                                 [('skipped', 'coalesced'), ('paused', 'provider_hold')])
                self.service.engine.create_once.assert_not_called()
                self.assertIsNotNone(self.service._change(action, 'local', None, 240))
                self.service.engine.create_once.assert_called_once()
        self.assertEqual(self.guard.call_count, 2)
        self.lock.assert_not_called()

    def test_automatic_hold_rejects_enroll_amend_fire_and_resume(self):
        self.receipt.record['status'] = 'acknowledged'
        self.guard.return_value = True
        config = self.rows['model']['config']
        before = deepcopy(self.rows)
        with self.assertRaisesRegex(ValueError, 'on hold'):
            self.service._enroll(dict(config, id='new'), None, self.now)
        expected = schedules._checkpoint(self.rows['model'])
        with self.assertRaisesRegex(ValueError, 'on hold'):
            self.service._enroll(dict(config, revision=2), expected, self.now)
        with self.assertRaisesRegex(ValueError, 'on hold'):
            self.service.request('scheduleFire', dict(id='model', expected=expected, confirmed=True))
        self.assertEqual(self.rows, before)
        self.rows['model']['paused'] = True
        with self.assertRaisesRegex(ValueError, 'on hold'):
            self.resume()
        self.assertTrue(self.rows['model']['paused'])
        self.service.engine.create_once.assert_not_called()
        self.service._dispatch.assert_not_called()

    def test_user_guard_must_report_explicit_false(self):
        self.receipt.record['status'] = 'acknowledged'
        for value in (None, 0, 'false', OSError(), trial_state.StateError('trial_storage')):
            with self.subTest(value=value):
                self.rows['model'] = row('model', ['inference', 'usageCredits'])
                self.guard.side_effect = [value]
                self.assertIsNone(self.service._change('automatic', 'model', None, self.now))
                self.assert_held()
        self.service.engine.create_once.assert_not_called()

    def test_missing_user_guard_blocks_only_automatic_model_work(self):
        with patch.object(trial_state, 'automatic_inference_blocked', None):
            self.assertIsNone(self.service._change('automatic', 'model', None, self.now))
            self.assert_held()
            self.assertIsNotNone(self.service._change('automatic', 'local', None, self.now))
        self.guard.assert_not_called()

    def test_clear_user_guard_preserves_existing_checks(self):
        self.receipt.record['status'] = 'acknowledged'
        self.assertIsNotNone(self.service._change('automatic', 'model', None, self.now))
        self.guard.assert_called_once_with()
        self.lock.assert_called_once()
        self.service.engine.create_once.assert_called_once()

    def test_user_guard_busy_does_not_pause_or_reserve(self):
        self.guard.side_effect = trial_state.StateError('busy')
        before = deepcopy(self.rows)
        self.assertIsNone(self.service._change('automatic', 'model', None, self.now))
        self.assertEqual(self.rows, before)
        self.service.engine.create_once.assert_not_called()

    def test_explicit_fire_stops_before_reservation(self):
        before = deepcopy(self.rows)
        data = dict(id='model', expected=schedules._checkpoint(self.rows['model']), confirmed=True)
        with self.assertRaisesRegex(ValueError, 'Provider on hold'):
            self.service.request('scheduleFire', data)
        self.assertEqual(self.rows, before)
        self.service.engine.create_once.assert_not_called()
        self.service._dispatch.assert_not_called()

    def assert_held(self):
        model = self.rows['model']
        self.assertTrue(model['paused'])
        self.assertFalse(model['running'])
        self.assertIsNone(model['occurrence'])
        self.assertEqual([e['event'] for e in model['events']], ['paused'])
        self.assertEqual(model['events'][0]['reason'], 'provider_hold')
        self.assertFalse(schedules._enabled(model))

    def resume(self):
        data = dict(id='model', expected=schedules._checkpoint(self.rows['model']), confirmed=True)
        return self.service.request('scheduleResume', data)

    def test_manual_tick_pauses_only_held_row(self):
        result = self.service.request('scheduleTick', dict(confirmed=True))
        self.assert_held()
        self.assertEqual(result['admitted'], [self.rows['local']['occurrence']])
        self.service.engine.create_once.assert_called_once()
        self.lock.assert_called_once()
        self.assertEqual(self.receipt.record['status'], 'pending')

    def test_timer_does_not_catch_up_after_clearance_or_resume(self):
        old = schedules._checkpoint(self.rows['model'])
        self.service.poll()
        self.assert_held()
        with self.assertRaisesRegex(ValueError, 'Provider on hold'):
            self.resume()
        self.receipt.record['status'] = 'acknowledged'
        self.now = 240
        self.service.poll()
        self.service.request('scheduleTick', dict(confirmed=True))
        self.assert_held()
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.service.request('scheduleResume', dict(id='model', expected=old, confirmed=True))
        self.assertEqual(self.resume()['admitted'], [])
        self.service.poll()
        self.service._dispatch.assert_called_once()
        self.now = 300
        self.service.poll()
        self.service.poll()
        reserved = [e['instant'] for e in self.rows['model']['events'] if e['event'] == 'reserved']
        self.assertEqual(reserved, [300])
        self.assertEqual(self.service._dispatch.call_count, 2)

    def test_unreadable_receipt_pauses_model_only(self):
        self.lock.side_effect = trial_state.StateError('trial_storage')
        self.service.poll()
        self.assert_held()
        self.assertTrue(self.rows['local']['occurrence'])

    def test_busy_lock_defers_without_pausing(self):
        self.lock.side_effect = trial_state.StateError('busy')
        before = deepcopy(self.rows['model'])
        self.service.poll()
        self.assertEqual(self.rows['model'], before)
        self.assertTrue(self.rows['local']['occurrence'])

    def test_running_row_keeps_ordinary_busy_handling(self):
        self.rows['model'].update(running=True, status='admitted')
        self.service.poll()
        self.lock.assert_not_called()
        self.assertFalse(self.rows['model']['paused'])
        self.assertEqual(self.rows['model']['events'][-1]['reason'], 'busy')

    def test_event_resume_resamples_without_replaying(self):
        model = self.rows['model']
        model.update(sample='before')
        model['config']['rule'] = dict(type='process_starts', match='Synthetic')
        self.service.processes = lambda: []
        probe = self.stub(schedules.events, 'probe', side_effect=[
            ('after', ['sample']), ('baseline', []), ('baseline', []), ('future', ['new'])])
        self.service.poll()
        self.assert_held()
        self.receipt.record['status'] = 'acknowledged'
        self.now = 180
        self.service.poll()
        self.assertEqual(probe.call_count, 1)
        self.resume()
        self.assertIsNone(probe.call_args.args[1])
        self.now = 195
        self.service.poll()
        self.assertIsNone(self.rows['model']['occurrence'])
        self.now = 210
        self.service.poll()
        self.assertEqual(self.rows['model']['status'], 'admitted')

    def test_manual_tick_requires_current_review_even_on_hold(self):
        before = deepcopy(self.rows)
        with self.assertRaisesRegex(ValueError, 'Schedules changed'):
            self.service.request('scheduleTick', dict(confirmed=True, expected={}))
        self.assertEqual(self.rows, before)
        self.lock.assert_not_called()
        self.service._dispatch.assert_not_called()
