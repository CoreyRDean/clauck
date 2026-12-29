"""Run the tray walkthrough through the offline CLI in one process."""
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import cli


SAMPLE = Path(__file__).resolve().parents[1] / 'examples' / 'portable' / 'trays'


class TraySample(unittest.TestCase):
    def invoke(self, payload=None, expected=0):
        source = '-' if payload is not None else str(SAMPLE / 'inputs.json')
        out, err = io.StringIO(), io.StringIO()
        with patch('sys.stdin', io.StringIO(payload or '')), redirect_stdout(out), redirect_stderr(err):
            code = cli.main(['run', '--graph', str(SAMPLE / 'cycle.json'),
                             '--input', source, '--stable', '--json'])
        self.assertEqual(code, expected, err.getvalue() or out.getvalue())
        if code == 1:
            self.assertEqual(out.getvalue(), '')
            return json.loads(err.getvalue())
        self.assertEqual(err.getvalue(), '')
        report = json.loads(out.getvalue())
        self.assertFalse(report['retained'])
        self.assertEqual(report['callLimit'], 0)
        self.assertNotIn('id', report)
        return report

    def test_sample_and_empty_tray(self):
        for payload, label, count in [(None, '007', 3), ('{"tray":{"label":"008","seedlings":[]}}', '008', 0)]:
            with self.subTest(label=label):
                result = self.invoke(payload)
                self.assertEqual(result['status'], 'completed')
                self.assertEqual(result['outputs'], {'summary': {'label': label, 'count': count}})

    def test_rejection_failure_and_correction(self):
        self.assertEqual(self.invoke('{"tray":[]}', 1)['error'], 'tray requires object')
        failed = self.invoke('{"tray":{"label":"008","seedlings":"mint"}}', 3)
        self.assertEqual(failed['status'], 'failed')
        self.assertEqual(failed['outputs'], {})
        self.assertEqual([issue['node'] for issue in failed['issues']], ['seedlings'])
        retry = self.invoke('{"tray":{"label":"008","seedlings":["mint"]}}')
        self.assertEqual(retry['outputs'], {'summary': {'label': '008', 'count': 1}})


if __name__ == '__main__':
    unittest.main()
