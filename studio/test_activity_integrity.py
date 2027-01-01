"""Check bounded request history without running Studio or a service."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import activity
import activity_meta
import activity_store


def row(second, status='succeeded', session='a', **fields):
    event = activity_meta.build('start', status, session * 32, 'c' * 32,
                                timestamp='2026-01-01T00:00:%02dZ' % second)
    return dict(event, **fields)


class ActivityIntegrity(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def record(self, *records):
        for record in records:
            self.assertTrue(activity_store.append(self.root, record))

    def test_sparse_replay_cannot_hide_two_different_targets(self):
        valid = row(5, session='b')
        self.record(row(1, run_id='1' * 32), row(2, run_id='2' * 32), row(3), valid)
        self.assertEqual(activity.snapshot(self.root),
                         dict(events=[valid], partial=True, truncated=False))

    def test_clock_reversal_cannot_erase_start_evidence(self):
        # A clock rollback puts one completion between two conflicting starts.
        self.record(row(3, 'started', pin='1' * 64), row(1, 'started', pin='2' * 64), row(2))
        self.assertEqual(activity.snapshot(self.root), dict(events=[], partial=True, truncated=False))

    def test_bounded_history_preserves_both_warnings_and_never_invents_links(self):
        start = row(4, 'started', pin='3' * 64)
        done = row(2)
        # The window contains 500 records but only one request.
        with patch.object(activity_store, 'read_history', return_value=([done, start] * 250, True)):
            self.assertEqual(activity.snapshot(self.root),
                             dict(events=[done], partial=True, truncated=True))
