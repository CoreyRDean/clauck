"""Exercise interrupted activity reads and recovery with private synthetic files."""
import fcntl
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import activity
import activity_meta
import activity_store as store
import graph


def record(status):
    return activity_meta.build('graph-list', status, '0' * 32, '1' * 32,
                               timestamp='2026-01-01T00:00:00Z')


class ReadRecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.started = record('started')
        self.failed = record('failed')
        for event in (self.started, self.failed):
            self.assertTrue(store.append(self.root, event))
        self.current = self.root / 'activity' / 'current.jsonl'

    def test_short_read_at_record_boundary_keeps_newest_outcome(self):
        boundary = len(graph.encode(self.started)) + 1
        pread = os.pread
        with patch.object(os, 'pread', lambda fd, n, offset: pread(fd, min(n, boundary), offset)):
            self.assertEqual(activity.snapshot(self.root),
                             dict(events=[self.failed], partial=False, truncated=False))

    def test_unexpected_eof_reports_unavailable_then_recovers(self):
        with patch.object(os, 'pread', return_value=b''):
            result = activity.snapshot(self.root)
            self.assertTrue(result['partial'])
            self.assertIn('error', result)
            self.assertEqual(result['events'], [])
        self.assertEqual(store.read_history(self.root), ([self.failed, self.started], False))

    def test_interrupted_tail_check_preserves_original_bytes(self):
        before = self.current.read_bytes()
        with patch.object(os, 'pread', return_value=b''):
            with self.assertRaises(OSError):
                store.append(self.root, record('failed'))
        self.assertEqual(self.current.read_bytes(), before)
        self.assertTrue(store.append(self.root, self.failed))
        self.assertEqual(store.read_history(self.root), ([self.failed, self.failed, self.started], False))

    def test_rotation_failure_and_interrupted_record(self):
        size = self.current.stat().st_size
        with patch.object(store, '_SEGMENT', size):
            with patch.object(os, 'write', side_effect=OSError('interrupted')):
                with self.assertRaises(OSError):
                    store.append(self.root, self.started)
            self.assertEqual(store.read_history(self.root), ([self.failed, self.started], False))
            self.current.write_bytes(graph.encode(self.started)[:-5])
            self.assertTrue(store.append(self.root, self.failed))
            self.assertEqual(store.read_history(self.root), ([self.failed, self.failed, self.started], True))

    def test_stalled_writer_times_out_then_recovers(self):
        before = self.current.read_bytes()
        flock = fcntl.flock

        def checked_lock(fd, flags):
            self.assertTrue(flags & fcntl.LOCK_NB, 'A blocking lock can stall Studio indefinitely.')
            return flock(fd, flags)

        with store._locked(self.root, write=True), patch.object(store, '_LOCK_TIMEOUT', 0.01), \
                patch.object(fcntl, 'flock', checked_lock):
            result = activity.snapshot(self.root)
            self.assertTrue(result['partial'])
            self.assertIn('error', result)
            with self.assertRaises(TimeoutError):
                store.append(self.root, self.started)
        self.assertEqual(self.current.read_bytes(), before)
        self.assertEqual(activity.snapshot(self.root)['events'], [self.failed])
        self.assertTrue(store.append(self.root, self.started))
