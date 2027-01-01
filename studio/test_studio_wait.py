"""Pure in-memory frames and clocks. No service process, credentials, or network."""
from contextlib import nullcontext
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import codex_adapter as adapter


class Workspace(adapter.GuardedTrial):
    workspace = True


class Waiting(unittest.TestCase):
    def setUp(self):
        self.seconds = 0
        self.signals = []
        self.receipt = Mock()
        self.route = Workspace()
        self.sent = io.BytesIO()
        self.processes = 0
        self.now = 100000
        self.reset = 3600
        self.output = {'ok': True}
        self.aborted = False

    def observation(self, used, reset):
        snapshot = dict(planType='pro', limitId='codex', spendControlReached=None,
                        normalModelSlug=None, individualLimit=None, rateLimitReachedType=None,
                        primary=dict(windowDurationMins=10080, usedPercent=used,
                                     resetsAt=self.now+reset), secondary=None,
                        credits=dict(hasCredits=False, unlimited=False, balance='0'))
        return dict(rateLimits=snapshot, rateLimitsByLimitId={'codex':snapshot},
                    accountId='synthetic', ordinaryUsageAllowed=True)

    def frames(self, *, wait=700, setup=0, post=0, ack=0, error=None, drift=False, renewal=False):
        def reply(serial, **result):
            return dict(id=serial, result=result)
        def event(method, **params):
            return dict(method=method, params=params)
        account = dict(type='chatgpt', planType='pro')
        yield setup, reply(1,userAgent='fixture/'+adapter._VERSION)
        yield 0, reply(2,account=account)
        yield 0, reply(3,**self.observation(7,self.reset))
        yield 0, reply(4,thread=dict(ephemeral=True,id='thread'), sandbox=dict(type='readOnly',networkAccess=False),
                       serviceTier=None, model=adapter._MODEL, modelProvider='openai', cwd='/fixture',
                       approvalPolicy='never', isolatedDynamicTools=True)
        yield 0, reply(5,account=account)
        yield 0, reply(6,**self.observation(8,self.reset))
        yield ack, reply(7,turn=dict(id='turn',status='inProgress'))
        yield wait, event('item/agentMessage/delta',threadId='other',turnId='turn',delta='excluded')
        yield 0, event('item/agentMessage/delta',threadId='thread',turnId='turn',delta='private')
        if error is not None:
            yield 0, error
            return
        yield 0, event('item/completed',threadId='thread',turnId='turn',
                       item=dict(type='agentMessage',text=json.dumps(self.output)))
        yield 0, event('turn/completed',threadId='thread',turn=dict(id='turn',status='completed'))
        yield post, reply(8,account=account)
        final = self.observation(9,self.reset+1000 if renewal else self.reset)
        if drift:
            final['accountId']='changed'
        yield 0, reply(9,**final)

    def execute(self, *, marked=True, stop=None, building=False, broken=False, **options):
        def cancel():
            return stop is not None and self.seconds >= stop
        def signal(state):
            self.signals.append(state)
            if state == 'sent':
                self.aborted = not (self.receipt.begin.called and
                                    self.sent.getvalue().endswith(b'\n') and
                                    self.sent.getvalue().count(b'turn/start') == 1)
            if broken:
                raise ValueError('display')
        if marked:
            cancel.studio_wait = signal

        def process():
            self.processes += 1
            stream = self.frames(**options) if self.processes == 1 else self.frames()
            def read(size):
                delay, frame = next(stream)
                self.seconds += delay
                return adapter._encode(frame) + b'\n'
            stdin = self.sent if self.processes == 1 else io.BytesIO()
            return nullcontext((SimpleNamespace(stdin=stdin,stdout=SimpleNamespace(read=read)),'/fixture'))

        clock = SimpleNamespace(monotonic=lambda:self.seconds,time=lambda:self.now+self.seconds)
        schema = dict(type='object',additionalProperties=False,required=['ok'],properties=dict(ok=dict(type='boolean')))
        with patch.object(adapter,'_process',process), patch.object(adapter,'time',clock), \
             patch.object(adapter,'_admit',return_value=nullcontext(self.receipt)), \
             patch.object(adapter.select,'select',lambda r,w,e,t:(r,w,e)):
            return self.route('fixture',schema,cancel,building=building)

    def failure(self, code, attempted=True, **options):
        with self.assertRaises(adapter.AdapterError) as error:
            self.execute(**options)
        self.assertEqual(error.exception.code, code)
        self.assertEqual(error.exception.attempted, attempted)
        self.assertEqual(self.sent.getvalue().count(b'turn/start'),int(attempted))
        self.receipt.finish.assert_not_called()
        return error.exception.proof

    def test_long_wait_one_send_fresh_account_checks(self):
        output, metadata = self.execute()
        self.assertEqual(output,self.output)
        self.assertFalse(self.aborted)
        self.receipt.begin.assert_called_once_with()
        self.receipt.finish.assert_called_once_with()
        self.assertEqual(self.signals,['sent','progress','checking'])
        self.assertEqual(metadata['elapsedMs'],700000)
        self.assertEqual(metadata['allowanceAudit'],dict(version=1,
            pre=dict(ordinaryUsageAllowed=True,usedPercent=8),
            post=dict(ordinaryUsageAllowed=True,usedPercent=9)))
        self.assertEqual(self.sent.getvalue().count(b'turn/start'),1)
        self.assertEqual(self.processes,1)

    def test_slow_ack_after_complete_write(self):
        self.execute(ack=720,wait=1)
        self.assertEqual(self.signals,['sent','progress','checking'])

    def test_stalled_preflight(self):
        self.failure('timeout',attempted=False,setup=21)
        self.assertEqual(self.signals,[])
        self.receipt.begin.assert_not_called()

    def test_stalled_postflight_keeps_hold(self):
        proof=self.failure('timeout',post=21)
        self.assertEqual(self.signals,['sent','progress','checking'])
        self.assertEqual(proof,dict(phase='audit',audit='failed',retry='review'))

    def test_stale_postflight_is_not_success(self):
        self.failure('stale',post=11)

    def test_cancel_during_extended_wait(self):
        proof=self.failure('cancelled',stop=600)
        self.assertEqual(self.signals,['sent','checking'])
        self.assertEqual(proof['retry'],'review')
        self.assertEqual(self.processes,2)  # a separate read-only check, no second turn

    def test_service_error_preserved_when_checking(self):
        proof=self.failure('unexpected_event',error=dict(method='unknown',params={}))
        self.assertEqual(self.signals,['sent','progress','checking'])
        self.assertEqual(proof['retry'],'review')
        self.assertEqual(proof['phase'],'stream')

    def test_service_notification_after_long_wait_is_not_a_timeout(self):
        proof=self.failure('service_error', error=dict(method='error',params=dict(
            error=dict(message='untrusted private detail'))))
        self.assertEqual(self.signals,['sent','progress','checking'])
        self.assertEqual(proof,dict(phase='stream',audit='passed',retry='review'))

    def test_partial_write_is_uncertain_and_never_signals_sent(self):
        server=adapter._Server(120, lambda:False)
        server.proc=SimpleNamespace(stdin=Mock())
        server.proc.stdin.write.side_effect=[1, OSError()]
        server.checked=0
        server.studio_wait=self.signals.append
        server.trial_log=self.receipt
        with patch.object(adapter.select,'select',return_value=([],[True],[])), \
             patch.object(adapter,'time',SimpleNamespace(monotonic=lambda:1)), self.assertRaises(OSError):
            server.send(dict(id=1,method='turn/start',params={}))
        self.receipt.begin.assert_called_once_with()
        self.receipt.cancel_unsent.assert_not_called()
        self.assertTrue(server.attempted)
        self.assertFalse(server.waiting)
        self.assertEqual(self.signals,[])

    def test_identity_drift_after_slow_output(self):
        self.failure('balance_changed',drift=True)

    def test_fresh_window_cannot_replace_original_margin(self):
        self.reset = 800
        self.failure('allowance',renewal=True)

    def test_original_reset_already_crossed(self):
        self.reset = 500
        self.failure('allowance',renewal=True)

    def test_unmarked_still_bounded(self):
        self.failure('timeout',marked=False,wait=121)
        self.assertEqual(self.signals,[])

    def test_builder_shares_monitored_wait(self):
        self.route.purpose='builder'
        self.execute(building=True,wait=1900)
        self.assertEqual(self.signals,['sent','progress','checking'])
        self.receipt.finish.assert_called_once_with()

    def test_builder_cannot_use_a_new_allowance_window(self):
        self.reset=500
        self.failure('allowance',building=True,renewal=True)
        self.assertEqual(self.signals,['sent','progress','checking'])

    def test_unmarked_builder_remains_bounded(self):
        self.failure('timeout',building=True,wait=241,marked=False)
        self.assertEqual(self.signals,[])

    def test_one_use_marker_ignored(self):
        self.route.purpose='test'
        self.failure('timeout',wait=121)
        self.assertEqual(self.signals,[])

    def test_callback_failure_cannot_disable_the_original_timeout(self):
        self.failure('timeout',broken=True,wait=121)
        self.assertEqual(self.signals,['sent','checking'])

    def test_blocked_turn_write_cannot_enter_extended_wait(self):
        server=adapter._Server(120, lambda:False)
        server.proc=SimpleNamespace(stdin=Mock())
        server.checked=0
        server.studio_wait=self.signals.append
        with patch.object(adapter.select,'select',return_value=([],[],[])), \
             patch.object(adapter,'time',SimpleNamespace(monotonic=Mock(side_effect=[1,1,121]))), \
             self.assertRaises(adapter.AdapterError) as error:
            server.send(dict(id=1,method='turn/start',params={}))
        self.assertEqual(error.exception.code,'timeout')
        self.assertFalse(server.attempted)
        self.assertEqual(self.signals,[])
        server.proc.stdin.write.assert_not_called()
