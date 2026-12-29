"""Use a synthetic guard and pipe transcripts. No login or provider process."""
from contextlib import ExitStack, nullcontext
import io
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import app
import codex_adapter as codex
import graph
import provider
import provider_review
import trial_state


class Comparison(unittest.TestCase):
    def setUp(self):
        stack = self.stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.home = self.root / 'workspace'
        self.home.mkdir(mode=0o700)
        stack.enter_context(patch.object(trial_state, 'STORE', self.root / 'ledger'))
        self.account, self.amount = 'fictional-test-account', '8.2500'
        self.path = self.home / provider.FILENAME
        self.policy = self.home / provider.RESERVE_FILE
        self.choice = dict(version=1, reserve=45, salt='a'*64,
                           binding=provider.binding('a'*64, self.account, self.amount))
        self.path.write_bytes(graph.encode(self.choice))
        self.path.chmod(0o600)
        with trial_state.locked() as ledger:
            ledger.begin()
            self.pending = ledger.pending()
        self.timestamp(self.pending['at'] - 900)
        self.before = self.evidence()
        self.studio = self.open()
        self.route = self.studio.invoke
        self.route.stopped, self.route.reason = True, 'service_error'
        self.denied = stack.enter_context(patch.object(codex, '_process', side_effect=AssertionError('No process')))
        stack.callback(self.denied.assert_not_called)
        stack.enter_context(patch.object(codex, '_run', side_effect=AssertionError('Unexpected provider activity')))
        stack.enter_context(patch.object(trial_state.Ledger, 'acknowledge',
                                         side_effect=AssertionError('Hold must survive')))

    def timestamp(self, stamp):
        os.utime(self.path, (stamp, stamp))

    def open(self):
        studio = app.Studio(self.home)
        self.stack.callback(studio.stop)
        return studio

    def evidence(self):
        return {p.name:p.read_bytes() for p in [self.path, *trial_state.STORE.iterdir()]}

    def hold(self):
        return self.studio.request('provider-hold', {})

    def save(self, value=0, **extra):
        hold = self.hold()
        data = dict(ticket=hold['ticket'], revision=hold['revision'], reserve=value)
        data.update(extra)
        return self.studio.request('provider-reserve', data)

    def intact(self):
        self.assertEqual(self.before, self.evidence())
        self.assertEqual(self.pending, trial_state.inspect_pending())
        self.assertIs(self.route, self.studio.invoke)
        self.assertEqual((self.route.stopped, self.route.reason), (True, 'service_error'))
        self.assertFalse(self.studio.selecting)

    def compare(self, used, *, account=None, balance=None, **extra):
        window = dict(windowDurationMins=10080, usedPercent=used, resetsAt=int(time.time())+900)
        rate = dict(planType='pro', limitId='codex', primary=window, secondary=None, spendControlReached=None,
                    normalModelSlug=None, individualLimit=None, rateLimitReachedType=None,
                    credits=dict(unlimited=False, hasCredits=True, balance=balance or self.amount))
        frames = [dict(userAgent='test/'+codex._VERSION), dict(account=dict(type='chatgpt',planType='pro')),
                  dict(accountId=account or self.account, ordinaryUsageAllowed=True, rateLimits=rate)]
        raw = b''.join(graph.encode(dict(id=i+1,result=f))+b'\n' for i,f in enumerate(frames))
        proc = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(raw))
        with patch.object(codex, '_process', return_value=nullcontext((proc, '/fixture'))), \
             patch.object(codex.select, 'select', lambda r,w,e,timeout: (r,w,e)):
            result = self.studio.request('provider-compare',dict(ticket=self.hold()['ticket'],**extra))
        sent = [json.loads(line) for line in proc.stdin.getvalue().splitlines()]
        self.assertEqual([f['method'] for f in sent],
                         ['initialize','initialized','account/read','account/rateLimits/read'])
        self.assertEqual(sent[2]['params'], {'refreshToken':False})
        self.assertEqual(sent[3]['params'], {})
        self.assertNotIn(self.amount, json.dumps(result))
        self.assertNotIn(self.account, json.dumps(result))
        self.intact()
        return result

    def test_legacy_reserve_only_changes_the_future_preference(self):
        state = self.hold()
        self.assertTrue(state['canCompare'])
        self.assertEqual(self.studio.bootstrap()['providerHold'], 'prior_attempt')
        self.studio.previews['sample'] = True
        previous = self.open()
        current = self.save()
        self.assertNotEqual(state['ticket'], self.hold()['ticket'])
        self.assertEqual(current, self.open().provider_info())
        self.assertEqual((current['reserve'], current['credits']), (0,False))
        self.assertFalse(self.studio.previews)
        self.assertEqual(self.policy.stat().st_mode & 0o777, 0o600)
        self.assertEqual(set(graph.loads(self.policy.read_bytes())), {'version','base','revision','reserve'})
        with self.assertRaisesRegex(codex.AdapterError, 'provider_changed'):
            previous.invoke.require_current()
        with self.assertRaisesRegex(trial_state.StateError, 'prior_attempt'):
            with codex._admit(self.open().invoke):
                self.fail('Hold was lost')
        self.intact()

    def test_same_second_can_edit_but_cannot_claim_historical_baseline(self):
        self.timestamp(self.pending['at'])
        self.assertTrue(self.hold()['canSetReserve'])
        self.assertFalse(self.hold()['canCompare'])
        self.assertFalse(self.hold()['canAcknowledge'])
        self.assertEqual(self.save()['reserve'], 0)
        with self.assertRaises(ValueError):
            self.studio.request('provider-compare', {'ticket':self.hold()['ticket']})
        self.intact()

    def test_stale_window_receipt_or_displayed_revision_cannot_overwrite(self):
        original = self.hold()
        other = self.open()
        held = other.request('provider-hold', {})
        self.save()
        self.assertFalse(other.request('provider-hold', {})['canSetReserve'])
        changed = self.hold()
        for owner, ticket, revision in ((other, held['ticket'], held['revision']),
                                        (self.studio, changed['ticket'], original['revision']),
                                        (self.studio, original['ticket'], changed['revision'])):
            with self.assertRaises((ValueError, codex.AdapterError)):
                owner.request('provider-reserve',dict(ticket=ticket, revision=revision, reserve=90))
        self.assertEqual(self.open().provider_info()['reserve'], 0)
        self.intact()

    def test_reject_unsafe_inputs_and_busy_receipt(self):
        for bad in (False, '0', None, -1, 100, .1):
            with self.assertRaises(ValueError):
                self.save(bad)
        with self.assertRaises(ValueError):
            self.save(credits=True)
        item = self.hold()
        data = dict(ticket=item['ticket'],revision=item['revision'],reserve=0)
        with trial_state.inspect_locked():
            with self.assertRaisesRegex(codex.AdapterError, 'busy'):
                self.studio.request('provider-reserve', data)
        with patch.object(self.studio,'builds',1), self.assertRaises(ValueError):
            self.save()
        self.assertFalse(self.policy.exists())
        self.intact()

    def test_comparison_distinguishes_threshold_from_identity_without_resolution(self):
        held = self.compare(82)
        self.assertEqual((held['match'],held['reason'],held['reserve']), (True,'reserve',45))
        self.save()
        result = self.compare(99)
        self.assertEqual((result['match'],result['reason'],result['reserve']), (True,'ok',0))
        self.assertEqual(result['usedPercent'],99)
        self.assertEqual(self.compare(100)['reason'], 'allowance')
        for kwargs in ({'account':'another account'}, {'balance':'8.25'}):
            changed = self.compare(5, **kwargs)
            self.assertEqual((changed['match'],changed['reason']), (False,'balance_changed'))
        self.assertIsNone(self.studio.review_comparison)
        with self.assertRaises(ValueError):
            self.studio.request('provider-ack',dict(ticket=self.hold()['ticket'],confirmed=True))
        self.intact()

    def test_check_expires_and_preferences_invalidate_earlier_comparisons(self):
        self.compare(20)
        with patch.object(provider_review.time,'monotonic',return_value=time.monotonic()+301):
            with self.assertRaises(ValueError):
                self.studio.request('provider-ack',dict(ticket=self.hold()['ticket'],confirmed=True))
        self.compare(20)
        self.save()
        self.assertIsNone(self.studio.review_comparison)
        self.intact()

    def test_no_model_or_refresh_method_on_comparison_transport(self):
        server = provider_review._AccountOnly(time.monotonic()+1,None)
        for method, params in [('account/read', {'refreshToken':True}), ('thread/start',{}),
                               ('turn/start',{}), ('account/rateLimits/read', {'unsafe':True})]:
            with self.assertRaises(codex.AdapterError):
                server.send(dict(method=method,params=params))
        with self.assertRaises(codex.AdapterError):
            server.invoke('not a prompt',{})
        self.intact()

    def test_invalid_preferences_never_become_a_default(self):
        self.policy.symlink_to(self.path)
        self.assertFalse(self.hold()['canSetReserve'])
        self.assertEqual(self.open().provider_info()['reason'], 'preference_unavailable')
        with self.assertRaises(ValueError):
            self.save()
        self.intact()

    def test_replaced_reference_cannot_inherit_an_earlier_reserve(self):
        self.save()
        choice = dict(version=2,reserve=15,credits=False,salt='c'*64)
        choice['binding'] = provider.fingerprint(choice, self.account, self.amount)
        self.path.write_bytes(graph.encode(choice))
        self.assertEqual(self.open().provider_info()['reserve'], 15)
        self.assertFalse(self.hold()['canSetReserve'])
        self.assertEqual(self.pending,trial_state.inspect_pending())
