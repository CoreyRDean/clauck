"""Check interrupted reference approval with real, disposable files."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ref_grants import Store


class ReferenceRecovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / 'notes.txt'
        self.source.write_bytes(b'green')
        self.home = self.root / 'home'
        self.store = Store(self.home)
        self.run = 'bc' * 16
        self.target = self.store.root / ('run-' + self.run + '.json')
        with patch('ref_grants.time.time', return_value=100000):
            self.token = self.store.prepare([str(self.source)])['token']
        with patch('ref_grants.os.rename', side_effect=OSError), self.assertRaises(ValueError):
            self.retry()
        self.assertFalse(self.target.exists())

    def retry(self, age=1):
        with patch('ref_grants.time.time', return_value=100000 + age):
            return Store(self.home).bind(self.token, self.run, ['S1/notes.txt'])

    def test_retry_rechecks_content_and_path(self):
        self.source.write_bytes(b'black')
        with self.assertRaises(ValueError):
            self.retry()
        self.assertFalse(self.target.exists())
        other = self.root / 'other.txt'
        other.write_bytes(b'green')
        self.source.unlink()
        self.source.symlink_to(other)
        with self.assertRaises(ValueError):
            self.retry()
        self.assertFalse(self.target.exists())
        self.source.unlink()
        self.source.write_bytes(b'green')
        receipt = self.retry(86399)
        self.assertEqual(self.store.open(self.run, receipt), {'S1/notes.txt': b'green'})
        self.source.unlink()
        self.assertEqual(self.retry(86400), receipt)
        with self.assertRaises(ValueError):
            self.store.open(self.run, receipt)

    def test_unpublished_review_retains_its_original_expiry(self):
        for age in (86400, -1):
            with self.subTest(age=age), self.assertRaises(ValueError):
                self.retry(age)
            self.assertFalse(self.target.exists())

    def test_expiry_removes_pending_grant(self):
        pending = self.store.root / ('draft-' + self.token + '.json')
        now = pending.stat().st_mtime + 86401
        with patch('ref_grants.time.time', return_value=now):
            new = self.store.prepare([str(self.source)])
            self.assertFalse(pending.exists())
            receipt = self.store.bind(new['token'], self.run, ['S1/notes.txt'])
        self.assertEqual(self.store.open(self.run, receipt), {'S1/notes.txt': b'green'})
