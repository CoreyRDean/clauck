"""Exercise offline CLI input checks before journal creation."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cli
import graph


class PortableRequired(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / 'new-home'
        self.source = Path(folder.name) / 'cycle.json'
        self.node = dict(id='title', label='Title', x=0, y=0, kind='input',
                         out='text', config={'required': True})
        self.cycle = dict(format=1, name='Title', version='1.0.0',
                          nodes=[self.node], edges=[], packages={})

    def invoke(self, inputs, code=0):
        self.source.write_bytes(graph.encode(self.cycle))
        out, err = io.StringIO(), io.StringIO()
        with patch('sys.stdin', io.StringIO(json.dumps(inputs))), \
                patch('sys.stdout', out), patch('sys.stderr', err):
            actual = cli.main(['run', '--stable', '--json-errors', '--graph', str(self.source),
                               '--input', '-', '--home', str(self.home)])
        self.assertEqual(actual, code, (out.getvalue(), err.getvalue()))
        if code:
            self.assertFalse(out.getvalue())
            self.assertFalse(self.home.exists())
            issue = json.loads(err.getvalue())
            self.assertEqual(issue['code'], 'offline_rejected')
            return issue['error']
        self.assertFalse(err.getvalue())
        return out.getvalue()

    def test_required_rejects_before_write_then_recovers(self):
        for blank in ('', ' \t\n', '\u2003'):
            with self.subTest(blank=blank):
                self.assertEqual(self.invoke({'title': blank}, 1), 'Enter nonblank text for title.')
        value = '  Title\n'
        receipt = self.invoke({'title': value})
        self.assertTrue((self.home / 'runs').is_dir())
        self.assertEqual(receipt, self.invoke({'title': value}))
        self.assertEqual(json.loads(receipt), dict(callLimit=0, digest=graph.digest(self.cycle),
                         expanded=1, issues=[], outputs={'title': value}, retained=True, status='completed'))

    def test_input_keys_types_and_legacy_whitespace(self):
        for config in ({'required': True}, {}):
            self.node['config'] = config
            self.assertEqual(self.invoke({}, 1), 'Supply inputs for these node IDs: title')
            self.assertEqual(self.invoke({'title': False}, 1), 'title requires text')
        self.assertEqual(json.loads(self.invoke({'title': ' '}))['outputs'], {'title': ' '})


if __name__ == '__main__':
    unittest.main()
