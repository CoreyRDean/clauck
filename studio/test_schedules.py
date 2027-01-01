"""Exercise the real local engine in private, temporary Studio homes."""
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import clock_rules
import engine
import events
import examples
import graph
import retention
import schedules


def at(iso):
    return int(datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp())


class Rules(unittest.TestCase):
    def test_calendar(self):
        start = at('2024-02-28')
        after = at('2024-02-29')
        rule = '0 0 29 FEB *'
        self.assertEqual(clock_rules.occurrences(rule, start, count=1), [after])
        self.assertEqual(clock_rules.latest(rule, start, at('2027-01-01')), after)
        self.assertIsNone(clock_rules.latest(rule, after, at('2027-01-01')))
        self.assertEqual(clock_rules.latest('*/15 9-10 * * MON-FRI', start,
                                            at('2024-03-03')), at('2024-03-01T10:45'))
        for bad in ('', '13', '60 * * * *', '*/0 * * * *', '0 0 * * 3-1', '0 0 * * 8'):
            with self.assertRaises(ValueError):
                clock_rules.parse(bad)
        with self.assertRaises(ValueError):
            clock_rules.occurrences(rule, start, '../UTC')
        with self.assertRaises(ValueError):
            clock_rules.occurrences('0 0 30 FEB *', start)

    def test_gap_and_fold(self):
        zone = 'America/New_York'
        self.assertEqual(clock_rules.occurrences('30 2 * * *', at('2024-03-10'), zone, 1),
                         [at('2024-03-11T06:30')])
        rule = '30 1 * * *'
        first = at('2024-11-03T05:30')
        second = first + 3600
        self.assertEqual(clock_rules.latest(rule, first - 1, second - 600, zone), first)
        self.assertIsNone(clock_rules.latest(rule, first, second, zone))
        self.assertFalse(clock_rules.matches(rule, datetime.fromtimestamp(second, ZoneInfo(zone))))
        self.assertEqual(clock_rules.occurrences(rule, first, zone, 1), [at('2024-11-04T06:30')])

    def test_process_command_accepts_no_user_input(self):
        with patch.object(events.subprocess, 'run') as ps:
            ps.return_value.stdout = b'  0 kernel_task\n  1 /bin/Note Pad\n'
            self.assertEqual(events.process_sample(), [('Note Pad', 1)])
            self.assertEqual(ps.call_args.args[0], ['/bin/ps', '-axww', '-o', 'pid=,comm='])
            ps.side_effect = OSError()
            self.assertIsNone(events.process_sample())


class Schedules(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.now = 60
        self.model = Mock(return_value=({'summary': 'test'}, {'simulated': True}))
        self.engine = engine.Engine(self.home / 'runs', self.model)
        self.sample = []
        self.s = self.service()
        self.config = dict(id='notes', revision=1, graph=examples.library()[0],
                           inputs={'title': ' Test '}, grants=[], step=False, callLimit=None,
                           rule={'type': 'cron', 'cron': '* * * * *', 'timezone': 'UTC'},
                           confirmed=True)

    def service(self, dispatch=None):
        return schedules.Schedules(self.home, self.engine, clock=lambda: self.now,
                                   processes=lambda: self.sample, dispatch=dispatch)

    def row(self, key='notes'):
        return next(item for item in self.s.request('scheduleList', {})['schedules'] if item['id'] == key)

    def enroll(self, **kw):
        self.s.request('scheduleEnroll', dict(self.config, **kw))
        return self.row(kw.get('id', 'notes'))

    def control(self, action, key='notes', expected=None):
        data = dict(id=key, confirmed=True, expected=expected or self.row(key)['checkpoint'])
        return self.s.request('schedule' + action, data)['admitted']

    def tick(self, now):
        self.now = now
        return self.s.request('scheduleTick', {'confirmed': True})['admitted']

    def test_reject_before_write(self):
        self.assertEqual(self.s.request('scheduleList', {}), {'schedules': [], 'admitted': []})
        before = list(self.home.iterdir())
        for change in (dict(confirmed=1), dict(step=1), dict(revision=True), dict(grants=['inference']),
                       dict(inputs={'title': False}), dict(inputs={'title': 'X', 'extra': 1}),
                       dict(inputs={'title': 2**55}), dict(id='..'), dict(callLimit=3),
                       dict(rule={'type': 'command_succeeds', 'run': 'false'}),
                       dict(rule={'type': 'file_added', 'path': '/tmp/../etc'}),
                       dict(rule={'type': 'cron', 'cron': '* * * * *', 'run': 'false'}),
                       dict(rule={'type': 'manual', 'path': '/etc'}), dict(disabled=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.enroll(**change)
            self.assertEqual(list(self.home.iterdir()), before)
        with self.assertRaises(ValueError):
            self.enroll(rule=dict(type='upstream', id='missing'))
        with self.assertRaises(ValueError):
            self.control('Resume', expected='missing')
        self.assertEqual(list(self.home.iterdir()), before)
        self.model.assert_not_called()

    def test_coalescing_idempotency_and_revision(self):
        initial = self.enroll()
        self.assertEqual(initial['next'], 120)
        self.assertEqual(self.tick(60), [])
        self.assertEqual(self.tick(40), [])
        key, = self.tick(271)
        self.assertEqual(key, graph.digest(['studio-slot', 'notes', 240])[:32])
        self.assertEqual(self.tick(240), [])
        self.assertEqual(self.tick(271), [])
        row = self.enroll()
        self.assertEqual(row['cursor'], 271)
        self.assertEqual(row['status'], 'completed')
        log = row['events']
        self.assertEqual([e['seq'] for e in log], list(range(1, len(log) + 1)))
        self.assertEqual((log[1]['reason'], log[1]['first'], log[1]['before']), ('coalesced', 120, 240))
        with self.assertRaises(ValueError):
            self.enroll(inputs={'title': 'changed'})
        with self.assertRaises(ValueError):
            self.enroll(revision=2, expected=initial['checkpoint'])
        with self.assertRaises(ValueError):
            self.enroll(revision=3, expected=row['checkpoint'])
        self.enroll(revision=2, inputs={'title': 'changed'}, expected=row['checkpoint'])
        new, = self.tick(300)
        self.assertEqual(self.engine.peek(key)['inputs'], {'title': ' Test '})
        self.assertEqual(self.engine.peek(new)['inputs'], {'title': 'changed'})
        for path in self.home.glob('schedules.*'):
            self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_pause_resume_retire(self):
        old = self.enroll()
        self.control('Pause')
        self.assertFalse(self.tick(300))
        with self.assertRaises(ValueError):
            self.control('Fire')
        with self.assertRaises(ValueError):
            self.control('Resume', expected=old['checkpoint'])
        self.control('Resume')
        self.assertFalse(self.tick(300))
        self.assertEqual(len(self.tick(360)), 1)
        self.control('Retire')
        self.assertTrue(self.row()['retired'])
        self.assertFalse(self.tick(420))
        with self.assertRaises(ValueError):
            self.control('Resume')
        self.assertTrue(self.enroll()['retired'])
        self.assertFalse(self.enroll(revision=2, expected=self.row()['checkpoint'])['retired'])

    def test_raw_inputs_step_and_manual_replay(self):
        self.config.pop('inputs')
        row = self.enroll(rule={'type': 'manual'}, rawInputs={'title': '  Test  '}, step=True)
        self.assertFalse(self.tick(120))
        key, = self.control('Fire')
        run = self.engine.peek(key)
        self.assertEqual(run['status'], 'paused')
        self.assertEqual(run['inputs'], {'title': '  Test  '})
        with self.assertRaises(ValueError):
            self.control('Fire', expected=row['checkpoint'])
        with self.assertRaises(ValueError):
            self.control('Fire')
        self.engine.action(key, 'cancel')
        self.control('Inspect')
        new, = self.control('Fire')
        self.assertNotEqual(key, new)

    def test_large_per_run_limit_enrollment(self):
        g = examples.library()[2]
        with self.assertRaises(ValueError):
            self.enroll(graph=g, inputs={'note': 'July'}, grants=['inference'], callLimit=2**53)
        for limit in (100001, 2**53-1):
            key = 'cap' + str(limit)
            self.enroll(id=key, graph=g, inputs={'note': 'July'}, grants=['inference'], callLimit=limit)
            self.assertEqual(self.row(key)['callLimit'], limit)
        self.model.assert_not_called()

    def test_model_limit_and_approval(self):
        g = examples.cycle('Summary', [examples.node('title', 'Title', 'input', 0),
            examples.node('agent', 'Summary', 'agent', 1, out='object',
                          prompt='Summarize', fields=['summary'])], [('title', 'agent')])
        for limit, grants in ((1, []), (None, ['inference']), (True, ['inference']),
                              (3, ['inference', 'other'])):
            with self.assertRaises(ValueError):
                self.enroll(graph=g, callLimit=limit, grants=grants)
        self.enroll(graph=g, callLimit=0, grants=['inference'])
        key, = self.tick(120)
        self.assertEqual(self.engine.peek(key)['callBudget']['used'], 0)
        self.assertFalse(self.tick(180))
        self.model.assert_not_called()
        self.engine.action(key, 'cancel')
        self.control('Inspect')
        self.enroll(graph=g, revision=2, expected=self.row()['checkpoint'],
                    callLimit=1, grants=['inference'])
        key, = self.tick(240)
        self.assertEqual(self.engine.peek(key)['callBudget']['used'], 1)
        self.model.assert_called_once()

    def test_async_queue_releases_lock_and_skips_busy(self):
        def dispatch(key, step):
            self.assertFalse(step)
            self.assertEqual(self.row()['status'], 'admitted')
            self.control('Pause')
        self.s = self.service(dispatch)
        self.enroll()
        key, = self.tick(120)
        self.assertTrue(self.row()['paused'])
        self.control('Resume')
        self.assertFalse(self.tick(180))
        self.assertEqual(self.row()['events'][-1]['reason'], 'busy')
        self.engine.advance(key)
        self.assertFalse(self.tick(181))
        self.assertFalse(self.row()['running'])

    def test_process_baseline_restarts_and_quiet_period(self):
        self.sample = [('Notes', 1)]
        self.enroll(rule={'type': 'process_starts', 'match': 'Notes', 'quiet_seconds': 3})
        self.sample.append(('Notes2', 2))
        self.assertFalse(self.tick(61))
        self.sample.append(('Notes', 3))
        self.assertFalse(self.tick(62))
        self.s = self.service()
        self.sample = None
        self.assertFalse(self.tick(65))
        self.assertFalse(self.row()['sourceAvailable'])
        self.sample = [('Notes', 3)]
        self.assertEqual(len(self.tick(66)), 1)
        self.assertFalse(self.tick(70))
        self.control('Pause')
        self.sample.append(('Notes', 4))
        self.control('Resume')
        self.assertFalse(self.tick(80))

    def test_file_trigger_no_follow_and_baseline(self):
        watch = self.home / 'watch'
        watch.mkdir()
        old = watch / 'old.txt'
        old.write_text('one')
        self.enroll(rule=dict(type='file_added', path=str(watch), glob='*.txt', quiet_seconds=1))
        self.assertTrue(self.row()['sourceAvailable'])
        (watch / 'symlink.txt').symlink_to(old)
        (watch / 'other.md').write_text('ignored')
        self.assertFalse(self.tick(61))
        (watch / 'new.txt').write_text('two')
        self.assertFalse(self.tick(62))
        self.assertEqual(len(self.tick(63)), 1)
        self.enroll(rule=dict(type='file_changed', path=str(old)), revision=2,
                    expected=self.row()['checkpoint'])
        old.write_text('changed')
        self.assertEqual(len(self.tick(64)), 1)
        old.unlink()
        old.symlink_to(watch / 'new.txt')
        self.assertFalse(self.tick(65))
        self.assertFalse(self.row()['sourceAvailable'])

    def test_upstream_revision_and_cycle_guards(self):
        self.enroll(rule=dict(type='manual'))
        self.control('Fire')
        self.enroll(id='summary', rule=dict(type='upstream', id='notes'))
        self.assertFalse(self.tick(61))
        self.control('Fire')
        self.assertEqual(len(self.tick(62)), 1)
        self.assertFalse(self.tick(63))
        with self.assertRaises(ValueError):
            self.enroll(revision=2, expected=self.row()['checkpoint'], rule=dict(type='upstream', id='summary'))
        self.enroll(revision=2, expected=self.row()['checkpoint'])
        self.control('Fire')
        self.assertFalse(self.tick(64))
        self.assertFalse(self.row('summary')['sourceAvailable'])

    def test_upstream_does_not_deliver_unobserved_historical_results(self):
        self.s = self.service(lambda key, step: None)
        self.enroll(rule=dict(type='manual'))
        key, = self.control('Fire')
        self.engine.advance(key)
        self.enroll(id='summary', rule=dict(type='upstream', id='notes'))
        self.assertFalse(self.tick(61))
        self.control('Pause', 'summary')
        key, = self.control('Fire')
        self.engine.advance(key)
        self.control('Resume', 'summary')
        self.assertFalse(self.tick(62))

    def test_duplicate_does_not_dispatch(self):
        self.enroll()
        key = graph.digest(['studio-slot', 'notes', 120])[:32]
        self.engine.create_once(self.config['graph'], self.config['inputs'], [], key)
        self.assertFalse(self.tick(120))
        self.assertEqual(self.row()['status'], 'duplicate')
        self.assertFalse(self.tick(180))
        self.assertEqual(len(self.engine.peek(key)['events']), 1)
        self.control('Inspect')
        self.assertEqual(self.row()['status'], 'ready')
        self.engine.advance(key)
        self.control('Inspect')
        self.assertEqual(self.row()['status'], 'completed')

    def test_conflicting_engine_occurrence_holds(self):
        self.enroll()
        key = graph.digest(['studio-slot', 'notes', 120])[:32]
        self.engine.create_once(self.config['graph'], {'title': 'other request'}, [], key)
        with self.assertRaises(ValueError):
            self.tick(120)
        self.assertEqual(self.row()['status'], 'reserved')
        with patch.object(self.engine, 'read', wraps=self.engine.read) as read:
            with self.assertRaises(ValueError):
                self.control('Inspect')
            read.assert_not_called()
        self.assertFalse(self.tick(180))
        self.assertEqual(len(self.engine.peek(key)['events']), 1)

    def test_competing_processes(self):
        self.enroll()
        script = """
from pathlib import Path
import sys
import engine
import schedules
home = Path(sys.argv[1])
s = schedules.Schedules(home, engine.Engine(home/'runs', None), clock=lambda: 120)
print('ready', flush=True)
input()
print(len(s.request('scheduleTick', {'confirmed': True})['admitted']))
"""
        jobs = [subprocess.Popen([sys.executable, '-B', '-c', script, str(self.home)],
                                 cwd=Path(__file__).parent, text=True, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE) for _ in range(3)]
        try:
            for p in jobs:
                self.assertEqual(p.stdout.readline().strip(), 'ready')
            for p in jobs:
                p.stdin.write('start\n')
                p.stdin.flush()
            self.assertEqual(sorted(p.communicate(timeout=15)[0].strip() for p in jobs), ['0', '0', '1'])
            self.assertTrue(all(p.returncode == 0 for p in jobs))
        finally:
            for p in jobs:
                if p.poll() is None:
                    p.kill()
                    p.communicate()
        row = self.row()
        self.assertEqual(sum(e['event'] == 'admitted' for e in row['events']), 1)
        self.assertEqual(self.engine.peek(row['occurrence'])['status'], 'completed')

    def test_crash_after_reservation_and_after_engine_marker(self):
        for index, target in enumerate(('create_once', '_save')):
            key = 'job' + str(index)
            self.enroll(id=key)
            with patch.object(self.engine if not index else engine, target, side_effect=OSError()):
                with self.assertRaises(OSError):
                    self.tick(self.now + 60)
            self.s = self.service()
            row = self.row(key)
            self.assertEqual(row['status'], 'reserved')
            path = self.home / 'runs' / (row['occurrence'] + '.json')
            self.assertFalse(path.exists())
            self.assertEqual(path.with_suffix('.head').exists(), bool(index))
            with self.assertRaises(ValueError):
                self.control('Inspect', key)
            self.assertFalse(self.tick(self.now + 60))
            self.assertFalse(path.exists())

    def test_crash_on_each_schedule_checkpoint(self):
        for fail_at in (1, 2, 3):
            key = 'job' + str(fail_at)
            self.enroll(id=key)
            saved = []
            atomic = retention.atomic

            def crash(path, data):
                if path == self.s.path:
                    saved.append(data)
                    if len(saved) == fail_at:
                        raise OSError('Interrupted write')
                atomic(path, data)

            with patch.object(retention, 'atomic', crash):
                with self.assertRaises(OSError):
                    self.tick(self.now + 60)
            self.s = self.service()
            row = self.row(key)
            if fail_at == 1:
                self.assertEqual(row['status'], 'idle')
                self.assertEqual(len(self.tick(self.now)), 1)
            else:
                self.assertEqual(row['status'], 'reserved' if fail_at == 2 else 'admitted')
                self.assertFalse(self.tick(self.now))
                self.assertEqual(self.engine.peek(row['occurrence'])['status'],
                                 'ready' if fail_at == 2 else 'completed')
                self.control('Inspect', key)
            self.control('Pause', key)

    def test_lost_dispatch_ack(self):
        calls = []

        def interrupted(key, step):
            calls.append(key)
            raise RuntimeError('interrupted')

        self.s = self.service(interrupted)
        self.enroll()
        with self.assertRaises(RuntimeError):
            self.tick(120)
        self.s = self.service()
        self.assertFalse(self.tick(180))
        self.assertEqual(self.row()['status'], 'admitted')
        self.assertEqual(calls, [self.row()['occurrence']])
        self.assertEqual(self.engine.peek(calls[0])['status'], 'ready')
        self.control('Pause')
        self.control('Inspect')
        self.assertTrue(self.row()['paused'])
        self.assertEqual(self.row()['status'], 'ready')

    def test_rollback_tamper_deletion_and_missing_head(self):
        self.enroll()
        path = self.s.path
        old = path.read_bytes()
        self.control('Pause')
        latest = path.read_bytes()
        changed = graph.loads(latest)
        changed['schedules']['notes']['paused'] = False
        for bad in (old, graph.encode(changed), b'', b'{}'):
            path.write_bytes(bad)
            with self.assertRaises(ValueError):
                self.tick(120)
            self.assertEqual(path.read_bytes(), bad)
        path.unlink()
        with self.assertRaises(ValueError):
            self.enroll()
        retention.atomic(path, latest)
        self.assertTrue(self.row()['paused'])
        self.s.lock.with_suffix('.head').unlink()
        with self.assertRaises(ValueError):
            self.enroll()

    def test_private_lock_symlink(self):
        self.enroll()
        lock = self.s.lock
        old = lock.with_name('original')
        lock.rename(old)
        lock.symlink_to(old)
        with self.assertRaises((OSError, ValueError)):
            self.tick(120)
        self.assertFalse(list((self.home / 'runs').glob('*.json')))


if __name__ == '__main__':
    unittest.main()
