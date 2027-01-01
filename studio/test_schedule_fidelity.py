"""Check Studio calendar and observer behavior with synthetic inputs."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import clock_rules
import events


def utc(iso):
    return int(datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp())


class Calendar(unittest.TestCase):
    def test_fold_across_midnight(self):
        zone = 'America/St_Johns'
        first = utc('2009-11-01T02:30')
        rule = '0 0 * * *'
        # At 00:01 local the clock returned to the previous day at 23:01.
        self.assertEqual(clock_rules.occurrences(rule, first - 60, zone, 1), [first])
        self.assertEqual(clock_rules.latest(rule, first - 60, first + 60, zone), first)
        self.assertIsNone(clock_rules.latest(rule, first, first + 3600, zone))
        self.assertEqual(clock_rules.latest('* * * * *', first - 120, first + 61, zone), first)

    def test_half_hour_transition_and_skipped_date(self):
        for zone, rule, start, following in [
            ('Australia/Lord_Howe', '45 1 * * *', '2024-04-06T14:45', '2024-04-07T15:15'),
            ('Australia/Lord_Howe', '15 2 * * *', '2024-10-04T15:45', '2024-10-06T15:15'),
            ('Pacific/Apia', '0 0 * * *', '2011-12-29T10:00', '2011-12-30T10:00'),
        ]:
            with self.subTest(zone=zone, rule=rule):
                first, second = utc(start), utc(following)
                self.assertEqual(clock_rules.occurrences(rule, first - 1, zone, 2), [first, second])
                self.assertIsNone(clock_rules.latest(rule, first, second - 1, zone))
                self.assertEqual(clock_rules.latest(rule, first, second, zone), second)
                self.assertTrue(clock_rules.matches(rule, datetime.fromtimestamp(second, ZoneInfo(zone))))


class Observation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / 'watch'
        self.root.mkdir()
        self.rule = dict(type='file_added', path=str(self.root), glob='*.txt', quiet_seconds=5)
        self.state = None
        self.assertEqual(self.sample(0), [])

    def sample(self, now):
        self.state, hits = events.probe(self.rule, self.state, now)
        self.assertIsNotNone(self.state)
        self.state = json.loads(json.dumps(self.state))
        return hits

    def test_writes_extend_only_the_pending_burst(self):
        old, new = self.root / 'old.txt', self.root / 'new.txt'
        old.write_text('base')
        self.assertEqual(self.sample(1), [])
        self.assertEqual(len(self.sample(6)), 1)
        new.write_text('part')
        self.assertEqual(self.sample(7), [])
        burst = self.state['pending']
        new.write_text('part two')
        self.assertEqual(self.sample(12), [])
        old.write_text('unrelated change')
        self.assertEqual(self.sample(16), [])
        self.assertEqual(self.sample(17), [burst])
        new.write_text('after delivery')
        self.assertEqual(self.sample(25), [])

    def test_same_name_replacement_after_failed_observation(self):
        new = self.root / 'new.txt'
        new.write_text('abc')
        self.assertEqual(self.sample(1), [])
        burst = self.state['pending']
        moved = self.root.rename(self.root.with_name('unavailable'))
        try:
            previous, hits = events.probe(self.rule, self.state, 6)
            self.assertIs(previous, self.state)
            self.assertEqual(hits, [])
        finally:
            moved.rename(self.root)
        replacement = self.root / 'temporary'
        replacement.write_text('def')
        replacement.replace(new)
        self.assertEqual(self.sample(7), [])
        self.assertEqual(self.sample(12), [burst])

    def test_removed_addition_and_legacy_checkpoint(self):
        new = self.root / 'new.txt'
        new.write_text('abc')
        self.assertEqual(self.sample(1), [])
        keys = ('rule', 'seen', 'pending', 'last', 'sequence')
        self.state = {key: self.state[key] for key in keys}
        burst = self.state['pending']
        new.unlink()
        self.assertEqual(self.sample(6), [burst])
        self.assertEqual(self.sample(7), [])

    def test_each_addition_must_settle(self):
        first = self.root / 'first.txt'
        first.write_text('one')
        self.assertEqual(self.sample(1), [])
        burst = self.state['pending']
        (self.root / 'second.txt').write_text('two')
        self.assertEqual(self.sample(5), [])
        first.write_text('more')
        self.assertEqual(self.sample(10), [])
        self.assertEqual(self.sample(15), [burst])
        self.assertEqual(self.sample(16), [])

    def test_process_observer_rejects_unusable_samples(self):
        with patch.object(events.subprocess, 'run') as ps:
            for data in (b'', b'abc\n', b'1 valid\n2 \xff\n', b'2147483648 impossible\n',
                         b'1 first\n1 second\n'):
                with self.subTest(data=data):
                    ps.return_value.stdout = data
                    self.assertIsNone(events.process_sample())
            ps.return_value.stdout = b'2 /folder/My App\n'
            self.assertEqual(events.process_sample(), [('My App', 2)])
            ps.side_effect = subprocess.TimeoutExpired('ps', 3)
            self.assertIsNone(events.process_sample())
