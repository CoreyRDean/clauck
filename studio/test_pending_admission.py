"""An unresolved turn must hold every built-in Studio route.

Exercise the local admission boundary only. No login, adapter process, account
probe, file-backed ledger, model invocation or background worker is needed.
"""
from contextlib import contextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import codex_adapter as codex
import provider
import provider_review
import trial_state


class ReceiptFixture(unittest.TestCase):
    def setUp(self):
        self.record = dict(version=1, id='e' * 32, at=100, status='pending')
        self.ledger = object.__new__(trial_state.Ledger)
        self.ledger.record = self.record.copy()
        self.failure = None
        self.inside = False
        self.stub(trial_state, 'locked', new=self.locked)
        self.stub(trial_state, 'inspect_pending', side_effect=self.ledger.pending)
        process = self.stub(codex, '_process', side_effect=AssertionError('No process expected'))
        self.addCleanup(process.assert_not_called)

    def stub(self, module, name, **kwargs):
        change = patch.object(module, name, **kwargs)
        self.addCleanup(change.stop)
        return change.start()

    @contextmanager
    def locked(self):
        if self.failure:
            raise trial_state.StateError(self.failure)
        self.assertFalse(self.inside)
        self.inside = True
        try:
            yield self.ledger
        finally:
            self.inside = False


class PendingAdmission(ReceiptFixture):
    def routes(self):
        yield 'standard', None
        yield 'workspace', provider.Selected('unused', dict(version=2, reserve=0, credits=False))
        yield 'legacy workspace', provider.Selected('unused', dict(version=1, reserve=45))
        yield 'session', codex.GuardedTrial()

    def test_pending_prevents_admission_without_changing_receipt(self):
        for name, route in self.routes():
            with self.subTest(route=name):
                with self.assertRaisesRegex(trial_state.StateError, '^prior_attempt$'):
                    with codex._admit(route):
                        self.fail('Admission reached the provider boundary with an unresolved receipt')
                self.assertEqual(self.ledger.record, self.record)

    def test_busy_or_unreadable_is_not_permission(self):
        for self.failure in ('busy', 'trial_storage'):
            for name, route in self.routes():
                with self.subTest(route=name, error=self.failure):
                    with self.assertRaisesRegex(trial_state.StateError, '^' + self.failure + '$'):
                        with codex._admit(route):
                            self.fail('Admission continued without an authoritative check')

    def test_reconciled_receipt_allows_admission_under_lock(self):
        self.ledger.record['status'] = 'acknowledged'
        for name, route in self.routes():
            with self.subTest(route=name):
                with codex._admit(route):
                    self.assertTrue(self.inside, 'Keep the shared lock through dispatch')
                self.assertFalse(self.inside)

    def test_unrelated_injected_route_stays_local(self):
        studio = SimpleNamespace(invoke=lambda: None)
        self.assertEqual(provider_review.reason(studio), '')
