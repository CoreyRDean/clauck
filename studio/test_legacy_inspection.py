"""Check the standalone inspector with small, synthetic files only."""
import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock

import legacy
import privacy


class Inspection(unittest.TestCase):
    def test_exact_v1_recovery_and_exclusive_archive(self):
        raw = b'\xef\xbb\xbf---\r\nname: Note\r\ntags: local\r\n---\r\nHello'
        record = dict(format='legacy-inspection/1', disabled=True, name='Note',
                      original=base64.b64encode(raw).decode(), sha256=hashlib.sha256(raw).hexdigest(),
                      producers=[], consumers=[], triggers=[],
                      diagnostics=['No automatic conversion for tags'])
        self.assertEqual(legacy.restore(record), raw)
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / 'sample.md'
            path.write_bytes(raw)
            self.assertEqual(legacy.inspect_file(path), record)
            archive = Path(home) / 'copy.json'
            legacy.archive(record, archive)
            self.assertEqual(legacy.restore(json.loads(archive.read_text())), raw)
            self.assertEqual(archive.stat().st_mode & 0o077, 0)
            with self.assertRaises(FileExistsError):
                legacy.archive(record, archive)
            self.assertEqual(legacy.restore(json.loads(archive.read_text())), raw)
        for invalid in ({}, None, dict(record, sha256='changed'), dict(record, disabled=False)):
            with self.assertRaises(ValueError):
                legacy.restore(invalid)

    def test_reject_sensitive_default_before_archive_creation(self):
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / 'copy.json'
            raw = b'---\ninputs:\n - {name: PASSWORD, default: sample}\n---\nName'
            with self.assertRaises(privacy.Sensitive):
                legacy.archive(legacy.inspect_job(raw), path)
            self.assertFalse(path.exists())

    def test_bounded_read_and_retry(self):
        path = MagicMock()
        read = path.open.return_value.__enter__.return_value.read
        oversized = MagicMock()
        oversized.__len__.return_value = 512001
        read.side_effect = [oversized, b'---\n---\n\xff', b'---\n---\n\0', b'---\n---\nOK']
        for message in ('512,000', 'UTF-8', 'binary'):
            with self.assertRaisesRegex(ValueError, message):
                legacy.inspect_file(path)
            read.assert_called_with(512001)
        self.assertTrue(legacy.inspect_file(path)['disabled'])
