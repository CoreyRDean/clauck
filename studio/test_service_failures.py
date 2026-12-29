"""Offline checks for lost results and explicit retries."""
import tempfile
import unittest
from unittest.mock import Mock

import engine
import examples
import packet
from service_diagnostics import service_code, service_message


class ServiceFailures(unittest.TestCase):
    def test_hook_denial_does_not_identify_the_hook_owner(self):
        code = service_code({'codexErrorInfo': 'inferenceHookDenied'})
        self.assertNotIn('workspace', service_message(code).lower())
        self.assertIn('hook', service_message(code).lower())

    def test_retry_requires_current_evidence_and_retains_only_safe_codes(self):
        graph = examples.cycle('Labels', [
            examples.node('text', 'Text', 'input', 0),
            examples.node('draft', 'Draft', 'agent', 1, out='object', prompt='Label', fields=['answer']),
        ], [('text', 'draft')])
        fallback = 'Inference or output validation failed'
        for attempted, code, expected in [
            (False, 'unavailable', 'unavailable'),
            (None, 'service_stream', 'service_stream'),
            (0, ['private-marker'], fallback),
            (False, {'detail': 'private-marker'}, fallback),
        ]:
            with self.subTest(code=code), tempfile.TemporaryDirectory() as root:
                failure = RuntimeError('private-marker')
                failure.code, failure.attempted = code, attempted
                invoke = Mock(side_effect=[failure, failure, ({'answer': 'Blue'}, {'simulated': True})])
                service = engine.Engine(root, invoke)
                key = service.create(graph, {'text': 'Blue'}, ['inference'], call_limit=3)
                stale = {}
                for attempt in (1, 2):
                    held = service.advance(key)
                    state = held['states']['draft']
                    self.assertEqual(state['error'], expected)
                    self.assertEqual(held['callBudget']['used'], attempt)
                    service = engine.Engine(root, invoke)
                    self.assertEqual(service.advance(key), held)
                    if attempted is False:
                        self.assertEqual(state['status'], 'failed')
                        current = dict(expected=held['events'][-1]['seq'])
                    else:
                        self.assertEqual(state['status'], 'uncertain')
                        current = dict(token=state['token'], note='I accept a possible duplicate call.')
                        with self.assertRaises(ValueError):
                            service.action(key, 'retry', 'draft', token=state['token'], note=' ')
                    with self.assertRaises(ValueError):
                        service.action(key, 'retry', 'draft', **stale)
                    self.assertEqual(service.peek(key), held)
                    service.action(key, 'retry', 'draft', **current)
                    stale = current
                    self.assertEqual(invoke.call_count, attempt)
                done = service.advance(key)
                self.assertEqual(done['status'], 'completed')
                self.assertEqual(invoke.call_count, 3)
                self.assertNotIn('private-marker', str(done))
                data = packet.evidence(done)
                self.assertNotIn(b'private-marker', packet.verify(data, packet.sha(data))['journal.json'])
