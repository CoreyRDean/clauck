"""Synthetic cases for the agent suggestion store. No dispatch or provider."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import graph
import proposals
import retention


class HandoffTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.store = proposals.Handoffs(self.home)
        self.args = dict(id='a'*32, node='parent/iteration:2/ask', token='b'*32,
                         command='revise', note='Please check the title.\n\tCafé')
        self.target = tuple(self.args[key] for key in ('id', 'node', 'token'))

    def submit(self, **fields):
        return self.store.submit('action', dict(self.args, **fields))

    def path(self, receipt):
        return self.store.folder / (receipt + '.json')

    def test_reopen_exact_advice_only(self):
        self.assertEqual(self.store.list(), dict(items=[], warnings=[]))
        self.assertEqual(self.store.matching(*self.target), [])
        self.assertEqual(list(self.home.iterdir()), [])
        for command in ['approve', 'respond', 'reject', 'revise']:
            submitted = self.submit(command=command)
            key = submitted['receipt']
            self.assertRegex(key, '^[a-f0-9]{64}$')
            self.assertEqual(submitted, dict(receipt=key, operation='action', status='pending'))
            detail = proposals.Handoffs(self.home).open(key)
            self.assertEqual(detail['arguments'], dict(self.args, command=command))
            self.assertEqual(self.path(key).stat().st_mode & 0o077, 0)
        self.assertEqual(list(self.home.iterdir()), [self.store.folder])
        self.assertEqual(self.store.folder.stat().st_mode & 0o077, 0)
        summary = self.store.list()
        self.assertEqual(summary['warnings'], [])
        self.assertEqual(len(summary['items']), 4)
        self.assertNotIn(self.args['note'], str(summary))
        self.assertNotIn(self.args['token'], str(summary))
        self.assertTrue(all('note' not in x and 'token' not in x for x in summary['items']))

    def test_match_is_bound_to_run_node_and_occurrence(self):
        first = self.submit()['receipt']
        self.submit(id='f'*32)
        self.submit(node='parent/iteration:1/ask')
        self.submit(token='f'*32)
        self.assertEqual(self.store.matching(*self.target),
                         [dict(command='revise', note=self.args['note'], receipt=first)])

    def test_reject_invalid_without_writing(self):
        for change in [dict(actor='operator'), dict(grants=[]), dict(answers={}),
                       dict(command='resume'), dict(command=['approve']), dict(id='A'*32),
                       dict(token='b'*31), dict(node='../ask'), dict(node='loop:0/ask'),
                       dict(node='x/'*8 + 'ask'), dict(note=123), dict(note=' \n\t'),
                       dict(note='x'*4001), dict(note='\rTest'), dict(note='Test\x80'),
                       dict(note='\x1b[0m'), dict(note='Test\ud800')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.submit(**change)
        with self.assertRaises(ValueError):
            self.store.submit('start', self.args)
        with self.assertRaises(ValueError):
            self.store.submit('action', {})
        for bad in [None, 'a'*63, 'a'*65, '../escape', 'a'*64+'\n']:
            with self.assertRaises(ValueError):
                self.store.open(bad)
        self.assertEqual(list(self.home.iterdir()), [])
        self.submit(note='🌱'*4000)

    def test_lost_acknowledgement_does_not_overwrite_or_duplicate(self):
        atomic = retention.atomic

        def lost(path, data):
            atomic(path, data)
            raise OSError('Response lost')

        with patch.object(retention, 'atomic', side_effect=lost), self.assertRaises(OSError):
            self.submit()
        with patch.object(retention, 'atomic', side_effect=AssertionError):
            receipt = self.submit()['receipt']
        self.assertEqual(self.store.list()['items'][0]['receipt'], receipt)

    def test_parallel_submissions_persist_once(self):
        with patch.object(retention, 'atomic', wraps=retention.atomic) as write:
            with ThreadPoolExecutor(4) as pool:
                replies = list(pool.map(lambda _: self.submit(), range(12)))
            write.assert_called_once()
        self.assertEqual(len({x['receipt'] for x in replies}), 1)

    def test_changed_record_cannot_replace_or_hide_another(self):
        good = self.submit()['receipt']
        bad = self.submit(note='Other suggestion')['receipt']
        path = self.path(bad)
        path.write_bytes(self.path(good).read_bytes())
        with self.assertRaises(ValueError):
            self.store.open(bad)
        with self.assertRaises(ValueError):
            self.submit(note='Other suggestion')
        self.assertEqual(path.read_bytes(), self.path(good).read_bytes())
        self.assertEqual(self.store.matching(*self.target)[0]['receipt'], good)
        self.assertEqual(len(self.store.list()['warnings']), 1)
        path.write_bytes(b'x' * 26001)
        with self.assertRaises(ValueError):
            self.store.open(bad)
        forged = dict(format=1, operation='action', arguments=dict(self.args, authorized=True))
        path.rename(self.path(graph.digest(forged)))
        self.path(graph.digest(forged)).write_bytes(graph.encode(forged))
        self.assertEqual(len(self.store.matching(*self.target)), 1)

    def test_symlinks_never_supply_suggestions(self):
        key = self.submit()['receipt']
        original = self.home / 'original'
        self.path(key).rename(original)
        self.path(key).symlink_to(original)
        self.assertEqual(self.store.matching(*self.target), [])
        with self.assertRaises((OSError, ValueError)):
            self.submit()
        backup = self.home / 'backup'
        self.store.folder.rename(backup)
        self.store.folder.symlink_to(backup)
        with self.assertRaises(ValueError):
            self.submit()
        with self.assertRaises(ValueError):
            self.store.matching(*self.target)

    def test_recent_scan_caps_content_reads(self):
        self.submit()
        for i in range(102):
            self.path('%064x' % i).write_bytes(b'{}')
        with patch.object(self.store, 'open', wraps=self.store.open) as read:
            self.assertIn('100', self.store.list()['warnings'][0])
            self.assertEqual(read.call_count, 100)


if __name__ == '__main__':
    unittest.main()
