"""Exercise the real MCP reader, bridge and rehearsal evaluator in memory."""
import io
import json
from pathlib import Path
import tempfile
import unittest

import examples
import mcp
from test_mcp import request


class RehearsalMCP(unittest.TestCase):
    def test_discover_reject_and_recover_without_a_workspace(self):
        cycle = examples.cycle('Trial', [
            examples.node('text', 'Text', 'input', 0),
            examples.node('trim', 'Trim', 'script', 1, op='trim', arg=''),
            examples.node('check', 'Check', 'human', 2, prompt='Approve the wording?'),
        ], [('text', 'trim'), ('trim', 'check')])
        args = dict(graph=cycle, inputs={'text': '  café  '})

        def call(key, arguments):
            return request('tools/call', key, name='studio_rehearse', arguments=arguments)

        frames = [
            request('tools/list', 1),
            request('tools/call', 2, name='studio_capabilities', arguments={'tool': 'studio_rehearse'}),
            call(3, []),
            call(4, dict(args, grants=[])),
            call(5, dict(args, target='trim')),
            call(6, dict(args, rawInputs=args['inputs'])),
            call(7, dict(graph=cycle, rawInputs=args['inputs'])),
        ]
        sink = io.BytesIO()
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder) / 'absent'
            mcp.serve(home=home, source=io.BytesIO(b''.join(frames)), sink=sink)
            self.assertFalse(home.exists())
        replies = [json.loads(line) for line in sink.getvalue().splitlines()]
        self.assertEqual([r['id'] for r in replies], list(range(1, 8)))
        tools = replies[0]['result']['tools']
        matches = [t for t in tools if t['name'] == 'studio_rehearse']
        self.assertEqual(len(matches), 1, 'Expected one studio_rehearse tool')
        tool = matches[0]
        self.assertTrue(tool['annotations']['readOnlyHint'])
        schema = tool['inputSchema']
        self.assertFalse(schema['additionalProperties'])
        self.assertEqual(replies[1]['result']['structuredContent'],
                         dict(name='studio_rehearse', mode='read', inputSchema=schema))
        self.assertEqual(replies[2]['error']['code'], -32602)
        self.assertTrue(replies[3]['result']['isError'])
        preview = replies[4]['result']
        self.assertFalse(preview['isError'])
        report = preview['structuredContent']
        self.assertEqual(json.loads(preview['content'][0]['text']), report)
        self.assertEqual((report['mode'], report['status'], report['target']),
                         ('rehearsal', 'completed', 'trim'))
        self.assertEqual({s['id']: s['output'] for s in report['steps']},
                         {'text': '  café  ', 'trim': 'café'})
        self.assertTrue(replies[5]['result']['isError'])
        full = replies[6]['result']['structuredContent']
        self.assertEqual(full['status'], 'blocked')
        self.assertEqual(next(s for s in full['steps'] if s['id'] == 'check')['status'], 'blocked')


if __name__ == '__main__':
    unittest.main()
