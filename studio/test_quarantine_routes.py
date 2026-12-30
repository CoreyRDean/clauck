"""A synthetic quarantine must stay closed across ordinary Studio routes."""
from contextlib import ExitStack
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import app
import codex_adapter as adapter
import graph
from examples import cycle, node
import provider
import provider_review as review
import retention
import schedules
import trial_state as state


class QuarantineRoutes(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.object(state, 'STORE', self.root / 'guard'))
        self.prior = dict(version=1, id='a'*32, at=1700000000, status='pending')
        self.marker = dict(self.prior, version=2, status='quarantined_unknown',
                           sourceDigest=graph.digest(self.prior), decisionDigest='b'*64)
        for module, name in ((subprocess,'Popen'), (socket,'socket'), (socket,'create_connection'),
                             (adapter,'_process'), (adapter._Server,'start'), (adapter._Server,'send'),
                             (review,'_read_account'), (review,'_verify')):
            self.block(module, name)

    def block(self, module, name):
        mock = self.stack.enter_context(patch.object(module, name, side_effect=AssertionError(name)))
        self.addCleanup(mock.assert_not_called)

    def seed_marker(self):
        state.STORE.mkdir(mode=0o700)
        lock = state.STORE / 'guarded-turn.lock'
        lock.touch(mode=0o600, exist_ok=False)
        retention.commit(lock, state.BINDING, graph.digest(self.marker),
                         lambda: retention.atomic(lock.with_suffix('.json'), graph.encode(self.marker)),
                         new=True)

    def seed(self):
        self.seed_marker()
        self.block(retention, 'commit')
        self.block(retention, 'atomic')

    def host(self, name, credits=None):
        folder = self.root / name
        folder.mkdir(mode=0o700)
        if credits is not None:
            choice = dict(version=2, salt='c'*64, binding='d'*64, credits=credits,
                          reserve=0 if credits else 45)
            path = folder / provider.FILENAME
            retention.atomic(path, graph.encode(choice))
            os.utime(path, (self.prior['at']-60,)*2)
        host = app.Studio(folder)
        self.addCleanup(host.stop)
        return host

    def snapshot(self):
        return {p: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                for p in self.root.rglob('*') if p.is_file()}

    def test_quarantine_stops_fresh_workspace_fallback_and_provider_changes(self):
        hosts = [self.host('fresh'), self.host('remembered', False), self.host('credits', True)]
        self.seed()
        before = self.snapshot()
        self.assertEqual(state.inspect_pending(), self.marker)
        self.assertFalse(app.trial_start_allowed())
        self.assertIs(hosts[0].invoke, adapter.invoke)
        with self.assertRaises(adapter.AdapterError):
            hosts[0].inference_route()
        for host in hosts:
            info = host.provider_info()
            rev = info['revision']
            self.assertEqual('prior_attempt', review.reason(host))
            self.assertIs(review.status(host)['retiredUnknown'], True)
            with self.assertRaises(adapter.AdapterError):
                host.select_provider(dict(choice='codex', revision=rev, reserve=60, credits=False))
            if info['remembered']:
                with self.assertRaises(adapter.AdapterError):
                    host.select_provider(dict(choice='forget', revision=rev))
            self.assertFalse(host.selecting)
            self.assertEqual(info, host.provider_info())
        for route in (None, adapter.GuardedTrial(), hosts[1].invoke, hosts[2].invoke):
            with self.assertRaisesRegex(state.StateError, 'prior_attempt'):
                with adapter._admit(route):
                    self.fail('Unexpected admission')
        self.assertEqual(before, self.snapshot())

    def test_v1_review_and_save_actions_cannot_consume_quarantine(self):
        host = self.host('selected', False)
        old = review._view(host, self.prior)
        self.assertTrue(old['canCompare'] and old['canAcknowledge'] and old['canSetReserve'])
        self.seed()
        before = self.snapshot()
        item = host.request('provider-hold', {})
        self.assertEqual(item, dict(status='pending', at=self.marker['at'], reason='prior_attempt',
                                   retiredUnknown=True, canCompare=False, canAcknowledge=False,
                                   canSetReserve=False, ticket=item['ticket']))
        self.assertNotEqual(old['ticket'], item['ticket'])
        for ticket in (old['ticket'], item['ticket']):
            for op, fields in [('provider-compare', {}), ('provider-ack', dict(confirmed=True)),
                               ('provider-reserve', dict(reserve=60, revision=old['revision']))]:
                with self.subTest(op=op), self.assertRaises((adapter.AdapterError, ValueError)):
                    host.request(op, dict(fields, ticket=ticket))
                self.assertFalse(host.selecting)
        self.assertEqual(before, self.snapshot())

    def test_ordinary_ledger_actions_must_refuse_the_record(self):
        self.seed()
        before = self.snapshot()
        for method, args in [('require_clear',()), ('begin',()), ('finish',()), ('cancel_unsent',()),
                             ('acknowledge',(self.prior,)), ('acknowledge',(self.marker,))]:
            with self.subTest(method=method), self.assertRaises(state.StateError):
                with state.locked() as journal:
                    self.assertEqual(journal.pending(), self.marker)
                    if method == 'cancel_unsent':
                        journal._reserved = self.marker['id']
                    getattr(journal,method)(*args)
        self.assertEqual(before, self.snapshot())

    def test_setup_rechecks_quarantine_after_an_earlier_preflight(self):
        folder = self.root / 'workspace'
        folder.mkdir(mode=0o700)
        self.seed()
        before = self.snapshot()

        def earlier_preflight(selection):
            # Simulate only setup's old in-memory account fields. No guard is changed.
            selection.account, selection.balance = 'fixture', '0'
            return dict(available=True)

        with patch.object(provider.Selected, 'status', earlier_preflight):
            with self.assertRaisesRegex(adapter.AdapterError, 'prior_attempt'):
                provider.remember(folder)
        self.assertEqual(self.snapshot(), before)

    def test_malformed_source_digest_is_storage_error(self):
        self.marker['sourceDigest'] = '0'*64
        self.seed()
        before = self.snapshot()
        with self.assertRaisesRegex(state.StateError,'trial_storage'):
            state.inspect_pending()
        with self.assertRaisesRegex(state.StateError,'trial_storage'):
            with adapter._admit(None):
                self.fail('Invalid source digest')
        self.assertEqual(before, self.snapshot())

    def block_turns(self):
        self.block(adapter, '_probe')
        self.block(adapter._Server, 'invoke')
        self.block(state.Ledger, 'begin')

    def schedule_host(self, root, now):
        host = app.Studio(self.root / root, invoke=adapter.GuardedTrial())
        self.addCleanup(host.stop)
        host.workspace.schedules.clock = lambda: now
        return host

    def enroll(self, host, *, local=False):
        action = (node('work', 'Clean', 'script', 1, op='trim', arg='') if local else
                  node('work', 'Label', 'agent', 1, out='object', prompt='Label text', fields=['name']))
        definition = cycle('Fixture', [node('text', 'Text', 'input', 0), action], [('text', 'work')])
        config = dict(id='local' if local else 'model', revision=1, graph=definition,
                      inputs=dict(text=' Sample '), step=False, confirmed=True, automatic=True,
                      grants=[] if local else ['inference'], rule=dict(type='cron', cron='* * * * *'))
        if not local:
            config['callLimit'] = 1
        host.request('schedule-enroll', config)

    def guard_snapshot(self):
        return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                for p in state.STORE.iterdir() if p.is_file()}

    def test_dormant_workspaces_honor_quarantine_and_run_local_control(self):
        self.block_turns()
        for root in ('window', 'explicit'):
            before = self.schedule_host(root, 60)
            self.enroll(before)
            self.enroll(before, local=True)
            self.assertFalse(list(before.runs.glob('*.json')))
            before.stop()
        self.assertFalse(state.STORE.exists())
        self.seed_marker()
        guard = self.guard_snapshot()
        for root in ('window', 'explicit'):
            with self.subTest(root=root):
                host = self.schedule_host(root, 240)
                with patch.object(adapter, '_admit', side_effect=AssertionError('No model admission')) as gate:
                    if root == 'window':
                        host.workspace.schedules.poll()
                    else:
                        host.request('schedule-tick', dict(confirmed=True))
                    host.wait_for_work()
                    gate.assert_not_called()
                self.assertFalse(host.errors)
                rows = {r['id']: r for r in host.request('schedule-list', {})['schedules']}
                model = rows['model']
                self.assertTrue(model['paused'])
                self.assertIsNone(model['occurrence'])
                self.assertEqual(model['events'][-1]['reason'], 'provider_hold')
                self.assertNotIn('reserved', [e['event'] for e in model['events']])
                local = rows['local']['occurrence']
                self.assertEqual([p.stem for p in host.runs.glob('*.json')], [local])
                result = host.engine.peek(local)
                self.assertEqual(result['status'], 'completed')
                self.assertEqual(result['states']['work']['output'], 'Sample')
                self.assertEqual(guard, self.guard_snapshot())

    def test_quarantine_after_reservation_preserves_unstarted_run(self):
        self.block_turns()
        host = self.schedule_host('reserved', 60)
        self.enroll(host)
        timers = host.workspace.schedules
        timers.clock = lambda: 120
        occurrence, step = timers._change('automatic', 'model', None, timers.clock())
        original = host.engine.peek(occurrence)
        self.assertEqual(original['status'], 'ready')
        self.assertEqual(original['callBudget']['used'], 0)
        self.seed_marker()
        guard = self.guard_snapshot()
        self.block(adapter, '_admit')
        self.block(host, 'schedule')
        timers._dispatch('model', occurrence, step)
        reopened = self.schedule_host('reserved', 240)
        self.block(reopened, 'schedule')
        row, = reopened.request('schedule-list', {})['schedules']
        self.assertTrue(row['paused'] and row['running'])
        self.assertEqual((row['status'], row['occurrence']), ('ready', occurrence))
        last = row['events'][-1]
        self.assertEqual((last['event'], last['reason'], last['occurrence']),
                         ('paused', 'provider_hold', occurrence))
        self.assertNotIn('dispatched', [e['event'] for e in row['events']])
        data = dict(id='model', expected=row['checkpoint'], confirmed=True)
        with self.assertRaisesRegex(ValueError, 'on hold'):
            reopened.request('schedule-resume', data)
        reopened.workspace.schedules._dispatch('model', occurrence, step)
        self.assertEqual(reopened.request('schedule-tick', dict(confirmed=True))['admitted'], [])
        self.assertEqual(reopened.engine.peek(occurrence), original)
        self.assertEqual(guard, self.guard_snapshot())

    def test_nested_handoff_does_not_replay_when_resumed(self):
        self.block_turns()
        self.block(adapter, '_admit')
        host = self.schedule_host('nested', 60)
        self.block(host, 'schedule')
        child = cycle('Label', [node('text', 'Text', 'input', 0),
            node('label', 'Label', 'agent', 1, out='object', prompt='Label it', fields=['name'])],
            [('text', 'label')])
        parent = cycle('Wrapper', [node('text', 'Text', 'input', 0),
            node('child', 'Child', 'cycle', 1, out='object', pin=graph.digest(child))],
            [('text', 'child')], [child])
        host.request('schedule-enroll', dict(id='nested', revision=1, graph=parent, step=False,
                     inputs=dict(text='Example'), grants=['inference'], callLimit=1,
                     rule=dict(type='cron', cron='* * * * *'), confirmed=True, automatic=True))
        timers = host.workspace.schedules
        timers.clock = lambda: 120
        old, step = timers._change('automatic', 'nested', None, 120)
        # Simulate the schedule authorization result only. No receipt is cleared.
        with patch.object(timers, 'authorize', return_value=schedules.PAUSE_FOR_REVIEW):
            timers._dispatch('nested', old, step)
        row, = host.request('schedule-list', {})['schedules']
        self.assertTrue(row['paused'])
        self.assertEqual(host.engine.peek(old)['callBudget']['used'], 0)
        host.engine.action(old, 'cancel')
        review = dict(id='nested', expected=row['checkpoint'], confirmed=True)
        row, = host.request('schedule-inspect', review)['schedules']
        self.assertFalse(row['running'])
        timers.clock = lambda: 240
        with self.assertRaisesRegex(ValueError, 'changed'):
            host.request('schedule-resume', review)
        review['expected'] = row['checkpoint']
        result = host.request('schedule-resume', review)
        self.assertEqual(result['admitted'], [])
        self.assertEqual(result['schedules'][0]['cursor'], 240)
        self.assertIsNone(timers._change('automatic', 'nested', None, 240))
        new, _ = timers._change('automatic', 'nested', None, 300)
        self.assertNotEqual(old, new)
        timers._dispatch('nested', old, step)
        self.assertEqual(host.engine.peek(old)['status'], 'cancelled')
        self.assertEqual(host.engine.peek(new)['callBudget']['used'], 0)

    def test_busy_handoff_keeps_unstarted_run_without_pausing(self):
        self.block_turns()
        self.block(adapter, '_admit')
        host = self.schedule_host('busy', 60)
        self.block(host, 'schedule')
        self.enroll(host)
        timers = host.workspace.schedules
        timers.clock = lambda: 120
        old, step = timers._change('automatic', 'model', None, 120)
        with patch.object(state, 'automatic_inference_blocked', side_effect=state.StateError('busy')):
            timers._dispatch('model', old, step)
        row, = host.request('schedule-list', {})['schedules']
        self.assertFalse(row['paused'])
        self.assertEqual(row['events'][-1]['reason'], 'provider_busy')
        timers._dispatch('model', old, step)
        self.assertEqual(host.engine.peek(old)['callBudget']['used'], 0)
