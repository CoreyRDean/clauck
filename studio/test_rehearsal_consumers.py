"""Keep editor order, CLI summaries and read-only MCP rehearsal reports consistent."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cli
import examples
import mcp
from test_mcp import request


class RehearsalConsumers(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / 'absent'
        for name in ('app.Studio', 'engine.Engine.__init__', 'codex_adapter.invoke', 'activity_store.append'):
            guard = patch(name, side_effect=AssertionError('Unexpected rehearsal effect via ' + name))
            guard.start()
            self.addCleanup(guard.stop)

    def compare(self, data, expected):
        def invoke(flag):
            out, err = io.StringIO(), io.StringIO()
            with patch('sys.stdin', io.StringIO(json.dumps(data))), redirect_stdout(out), redirect_stderr(err):
                code = cli.main(['rehearse', '--home', str(self.home), flag])
            self.assertEqual((code, err.getvalue()), (0, ''))
            return out.getvalue()

        report = json.loads(invoke('--json'))
        summary = invoke('--summary')
        frame = request('tools/call', 1, name='studio_rehearse', arguments=data)
        sink = io.BytesIO()
        mcp.serve(home=self.home, source=io.BytesIO(frame), sink=sink)
        result = json.loads(sink.getvalue())['result']
        self.assertFalse(self.home.exists())
        self.assertFalse(result['isError'])
        self.assertEqual(json.dumps(report, sort_keys=True), json.dumps(result['structuredContent'], sort_keys=True))
        self.assertEqual(report, json.loads(result['content'][0]['text']))
        self.assertEqual(report['status'], expected)
        positions = {step['id']: i for i, step in enumerate(report['steps'])}
        for edge in data['graph']['edges']:
            self.assertLess(positions[edge['from']], positions[edge['to']])
        self.assertIn('Offline rehearsal  ' + expected, summary)
        self.assertEqual([line.split() for line in summary.splitlines() if line.startswith('  ')],
                         [[step['id'], step['status']] for step in report['steps']])
        self.assertNotIn('Private', summary)
        return {s['id']: s for s in report['steps']}

    def test_reversed_field_notes(self):
        graph = next(g for g in examples.library() if g['name'] == 'Field notes')
        graph['nodes'].reverse()
        data = dict(graph=graph, inputs={'note': 'Private observation'},
                    samples={'classify': {'season': 'spring'}, 'draft': {'sentence': 'Private buds.'}})
        rows = self.compare(data, 'blocked')
        self.assertEqual({k for k, s in rows.items() if s['status'] == 'completed'}, {'note'})
        self.assertEqual({k for k, s in rows.items() if s['status'] == 'simulated'},
                         {'classify', 'valid', 'season', 'guide', 'reply', 'draft'})
        for key in ('critic', 'accept'):
            self.assertEqual(rows[key]['status'], 'blocked')
            self.assertTrue(rows[key]['simulated'])
            self.assertNotIn('output', rows[key])
        self.assertEqual(rows['reply']['output'], {'cue': 'buds'})

    def test_reversed_schema_check(self):
        contract = dict(version=1, schema=dict(type='object', additionalProperties=False,
                        properties={'ready': {'type': 'boolean'}}, required=['ready']))
        graph = examples.cycle('Check a record', [
            examples.node('copy', 'Copy', 'script', 2, out='object', op='identity', arg=''),
            examples.node('check', 'Check', 'check', 1, out='object', op='schema', arg=json.dumps(contract)),
            examples.node('record', 'Private input', 'input', 0, out='object')
        ], [('record', 'check'), ('check', 'copy')])
        bad = self.compare(dict(graph=graph, inputs={'record': {'ready': 0}}), 'failed')
        self.assertEqual(bad['check']['status'], 'failed')
        self.assertEqual(bad['copy']['status'], 'blocked')
        self.assertNotIn('output', bad['copy'])
        good = self.compare(dict(graph=graph, rawInputs={'record': '{"ready": false}'}), 'completed')
        self.assertIs(good['copy']['output']['ready'], False)
