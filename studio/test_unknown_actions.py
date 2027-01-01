"""End-to-end local recovery requests with disposable records and no transport."""
from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import codex_adapter as adapter
import engine
import examples
import graph
import one_use
import provider
import provider_review
import retention
import trial_state as guard


class UnknownActions(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(guard, 'STORE', root / 'guard'))
        for obj, names in ((subprocess, ['Popen']), (socket, ['socket', 'create_connection']),
                           (adapter, ['_process', '_probe', '_run', '_invoke']),
                           (provider_review, ['_read_account', '_compare', '_verify']),
                           (provider, ['remember', 'forget']), (one_use, ['live'])):
            for name in names:
                blocked = stack.enter_context(patch.object(obj, name, side_effect=AssertionError(name)))
                self.addCleanup(blocked.assert_not_called)

        self.home = root / 'fixture'
        self.home.mkdir(mode=0o700)
        self.choice = self.home / provider.FILENAME
        self.reserve = self.home / provider.RESERVE_FILE
        # The original v1 record requires 45. A matching local preference sets zero.
        choice = dict(version=1, salt='a'*64, binding='b'*64, reserve=45)
        pref = dict(version=1, base=graph.digest(choice), revision='c'*64, reserve=0)
        for path, value in [(self.choice, choice), (self.reserve, pref)]:
            retention.atomic(path, graph.encode(value))
            os.utime(path, (1700000000, 1700000000))

        self.host = self.open_host()
        fake = Mock(side_effect=[adapter.AdapterError('service_error', attempted=True),
                                 adapter.AdapterError('trial_stopped')])
        runtime = engine.Engine(self.host.runs, fake)
        node = examples.node
        g = examples.cycle('Seed labels', [
            node('seed', 'Seed', 'input', 0),
            node('label', 'Label', 'agent', 1, out='object', prompt='Describe', fields=['name'])
        ], [('seed', 'label')])
        self.key = runtime.create(g, {'seed': 'Mint'}, ['inference'], call_limit=3)
        state = runtime.advance(self.key)['states']['label']
        runtime.action(self.key, 'retry', 'label', state['token'], 'Historical synthetic retry')
        self.run = runtime.advance(self.key)
        self.assertEqual(fake.call_count, 2)
        self.assertEqual(engine.replay_locks(self.run), {'label'})
        self.ref = dict(id=self.key, seq=len(self.run['events']), digest=self.run['digest'])
        self.timers = self.host.workspace.schedules
        self.timers.clock = lambda: 60
        self.host.request('schedule-enroll', dict(id='fixture', revision=1, graph=g,
                          inputs={'seed':'Test'}, grants=['inference'], automatic=True,
                          step=False, callLimit=1, confirmed=True, rule=dict(type='cron', cron='* * * * *')))
        guard.STORE.mkdir(mode=0o700)
        lock = guard.STORE / 'guarded-turn.lock'
        lock.touch(mode=0o600)
        self.pending = dict(version=1, id='d'*32, at=1700000010, status='pending')
        retention.commit(lock, guard.BINDING, graph.digest(self.pending),
                         lambda: retention.atomic(lock.with_suffix('.json'), graph.encode(self.pending)), new=True)
        self.marker = lock.with_suffix('.json').read_bytes()
        self.head = lock.with_suffix('.head').read_bytes()
        self.archive = guard.STORE / 'guarded-turn.unknown.json'
        self.before = self.originals()

    def open_host(self):
        host = app.Studio(self.home)
        self.addCleanup(host.stop)
        host.inspect_clients = lambda: dict(complete=True, apps=0, workers=0, schedulers=0)
        host.confirm_unknown = Mock(return_value=True)
        self.assertIsInstance(host.invoke, provider.Selected)
        self.assertEqual((host.invoke.reserve, host.invoke.credits), (0, False))
        return host

    def originals(self):
        return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                for p in [self.choice, self.reserve, *self.host.runs.glob(self.key + '.*')]}

    def local(self, op, **fields):
        return self.host.request('unknown-' + op, {**self.ref, **fields}, local_log=True)

    def record(self, ticket):
        return self.local('record', ticket=ticket, clientsClosed=True, permanent=True)

    def test_visible_activity_in_any_snapshot_blocks_the_decision(self):
        ok = self.host.inspect_clients()
        for position in range(3):
            for issue in [dict(apps=1), dict(workers=2), dict(schedulers=1), dict(complete=False)]:
                self.host.confirm_unknown.reset_mock()
                self.host.inspect_clients = Mock(side_effect=[ok]*position + [dict(ok, **issue)])
                preview = self.local('preview')
                self.assertEqual(preview['canConfirm'], position != 0)
                with self.assertRaisesRegex(ValueError, 'No decision recorded'):
                    self.record(preview['ticket'])
                self.assertEqual(self.host.confirm_unknown.call_count, int(position == 2))
                self.assertEqual(self.host.inspect_clients.call_count, position+1)
                with self.assertRaises(ValueError):
                    self.record(preview['ticket'])
                self.assertFalse(self.archive.exists())
                self.assertEqual(guard.inspect_pending(), self.pending)
                self.assertEqual(self.originals(), self.before)

    def test_without_a_native_scanner_there_is_no_attestation(self):
        self.host.inspect_clients = None
        preview = self.local('preview')
        self.assertIs(preview['canConfirm'], False)
        self.assertIs(preview['clients']['complete'], False)
        with self.assertRaises(ValueError):
            self.record(preview['ticket'])
        self.host.confirm_unknown.assert_not_called()

    def test_local_confirmation_decline_consumes_ticket(self):
        with self.assertRaises(ValueError):
            self.host.request('unknown-preview', self.ref)
        preview = self.local('preview')
        self.assertEqual(preview['status'], 'pending')
        self.assertTrue(preview['canConfirm'])
        self.assertRegex(preview['ticket'], '^[0-9a-f]{64}$')
        self.assertEqual(preview['snapshotHash'], graph.digest(self.run))
        self.assertEqual(preview['markerHash'], graph.digest(self.pending))
        self.assertIs(preview['plan']['liveAvailable'], False)
        self.host.confirm_unknown.return_value = False
        with self.assertRaises(ValueError):
            self.record(preview['ticket'])
        self.host.confirm_unknown.return_value = True
        with self.assertRaises(ValueError):
            self.record(preview['ticket'])
        self.host.confirm_unknown.assert_called_once()
        self.assertEqual(self.originals(), self.before)
        self.assertFalse(self.archive.exists())
        self.assertEqual(guard.inspect_pending(), self.pending)

    def test_interrupted_example_is_reserved_after_reopen(self):
        pending = self.local('preview')
        retired = self.record(pending['ticket'])
        held = guard.inspect_pending()
        with patch.object(one_use, 'rehearse', side_effect=ValueError('Fixture interruption')) as example:
            with self.assertRaisesRegex(ValueError, 'Fixture interruption'):
                self.local('rehearse', ticket=retired['ticket'])
            self.host.stop()
            self.host = self.open_host()
            current = self.local('preview')
            self.assertEqual((current['status'], current['rehearsal']), ('retired', 'reserved'))
            with self.assertRaises(ValueError):
                self.local('rehearse', ticket=current['ticket'])
            example.assert_called_once()
        self.assertEqual(self.originals(), self.before)
        self.assertEqual(guard.inspect_pending(), held)

    def test_original_changes_while_confirming(self):
        view = self.local('preview')

        def changed(summary):
            # No locks should remain held while the operator reviews the dialog.
            with guard.inspect_locked(exclusive=True) as marker:
                self.assertEqual(marker, self.pending)
            with engine._lock(self.host.engine._path(self.key).with_suffix('.lock'), wait=False) as acquired:
                self.assertTrue(acquired)
            self.host.engine.action(self.key, 'pause')
            return True

        self.host.confirm_unknown.side_effect = changed
        with self.assertRaises(ValueError):
            self.record(view['ticket'])
        self.host.confirm_unknown.assert_called_once()
        self.assertFalse(self.archive.exists())
        self.assertEqual(guard.inspect_pending(), self.pending)
        self.assertEqual(self.host.engine.peek(self.key)['status'], 'paused')

    def test_preference_change_invalidates_ticket(self):
        view = self.local('preview')
        old = self.reserve.read_bytes()
        pref = graph.loads(old)
        retention.atomic(self.reserve, graph.encode(dict(pref, reserve=5, revision='e'*64)))
        with self.assertRaises(ValueError):
            self.record(view['ticket'])
        self.host.confirm_unknown.assert_not_called()
        retention.atomic(self.reserve, old)
        with self.assertRaises(ValueError):
            self.record(view['ticket'])
        self.assertFalse(self.archive.exists())
        self.assertEqual(guard.inspect_pending(), self.pending)

    def test_parallel_sessions_share_one_reservation(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        pending = self.local('preview')
        first = self.record(pending['ticket'])
        other = self.open_host()
        second = other.request('unknown-preview', self.ref, local_log=True)
        self.assertEqual(second['rehearsal'], 'available')
        started, release = Event(), Event()
        rehearse = one_use.rehearse

        def delayed():
            started.set()
            self.assertTrue(release.wait(5))
            return rehearse()

        with patch.object(one_use, 'rehearse', side_effect=delayed) as example, ThreadPoolExecutor(1) as pool:
            answer = pool.submit(self.local, 'rehearse', ticket=first['ticket'])
            try:
                self.assertTrue(started.wait(3))
                with self.assertRaises(ValueError):
                    other.request('unknown-rehearse', dict(self.ref, ticket=second['ticket']), local_log=True)
            finally:
                release.set()
            self.assertEqual(answer.result()['providerCalls'], 0)
            example.assert_called_once()
        self.assertEqual(other.request('unknown-preview', self.ref, local_log=True)['rehearsal'], 'completed')
        self.assertEqual(self.originals(), self.before)

    def test_no_live_authority_and_no_hidden_transport(self):
        preview = self.local('preview')
        for extra in (dict(credits=True), dict(override=True), dict(prompt='Other input'), dict(limit=2)):
            with self.assertRaises(ValueError):
                self.local('record', ticket=preview['ticket'], clientsClosed=True, permanent=True, **extra)
        self.host.confirm_unknown.assert_not_called()
        preview = self.record(preview['ticket'])
        with self.assertRaises(ValueError):
            self.host.request('unknown-live', dict(self.ref, ticket=preview['ticket']))
        with patch.object(one_use, 'live', side_effect=ValueError('No funding restriction')) as deny:
            with self.assertRaisesRegex(ValueError, 'No funding restriction'):
                self.local('live', ticket=preview['ticket'])
            with self.assertRaises(ValueError):
                self.local('live', ticket=preview['ticket'])
            deny.assert_called_once_with()
        self.assertEqual(self.local('preview')['rehearsal'], 'available')
        self.assertEqual(guard.inspect_pending()['status'], 'quarantined_unknown')
        self.assertEqual(self.originals(), self.before)

    def test_record_blocks_live_work_and_permits_one_offline_rehearsal(self):
        pending = self.local('preview')
        with self.assertRaises(ValueError):
            self.local('rehearse', ticket=pending['ticket'])
        pending = self.local('preview')
        with self.assertRaises(ValueError):
            self.host.request('unknown-record', dict(self.ref, ticket=pending['ticket'],
                              clientsClosed=True, permanent=True))
        self.host.confirm_unknown.assert_not_called()
        retired = self.record(pending['ticket'])
        self.host.confirm_unknown.assert_called_once()
        self.assertEqual((retired['status'], retired['rehearsal']), ('retired', 'available'))
        self.assertIs(retired['plan']['liveAvailable'], False)
        held = guard.inspect_pending()
        self.assertEqual(held['status'], 'quarantined_unknown')
        archive = graph.loads(self.archive.read_bytes())
        self.assertEqual(bytes.fromhex(archive['originalMarkerHex']), self.marker)
        self.assertEqual(bytes.fromhex(archive['originalHeadHex']), self.head)
        self.assertEqual(held['decisionDigest'], graph.digest(archive))
        run_head = self.host.engine._path(self.key).with_suffix('.head')
        self.assertEqual(archive['decision']['runHeadHash'], hashlib.sha256(run_head.read_bytes()).hexdigest())
        self.timers.clock = lambda: 120
        self.timers.poll()
        row, = self.host.request('schedule-list', {})['schedules']
        self.assertTrue(row['paused'])
        self.assertIsNone(row['occurrence'])
        with self.assertRaises((ValueError, adapter.AdapterError)):
            self.host.request('action', dict(id=self.key, command='retry', node='label',
                              note='Synthetic retry', expected=self.ref['seq']))
        with self.assertRaises(ValueError):
            self.host.request('unknown-rehearse', dict(self.ref, ticket=retired['ticket']))
        with patch.object(one_use, 'rehearse', wraps=one_use.rehearse) as rehearsal:
            answer = self.local('rehearse', ticket=retired['ticket'])
            self.assertEqual(answer, dict(mode='offline', attempts=1, providerCalls=0,
                                         output=dict(bullet1='Mint', bullet2='Sage', bullet3='Thyme')))
            with self.assertRaises(ValueError):
                self.local('rehearse', ticket=retired['ticket'])
            self.host.stop()
            self.host = self.open_host()
            again = self.local('preview')
            self.assertEqual(again['rehearsal'], 'completed')
            with self.assertRaises(ValueError):
                self.local('rehearse', ticket=again['ticket'])
            rehearsal.assert_called_once()
        self.assertEqual(self.originals(), self.before)
        self.assertEqual(guard.inspect_pending(), held)
        self.assertEqual(graph.loads(self.archive.read_bytes()), archive)


if __name__ == '__main__':
    unittest.main()
