"""Exercise reference review and aggregate selection limits without a provider."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import ref_files
import ref_grants


RUN = 'ab' * 16


class SelectionLimit(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.store = ref_grants.Store(self.root / 'workspace')

    def test_combined_limit_before_reopen_and_after_restart(self):
        first = self.root / 'first.zip'
        with zipfile.ZipFile(first, 'w') as z:
            z.writestr('field.md', b'abc')
            z.writestr('extra.md', b'd')
        second = self.root / 'second.txt'
        second.write_bytes(b'ef')
        token = self.store.prepare([str(first), str(second)])['token']
        selection = ['S1/field.md', 'S2/second.txt']
        with patch('ref_archive.MAX_TOTAL', 5):
            with patch('ref_files.read') as one, patch('ref_files.read_many') as many:
                with self.assertRaisesRegex(ValueError, 'combined'):
                    self.store.bind(token, RUN, selection + ['S1/extra.md'])
                one.assert_not_called()
                many.assert_not_called()
            receipt = self.store.bind(token, RUN, selection)
        restarted = ref_grants.Store(self.root / 'workspace')
        with patch('ref_archive.MAX_TOTAL', 4), patch('ref_files.read') as one:
            with self.assertRaisesRegex(ValueError, 'combined'):
                restarted.open(RUN, receipt)
            one.assert_not_called()
        self.assertEqual(restarted.open(RUN, receipt), dict(zip(selection, [b'abc', b'ef'])))

    def test_rejected_file_has_review_reason_and_cannot_be_selected(self):
        good = self.root / 'notes.txt'
        good.write_bytes(b'allowed')
        for name, raw, reason in [('photo.png', b'image', 'Unsupported file type'),
                                  ('binary.txt', b'\xff', 'Invalid UTF-8'),
                                  ('draft.md', b'password = "synthetic only"', 'Possible credential')]:
            with self.subTest(name=name):
                bad = self.root / name
                bad.write_bytes(raw)
                with self.assertRaises(ValueError):
                    ref_files.snapshot(str(bad))
                review = self.store.prepare([str(bad), str(good)])
                rejected = review['sources'][0]
                self.assertEqual(rejected['entries'], [
                    dict(name=name, bytes=len(raw), reason=reason, sha256='')])
                self.assertEqual(rejected['sha256'], '')
                self.assertNotIn(str(self.root), json.dumps(review))
                self.assertNotIn('synthetic only', json.dumps(review))
                with self.assertRaises(ValueError):
                    self.store.bind(review['token'], RUN, ['S1/' + name])
                occurrence = '%032x' % len(raw)
                receipt = self.store.bind(review['token'], occurrence, ['S2/notes.txt'])
                self.assertEqual(self.store.open(occurrence, receipt), {'S2/notes.txt': b'allowed'})
