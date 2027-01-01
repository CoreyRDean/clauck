"""Verify advice is separate from human authority, refresh and private drafts."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import bridge
from test_decisions import workflow


class DecisionHandoffs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.ui = app.Studio(self.home)
        self.addCleanup(self.ui.stop)
        self.agent = bridge.Session(self.home, actor='mcp')
        self.addCleanup(self.agent.close)
        cycle = workflow()
        cycle['nodes'][3]['config']['expiresAfter'] = 300
        self.engine = self.ui.engine
        rid = self.engine.create(cycle, dict(left='A', right='B'), [])
        run = self.engine.advance(rid)
        self.gate = dict(id=rid, node='approve', token=run['states']['approve']['token'])
        self.form = dict(id=rid, node='decide', token=run['states']['decide']['token'])
        self.advice = dict(self.gate, command='approve', note='Check the first input.')
        self.expiry = run['states']['approve']['expiresAt']

    def test_suggestion_survives_restart_without_changing_draft_or_run(self):
        view = self.ui.request('decision', self.gate)
        draft = dict(note='Unfinished private note', values={})
        self.ui.request('defer', dict(self.gate, candidate=view['digest'], draft=draft, draftVersion=''))
        original = self.engine.peek(self.gate['id'])
        receipt = self.agent.call('handoff-submit', self.advice)['receipt']
        self.agent.close()
        second = bridge.Session(self.home, actor='mcp')
        self.addCleanup(second.close)
        self.assertEqual(second.call('handoff-open', dict(receipt=receipt))['status'], 'pending')
        result = second.call('decision', self.gate)
        self.assertNotIn('draft', result)
        self.assertNotIn('draftVersion', result)
        self.assertNotIn(draft['note'], str(result))
        view = self.ui.request('decision', self.gate)
        self.assertEqual(view['draft'], draft)
        self.assertEqual(view['handoffs'], [dict(note=self.advice['note'], command='approve', receipt=receipt)])
        self.assertNotIn('handoffs', self.ui.request('decision', self.form))
        self.assertEqual(original, self.engine.peek(self.gate['id']))

    def test_expired_and_renewed_suggestions_never_transfer(self):
        ref = self.agent.call('handoff-submit', self.advice)
        with patch('engine.time.time', return_value=self.expiry + 1):
            with self.assertRaisesRegex(ValueError, 'expired'):
                self.agent.call('handoff-submit', self.advice)
            self.assertEqual(self.agent.call('handoff-open', dict(receipt=ref['receipt']))['status'],
                             'unavailable')
            self.ui.request('action', dict(self.gate, command='refresh'))
        current = self.engine.peek(self.gate['id'])['states']['approve']
        self.assertNotIn('handoffs', self.ui.request('decision', dict(self.gate, token=current['token'])))
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.agent.call('handoff-submit', self.advice)

    def test_invalid_commands_do_not_create_a_store(self):
        for bad in [dict(self.advice, command=cmd) for cmd in ('respond','revise','cancel','refresh')] + [
                dict(self.form, command='approve', note='A'), dict(self.advice, actor='cli')]:
            with self.assertRaises(ValueError):
                self.agent.call('handoff-submit', bad)
        self.assertFalse((self.home / 'agent-handoffs').exists())
        self.agent.call('handoff-submit', dict(self.form, command='respond', note='Review both.'))
        self.assertEqual(self.ui.request('decision', self.form)['draft'].get('values', {}), {})

    def test_cli_can_include_executable_read_only_next_step(self):
        import cli
        import io
        import json
        import sys
        def invoke(op, args):
            output = io.StringIO()
            with patch.multiple(sys, stdin=io.StringIO(json.dumps(args)), stdout=output):
                self.assertEqual(cli.main(['--home', str(self.home), '--next', op]), 0)
            return json.loads(output.getvalue())
        reply = invoke('handoff-submit', self.advice)
        step, = reply['nextSteps']
        self.assertEqual(step['operation'], 'handoff-open')
        self.assertEqual(step['arguments'], dict(receipt=reply['result']['receipt']))
        opened = invoke(step['operation'], step['arguments'])
        self.assertEqual(opened['result']['arguments'], self.advice)
        self.assertEqual(opened['nextSteps'], [])
