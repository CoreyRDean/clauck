"""Exercise MCP and one-shot CLI decisions with a synthetic terminal."""
import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import bridge
import cli
import examples
import graph
import mcp


class CLIHandoff(unittest.TestCase):
    def invoke(self, command, data, flag='--json', code=0, confirmation=None):
        source = io.TextIOWrapper(io.BytesIO(json.dumps(data).encode() + b'\n'))
        output = io.TextIOWrapper(io.BytesIO(), write_through=True)
        errors = io.StringIO()
        errors.isatty = lambda: confirmation is not None
        terminal = None
        if confirmation is not None:
            reader, writer = os.pipe()
            with os.fdopen(writer, 'w') as sink:
                sink.write(confirmation + '\n')
            terminal = os.fdopen(reader, 'r')
            self.addCleanup(terminal.close)
        argv = [command, '--home', self.home] + ([flag] if flag else [])
        with patch.object(sys, 'stdin', source), patch.object(sys, 'stdout', output), \
                patch.object(sys, 'stderr', errors), \
                patch.object(bridge, 'open', return_value=terminal, create=True) as tty:
            actual = cli.main(argv)
        self.assertEqual(actual, code, errors.getvalue())
        if confirmation is None:
            tty.assert_not_called()
        else:
            tty.assert_called_once_with('/dev/tty', 'r', encoding='utf-8')
        result = output.buffer.getvalue().decode()
        if code:
            self.assertEqual(result, '')
            return errors.getvalue() if confirmation is not None else json.loads(errors.getvalue())
        return result if flag == '--summary' else json.loads(result)

    def agent(self, command, args):
        meta = {'io.modelcontextprotocol/protocolVersion': mcp.VERSION,
                'io.modelcontextprotocol/clientCapabilities': {}}
        params = dict(name='studio_' + command, arguments=args, _meta=meta)
        frame = dict(jsonrpc='2.0', method='tools/call', id=7, params=params)
        reply = self.invoke('mcp', frame, flag=None)
        self.assertEqual(reply['id'], 7)
        return reply['result']

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = folder.name
        cycle = examples.cycle('Review text', [
            examples.node('text', 'Text', 'input', 0),
            examples.node('gate', 'Review', 'human', 1, prompt='Keep this text?')
        ], [('text', 'gate')])
        run = self.invoke('start', dict(graph=cycle, inputs={'text': 'Sample'}, grants=[],
                                       occurrence='a' * 32))
        self.key = dict(id=run['id'])
        self.before = self.invoke('read', self.key)
        token = self.before['states']['gate']['token']
        self.gate = dict(self.key, node='gate', token=token)
        self.advice = dict(self.gate, command='reject', note='Check café spelling.')

    def test_agent_advice_then_independent_operator_approval(self):
        saved = self.agent('handoff-submit', self.advice)['structuredContent']
        receipt = dict(receipt=saved['receipt'])
        self.assertEqual(self.invoke('handoff-submit', self.advice), saved)
        items = self.invoke('handoff-list', {})['items']
        self.assertEqual([item['receipt'] for item in items], [saved['receipt']])
        self.assertEqual(self.invoke('handoff-open', receipt)['arguments'], self.advice)
        for command, data in [('handoff-submit', self.advice), ('handoff-list', {}),
                              ('handoff-open', receipt)]:
            summary = self.invoke(command, data, '--summary')
            self.assertIn(saved['receipt'], summary)
            self.assertNotIn(self.advice['note'], summary)
            self.assertNotIn(self.gate['token'], summary)
        view = self.invoke('decision', self.gate)
        self.assertEqual(view['handoffs'][0]['receipt'], saved['receipt'])
        approval = dict(self.gate, command='approve')
        self.assertTrue(self.agent('action', approval)['isError'])
        self.invoke('action', approval, code=1)
        self.invoke('action', approval, code=1, confirmation='wrong')
        self.assertEqual(self.invoke('read', self.key)['events'], self.before['events'])
        self.invoke('action', approval, confirmation=graph.digest(['action', approval])[:12])
        self.assertEqual(self.invoke('read', self.key)['status'], 'completed')
        self.assertEqual(self.invoke('handoff-open', receipt)['status'], 'unavailable')
        self.assertTrue(self.agent('handoff-submit', self.advice)['isError'])

    def test_rejected_request_then_repair(self):
        bad = dict(self.advice, command='cancel')
        error = self.invoke('handoff-submit', bad, '--json-errors', code=1)
        self.assertEqual(error['code'], 'request_rejected')
        self.assertTrue(error['repair'])
        self.assertEqual(self.invoke('handoff-list', {})['items'], [])
        self.assertEqual(self.invoke('handoff-submit', self.advice)['status'], 'pending')
        self.assertEqual(self.invoke('read', self.key)['events'], self.before['events'])
