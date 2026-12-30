"""Synthetic in-memory review fixtures only."""
import unittest
from copy import deepcopy

import call_limit
import engine
import graph
from examples import cycle, node
from recovery_evidence import check


INTENT = 'retire-as-unknown-no-replay'


def frozen():
    g = cycle('Garden', [node('text', 'Text', 'input', 0),
                         node('herb', 'Herb', 'agent', 1, out='object', prompt='Name', fields=['name'])],
              [('text', 'herb')])
    run = dict(id='1' * 32, graph=g, digest=graph.digest(g), protocol=3,
               inputs={'text': 'leaf'}, grants=['inference'], events=[], status='failed')
    def add(name, key='', **data):
        engine._event(run, name, key, at=53, **data)
    add('created', protocol=3, digest=run['digest'], occurrence=run['id'], step=False,
        request=call_limit.request(g, run['inputs'], run['grants'], False))
    add('started', 'text', attempt=1, versions={})
    version = graph.digest([run['id'], 'text', 1, {}, 'leaf'])
    add('completed', 'text', version=version)
    versions = dict(text=version)
    add('started', 'herb', attempt=1, versions=versions)
    add('error', 'herb', status='uncertain', error='service_error', attempt=1, provenance=None)
    add('settled', status='uncertain')
    add('retry', 'herb', actor='local operator', graph=run['digest'], note='Earlier review', status='ready')
    add('started', 'herb', attempt=2, versions=versions)
    add('error', 'herb', status='failed', error='prior_attempt', attempt=2, provenance=None)
    add('settled', status='failed')
    run['states'] = dict(text=dict(status='completed', attempts=1, versions={}, output='leaf',
                                   version=version, retries=0, revisions=0),
                         herb=dict(status='failed', attempts=2, versions=versions, retries=1,
                                   revisions=0, error='prior_attempt'))
    return run, dict(version=1, at=420, id='3' * 32, status='pending')


def request(run, marker, **changes):
    challenge = dict(nonceHash='5' * 64, issuedAt=500, expiresAt=620,
                     snapshotHash=graph.digest(run), markerHash=graph.digest(marker))
    challenge.update(changes)
    request = dict(intent=INTENT, snapshotHash=challenge['snapshotHash'], markerHash=challenge['markerHash'],
                   reviewHash=graph.digest(['recovery-review-v1', INTENT, run['id'], challenge]))
    return dict(run=run, marker=marker, selection=run['id'], descriptor=request, challenge=challenge, now=501)


class Evidence(unittest.TestCase):
    def test_matching_frozen_pair_no_mutations_or_consumption(self):
        data = request(*frozen())
        original = deepcopy(data)
        for now in (500, 501, 619):
            self.assertIs(check(**dict(data, now=now)), True)
        self.assertEqual(data, original)

    def test_freshness_from_host_only(self):
        data = request(*frozen())
        for now in (499, 620, 999, None, True, 501.0):
            self.assertFalse(check(**dict(data, now=now)))
        for edit in (dict(issuedAt=False), dict(expiresAt=621), dict(nonceHash='a'),
                     dict(expiresAt=500), dict(issuedAt=500.0), dict(expiresAt=620.0)):
            self.assertFalse(check(**request(*frozen(), **edit)))
        rotated = request(*frozen(), nonceHash='b' * 64, issuedAt=501)
        self.assertFalse(check(**dict(rotated, descriptor=data['descriptor'])))

    def test_strict_descriptor_no_other_privileges(self):
        data = request(*frozen())
        desc = data['descriptor']
        for key in desc:
            missing = desc.copy()
            del missing[key]
            self.assertFalse(check(**dict(data, descriptor=missing)))
            self.assertFalse(check(**dict(data, descriptor=dict(desc, **{key: '0' * 64}))))
        for change in (dict(intent='confirmed'), dict(intent='retry'), dict(replay=False),
                       dict(credits=True), dict(now=501), dict(session='grant')):
            self.assertFalse(check(**dict(data, descriptor=dict(desc, **change))))

    def test_substitution(self):
        data = request(*frozen())
        self.assertFalse(check(**dict(data, selection='f' * 32)))
        self.assertFalse(check(**dict(data, marker=dict(data['marker'], id='e' * 32))))
        data['run']['events'][6]['note'] = 'Another review'
        self.assertFalse(check(**data))
        rebuilt = request(data['run'], data['marker'])
        self.assertFalse(check(**dict(rebuilt, challenge=data['challenge'])))

    def test_invalid_marker_even_if_hash_matches(self):
        run, marker = frozen()
        for bad in (None, {}, dict(marker, status='checked'), dict(marker, version=True),
                    dict(marker, at=0), dict(marker, id='bad'), dict(marker, linked=True)):
            self.assertFalse(check(**request(run, bad)))

    def test_invalid_compound_even_if_hash_matches(self):
        for edit in (dict(needsBaseline='pending'), dict(needsRecovery='pending'),
                     dict(status='running'), dict(digest='c' * 64), dict(states={}), dict(events=[])):
            run, marker = frozen()
            self.assertFalse(check(**request(dict(run, **edit), marker)))
        for index, edit in ((0, dict(occurrence='2' * 32)), (4, dict(status='failed')), (4, dict(time=True)),
                            (6, dict(actor='other')), (6, dict(note='')), (6, dict(event='resume')),
                            (7, dict(versions={})), (8, dict(node='text')), (8, dict(error='account')),
                            (8, dict(attempt=True)), (8, dict(provenance={'attempted': True}))):
            run, marker = frozen()
            run['events'][index].update(edit)
            self.assertFalse(check(**request(run, marker)))
        run, marker = frozen()
        run['events'] = run['events'][:6]
        self.assertFalse(check(**request(run, marker)))
        for edit in (dict(error='trial_stopped'), dict(attempts=3), dict(retries=False), dict(retries=2), dict(token='bad')):
            run, marker = frozen()
            run['states']['herb'].update(edit)
            self.assertFalse(check(**request(run, marker)))

    def test_legacy_interruption_without_number(self):
        run, marker = frozen()
        run['events'][4] = dict(event='interrupted', node='herb', status='uncertain', seq=5, time=53)
        self.assertTrue(check(**request(run, marker)))
