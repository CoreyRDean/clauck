"""Exercise the activity view with synthetic local request history."""
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import activity
import activity_meta
import activity_store
import bridge


def event(session='a', request=1, status='started', at='00:00:00'):
    return activity_meta.build('start', status, session * 32, '%032x' % request,
                               timestamp='2026-01-01T' + at + 'Z')


class ActivityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def record(self, *records):
        for row in records:
            self.assertTrue(activity_store.append(self.root, row))

    def test_cross_session_same_request_id_and_replays(self):
        start = event()
        done = dict(event(status='succeeded', at='00:00:01.100'), run_id='d' * 32)
        denied = event('b', status='denied', at='00:00:01')
        self.record(start, denied, done, start, done)
        before = activity_store.recent(self.root)
        self.assertEqual(activity.snapshot(self.root),
                         dict(events=[done, denied], partial=False, truncated=False))
        self.assertEqual(activity_store.recent(self.root), before)

    def test_orphan_age_and_late_completion(self):
        now = datetime(2026, 1, 1, 0, 15, tzinfo=timezone.utc)
        just_started = event(at='00:14:59')
        stale = event(request=2)
        future = event(request=3, at='00:15:01')
        with patch.object(activity, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = now
            self.record(stale, just_started, future)
            self.assertEqual(activity.snapshot(self.root)['events'],
                             [dict(future, status='unconfirmed'), just_started, stale])
            clock.now.return_value = now.replace(microsecond=1)
            self.assertEqual(activity.snapshot(self.root)['events'][-1], dict(stale, status='unconfirmed'))
            failed = event(request=3, status='failed', at='00:15:00')
            self.record(failed)
            self.assertEqual(activity.snapshot(self.root)['events'][0], failed)

    def test_conflicting_outcomes_do_not_claim_success(self):
        other = event('b', status='failed')
        self.record(event(status='succeeded'), other, event(status='failed'))
        self.assertEqual(activity.snapshot(self.root),
                         dict(events=[other], partial=True, truncated=False))

    def test_display_limit_after_grouping(self):
        for i in range(51):
            self.record(event(request=i), event(request=i, status='succeeded'))
        result = activity.snapshot(self.root)
        self.assertTrue(result['truncated'])
        self.assertEqual([int(row['request_id'], 16) for row in result['events']], list(range(50, 0, -1)))

    def test_unavailable_then_recovered(self):
        self.assertEqual(activity.snapshot(self.root), dict(events=[], partial=False, truncated=False))
        self.assertEqual(list(self.root.iterdir()), [])
        blocked = self.root / 'activity'
        blocked.touch()
        result = activity.snapshot(self.root)
        self.assertEqual(result['events'], [])
        self.assertTrue(result['partial'])
        self.assertTrue(result['error'])
        self.assertNotIn(str(self.root), str(result))
        blocked.unlink()
        row = event(status='succeeded')
        self.record(row)
        self.assertEqual(activity.snapshot(self.root), dict(events=[row], partial=False, truncated=False))

    def test_corruption_never_echoes_text(self):
        good = event(status='succeeded')
        self.record(good)
        with (self.root / 'activity' / 'current.jsonl').open('ab') as journal:
            journal.write(b'{"private":"synthetic"}\n{"interrupted"')
        self.assertEqual(activity.snapshot(self.root), dict(events=[good], partial=True, truncated=False))

    def test_real_bridge_sessions_share_only_the_same_workspace(self):
        for _ in range(2):
            session = bridge.Session(home=self.root, actor='mcp')
            try:
                session.call('graph-list', {})
            finally:
                session.close()
        rows = activity.snapshot(self.root)['events']
        self.assertEqual([e['status'] for e in rows], ['succeeded', 'succeeded'])
        self.assertNotEqual(rows[0]['session_id'], rows[1]['session_id'])
        self.assertEqual(activity.snapshot(self.root / 'other')['events'], [])

    def test_contradictory_run_links_are_suppressed(self):
        done = event(status='succeeded')
        self.record(dict(done, run_id='1' * 32), dict(done, run_id='2' * 32))
        self.assertEqual(activity.snapshot(self.root), dict(events=[], partial=True, truncated=False))
