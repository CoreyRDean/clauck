"""Only synthetic v1 fixtures in disposable guard directories."""
import hashlib
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

import decision_contract
import engine
import graph
import retention
import trial_state as guard
import unknown_store as store
from test_recovery_evidence import frozen, request


class UnknownStore(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        mount = patch.object(guard, 'STORE', Path(tmp.name))
        mount.start()
        self.addCleanup(mount.stop)
        self.lock = guard.STORE / 'guarded-turn.lock'
        self.head = self.lock.with_suffix('.head')
        self.marker = self.lock.with_suffix('.json')
        self.archive = guard.STORE / store._RECORD
        self.run, self.prior = frozen()
        self.lock.touch(mode=0o600, exist_ok=False)
        retention.commit(self.lock, guard.BINDING, graph.digest(self.prior),
                         lambda: retention.atomic(self.marker, graph.encode(self.prior)), new=True)
        data = request(self.run, self.prior)
        revision = 'b' * 64
        intent = graph.digest(['unknown-decision-v1', data['descriptor']['reviewHash'],
                               revision, decision_contract.LEGACY_EXPLANATION])
        self.decision = decision_contract.content(**data, original_revision=revision,
                                                    current_revision=revision, intent_digest=intent)
        self.decision.update(confirmedLocally=True, savedAtNs=(self.prior['at'] - 1) * 10**9,
                             runHeadHash='c'*64, choiceHash='d'*64,
                             markerHeadHash=hashlib.sha256(self.head.read_bytes()).hexdigest())

    def snapshot(self):
        return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                for p in guard.STORE.iterdir()}

    def write(self):
        with guard.inspect_locked(exclusive=True) as pending:
            return store.write_held(pending, self.decision)

    def read(self):
        with guard.inspect_locked() as held:
            return store.check_held(held)

    def test_round_trip_is_still_held(self):
        original = self.marker.read_bytes(), self.head.read_bytes()
        self.assertEqual(len(original[1]), 96)
        held = self.write()
        before = self.snapshot()
        row = graph.loads(self.archive.read_bytes())
        self.assertEqual(stat.S_IMODE(self.archive.stat().st_mode), 0o600)
        self.assertEqual(original, (bytes.fromhex(row['originalMarkerHex']),
                                    bytes.fromhex(row['originalHeadHex'])))
        self.assertEqual(held, dict(self.prior, version=2, status='quarantined_unknown',
                                    sourceDigest=graph.digest(self.prior), decisionDigest=graph.digest(row)))
        self.assertEqual(self.read(), self.decision)
        self.read().clear()
        self.assertEqual(self.read(), self.decision)
        self.assertTrue(guard.automatic_inference_blocked())
        with self.assertRaises(guard.StateError):
            self.write()
        for method, args in [('begin', ()), ('finish', ()), ('cancel_unsent', ()),
                             ('acknowledge', (held,)), ('acknowledge', (self.prior,))]:
            with self.assertRaises(guard.StateError), guard.locked() as ledger:
                getattr(ledger, method)(*args)
        with self.assertRaises(ValueError):
            engine._require_replay_safe(self.run, keys={'herb'})
        self.assertEqual(before, self.snapshot())

    def test_wrong_inputs_no_writes(self):
        before = self.snapshot()
        with guard.inspect_locked(exclusive=True) as pending:
            for bad in (None, dict(pending, at=True), dict(pending, version=True), dict(pending, id='0'*32)):
                with self.assertRaises(guard.StateError):
                    store.write_held(bad, self.decision)
            for key in self.decision:
                bad = self.decision.copy()
                del bad[key]
                with self.assertRaises(guard.StateError):
                    store.write_held(pending, bad)
            for changes in (dict(version=True), dict(confirmedLocally=1), dict(confirmedLocally=False),
                            dict(savedAtNs=0), dict(savedAtNs=True), dict(savedAtNs=pending['at'] * 10**9),
                            dict(issuedAt=False), dict(comparedAt=620), dict(expiresAt=621),
                            dict(runHeadHash='bad'), dict(choiceHash='unknown'), dict(markerHeadHash='0'*64),
                            dict(markerHash='0'*64), dict(savedRevision='0'*64), dict(reviewHash='0'*64),
                            dict(legacyExplanation='different'), dict(intent='retry'), dict(payload='private')):
                with self.subTest(fields=list(changes)), self.assertRaises(guard.StateError):
                    store.write_held(pending, dict(self.decision, **changes))
        self.assertEqual(self.snapshot(), before)

    def test_preexisting_file_and_link(self):
        for link in (False, True):
            if link:
                self.archive.symlink_to(self.marker)
            else:
                self.archive.write_bytes(b'preexisting')
            before = self.snapshot()
            with self.assertRaises(guard.StateError):
                self.write()
            self.assertEqual(before, self.snapshot())
            self.archive.unlink()

    def test_reject_changed_held_pair(self):
        held = self.write()
        with guard.inspect_locked(), self.assertRaises(guard.StateError):
            store.check_held(dict(held, decisionDigest='0'*64))
        raw = self.archive.read_bytes()
        row = graph.loads(raw)
        for data in (raw[:-1], raw+b' ', graph.encode(dict(row, originalHeadHex='0'*192)),
                     graph.encode(dict(row, originalMarkerHex='ab')),
                     graph.encode(dict(row, decision=dict(self.decision, choiceHash='0'*64)))):
            self.archive.write_bytes(data)
            with self.assertRaises(guard.StateError):
                self.read()
        self.archive.write_bytes(raw)
        self.archive.chmod(0o640)
        with self.assertRaises(guard.StateError):
            self.read()
        self.archive.chmod(0o600)
        os.link(self.archive, guard.STORE / 'alias')
        with self.assertRaises(guard.StateError):
            self.read()
        self.archive.unlink()
        with self.assertRaises(guard.StateError):
            self.read()
        self.assertTrue(guard.automatic_inference_blocked())

    def interrupt(self, stage):
        atomic = retention.atomic
        append = store._append
        writes = []

        def interrupted(path, raw):
            atomic(path, raw)
            writes.append(path)
            if stage == ('prepare', 'replace', 'final')[len(writes)-1]:
                raise OSError('cut')

        def partial(raw):
            if stage == 'short':
                self.archive.write_bytes(raw[:8])
                raise OSError('short')
            append(raw)
            if stage == 'archive':
                raise OSError('cut')

        with patch.object(retention, 'atomic', interrupted), patch.object(store, '_append', partial):
            with self.assertRaisesRegex(guard.StateError, '^trial_storage$'):
                self.write()
        before = self.snapshot()
        if stage == 'final':
            self.assertEqual(self.read(), self.decision)
            self.assertTrue(guard.automatic_inference_blocked())
        else:
            for action in (self.read, self.write, guard.automatic_inference_blocked):
                with self.assertRaisesRegex(guard.StateError, '^trial_storage$'):
                    action()
            with self.assertRaises(guard.StateError), guard.locked():
                self.fail('Writer opened an unfinished transition')
        self.assertEqual(self.snapshot(), before)

    def test_interrupted_prepared_head(self):
        self.interrupt('prepare')

    def test_short_evidence_file(self):
        self.interrupt('short')

    def test_interrupted_after_evidence(self):
        self.interrupt('archive')

    def test_interrupted_after_marker(self):
        self.interrupt('replace')

    def test_interrupted_after_final_head(self):
        self.interrupt('final')

    def test_surviving_unknown_evidence_rejects_partial_rollback(self):
        # A restore may combine an older, internally consistent ledger with
        # newer evidence. No reader may authorize work or repair that mixture.
        self.write()
        self.assertEqual(self.read(), self.decision)
        artifacts = [(store._RECORD, self.archive.read_bytes()),
                     ('unknown-example.reserved', b'partial'),
                     ('unknown-example.done', b'partial')]
        ready = dict(version=1, id='', at=0, status='ready')
        for name, raw in artifacts:
            for prior in (self.prior, ready, None):
                with self.subTest(evidence=name, prior=prior and prior['status']), \
                     tempfile.TemporaryDirectory() as folder, patch.object(guard, 'STORE', Path(folder)):
                    lock = guard.STORE / 'guarded-turn.lock'
                    if prior is not None:
                        lock.touch(mode=0o600)
                        retention.commit(lock, guard.BINDING, graph.digest(prior),
                                         lambda: retention.atomic(lock.with_suffix('.json'),
                                                                  graph.encode(prior)), new=True)
                    retention.atomic(guard.STORE / name, raw)
                    before = self.snapshot()
                    for inspect in (guard.inspect_pending, guard.automatic_inference_blocked):
                        with self.assertRaisesRegex(guard.StateError, '^trial_storage$'):
                            inspect()
                    with self.assertRaisesRegex(guard.StateError, '^trial_storage$'), guard.locked():
                        self.fail('Ordinary ledger access after a partial restore')
                    self.assertEqual(before, self.snapshot())
