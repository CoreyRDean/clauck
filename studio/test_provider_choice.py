"""Provider selection is local to a workspace, outside graph data and proposals."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import codex_adapter as adapter
import provider
import trial_state


class Choice(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / 'workspace'
        location = patch.object(trial_state, 'STORE', Path(self.temp.name) / 'ledger')
        location.start()
        self.addCleanup(location.stop)
        self.file = self.folder / provider.FILENAME
        self.host = self.open()
        self.identity = 'personal-account-under-test'
        self.amount = '83242.4825'
        self.calls = []
        probe = patch.object(adapter, '_run', self.run_probe)
        probe.start()
        self.addCleanup(probe.stop)

    def open(self):
        host = app.Studio(self.folder)
        self.addCleanup(host.stop)
        return host

    def run_probe(self, *, personal_trial):
        self.calls.append('preflight')
        personal_trial.bind(dict(accountId=self.identity,rateLimits=dict(
            credits=dict(hasCredits=True, balance=self.amount))))
        return dict(available=True)

    def choose(self, host):
        return host.request('select-provider', dict(choice='personal-codex-45'))

    def test_remember_without_sending_and_forget(self):
        self.assertFalse(self.host.bootstrap()['provider']['configured'])
        self.assertFalse(self.file.exists())
        result = self.choose(self.host)
        self.assertEqual(self.calls, ['preflight'])
        self.assertTrue(result['remembered'])
        self.assertEqual(result['reserve'], 45)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        for text in (self.file.read_text(),json.dumps(result),json.dumps(self.host.bootstrap())):
            for value in (self.identity,self.amount):
                self.assertNotIn(value,text)
        new = self.open()
        self.assertTrue(new.bootstrap()['provider']['remembered'])
        self.assertEqual(self.calls,['preflight'])
        self.assertTrue(new.request('status',{})['available'])
        self.host.request('select-provider',dict(choice='forget'))
        self.assertFalse(self.file.exists())
        self.assertEqual(new.request('status',{})['reason'],'provider_changed')
        self.assertFalse(self.open().bootstrap()['provider']['remembered'])

    def test_drift_does_not_rebind_across_restart(self):
        self.choose(self.host)
        before = self.file.read_bytes()
        self.amount = '1.13'
        self.assertEqual(self.open().request('status',{})['reason'],'balance_changed')
        self.amount = '83242.4825'
        self.identity = 'different'
        self.assertEqual(self.open().request('status',{})['reason'],'balance_changed')
        self.assertEqual(before,self.file.read_bytes())

    def test_reject_invalid_choice_extra_keys_and_concurrent_work(self):
        for request in ({},{'choice':True},{'choice':'personal-codex-45','balance':False}):
            with self.assertRaises(ValueError):
                self.host.request('select-provider',request)
        self.host.builds = 1
        with self.assertRaises(ValueError):
            self.choose(self.host)
        self.host.builds = 0
        self.assertFalse(self.file.exists())
        self.assertFalse(self.calls)

    def test_bad_file_never_activates_or_sends(self):
        self.file.symlink_to(self.folder/'elsewhere')
        host = self.open()
        self.assertEqual(host.provider_info()['reason'],'preference_unavailable')
        with self.assertRaisesRegex(adapter.AdapterError,'preference_unavailable'):
            host.infer('demo',{})
        self.assertFalse(self.calls)

    def test_busy_before_admission_preserves_session_and_old_choice(self):
        self.choose(self.host)
        before = self.file.read_bytes()
        with patch.object(adapter,'_run',side_effect=adapter.AdapterError('busy')):
            self.assertEqual(self.host.request('status',{})['reason'],'busy')
        self.assertTrue(self.host.request('status',{})['available'])
        self.assertEqual(before,self.file.read_bytes())

    def test_unsettled_turn_is_never_acknowledged_by_selection(self):
        with trial_state.locked() as ledger:
            ledger.begin()
            pending = ledger.pending()
        with self.assertRaisesRegex(adapter.AdapterError, 'prior_attempt'):
            self.choose(self.host)
        self.assertFalse(self.file.exists())
        with trial_state.locked() as ledger:
            self.assertEqual(pending,ledger.pending())
