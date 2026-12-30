"""In-memory synthetic evidence. No guard, adapter, workspace or user data."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import graph
import decision_contract as contract
from test_recovery_evidence import frozen, request


REVISION = 'a' * 64


def fixture():
    data = request(*frozen())
    review = data['descriptor']['reviewHash']
    digest = graph.digest(['unknown-decision-v1', review, REVISION, contract.LEGACY_EXPLANATION])
    return dict(data, original_revision=REVISION, current_revision=REVISION, intent_digest=digest)


class DecisionContract(unittest.TestCase):
    def test_only_inert_content_and_permanent_uncertainty(self):
        data = fixture()
        before = deepcopy(data)
        row = contract.content(**data)
        self.assertEqual(row, dict(version=1, intent='retire-as-unknown-no-replay',
            disposition='unknown', legacyBinding='unbound', legacyExplanation=contract.LEGACY_EXPLANATION,
            selectionHash=graph.digest(data['selection']), snapshotHash=graph.digest(data['run']),
            markerHash=graph.digest(data['marker']), savedRevision=REVISION,
            issuedAt=500, expiresAt=620, comparedAt=501,
            reviewHash=data['descriptor']['reviewHash'], intentDigest=data['intent_digest']))
        self.assertIn('does not identify a run or account', row['legacyExplanation'])
        self.assertEqual(data, before)
        self.assertEqual(row, contract.content(**data))
        data['challenge'].clear()
        data['descriptor'].clear()
        self.assertEqual(row, contract.content(**before))

    def test_revision_digest_only(self):
        for bad in (None, False, '', REVISION[:-1], REVISION.upper(), 'g'*64, REVISION+'\n',
                    {'binding': REVISION}, 'fictional-account'):
            self.assertIsNone(contract.content(**dict(fixture(), original_revision=bad,
                                                       current_revision=bad)))
        for change in (dict(current_revision='b'*64), dict(original_revision='b'*64),
                       dict(original_revision='b'*64, current_revision='b'*64),
                       dict(intent_digest=None), dict(intent_digest='f'*64)):
            self.assertIsNone(contract.content(**dict(fixture(), **change)))

    def test_no_stale_intent_on_new_valid_evidence(self):
        base = fixture()
        for change in ('run', 'marker', 'window', 'nonce'):
            run, marker = frozen()
            if change == 'run':
                run['events'][6]['note'] = 'new synthetic note'
            if change == 'marker':
                marker['id'] = '4'*32
            extra = {'window': dict(issuedAt=501), 'nonce': dict(nonceHash='6'*64)}
            fresh = request(run, marker, **extra.get(change, {}))
            self.assertTrue(contract.recovery_evidence.check(**fresh))
            self.assertIsNone(contract.content(**dict(base, **fresh)))

    def test_existing_evidence_check_is_mandatory(self):
        with patch.object(contract.recovery_evidence, 'check', return_value=False) as check:
            self.assertIsNone(contract.content(**fixture()))
            check.assert_called_once()
        for now in (499, 620, True):
            self.assertIsNone(contract.content(**dict(fixture(), now=now)))
        for change in (dict(intent='retry'), dict(grant=True), dict(credits=False)):
            data = fixture()
            data['descriptor'].update(change)
            self.assertIsNone(contract.content(**data))

    def test_match_cannot_substitute_for_unknown_evidence_or_acknowledgment(self):
        data = fixture()
        with patch.object(contract, 'LEGACY_EXPLANATION', 'Other wording'):
            self.assertIsNone(contract.content(**data))
        for missing in ('run', 'marker', 'selection', 'challenge', 'descriptor'):
            self.assertIsNone(contract.content(**dict(fixture(), **{missing: None})))
        run, marker = frozen()
        run['events'] = run['events'][:6]
        data = request(run, marker)
        data.update(original_revision=REVISION, current_revision=REVISION, intent_digest=graph.digest(
            ['unknown-decision-v1', data['descriptor']['reviewHash'], REVISION, contract.LEGACY_EXPLANATION]))
        self.assertIsNone(contract.content(**data))
