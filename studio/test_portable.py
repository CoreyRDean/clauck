"""Run the actual offline CLI, engine, private journals and shell examples."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import engine
import examples
import graph
import portable


STUDIO = Path(__file__).resolve().parent
SAMPLE = STUDIO.parent / 'examples' / 'portable'


class Portable(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='portable with spaces ')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.private = self.root / 'workspace'
        self.title, self.router, self.mixed = examples.library()[:3]

    def shell(self, *args, data='', code=0):
        # Use this interpreter for shell examples. The macOS launcher can leave
        # an xcrun cache in a fresh HOME before Python starts.
        search = os.pathsep.join((str(Path(sys.executable).parent), os.environ['PATH']))
        result = subprocess.run(args, input=data.encode(), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=30, cwd=self.root,
                                env=dict(os.environ, PATH=search, HOME=str(self.root), TMPDIR=str(self.root),
                                         PYTHONDONTWRITEBYTECODE='1'))
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        return result

    def run_cli(self, cycle, inputs, *flags, code=0):
        path = self.root / 'cycle.json'
        path.write_bytes(graph.encode(cycle))
        result = self.shell(sys.executable, '-B', STUDIO / 'cli.py', 'run', '--json',
                            '--graph', path, '--input', '-', *flags,
                            data=inputs if isinstance(inputs, str) else json.dumps(inputs), code=code)
        if code == 1:
            self.assertFalse(result.stdout)
            return json.loads(result.stderr)['error']
        self.assertFalse(result.stderr)
        return json.loads(result.stdout)

    def test_checked_in_example_from_another_directory(self):
        self.assertEqual(self.shell('sh', SAMPLE / 'check.sh').stdout, b'Title workshop passed\n')
        result = self.shell('sh', SAMPLE / 'run.sh', '-', data='{"title":"  Small pond "}')
        report = json.loads(result.stdout)
        self.assertEqual(report['outputs'], {'card': 'SMALL POND · Source length 10'})
        self.assertEqual(report['callLimit'], 0)
        self.assertEqual(report['expanded'], 8)
        self.assertFalse(report['retained'])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_ci_gate_sample_reports_only_the_expected_hold(self):
        result = self.shell('sh', SAMPLE / 'check.sh', '--gate')
        self.assertEqual(result.stdout, b'Library welcome stopped for review\n')
        self.assertFalse(result.stderr)
        self.assertFalse(list(self.root.iterdir()))
        invalid = self.shell('sh', SAMPLE / 'check.sh', '--gate', 'extra', code=1)
        self.assertFalse(invalid.stdout)
        self.assertIn(b'Usage:', invalid.stderr)

    def test_retained_hold_is_reviewable_and_never_auto_approved(self):
        report = self.run_cli(self.router, {'ready': True}, '--home', self.private, code=2)
        self.assertEqual(report['status'], 'waiting')
        self.assertEqual(report['outputs'], {})
        self.assertEqual(report['issues'], [dict(node='gate', status='waiting')])
        self.assertTrue(report['retained'])
        run = engine.Engine(self.private / 'runs', None).peek(report['id'])
        self.assertEqual(run['digest'], report['digest'])
        self.assertEqual(run['states']['gate']['status'], 'waiting')
        self.assertNotIn(run['states']['gate']['token'], json.dumps(report))
        self.assertEqual(run['callBudget']['used'], 0)
        self.assertEqual(run['grants'], [])

    def test_inactive_gate_does_not_block(self):
        result = self.run_cli(self.router, {'ready': False})
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['outputs'], {'decision': {'defer': False}})

    def test_failed_child_returns_no_partial_success(self):
        report = self.run_cli(self.title, {'title': '   '}, code=3)
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['issues'][0]['node'], 'clean/valid')
        self.assertEqual(report['outputs'], {})

    def test_invalid_json_or_input_contract_is_an_invocation_error(self):
        for raw in ('{"title":"a","title":"b"}', '{"title":NaN}', '{}', '{"title":true}'):
            with self.subTest(raw=raw):
                self.assertTrue(self.run_cli(self.title, raw, code=1))

    def test_limits_and_inference_fail_before_persistence(self):
        for cycle, flags in [(self.title, ('--call-limit', '1')), (self.title, ('--max-nodes', '7')),
                             (self.title, ('--max-nodes', '0')), (self.mixed, ())]:
            with self.subTest(flags=flags):
                self.assertTrue(self.run_cli(cycle, {}, '--home', self.private, *flags, code=1))
                self.assertFalse(self.private.exists())

    def test_stale_child_fails_validation(self):
        child = next(iter(self.title['packages'].values()))
        child['name'] = 'Different child'
        with self.assertRaises(ValueError):
            portable.run(self.title, {'title': 'hello'}, home=self.private)
        self.assertFalse(self.private.exists())

    def test_reject_shared_or_linked_journals(self):
        self.private.mkdir()
        self.private.chmod(0o755)
        with self.assertRaises(ValueError):
            portable.run(self.title, {'title': 'hello'}, home=self.private)
        self.private.chmod(0o700)
        (self.private / 'runs').symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            portable.run(self.title, {'title': 'hello'}, home=self.private)
        self.assertFalse(list(self.root.glob('*.json')))


if __name__ == '__main__':
    unittest.main()
