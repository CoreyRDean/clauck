"""Exercise provider descriptions and injected adapters without a provider process."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import codex_adapter
from test_runtime_portability import workflow


class Synthetic:
    def __init__(self, truth):
        self.truth = truth
        self.calls = 0

    def __bool__(self):
        return self.truth

    def __call__(self, prompt, schema, *, cancel):
        self.calls += 1
        if cancel() is not False or schema['required'] != ['title']:
            raise AssertionError('Unexpected request')
        return {'title': 'Garden'}, {'provider': 'fixture', 'simulated': True}


class RouteIsolation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        for name in ('status', 'invoke'):
            guard = patch.object(codex_adapter, name, side_effect=AssertionError(name))
            setattr(self, name, guard.start())
            self.addCleanup(guard.stop)

    def open(self, route):
        host = app.Studio(self.home, invoke=route)
        self.addCleanup(host.stop)
        return host

    def test_injected_callable_never_falls_back(self):
        route = Synthetic(False)
        host = self.open(route)
        self.assertIs(host.invoke, route)
        key = host.engine.create(workflow(), {'source': 'garden'}, ['inference'], call_limit=1)
        run = host.engine.advance(key)
        self.assertEqual(run['status'], 'completed')
        self.assertEqual(run['states']['draft']['output'], {'title': 'Garden'})
        self.assertEqual(host.engine.advance(key)['states'], run['states'])
        self.assertEqual(route.calls, 1)
        self.invoke.assert_not_called()

    def test_status_does_not_probe_another_account(self):
        host = self.open(Synthetic(True))
        self.assertEqual(host.request('status', {}), {'available': False, 'reason': 'unavailable'})
        self.status.assert_not_called()
        data = host.bootstrap()
        self.assertIsNone(data['route'])
        self.assertFalse(data['provider']['canSelect'])
        self.assertNotIn('Codex', data['provider']['label'])
        self.assertEqual(host.invoke.calls, 0)

    def test_default_description_and_explicit_status_still_work(self):
        host = self.open(None)
        self.assertEqual(host.bootstrap()['route'], codex_adapter.description())
        self.status.assert_not_called()
        self.status.side_effect = None
        self.status.return_value = {'available': False, 'reason': 'account'}
        self.assertEqual(host.request('status', {}), self.status.return_value)
        self.status.assert_called_once_with()
        self.invoke.assert_not_called()

    def test_candidate_descriptions_grant_no_access(self):
        # Research descriptors only. None has a verified execution route.
        candidates = (
            dict(adapter='claude-code', label='Claude Code', evidence='structured_output',
                 hold='Account, cost and isolation are unverified.'),
            dict(adapter='cursor', label='Cursor CLI', evidence=None,
                 hold='The headless protocol is unverified.'),
            dict(adapter='ollama', label='Ollama', evidence='message.content',
                 hold='A local endpoint can still use cloud models.'),
        )
        host = self.open(None)
        before = host.provider_info()
        self.assertTrue(before['canSelect'])
        with patch.object(app.provider, 'remember') as remember:
            for candidate in candidates:
                with self.subTest(provider=candidate['label'], hold=candidate['hold']):
                    request = dict(choice=candidate['adapter'], revision=None, credits=False, reserve=0)
                    with self.assertRaisesRegex(ValueError, 'Select a provider'):
                        host.select_provider(request)
                    self.assertEqual(host.provider_info(), before)
                    self.assertIs(host.invoke, self.invoke)
            remember.assert_not_called()
        self.status.assert_not_called()
        self.invoke.assert_not_called()
