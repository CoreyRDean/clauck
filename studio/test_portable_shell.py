"""Subprocess checks for the portable Cycle entry point."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

import engine
import examples
import graph


STUDIO = Path(__file__).resolve().parent
SAMPLE = STUDIO.parent / 'examples' / 'portable'


def nested(child, count):
    return examples.cycle('Repeat workshop', [
        examples.node('start', 'Start', 'input', 0),
        examples.node('repeat', 'Repeat', 'repeat', 1, pin=graph.digest(child), limit=count),
    ], [('start', 'repeat')], [child])


class Shell(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='Cycle tests ')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / 'private'
        self.cycle = self.root / 'graph.json'
        self.title = graph.loads((SAMPLE / 'title.json').read_bytes())
        self.cycle.write_bytes(graph.encode(self.title))
        self.cmd = [sys.executable, '-B', STUDIO / 'cli.py', 'run', '--graph', self.cycle,
                    '--input', '-', '--json']
        self.env = dict(HOME=str(self.root), TMPDIR=str(self.root), PATH=os.environ['PATH'],
                        PYTHONIOENCODING='ascii')

    def call(self, data, *args, code=0):
        result = subprocess.run([*self.cmd, *args], input=data, capture_output=True,
                                timeout=30, cwd=self.root, env=self.env)
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        self.assertFalse(result.stdout if code == 1 else result.stderr)
        raw = result.stderr if code == 1 else result.stdout
        self.assertEqual(len(raw.splitlines()), 1)
        return raw

    def test_invalid_input_leaves_no_workspace(self):
        cases = (b'{}', b'{"title":false}', b'{"title":"\xff"}', b'{"title":"a","title":"b"}',
                 b'{"title":1e999}', b'{"title":"' + b'x' * 2000000 + b'"}')
        for index, data in enumerate(cases):
            with self.subTest(size=len(data)):
                workspace = self.root / str(index)
                error = self.call(data, '--home', workspace, code=1)
                self.assertTrue(json.loads(error)['error'])
                self.assertFalse(workspace.exists())

    def test_nested_results_match_with_and_without_storage(self):
        self.cycle.write_bytes(graph.encode(nested(self.title, 2)))
        data = '{"start":"  Café  "}'.encode()
        self.call(data, '--max-nodes', '17', code=1)
        expected = {'repeat': 'CAFÉ · SOURCE LENGTH 4 · Source length 22'}
        for storage in ([], ['--home', self.home]):
            self.env['PYTHONHASHSEED'] = '13'
            first = self.call(data, '--stable', *storage)
            self.env['PYTHONHASHSEED'] = '99'
            self.assertEqual(first, self.call(data, '--stable', *storage))
            report = json.loads(first)
            self.assertNotIn('id', report)
            self.assertEqual(report['expanded'], 18)
            self.assertEqual(report['retained'], bool(storage))
            self.assertEqual(report['outputs'], expected)
        service = engine.Engine(self.home / 'runs', None)
        journals = list(service.root.glob('*.json'))
        self.assertEqual(len(journals), 2)
        for path in journals:
            run = service.peek(path.stem)
            self.assertEqual(run['inputs'], json.loads(data))
            self.assertEqual(run['states']['repeat']['output'], expected['repeat'])
            self.assertEqual(run['callBudget']['used'], 0)

    def test_nested_inference_never_dispatches(self):
        child = examples.cycle('Generate text', [
            examples.node('start', 'Input', 'input', 0),
            examples.node('make', 'Generate', 'agent', 1, out='object', prompt='Write.', fields=['text']),
            examples.node('text', 'Extract', 'script', 2, op='field', arg='text')
        ], [('start', 'make'), ('make', 'text')])
        self.cycle.write_bytes(graph.encode(nested(child, 1)))
        self.assertIn(b'inference', self.call(b'{"start":"test"}', '--home', self.home, code=1))
        self.assertFalse(self.home.exists())

    def test_shell_argument_errors(self):
        for args in ([''], ['-', 'extra']):
            result = subprocess.run(['sh', SAMPLE / 'run.sh', *args], input=b'{"title":"test"}',
                                    cwd=self.root, env=self.env, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(result.stdout)

    def test_workspace_option_errors_are_json(self):
        for value in ('', '~unknown_portable_cycle_user_9374/home'):
            error = self.call(b'{"title":"test"}', '--home', value, code=1)
            self.assertTrue(json.loads(error)['error'])

    def test_closed_output_pipe_has_no_shutdown_traceback(self):
        with subprocess.Popen(self.cmd, cwd=self.root, env=self.env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            proc.stdout.close()
            proc.stdout = None
            _, err = proc.communicate(b'{"title":"test"}', timeout=15)
            self.assertEqual(proc.returncode, 1)
            self.assertFalse(err)

    def test_interrupt_after_checkpoint(self):
        self.cycle.write_bytes(graph.encode(nested(self.title, 20)))
        for sig, storage in ((signal.SIGTERM, []), (signal.SIGINT, ['--home', self.home])):
            with self.subTest(sig=sig), subprocess.Popen(
                    [*self.cmd, *storage], cwd=self.root, env=self.env, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
                try:
                    proc.stdin.write(b'{"start":"test"}')
                    proc.stdin.close()
                    proc.stdin = None
                    deadline = time.monotonic() + 10
                    while True:
                        journals = list(self.root.glob('*/runs/*.json'))
                        if journals and json.loads(journals[0].read_bytes())['status'] == 'running':
                            break
                        self.assertIsNone(proc.poll())
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(.005)
                    proc.send_signal(sig)
                    out, err = proc.communicate(timeout=15)
                    self.assertEqual(proc.returncode, 128 + sig, err)
                    self.assertFalse(out)
                    self.assertNotIn(b'Traceback', err)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.communicate()
                if not storage:
                    self.assertFalse(list(self.root.glob('clauck-*')))
                    continue
                service = engine.Engine(self.home / 'runs', None)
                key = journals[0].stem
                saved = service.peek(key, activity=True)
                self.assertIn('needsRecovery', saved)
                service.recover(key, saved['needsRecovery'])
                after = service.peek(key)
                self.assertEqual(after['status'], 'ready')
                self.assertEqual(after['inputs'], {'start': 'test'})
                self.assertEqual(after['callBudget']['used'], 0)
