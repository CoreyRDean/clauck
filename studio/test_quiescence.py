"""Synthetic process snapshots only. No access to actual macOS session data."""
import subprocess
import unittest
from unittest.mock import patch

import quiescence as q


class Quiescence(unittest.TestCase):
    def scan(self, paths=(), jobs=(), scripts=()):
        replies = [[f'80 1 {q._APP}', '81 80 /bin/python3', *paths],
                   ['PID\tStatus\tLabel', '80 0 application.org.clauck.studio.preview.42', *jobs],
                   list(scripts)]

        def read(*args):
            self.assertIn(args[0], ('/bin/ps', '/bin/launchctl'))
            return replies.pop(0)
        return q._snapshot(read, 504, 80, 81)

    def test_other_copies_and_idle_scheduler(self):
        result = self.scan(['82 1 /tmp/Studio.app/Contents/MacOS/ClauckStudio',
                            '83 82 /usr/bin/python3.9', '84 1 /bin/bash', '85 1 /bin/zsh'],
                           ['82 0 application.org.clauck.studio.preview.70',
                            '- 0 com.someone.claude-scheduler', '- 0 net.other.service'],
                           ['83 python3 -B /tmp/Studio.app/Contents/Resources/studio/app.py private-data',
                            '84 /bin/bash /home/.clauck/run-job.sh sensitive', '85 /bin/zsh'])
        self.assertEqual(result, dict(complete=True, workers=2, apps=1, schedulers=1))
        self.assertFalse(q.clear(result))

    def test_distinct_jobs_scripts_and_no_pid(self):
        for entry in ('- 0 com.example.codex-scheduler', '12 0 org.clauck.scheduler',
                      '- 0 local.clauck.timer'):
            self.assertFalse(q.clear(self.scan(jobs=[entry])))
        for script in ('/tmp/project/studio/cli.py', 'studio/mcp.py', 'studio/app.py',
                       '/home/.local/bin/clauck', '/home/.clauck/trigger-job.sh',
                       '/home/.clauck/dag-runner.py', '/tmp/clauck/lib/scheduler.py'):
            self.assertFalse(q.clear(self.scan(['22 1 Python'], scripts=['22 python ' + script])))
        self.assertFalse(q.clear(self.scan(['100 1 /abc/clauck-mcp'])))
        self.assertFalse(q.clear(self.scan(jobs=['100 0 application.org.clauck.studio.preview.other'])))

    def test_no_false_grant_from_missing_or_malformed_results(self):
        good = self.scan(['22 1 Python'], jobs=['- 0 org.other.claude'],
                         scripts=['22 python /unrelated/program.py'])
        self.assertTrue(q.clear(good))
        for data in (None, {}, dict(good, complete=1), dict(good, apps=False),
                     dict(good, extra=1), dict(good, workers=-1)):
            self.assertFalse(q.clear(data))
        self.assertFalse(q.clear(self.scan(['22 1 python3'], scripts=[])))

    def test_identity_and_malformed_process_data(self):
        for rows in [[],['80 1 /wrong/path','81 80 python'],['80 1 '+q._APP,'81 99 python'],
                     ['80 1 '+q._APP], ['corrupt']]:
            with self.assertRaises(ValueError):
                q._snapshot(lambda *a: rows, 504, 80, 81)

    def test_bounded_commands_and_unavailable(self):
        with patch.object(q.sys, 'platform', 'darwin'), patch.object(q.subprocess, 'run') as run:
            for result in (OSError(),subprocess.TimeoutExpired('/bin/ps', 3),
                           subprocess.CompletedProcess([], 1, b'22 1 Script', b''),
                           subprocess.CompletedProcess([], 0, b'22 1 Script', b'noise'),
                           subprocess.CompletedProcess([], 0, b'x' * (2*1024*1024+1), b'')):
                run.side_effect = [result]
                self.assertEqual(q.inspect(), q.unavailable())
                args, kwargs = run.call_args
                self.assertEqual(args[0][0], '/bin/ps')
                self.assertLessEqual(kwargs['timeout'], 3)
                self.assertEqual(set(kwargs['env']), {'PATH','LC_ALL'})
            run.reset_mock()
            with self.assertRaises(ValueError):
                q._read(0, '/bin/ps')
            run.assert_not_called()
