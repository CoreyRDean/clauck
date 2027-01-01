"""Synthetic sealed workspace, fake stdio provider, no real account or model."""
import fcntl
import unittest
from unittest.mock import Mock, patch

import codex_adapter
import foreground_access as access
import foreground_store as store
import graph
import interrupted_manual as manual
import one_use
import retention
import test_foreground_access as fixture
import trial_state as guard

CLEAR = dict(complete=True, apps=0, workers=0, schedulers=0)
ACK = dict(clientsClosed=True, outcomeUnknown=True, noReplay=True, futureOnly=True, zeroCredits=True)


class InterruptedManual(unittest.TestCase):
    def setUp(self):
        self.fixture = case = fixture.ForegroundAccess()
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.studio = case.host
        self.studio.inspect_clients = Mock(return_value=dict(CLEAR))
        self.studio.confirm_manual = Mock(return_value=True)
        self.old = case.record()
        self.test_run = access.test_once(self.studio, self.old)['test']
        self.originals = [store.folder() / 'review.json', *self.studio.runs.glob(self.test_run + '.*')]
        self.proof = [p.read_bytes() for p in self.originals]

    def interrupt(self):
        with guard.locked() as ledger, store.checked(self.studio, ledger.pending()) as (seal, before):
            receipt = store.Receipt(self.studio, ledger.pending(), seal, before)
            receipt.begin()
            return receipt.pending

    def preview(self):
        return manual.request(self.studio, 'manual-preview', {})

    def record(self, preview, **kw):
        return manual.request(self.studio, 'manual-record', dict(ACK, ticket=preview['ticket']) | kw)

    def test_only_an_explicit_installed_window_with_native_confirmation_can_release(self):
        self.interrupt()
        expected = self.studio.request('manual-preview', {}, local_log=True)
        with self.assertRaises(ValueError):
            self.studio.request('manual-record', dict(ACK, ticket=expected['ticket']))
        self.studio.confirm_manual = None
        with self.assertRaisesRegex(ValueError, 'not confirmed'):
            self.studio.request('manual-record', dict(ACK, ticket=expected['ticket']), local_log=True)
        self.assertEqual(self.preview()['phase'], 'sending')

    def test_record_keeps_both_histories_and_never_repeats_work(self):
        pending = self.interrupt()
        before = self.fixture.track.read_bytes()
        with patch.object(codex_adapter, '_process', side_effect=AssertionError('No account or model calls')):
            preview = self.preview()
            self.assertTrue(preview['canConfirm'])
            self.assertIsNone(access.token(self.studio))
            self.assertEqual(preview['attempts'], 2)
            result = self.record(preview)
            self.assertEqual((result['outcome'], result['usage']), ('unknown', 'unknown'))
            self.assertEqual(result['reference'], preview['reference'])
            self.assertEqual(result['phase'], 'enabled')
            with self.assertRaises(ValueError):
                self.record(preview)
            with self.assertRaises(ValueError):
                self.preview()
            renewed = self.fixture.studio()
            self.assertIsNone(access.token(renewed))
            renewed.foreground = True
            token = access.token(renewed)
            self.assertTrue(token)
            self.assertNotEqual(token, self.old)
            self.assertIsNone(access.token(renewed, self.fixture.key))
            self.assertIsNone(access.token(renewed, self.test_run))
            self.assertEqual([p.read_bytes() for p in self.originals], self.proof)
            with guard.inspect_locked() as marker, store.checked(renewed, marker) as (_, state):
                self.assertEqual(state['proof'], pending['proof'])
                self.assertEqual(state['attempts'], 2)
            self.fixture.check_closed()
            self.assertEqual(self.fixture.track.read_bytes(), before)

    def test_only_strict_local_current_consent_can_change_a_hold(self):
        with self.assertRaises(ValueError):
            self.preview()
        before = self.interrupt()
        for name in ACK:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.record(self.preview(), **{name: 1})
        old = self.preview()
        self.preview()
        with self.assertRaises(ValueError):
            self.record(old)
        self.studio.foreground = False
        with self.assertRaises(ValueError):
            self.preview()
        self.studio.foreground = True
        with guard.locked(), self.assertRaises(ValueError):
            self.preview()
        self.studio.active['test'] = 1
        with self.assertRaises(ValueError):
            self.preview()
        self.studio.active.clear()
        preview = self.preview()
        self.studio.inspect_clients.return_value = dict(CLEAR, complete=False)
        with self.assertRaises(ValueError):
            self.record(preview)
        with guard.inspect_locked() as marker, store.checked(self.studio, marker) as (_, state):
            self.assertEqual(state, before)
        self.assertEqual(self.fixture.count(), 1)

    def start(self, key, *, step=True):
        data = dict(graph=one_use._definition(), inputs=dict(note='Future work'), grants=['inference'],
                    step=step, occurrence=key, callLimit=2)
        result = self.studio.request('start', data, local_log=True)
        self.studio.wait_for_work()
        self.assertTrue(result['created'])
        return self.studio.engine.peek(key)

    def test_existing_manual_grant_needs_an_explicit_new_action(self):
        key = 'a' * 32
        self.assertEqual(self.start(key)['status'], 'paused')
        self.interrupt()
        self.record(self.preview())
        self.assertEqual(self.fixture.count(), 1)
        self.assertIsNone(access.token(self.fixture.studio(), key))
        self.assertNotEqual(access.token(self.studio, key), self.old)
        worker = self.studio.engine._path(key).with_suffix('.worker')
        with worker.open('rb') as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertIsNone(access.token(self.studio, key))
        self.assertTrue(access.token(self.studio, key))
        self.studio.request('action', dict(id=key, command='resume'), local_log=True)
        self.studio.wait_for_work()
        self.assertEqual(self.studio.engine.peek(key)['status'], 'completed')
        self.assertEqual(self.fixture.count(), 2)
        self.fixture.check_closed()

    def test_uncertain_run_keeps_its_hold_after_manual_recovery(self):
        self.fixture.mode = 'disconnect'
        key = 'b' * 32
        run = self.start(key, step=False)
        self.assertEqual(run['status'], 'uncertain')
        self.assertEqual(self.fixture.count(), 2)
        self.record(self.preview())
        self.assertTrue(access.token(self.studio))
        self.assertIsNone(access.token(self.studio, key))
        with self.assertRaises((ValueError, codex_adapter.AdapterError)):
            self.studio.request('action', dict(id=key, command='retry', node='draft',
                                token=run['states']['draft']['token'], note='Synthetic'), local_log=True)
        self.assertEqual(self.fixture.count(), 2)
        self.assertEqual(self.studio.engine.peek(key), run)

    def test_denied_review_preserves_explicit_revise_after_unrelated_interruption(self):
        import examples
        key = 'e' * 32
        source = examples.cycle('Proof', [
            examples.node('text', 'Text', 'input', 0),
            examples.node('draft', 'Draft', 'agent', 1, out='object', prompt='Title', fields=['title']),
            examples.node('audit', 'Check', 'review', 2, out='object', target='draft', criteria=['Clear']),
        ], [('text', 'draft'), ('draft', 'audit')])
        replies = iter([{'title':'Notes'}, {'pass':False, 'evidence':'Notes', 'feedback':'Add title'},
                        {'title':'Revised notes'}, {'pass':True, 'evidence':'Revised', 'feedback':'Clear'}])
        def command():
            self.fixture.reply = next(replies)
            return self.fixture.command()
        with patch.object(codex_adapter, '_command', command):
            self.studio.request('start', dict(graph=source, inputs={'text':'Notes'}, step=False,
                                grants=['inference'], occurrence=key, callLimit=4), local_log=True)
            self.studio.wait_for_work()
            run = self.studio.engine.peek(key)
            self.assertTrue(run['states']['audit'].get('denied'), run['states'])
            self.interrupt()
            self.record(self.preview())
            self.assertEqual(self.fixture.count(), 3)
            self.assertEqual(run, self.studio.engine.peek(key))
            self.assertEqual(self.studio.request('read', dict(id=key, display=True), local_log=True)['providerHold'], '')
            self.assertTrue(access.token(self.studio, key))
            self.studio.request('action', dict(command='revise', id=key, node='audit', note='Apply review',
                                token=run['states']['audit']['token']), local_log=True)
            self.studio.wait_for_work()
        self.assertEqual(self.fixture.count(), 5)
        self.assertEqual(self.studio.engine.peek(key)['status'], 'completed')

    def test_lost_decision_write_blocks_the_route(self):
        self.interrupt()
        preview = self.preview()
        with patch.object(store, 'append', return_value=None), self.assertRaises(ValueError):
            self.record(preview)
        self.assertIsNone(access.token(self.studio))
        with self.assertRaises(ValueError):
            self.preview()
        self.fixture.check_closed()

    def test_lost_state_write_preserves_evidence_with_unsettled_head(self):
        pending = self.interrupt()
        preview = self.preview()
        atomic = retention.atomic
        def lost(path, raw):
            if path.name != 'state.json':
                atomic(path, raw)
        with patch.object(retention, 'atomic', lost), self.assertRaises(ValueError):
            self.record(preview)
        decision, = store.folder().glob('manual-*.json')
        self.assertEqual(store._read(decision)['before'], pending)
        self.assertIsNone(access.token(self.studio))
        self.assertEqual(self.fixture.count(), 1)
        self.fixture.check_closed()

    def test_repeat_holds_keep_all_prior_decisions_and_fail_closed_on_missing_history(self):
        self.interrupt()
        self.record(self.preview())
        first, = store.folder().glob('manual-*.json')
        previous = first.read_bytes()
        token = access.token(self.studio)
        self.assertEqual(self.interrupt()['attempts'], 3)
        self.record(self.preview())
        self.assertNotEqual(token, access.token(self.studio))
        self.assertEqual(first.read_bytes(), previous)
        self.assertEqual(len(list(store.folder().glob('manual-*.json'))), 2)
        first.unlink()
        self.assertIsNone(access.token(self.studio))
        self.fixture.check_closed()

    def test_stale_grant_or_other_account_or_credit_balance_rejected_before_send(self):
        self.interrupt()
        self.record(self.preview())
        def send(token):
            access.Foreground(self.studio, token, 'builder')('new', fixture.test_codex_adapter.SCHEMA)
        with self.assertRaises(codex_adapter.AdapterError):
            send(self.old)
        token = access.token(self.studio)
        def other_account():
            args = self.fixture.command()
            args[-1] = args[-1].replace('"demo"', '"other"')
            return args
        with patch.object(codex_adapter, '_command', other_account), self.assertRaises(codex_adapter.AdapterError):
            send(token)
        self.fixture.mode = 'weekly_paid'
        with self.assertRaises(codex_adapter.AdapterError):
            send(token)
        self.assertEqual(self.fixture.count(), 1)
        self.fixture.mode = 'paid_after'
        with self.assertRaises(codex_adapter.AdapterError):
            send(token)
        self.assertEqual(self.fixture.count(), 2)
        self.assertIsNone(access.token(self.studio))
        self.assertEqual(self.preview()['attempts'], 3)

    def test_clients_or_saved_proof_change_during_confirmation(self):
        self.interrupt()
        self.studio.confirm_manual = Mock(return_value=False)
        with self.assertRaises(ValueError):
            self.record(self.preview())
        self.studio.confirm_manual.return_value = True
        self.studio.inspect_clients.side_effect = [CLEAR, CLEAR, dict(CLEAR, workers=1)]
        with self.assertRaises(ValueError):
            self.record(self.preview())
        self.studio.inspect_clients.side_effect = None
        preview = self.preview()
        self.studio.manual_review['deadline'] = 0
        with self.assertRaises(ValueError):
            self.record(preview)
        def corrupt_proof(summary):
            retention.atomic(self.studio.engine._path(self.test_run), b'{}')
            return True
        self.studio.confirm_manual.side_effect = corrupt_proof
        with self.assertRaises(ValueError):
            self.record(self.preview())
        self.assertFalse(list(store.folder().glob('manual-*.json')))
        self.assertIsNone(access.token(self.studio))
        self.assertEqual(self.fixture.count(), 1)

    def test_lost_final_checkpoint_cannot_enable_the_route(self):
        self.interrupt()
        preview = self.preview()
        write = retention._write
        def lose_final(lock, request, current, pending=b''):
            if pending:
                write(lock, request, current, pending)
        with patch.object(retention, '_write', lose_final), self.assertRaises(ValueError):
            self.record(preview)
        self.assertIsNone(access.token(self.studio))
        self.assertEqual(store._read(store.folder() / 'state.json')['phase'], 'enabled')
        self.assertEqual(len(list(store.folder().glob('manual-*.json'))), 1)
        self.fixture.check_closed()

    def test_stale_state_pair_cannot_hide_a_saved_interruption(self):
        history = {path: path.read_bytes() for path in store.folder().glob('state.*')}
        self.interrupt()
        self.record(self.preview())
        self.assertTrue(access.token(self.studio))
        for path, data in history.items():
            retention.atomic(path, data)
        self.assertIsNone(access.token(self.studio))
        self.assertEqual(self.fixture.count(), 1)
        self.fixture.check_closed()

    def test_completed_snapshot_can_seed_independent_work_without_resuming(self):
        self.interrupt()
        self.record(self.preview())
        key = 'c' * 32
        done = self.start(key, step=False)
        self.assertEqual(done['status'], 'completed')
        self.assertIsNone(access.token(self.studio, key))
        request = dict(id=key, display=True, replayInputs=True)
        source = self.studio.request('read', request, local_log=True)
        self.assertEqual(source['providerHold'], '')
        self.assertEqual(source['replayInputs'], {'note':'Future work'})
        self.assertTrue(self.studio.request('read', request)['providerHold'])
        with self.assertRaises(ValueError):
            self.studio.request('action', dict(id=key, command='continue'), local_log=True)
        duplicate = self.studio.request('copy-graph', dict(graph=source['graph'], name='Independent copy',
                                                           version='1.0.0'))
        self.assertEqual(self.fixture.count(), 2)
        data = dict(graph=duplicate['graph'], inputs=dict(note='New matter'), grants=['inference'],
                    occurrence='f'*32, callLimit=1)
        created = self.studio.request('start', data, local_log=True)
        self.studio.wait_for_work()
        self.assertTrue(created['created'])
        self.assertEqual(self.studio.engine.peek(created['id'])['status'], 'completed')
        self.assertEqual(self.fixture.count(), 3)
        self.assertEqual(self.studio.engine.peek(key), done)
        self.fixture.check_closed()

    def test_large_clean_manual_journal_does_not_inherit_the_old_qa_review_limit(self):
        self.interrupt()
        self.record(self.preview())
        key = 'a' * 32
        self.assertEqual(self.start(key)['status'], 'paused')
        path = self.studio.engine._path(key)
        # JSON whitespace increases the journal size without changing any logical record.
        retention.atomic(path, b' ' * 8_000_001 + path.read_bytes())
        self.assertEqual(self.studio.engine.peek(key)['status'], 'paused')
        self.assertTrue(access.token(self.studio, key))
        with self.assertRaises(ValueError), access.unknown_snapshot.checked(self.studio.engine, key):
            self.fail('The historical review limit must remain in force.')
        self.assertEqual(self.fixture.count(), 1)

    def test_clean_preflight_failure_preserves_review_without_repeating_any_call(self):
        self.interrupt()
        self.record(self.preview())
        self.fixture.mode = 'weekly_paid'
        key = 'd' * 32
        run = self.start(key, step=False)
        self.assertEqual(run['status'], 'failed')
        self.assertEqual(self.fixture.count(), 1)
        self.assertEqual(self.studio.request('read', dict(id=key, display=True), local_log=True)['providerHold'], '')
        self.assertTrue(access.token(self.studio, key))
        self.assertEqual(self.studio.engine.peek(key), run)
        self.assertEqual(self.fixture.count(), 1)

    def test_old_held_and_test_runs_and_missing_completed_receipt_cannot_seed_a_copy(self):
        self.interrupt()
        self.record(self.preview())
        def held(key):
            return self.studio.request('read', dict(id=key, display=True), local_log=True)['providerHold']
        self.assertTrue(held(self.fixture.key))
        self.assertTrue(held(self.test_run))
        key = 'd' * 32
        run = self.start(key, step=False)
        self.assertEqual(run['status'], 'completed')
        self.assertFalse(held(key))
        saved = self.studio.engine._path(key)
        saved.with_suffix('.head').unlink()
        saved.with_suffix('.lock').unlink()
        self.assertTrue(held(key))
        self.assertEqual(self.fixture.count(), 2)
