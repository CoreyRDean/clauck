"""In-memory fixtures only. No run store, account, transport or adapter."""
from copy import deepcopy
import unittest

import engine
from examples import cycle, node
from recovery_preview import preview


PENDING = dict(version=1, id='a' * 32, status='pending', at=123)


def record(*, interrupted=False, refusal='prior_attempt', target='first'):
    graph = cycle('Private example', [
        node('text', 'Text', 'input', 0),
        node('first', 'Private name', 'agent', 1, out='object', prompt='Secret', fields=['name']),
        node('second', 'Second', 'agent', 2, out='object', prompt='Secret', fields=['name'])
    ], [('text', 'first'), ('text', 'second')])
    run = dict(graph=graph, events=[], inputs={'text': 'Do not disclose'})
    engine._event(run, 'created', at=123, occurrence='private')
    engine._event(run, 'started', 'text', at=123, attempt=1)
    engine._event(run, 'completed', 'text', at=123)
    engine._event(run, 'started', 'first', at=123, attempt=1)
    if interrupted:
        engine._event(run, 'interrupted', 'first', at=123, status='uncertain')
    else:
        engine._event(run, 'error', 'first', at=123, status='uncertain', attempt=1,
                      error='service_error', provenance=None)
    engine._event(run, 'retry', 'first', at=123, note='private', status='uncertain')
    attempt = 2 if target == 'first' else 1
    engine._event(run, 'started', target, at=123, attempt=attempt)
    engine._event(run, 'error', target, at=123, status='failed', attempt=attempt, error=refusal)
    return run


class Preview(unittest.TestCase):
    def test_redaction_and_legacy_shape(self):
        for interrupted in (False, True):
            for refusal in ('trial_stopped', 'prior_attempt'):
                run = record(interrupted=interrupted, refusal=refusal)
                before = deepcopy((run, PENDING))
                self.assertEqual(preview(run, PENDING), dict(candidate=True, reason='candidate',
                    disposition='unknown', holdBinding='unbound', attempts=2, revision=8,
                    uncertainFailures=1, guardRefusals=1))
                self.assertEqual((run, PENDING), before)

    def test_marker_does_not_identify_a_run(self):
        run = record()
        for at in (1, 123, 987654321):
            self.assertEqual(preview(run, dict(PENDING, at=at)), preview(run, PENDING))
        for marker in (None, {}, 'private', dict(PENDING, at=True), dict(PENDING, version=True),
                       dict(PENDING, status='checked'), dict(PENDING, id='private'),
                       dict(PENDING, run='private')):
            self.assertEqual(preview(run, marker), dict(preview(run, PENDING), holdBinding='unavailable'))

    def test_requires_same_chain(self):
        for run in (record(target='second'), record(refusal='account')):
            result = preview(run, PENDING)
            self.assertEqual((result['candidate'], result['disposition'], result['reason']),
                             (False, 'unknown', 'no_candidate'))
        for name in ('completed', 'waiting', 'assessed'):
            run = record()
            engine._event(run, name, 'first', at=123)
            self.assertFalse(preview(run)['candidate'])

    def test_counts_across_pauses(self):
        run = record()
        engine._event(run, 'pause', at=123, status='uncertain')
        engine._event(run, 'retry', 'first', at=123, status='uncertain')
        engine._event(run, 'started', 'first', at=123, attempt=3)
        engine._event(run, 'error', 'first', at=123, attempt=3, status='failed', error='trial_stopped')
        result = preview(run)
        self.assertEqual((result['attempts'], result['uncertainFailures'],
                          result['guardRefusals'], result['revision']), (3, 1, 2, 12))

    def test_rejects_malformed_and_changed_proof(self):
        run = record()
        failure = run['events'][4]
        failure['failure'] = engine._failure('service_error', True,
                                            dict(phase='turn', audit='failed', retry='review'))
        failure['failureDigest'] = engine._failure_digest('private', failure)
        self.assertTrue(preview(run)['candidate'])
        failure['failure']['audit'] = 'passed'
        invalid = [None, {}, dict(events=[]), run]
        for index, changes in [(0, dict(seq=True)), (3, dict(attempt=False)),
                               (4, dict(attempt=2)), (7, dict(seq=99)), (7, dict(node=[]))]:
            broken = record()
            broken['events'][index].update(changes)
            invalid.append(broken)
        for broken in invalid:
            self.assertEqual(preview(broken), dict(candidate=False, reason='invalid_record',
                disposition='unknown', revision=None, attempts=None, guardRefusals=None,
                uncertainFailures=None, holdBinding='unavailable'))
