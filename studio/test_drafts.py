"""Workflow drafts use a disposable Studio home and no provider."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import drafts
import examples
import graph
import privacy
import retention


class DraftTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        library = self.home / 'cycles'
        library.mkdir(mode=0o700)
        self.base = examples.cycle('Sample', [examples.node('data', 'Title', 'input', 0)], [])
        self.pin = graph.digest(self.base)
        self.source = library / (self.pin + '.json')
        retention.atomic(self.source, graph.encode(self.base))
        self.store = drafts.Drafts(self.home)
        self.changed = dict(self.base, name='  Ne\u0301w 🐈  ')
        self.intent = '\t  藍\r\n👩🏽‍💻  e\u0301 / é \n\n'

    def test_restart_preserves_exact_input_and_isolates_saved_revisions(self):
        saved = self.store.save(self.pin, '', self.changed, self.intent)
        script = ('import drafts,graph,sys; '
                  'sys.stdout.buffer.write(graph.encode(drafts.Drafts(sys.argv[1]).load(sys.argv[2])))')
        observed = subprocess.check_output([sys.executable, '-B', '-c', script, str(self.home), self.pin],
                                           cwd=Path(__file__).resolve().parent, env=dict(os.environ, HOME=str(self.home)))
        self.assertEqual(graph.loads(observed), saved)
        self.assertEqual(saved['intent'], self.intent)
        self.assertEqual(saved['graph'], self.changed)
        self.assertFalse(saved['stale'])
        self.assertEqual(self.source.read_bytes(), graph.encode(self.base))
        second = dict(self.base, version='1.0.1')
        pin = graph.digest(second)
        retention.atomic(self.source.parent / (pin + '.json'), graph.encode(second))
        self.assertIsNone(self.store.load(pin)['graph'])
        blank = dict(self.base, nodes=[])
        self.store.save('', '', blank, '   ')
        self.assertEqual(self.store.load('')['intent'], '   ')
        items = self.store.list()['items']
        self.assertEqual({x['pin'] for x in items}, {'', self.pin})
        self.assertTrue(all('intent' not in x and 'graph' not in x for x in items))

    def test_concurrent_windows_and_deleted_revision_cannot_overwrite(self):
        original = self.store.save(self.pin, '', self.base, 'first')
        barrier = threading.Barrier(2)

        def save(intent):
            store = drafts.Drafts(self.home)
            barrier.wait(timeout=5)
            try:
                return store.save(self.pin, original['version'], self.changed, intent)
            except drafts.Conflict:
                return None

        with ThreadPoolExecutor(2) as pool:
            winners = [v for v in pool.map(save, ('second', 'third')) if v]
        self.assertEqual(winners, [self.store.load(self.pin)])
        with self.assertRaises(drafts.Conflict):
            self.store.delete(self.pin, original['version'])
        deleted = self.store.delete(self.pin, winners[0]['version'])
        self.assertIsNone(deleted['graph'])
        self.assertTrue(deleted['version'])
        self.assertEqual(drafts.Drafts(self.home).load(self.pin), deleted)
        self.assertEqual(self.store.list()['items'], [])
        for old in ('', winners[0]['version']):
            with self.assertRaises(drafts.Conflict):
                self.store.save(self.pin, old, self.base, 'late arrival')
        replacement = self.store.save(self.pin, deleted['version'], self.base, 'first')
        self.assertNotEqual(original['version'], replacement['version'])

    def test_source_change_allows_recovery_and_explicit_discard_only(self):
        saved = self.store.save(self.pin, '', self.changed, self.intent)
        retention.atomic(self.source, graph.encode(self.changed))
        self.assertEqual(self.store.load(self.pin), dict(saved, stale=True))
        self.source.unlink()
        self.assertTrue(self.store.list()['items'][0]['stale'])
        with self.assertRaises(drafts.Conflict):
            self.store.save(self.pin, saved['version'], self.base, 'replace')
        self.assertEqual(self.store.load(self.pin)['intent'], self.intent)
        self.store.delete(self.pin, saved['version'])
        self.assertFalse(self.store.list()['items'])

    def test_invalid_or_failed_writes_leave_previous_draft_intact(self):
        saved = self.store.save('', '', self.base, self.intent)
        for pin, value, intent in [('../cycles', self.base, 'x'), ('', self.base, 'a'*graph.LIMIT),
                                   ('', dict(self.base, grant=True), ''), ('', self.base, None),
                                   ('', dict(self.base, name='x'*graph.LIMIT), '')]:
            with self.assertRaises(ValueError):
                self.store.save(pin, saved['version'], value, intent)
        with self.assertRaises(privacy.Sensitive):
            self.store.save('', saved['version'], self.base, 'password' + '=example')
        with patch.object(retention.os, 'replace', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                self.store.save('', saved['version'], self.changed, 'lost')
        self.assertEqual(self.store.load(''), saved)

    def test_lost_response_and_wrong_slot_version(self):
        text = '\x00' * 6000
        self.store.save('', '', self.base, text)
        with self.assertRaises(drafts.Conflict):
            self.store.save('', '', self.base, text)
        latest = self.store.load('')
        self.assertEqual(latest['intent'], text)
        with self.assertRaises(drafts.Conflict):
            self.store.save(self.pin, latest['version'], self.base, text)
        self.assertIsNone(self.store.load(self.pin)['graph'])
        self.store.delete('', latest['version'])
        path, = (self.home / 'builder-drafts').glob('*.json')
        self.assertLess(path.stat().st_size, 300)
        self.assertNotIn(b'Sample', path.read_bytes())

    def test_oversized_and_linked_storage_fail_closed(self):
        saved = self.store.save(self.pin, '', self.base, 'safe')
        folder = self.home / 'builder-drafts'
        path, = folder.glob('*.json')
        retention.atomic(path, b' ' * 2_100_000)
        with self.assertRaises(ValueError):
            self.store.delete(self.pin, saved['version'])
        self.assertEqual(path.stat().st_size, 2_100_000)
        folder.rename(self.home / 'old')
        folder.symlink_to(self.source.parent)
        with self.assertRaises(ValueError):
            self.store.save('', '', self.base, 'rejected')
        self.assertEqual(list(self.source.parent.iterdir()), [self.source])

    def test_private_files_and_damaged_record_isolation(self):
        self.store.save('', '', self.base, 'local')
        folder = self.home / 'builder-drafts'
        path, = folder.glob('*.json')
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.store.save(self.pin, '', self.base, 'other')
        retention.atomic(path, path.read_bytes().replace(b'local', b'wrong'))
        with self.assertRaises(ValueError):
            self.store.load('')
        self.assertTrue(self.store.list()['warnings'])
        self.assertEqual([item['pin'] for item in self.store.list()['items']], [self.pin])
        path.unlink()
        path.symlink_to(self.source)
        with self.assertRaises((OSError, ValueError)):
            self.store.save('', '', self.changed, 'test')
        self.assertEqual(self.source.read_bytes(), graph.encode(self.base))


if __name__ == '__main__':
    unittest.main()
