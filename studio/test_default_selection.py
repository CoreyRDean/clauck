"""Isolated Studio admission and lost-reply checks. No provider or login."""
from contextlib import ExitStack, nullcontext
import io
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import app
import codex_adapter as adapter
import examples
import graph
import provider
import trial_state


class DefaultSelection(unittest.TestCase):
    def setUp(self):
        stack = self.stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.home = root / 'workspace'
        stack.enter_context(patch.object(trial_state, 'STORE', root / 'ledger'))
        lock = root / 'adapter'
        lock.touch()
        stack.enter_context(patch.object(adapter, '__file__', str(lock)))
        blocked = stack.enter_context(patch.object(adapter, '_process', side_effect=AssertionError))
        stack.callback(blocked.assert_not_called)
        self.host = self.open()
        self.local = examples.cycle('Text', [examples.node('note', 'Note', 'input', 0)], [])
        self.graph = examples.cycle('Label', [
            *self.local['nodes'],
            examples.node('tag', 'Label', 'agent', 1, out='object', prompt='Label', fields=['word'])
        ], [('note', 'tag')])
        self.request = dict(graph=self.graph, inputs={'note':'July'}, grants=['inference'],
                            callLimit=1, occurrence='1'*32)

    def open(self):
        host = app.Studio(self.home)
        self.stack.callback(host.stop)
        return host

    def test_default_preflight_and_preview_do_not_authorize(self):
        with patch.object(adapter, 'status', return_value={'available':True}):
            self.assertTrue(self.host.request('status', {})['available'])
        payload = dict(mode='codex', graph=self.local, intent='Change the title')
        view = self.host.request('build-preview', payload)
        with self.assertRaisesRegex(adapter.AdapterError, 'provider_changed') as caught:
            self.host.request('build', dict(payload, confirmed=True, ticket=view['ticket'], material=view['material']))
        self.assertIn(view['ticket'], self.host.previews)
        self.assertIn('Settings', app.adapter_failure(caught.exception)['error'])
        with self.assertRaisesRegex(adapter.AdapterError, 'provider_changed'):
            self.host.request('start', self.request)
        self.assertFalse(list(self.host.runs.iterdir()))
        self.assertFalse(trial_state.STORE.exists())

    def test_default_keeps_pending_reason_and_cannot_infer(self):
        with trial_state.locked() as journal:
            journal.begin()
            before = journal.pending()
        for action in (lambda:self.host.infer('test', {}), lambda:self.host.authorize_run(['inference'])):
            with self.assertRaisesRegex(adapter.AdapterError, 'prior_attempt') as caught:
                action()
            self.assertFalse(caught.exception.attempted)
        self.assertEqual(trial_state.inspect_pending(), before)
        self.assertFalse(self.host.request('provider-hold', {})['canAcknowledge'])

    def test_zero_limit_and_duplicate_stay_local(self):
        zero = dict(self.request, callLimit=0)
        receipt = self.host.request('start', zero)
        self.host.wait_for_work()
        self.assertTrue(receipt['created'])
        self.assertEqual(self.host.engine.peek(receipt['id'])['status'], 'limited')
        self.assertFalse(self.host.request('start', zero)['created'])
        before = self.host.engine.peek(receipt['id'])
        with self.assertRaisesRegex(adapter.AdapterError, 'provider_changed'):
            self.host.request('action', dict(id=receipt['id'], command='extend', add=1,
                                             token=before['callHold']['token']))
        self.assertEqual(self.host.engine.peek(receipt['id']), before)
        request = dict(self.request, occurrence='2'*32)
        self.host.engine.create_once(self.graph, request['inputs'], request['grants'], request['occurrence'], call_limit=1)
        self.assertFalse(self.host.request('start', request)['created'])
        self.assertFalse(trial_state.STORE.exists())

    def test_retry_requires_selection_after_reopening(self):
        def offline(*args, **kwargs):
            raise adapter.AdapterError('busy')
        fixture = app.Studio(self.home, offline)
        self.stack.callback(fixture.stop)
        key = fixture.request('start', dict(self.request, callLimit=2))['id']
        fixture.wait_for_work()
        before = self.host.engine.peek(key)
        self.assertEqual(before['status'], 'failed')
        with self.assertRaisesRegex(adapter.AdapterError, 'provider_changed'):
            self.host.request('action', dict(id=key, command='retry', node='tag', expected=before['events'][-1]['seq']))
        self.assertEqual(self.host.engine.peek(key), before)

    def test_saved_selection_disconnect_preserves_one_receipt_and_diagnostic(self):
        choice = dict(version=2, salt='a'*64, reserve=0, credits=False)
        choice['binding'] = provider.fingerprint(choice, 'fixture', None)
        path = self.home / provider.FILENAME
        path.write_bytes(graph.encode(choice))
        path.chmod(0o600)
        stamp = time.time() - 60
        os.utime(path, (stamp, stamp))
        host = self.open()
        frames = []
        def process():
            proc = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO())
            frames.append(proc)
            return nullcontext((proc,'/fixture'))
        def start(server, proc, cwd, account_only=False):
            server.proc = proc
            server.personal_trial.bind(dict(accountId='fixture',rateLimits=dict(credits=dict(balance=None))))
            server.plan, server.used, server.thread = 'pro', 1, 'synthetic'
        with patch.object(adapter, '_process', process), patch.object(adapter._Server,'start',start), \
             patch.object(adapter, '_probe', side_effect=lambda server: ('pro',time.monotonic())), \
             patch.object(adapter.select,'select',lambda r,w,e,t:(r,w,e)):
            key = host.request('start', self.request)['id']
            host.wait_for_work()
        self.assertEqual(sum(p.stdin.getvalue().count(b'turn/start') for p in frames), 1)
        pending = trial_state.inspect_pending()
        self.assertIsNotNone(pending)
        new = self.open()
        self.assertTrue(new.request('provider-hold', {})['canCompare'])
        run = new.engine.peek(key)
        self.assertEqual(run['status'], 'uncertain')
        self.assertEqual(run['callBudget']['used'], 1)
        failure, = [e['failure'] for e in run['events'] if e['event']=='error']
        self.assertEqual((failure['family'],failure['phase'],failure['retry']), ('disconnected','turn','review'))
        self.assertEqual(new.request('status', {})['reason'], 'prior_attempt')
        self.assertEqual(trial_state.inspect_pending(), pending)
