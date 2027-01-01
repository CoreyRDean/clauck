"""Private ledger tests. All effects are synthetic inference or local file writes."""
from pathlib import Path
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import delivery
import engine
import packet
from examples import cycle, node


def fixture():
    return cycle('One label', [node('note','Note','input',0),
                 node('label','Label','agent',1,out='object',prompt='Describe',fields=['text'])],
                 [('note','label')])


def content():
    return packet.bundle({'name': 'A desk copy'})[1]


class Retention(unittest.TestCase):
    rid, key = 'a'*32, 'b'*32

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.calls = []
        self.runs = engine.Engine(self.root/'runs', self.simulate)
        self.out = delivery.Delivery(self.root/'copies')
        self.job = (fixture(), dict(note='Sample'), ['inference'], self.rid)
        self.request = (self.key, self.rid, content(), ['local'])

    def simulate(self, *args, **kwargs):
        self.calls.append(1)
        return dict(text='Test'), dict(simulated=True)

    def test_missing_run_does_not_recreate_request(self):
        self.runs.create_once(*self.job)
        self.runs.advance(self.rid)
        self.runs._path(self.rid).unlink()
        with self.assertRaises(ValueError):
            self.runs.create_once(*self.job)
        self.assertEqual(self.calls, [1])

    def test_missing_delivery_directory_does_not_authorize_another_write(self):
        self.out.intent(*self.request)
        self.out.deliver(self.key, 'local', self.rid, content(), True)
        folder, receipt = self.out.paths(self.key)
        folder.rename(self.root/'removed')
        with self.assertRaises(ValueError):
            self.out.intent(*self.request)
        self.assertFalse(folder.exists())

    def test_valid_earlier_run_cannot_be_advanced_or_reopened(self):
        self.runs.create_once(*self.job)
        path = self.runs._path(self.rid)
        original = path.read_bytes()
        self.runs.advance(self.rid)
        path.write_bytes(original)
        with self.assertRaises(ValueError):
            self.runs.advance(self.rid)
        with self.assertRaises(ValueError):
            self.runs.create_once(*self.job)
        self.assertEqual(self.calls, [1])

    def test_restoring_intent_does_not_reverse_revocation(self):
        self.out.intent(*self.request)
        folder, path = self.out.paths(self.key)
        original = path.read_bytes()
        self.out.cancel(self.key, 'local')
        path.write_bytes(original)
        with self.assertRaises(ValueError):
            self.out.deliver(self.key, 'local', self.rid, content(), True)
        self.assertFalse((folder/'local.zip').exists())

    def test_historical_creation_without_occurrence_is_inspectable(self):
        import graph
        self.runs.create_once(*self.job)
        path = self.runs._path(self.rid)
        snapshot = self.runs.read(self.rid)
        snapshot.pop('protocol')
        for key in ('request','step','occurrence','protocol'):
            snapshot['events'][0].pop(key)
        path.with_suffix('.head').unlink()
        path.with_suffix('.lock').write_bytes(b'')
        engine._save(path, snapshot)
        original = path.read_bytes()
        held = self.runs.read(self.rid)
        self.assertEqual(held['needsBaseline'], graph.digest(snapshot))
        with self.assertRaises(ValueError):
            self.runs.advance(self.rid)
        self.assertEqual(path.read_bytes(),original)
        with self.assertRaises(ValueError):
            self.runs.create_once(*self.job)
        self.runs.baseline(self.rid,held['needsBaseline'],True)
        self.assertFalse(self.calls)
        self.assertEqual(path.read_bytes(),original)
        self.assertEqual(self.runs.read(self.rid),snapshot)

    def test_modern_missing_request_cannot_look_like_a_legacy_journal(self):
        self.runs.create_once(*self.job)
        path = self.runs._path(self.rid)
        snapshot = self.runs.read(self.rid)
        snapshot['events'][0].pop('request')
        engine._save(path, snapshot)
        with self.assertRaises(ValueError):
            self.runs.read(self.rid)

    def test_partial_head_and_missing_mark_are_holds(self):
        self.runs.create_once(*self.job)
        path = self.runs._path(self.rid)
        head, lock = path.with_suffix('.head'), path.with_suffix('.lock')
        disk = head.read_bytes()
        for fragment in (disk[:31], disk[:-1], disk + b'!', disk[::-1]):
            head.write_bytes(fragment)
            with self.assertRaises(ValueError):
                self.runs.advance(self.rid)
        head.unlink()
        with self.assertRaises(ValueError):
            self.runs.read(self.rid)
        head.write_bytes(disk)
        lock.unlink()
        with self.assertRaises(ValueError):
            self.runs.advance(self.rid)
        self.assertEqual(self.calls, [])

    def test_old_store_needs_explicit_reconciliation_before_mutation(self):
        self.runs.create_once(*self.job)
        path = self.runs._path(self.rid)
        path.with_suffix('.head').unlink()
        path.with_suffix('.lock').write_bytes(b'')
        old = self.runs.read(self.rid)
        self.assertEqual(old['status'], 'ready')
        self.assertFalse(path.with_suffix('.head').exists())
        with self.assertRaises(ValueError):
            self.runs.advance(self.rid)
        with self.assertRaises(ValueError):
            self.runs.action(self.rid, 'pause')
        for confirmed, pin in ((False,old['needsBaseline']), (1,old['needsBaseline']), (True,'old')):
            with self.assertRaises(ValueError):
                self.runs.baseline(self.rid, pin, confirmed)
        self.runs.baseline(self.rid, old['needsBaseline'], True)
        with self.assertRaises(ValueError):
            self.runs.baseline(self.rid, old['needsBaseline'], True)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.runs.advance(self.rid)['status'], 'completed')
        self.assertTrue(path.with_suffix('.head').exists())
        self.assertEqual(self.calls, [1])

    def test_crash_at_replace_reconciles_only_adjacent_versions(self):
        self.runs.create_once(*self.job)
        path = self.runs._path(self.rid)
        original = path.read_bytes()
        with patch.object(engine, '_save', side_effect=OSError()), self.assertRaises(OSError):
            self.runs.action(self.rid, 'pause')
        self.assertEqual(self.runs.read(self.rid)['status'], 'ready')
        save = engine._save
        def stop_after_replace(p, r):
            save(p, r)
            raise SystemExit()
        with patch.object(engine, '_save', side_effect=stop_after_replace), self.assertRaises(SystemExit):
            self.runs.action(self.rid, 'pause')
        self.assertEqual(self.runs.read(self.rid)['status'], 'paused')
        path.write_bytes(original)
        with self.assertRaises(ValueError):
            self.runs.advance(self.rid)
        self.assertFalse(self.calls)

    def _requests(self):
        yield (lambda: self.runs.create_once(*self.job), self.runs._path(self.rid),
               self.runs._path(self.rid).with_suffix('.lock'))
        yield (lambda: self.out.intent(*self.request), self.out.paths(self.key)[1],
               self.out.root/(self.key + '.lock'))

    def test_unmarked_keyed_duplicates_require_reconciliation(self):
        for create, path, lock in self._requests():
            create()
            original = path.read_bytes()
            head = lock.with_suffix('.head')
            head.unlink()
            lock.write_bytes(b'')
            with patch.object(engine, '_save') as save, self.assertRaises(ValueError):
                create()
            save.assert_not_called()
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(lock.read_bytes(), b'')
            self.assertFalse(head.exists())
        self.assertEqual(self.calls, [])
        self.assertFalse((self.out.paths(self.key)[0]/'local.zip').exists())

    def test_initial_head_failure_prevents_recreation(self):
        for create, path, lock in self._requests():
            with patch('retention._write', side_effect=OSError), self.assertRaises(OSError):
                create()
            marker = lock.read_bytes()
            self.assertEqual(len(marker), 32)
            with self.assertRaises(ValueError):
                create()
            self.assertEqual(lock.read_bytes(), marker)
            self.assertFalse(lock.with_suffix('.head').exists())
            self.assertFalse(path.exists())
        # Even after losing the incomplete delivery folder, the retained stamp
        # must prevent a fresh request with the same occurrence.
        folder, _ = self.out.paths(self.key)
        folder.rmdir()
        with self.assertRaises(ValueError):
            self.out.intent(*self.request)
        self.assertFalse(folder.exists())
        self.assertEqual(self.calls, [])

    def test_delivery_reconciles_one_side_of_interrupted_receipt_replace(self):
        save = engine._save
        for index, (status, replaced) in enumerate((
                ('cancelled', False), ('cancelled', True),
                ('attempted', False), ('attempted', True))):
            with self.subTest(status=status, replaced=replaced):
                key = str(index)*32
                self.out.intent(key, *self.request[1:])
                folder, path = self.out.paths(key)
                backup = self.root/(key + '.alternate')
                backup.write_bytes(path.read_bytes())

                def interrupt(p, receipt):
                    # Capture both valid receipts. Only one can survive recovery.
                    save(p if replaced else backup, receipt)
                    raise SystemExit()

                with patch.object(engine, '_save', side_effect=interrupt), \
                        patch.object(self.out, '_write') as write, self.assertRaises(SystemExit):
                    if status == 'cancelled':
                        self.out.cancel(key, 'local')
                    else:
                        self.out.deliver(key, 'local', self.rid, content(), True)
                write.assert_not_called()
                self.assertFalse((folder/'local.zip').exists())
                restored = delivery.Delivery(self.out.root)
                self.assertEqual(restored.inspect(key)['copies']['local'],
                                 status if replaced else 'intended')
                path.write_bytes(backup.read_bytes())
                with self.assertRaises(ValueError):
                    restored.inspect(key)
                with self.assertRaises(ValueError):
                    restored.deliver(key, 'local', self.rid, content(), True)
                self.assertFalse((folder/'local.zip').exists())

    def test_kill_before_and_after_local_write_never_dispatches_twice(self):
        for when, status in (('before','uncertain'), ('after','verified')):
            key = when[0] * 32
            self.out.intent(key, *self.request[1:])
            result = subprocess.run([sys.executable, '-B', __file__, '--interrupt',
                                     str(self.out.root), when])
            self.assertEqual(result.returncode, -signal.SIGKILL)
            restarted = delivery.Delivery(self.out.root)
            self.assertEqual(restarted.inspect(key)['copies']['local'], 'attempted')
            with self.assertRaises(ValueError):
                restarted.deliver(key, 'local', self.rid, content(), True)
            seen = restarted.reconcile(key, 'local')
            self.assertEqual(status, seen['copies']['local'])
            self.assertEqual(1, sum(e['status']=='attempted' for e in seen['events']))


if __name__ == '__main__' and sys.argv[1:2] == ['--interrupt']:
    path, when = sys.argv[2:]
    out = delivery.Delivery(path)
    def stop(dest, raw):
        if when == 'after':
            delivery.Delivery._write(dest, raw)
        os.kill(os.getpid(), signal.SIGKILL)
    with patch.object(out, '_write', side_effect=stop):
        out.deliver(when[0]*32, 'local', 'a'*32, content(), True)
