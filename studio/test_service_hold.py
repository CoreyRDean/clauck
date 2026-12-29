"""A stopped guard must preserve the pending decision and remaining attempts."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import codex_adapter as adapter
from examples import cycle, node
import trial_state


class ServiceHold(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.calls = []
        for module, name, value in ((trial_state, 'STORE', root / 'ledger'),
                                    (adapter, '_run', self.dispatch)):
            replacement = patch.object(module, name, value)
            replacement.start()
            self.addCleanup(replacement.stop)
        self.guard = adapter.GuardedTrial()
        self.host = app.Studio(root / 'workspace', self.guard)
        self.addCleanup(self.host.stop)

    def dispatch(self, prompt=None, schema=None, cancel=None, personal_trial=None):
        if prompt is None:
            return dict(available=True)
        self.calls.append(prompt)
        raise self.failure

    def start(self, failure):
        self.failure = failure
        graph = cycle('Labels', [
            node('text', 'Text', 'input', 0),
            node('label', 'Label', 'agent', 1, out='object', prompt='Label it', fields=['name'])
        ], [('text', 'label')])
        self.key = self.host.request('start', dict(graph=graph, inputs=dict(text='July'),
                                                   grants=['inference'], callLimit=2))['id']
        first = self.read()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(first['callBudget']['used'], 1)
        return first

    def read(self):
        self.host.wait_for_work()
        self.assertFalse(self.host.errors)
        return self.host.request('read', dict(id=self.key))

    def test_guard_stopped_before_retry_preserves_uncertainty(self):
        first = self.start(adapter.AdapterError('service_error', attempted=True))
        state = first['states']['label']
        self.assertEqual((state['status'], state['error']), ('uncertain', 'service_error'))
        self.assertTrue(self.guard.stopped)
        retry = dict(id=self.key, command='retry', node='label', token=state['token'],
                     note='I acknowledge possible duplicate usage.', expected=first['events'][-1]['seq'])
        try:
            self.host.request('action', retry)
        except (ValueError, adapter.AdapterError):
            pass
        after = self.read()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(after['callBudget'], first['callBudget'], after['states']['label'])
        self.assertEqual(after['states'], first['states'])
        self.assertEqual(after['events'], first['events'])

    def test_retry_after_transient_refusal_still_works(self):
        first = self.start(adapter.AdapterError('busy', attempted=False))
        self.assertFalse(self.guard.stopped)
        self.assertEqual(first['states']['label']['status'], 'failed')
        self.host.request('action', dict(id=self.key, command='retry', node='label',
                                         expected=first['events'][-1]['seq']))
        after = self.read()
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(after['callBudget']['used'], 2)
