"""Check the CLI wire format with synthetic data and the offline engine."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import cli
import examples
import graph


class RepairCLI(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.cycle = self.root / 'test.json'
        self.title, self.router = examples.library()[:2]
        self.cycle.write_bytes(graph.encode(self.title))

    def invoke(self, *flags, raw=b'', exit_code=1, session=False):
        result = subprocess.run(
            [sys.executable, '-B', cli.__file__, *flags], input=raw, cwd=self.root,
            env=dict(os.environ, HOME=str(self.root), TMPDIR=str(self.root)),
            capture_output=True, timeout=15)
        self.assertEqual(result.returncode, exit_code, (result.stdout, result.stderr))
        self.assertFalse(result.stdout if exit_code == 1 and not session else result.stderr)
        data = result.stderr if exit_code == 1 and not session else result.stdout
        self.assertEqual(len(data.splitlines()), 1)
        return json.loads(data)

    def test_repairs_do_not_create_journals(self):
        run = ['run', '--graph', self.cycle, '--input', '-', '--home', 'private']
        for flags, raw, expected in [
            (['--secret-option'], b'', 'options'),
            (run + ['--max-nodes', 'secret-value'], b'', 'options'),
            (['run'], b'', 'options'),
            (['run', '--graph', 'secret-path', '--input', '-'], b'', 'file_access'),
            (run, b'{"secret":}', 'invalid_json'),
            (run, b'{"secret":1,"secret":2}', 'invalid_json'),
            (run, b'[]', 'invalid_json'),
            (run, b'{"x":NaN}', 'invalid_json'),
            (run, b' ' * (cli.LIMIT - 2) + b'{}', 'offline_rejected'),
            (run, b'\xff', 'invalid_utf8'),
            (run, b' ' * (cli.LIMIT + 1), 'request_too_large'),
            (run, b'{}', 'offline_rejected'),
            (['describe', 'secret-operation'], b'', 'request_rejected'),
        ]:
            with self.subTest(flags=flags, expected=expected):
                error = self.invoke(*flags, '--json-errors', raw=raw)
                self.assertEqual(set(error), {'error', 'repair', 'code', 'exitCode'})
                self.assertEqual(error['code'], expected)
                self.assertEqual(error['exitCode'], 1)
                self.assertTrue(error['error'] and error['repair'])
                self.assertNotIn('secret', str(error))
                self.assertFalse((self.root / 'private').exists())

    def test_recovery_and_offline_exit_codes(self):
        flags = ['--json-errors', 'run', '--stable', '--graph', self.cycle, '-i', '-']
        self.assertEqual(self.invoke(*flags, raw=b'{')['code'], 'invalid_json')
        result = self.invoke(*flags, raw=b'{"title":"pond"}', exit_code=0)
        self.assertEqual(result['status'], 'completed')
        self.assertNotIn('id', result)
        self.assertEqual(result, self.invoke('--json', *flags[1:], raw=b'{"title":"pond"}', exit_code=0))
        self.assertEqual(self.invoke(*flags, raw=b'{"title":" "}', exit_code=3)['status'], 'failed')
        self.cycle.write_bytes(graph.encode(self.router))
        self.assertEqual(self.invoke(*flags, raw=b'{"ready":true}', exit_code=2)['status'], 'waiting')

    def test_legacy_and_session_shapes(self):
        self.assertEqual(set(self.invoke('run', '--json')), {'error'})
        self.assertEqual(set(self.invoke('--json', 'run', '--', '--json-errors')), {'error'})
        reply = self.invoke('session', '--json-errors', raw=b'{"id":2,"name":3}\n', exit_code=1,
                            session=True)
        self.assertEqual(set(reply), {'id', 'error'})
