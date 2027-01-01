"""Exercise manual review with in-memory receipts and a stub account probe."""
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
import unittest
from unittest.mock import Mock, patch

import app
import codex_adapter as codex
import trial_state


class ProviderReview(unittest.TestCase):
    def setUp(self):
        home = TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.stub(trial_state, 'STORE', new=Path(home.name))
        self.host = host = object.__new__(app.Studio)
        host.invoke = codex.GuardedTrial()
        host.invoke.account, host.invoke.balance = 'fixture', '0'
        host.provider_error, host.review_nonce = '', 'session'
        host.selecting = host.stopping = False
        host.active, host.builds, host.mutex = {}, 0, RLock()
        host.previews = {'draft': 1}
        self.log = object.__new__(trial_state.Ledger)
        self.log.record = dict(status='pending', at=123, id='a' * 32, version=1)
        self.log._read = lambda: self.log.record.copy()
        self.log._write = Mock(side_effect=lambda row: setattr(self.log, 'record', row))
        self.inspect = self.stub(trial_state, 'inspect_pending', side_effect=self.log.pending)
        self.lock = self.stub(trial_state, 'locked', return_value=nullcontext(self.log))
        self.process = self.stub(codex, '_process', return_value=nullcontext((None, None)))
        self.start = self.stub(codex._Server, 'start')
        self.turn = self.stub(codex._Server, 'invoke', side_effect=AssertionError('unexpected turn'))
        self.addCleanup(self.turn.assert_not_called)

    def stub(self, obj, name, **kw):
        change = patch.object(obj, name, **kw)
        self.addCleanup(change.stop)
        return change.start()

    def hold(self):
        return self.host.request('provider-hold', {})

    def ack(self, ticket, confirmed=True):
        return self.host.request('provider-ack', dict(ticket=ticket, confirmed=confirmed))

    def test_inaccessible_is_not_clear_and_absent_is_read_only(self):
        self.inspect.side_effect = trial_state.StateError('trial_storage')
        self.assertEqual(self.hold(), dict(status='unavailable', reason='trial_storage'))
        self.inspect.side_effect = None
        self.inspect.return_value = None
        self.assertEqual(self.hold(), dict(status='clear'))
        self.lock.assert_not_called()
        self.process.assert_not_called()

    def test_pending_privacy_confirmation_and_stale_tickets(self):
        state = self.hold()
        ticket = state['ticket']
        self.assertEqual(state, dict(status='pending', reason='prior_attempt', at=123, ticket=ticket))
        self.assertNotIn(self.log.record['id'], ticket)
        for flag in (False, 1, 'true', None):
            with self.assertRaises(ValueError):
                self.ack(ticket, flag)
        self.host.review_nonce = 'second-session'
        with self.assertRaises(ValueError):
            self.ack(ticket)
        ticket = self.hold()['ticket']
        self.log.record['id'] = 'b' * 32
        with self.assertRaises(ValueError):
            self.ack(ticket)
        self.process.assert_not_called()
        self.log._write.assert_not_called()
        self.assertFalse(self.host.selecting)

    def test_manual_review_blocks_overlap_and_does_not_retry(self):
        ticket = self.hold()['ticket']
        for key, value in [('active', {'run': 1}), ('selecting', True), ('builds', 1), ('stopping', True)]:
            with patch.object(self.host, key, value), self.assertRaises(ValueError):
                self.ack(ticket)
        self.process.assert_not_called()

        def during_probe(proc, folder, *, account_only):
            self.assertIs(account_only, True)
            with self.assertRaises(ValueError):
                self.ack(ticket)
            for op in ('build', 'start'):
                with self.assertRaisesRegex(ValueError, 'Finish choosing'):
                    self.host.request(op, {})

        self.start.side_effect = during_probe
        self.assertEqual(self.ack(ticket), dict(status='clear'))
        self.assertEqual(self.log.record['status'], 'acknowledged')
        self.assertFalse(self.host.previews)
        with self.assertRaises(ValueError):
            self.ack(ticket)
        self.start.assert_called_once()
        self.log._write.assert_called_once()

    def test_failed_probe_and_changed_receipt_preserve_hold(self):
        route = self.host.invoke
        ticket = self.hold()['ticket']
        self.start.side_effect = codex.AdapterError('balance_changed')
        with self.assertRaises(codex.AdapterError) as failure:
            self.ack(ticket)
        self.assertEqual(failure.exception.code, 'balance_changed')
        self.assertEqual(self.hold()['ticket'], ticket)
        # Even a replacement in the locked ledger cache cannot inherit consent.
        self.start.side_effect = lambda *a, **kw: self.log.record.update(id='b' * 32)
        with self.assertRaises(codex.AdapterError):
            self.ack(ticket)
        self.assertIs(self.host.invoke, route)
        self.assertFalse(self.host.selecting)
        self.assertTrue(self.host.previews)
        self.log._write.assert_not_called()

    def test_unbound_session_cannot_confirm_a_previous_account(self):
        self.host.invoke.account = None
        with self.assertRaises(codex.AdapterError) as failure:
            self.ack(self.hold()['ticket'])
        self.assertEqual(failure.exception.code, 'account')
        self.process.assert_not_called()
        self.log._write.assert_not_called()
        self.assertFalse(self.host.selecting)

    def test_provider_info_uses_one_snapshot_during_forget(self):
        route = app.provider.Selected('unused', dict(version=2, reserve=9, credits=False))
        reads = iter((route,))

        class DuringForget(app.Studio):
            provider_error = ''

            @property
            def invoke(self):
                return next(reads, codex.invoke)

        self.host.invoke = route
        self.assertEqual(object.__new__(DuringForget).provider_info(), self.host.provider_info())
