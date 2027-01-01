"""Verify synthetic service failures through restart, retry and evidence replay."""
import copy
import tempfile
import unittest
from unittest.mock import Mock

import engine
import examples
import graph
import inspection
import packet


def failure(attempted):
    exc = RuntimeError('private-error-marker')
    exc.code = 'service_internal'
    exc.attempted = attempted
    exc.proof = dict(phase='turn', audit='passed', retry='review', httpClass='5xx')
    return exc


def errors(events):
    return [e for e in events if e['event'] == 'error']


class FailureTrace(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        cycle = examples.cycle('Label', [
            examples.node('text', 'Text', 'input', 0),
            examples.node('draft', 'Draft', 'agent', 1, out='object', prompt='Label', fields=['answer'])
        ], [('text', 'draft')])
        self.invoke = Mock(side_effect=[failure(False), failure(True), ({'answer': 'Blue'}, {'simulated': True})])
        self.service = engine.Engine(self.root, self.invoke)
        self.key = self.service.create(cycle, {'text': 'Blue'}, ['inference'], call_limit=3)

    def test_attempt_history_survives_restart_and_explicit_retries(self):
        expected = []
        for attempt, (attempted, status) in enumerate([(False, 'failed'), (True, 'uncertain')], 1):
            held = self.service.advance(self.key)
            state = held['states']['draft']
            self.assertEqual((state['status'], state['error']), (status, 'service_internal'))
            expected.append(dict(provider='codex', family='service_internal', attempted=attempted,
                                 phase='turn', audit='passed', retry='review', httpClass='5xx'))
            self.service = engine.Engine(self.root, self.invoke)
            self.assertEqual(self.service.advance(self.key), held)
            self.assertEqual(self.invoke.call_count, attempt)
            for events in (held['events'], inspection.timeline(held['events'])):
                rows = errors(events)
                self.assertEqual([row.get('failure') for row in rows], expected)
                self.assertEqual((rows[-1]['attempt'], rows[-1]['status']), (attempt, status))
            seq = held['events'][-1]['seq']
            with self.assertRaises(ValueError):
                self.service.action(self.key, 'retry', 'draft', expected=seq - 1)
            retry = dict(token=state['token'], note='Possible duplicate acknowledged') if attempted else dict(expected=seq)
            self.service.action(self.key, 'retry', 'draft', **retry)
        done = self.service.advance(self.key)
        self.assertEqual((done['status'], self.invoke.call_count), ('completed', 3))
        raw = packet.evidence(done)
        replay = graph.loads(packet.verify(raw, packet.sha(raw))['journal.json'])
        self.assertNotIn('private-error-marker', str(replay))
        self.assertEqual([e['failure'] for e in errors(replay['events'])], expected)
        self.assertFalse(any('failure' in e for e in replay['events'] if e['event'] != 'error'))
        self.assertEqual([e['failure'] for e in errors(inspection.timeline(replay['events']))], expected)
        self.check_integrity(replay)
        for event in errors(replay['events']):
            del event['failure'], event['failureDigest']
        packet.evidence(replay)
        self.assertTrue(all('failure' not in row for row in inspection.timeline(replay['events'])))

    def check_integrity(self, replay):
        for change in (dict(attempted=True), dict(attempted=0), dict(family='service_stream'),
                       dict(provider='unknown'), dict(detail='private-error-marker'),
                       dict(audit='failed'), dict(retry='wait')):
            with self.subTest(change=change):
                altered = copy.deepcopy(replay)
                errors(altered['events'])[0]['failure'].update(change)
                with self.assertRaises(ValueError):
                    packet.evidence(altered)
                row = errors(inspection.timeline(altered['events']))[0]
                self.assertNotIn('failure', row)
                self.assertTrue(row['failureUnavailable'])
        for key in ('failure', 'failureDigest'):
            altered = copy.deepcopy(replay)
            del errors(altered['events'])[0][key]
            with self.assertRaises(ValueError):
                packet.evidence(altered)
        altered = copy.deepcopy(replay)
        altered['events'][0]['failure'] = errors(replay['events'])[0]['failure']
        with self.assertRaises(ValueError):
            packet.evidence(altered)

    def test_unknown_details_do_not_change_the_error_or_retry_state(self):
        exc = failure(True)
        exc.proof.update(phase=['private-error-marker'], message='private-error-marker')
        self.invoke.side_effect = exc
        run = self.service.advance(self.key)
        self.assertNotIn('failure', errors(run['events'])[0])
        self.assertEqual(run['states']['draft']['status'], 'uncertain')
        self.assertNotIn('private-error-marker', str(self.service.peek(self.key)))
        self.assertEqual(self.invoke.call_count, 1)

    def test_only_the_closed_vocabulary_survives(self):
        import service_diagnostics
        exc = failure(False)
        exc.code = 'service_busy'
        exc.proof = service_diagnostics.failure_proof(exc.code, 'preflight', False, 'not_run', None)
        exc.proof.update(detail='private-error-marker', provider='private-error-marker', attempted=True)
        self.invoke.side_effect = exc
        run = self.service.advance(self.key)
        self.assertEqual(errors(run['events'])[0]['failure'], {
            'phase': 'preflight', 'audit': 'not_run', 'retry': 'wait',
            'family': 'service_busy', 'provider': 'codex', 'attempted': False})
        self.assertNotIn('private-error-marker', str(run))
        self.assertEqual(self.invoke.call_count, 1)

    def test_checker_rejects_modified_class_even_with_updated_outer_checksum(self):
        from pathlib import Path
        held = self.service.advance(self.key)
        errors(held['events'])[0]['failure']['httpClass'] = '4xx'
        path = Path(self.root) / (self.key + '.json')
        path.write_bytes(graph.encode(dict(held, checksum=graph.digest(held))))
        with self.assertRaisesRegex(ValueError, 'Invalid inference failure evidence'):
            self.service.peek(self.key)

    def test_local_authorization_failure_never_claims_a_provider_response(self):
        self.service.authorize = Mock(side_effect=failure(False))
        run = self.service.advance(self.key)
        self.invoke.assert_not_called()
        self.assertEqual(run['states']['draft']['status'], 'failed')
        self.assertNotIn('failure', errors(run['events'])[0])
        self.assertNotIn('private-error-marker', str(run))
