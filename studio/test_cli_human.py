"""Exercise summary mode with local examples and a temporary workspace."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cli
import cli_human
import examples


class HumanCLI(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name) / 'studio'
        self.file = self.home.parent / 'cycle.json'
        self.title, self.router, self.mixed = examples.library()[:3]

    def invoke(self, *args, cycle=None, inputs=None, expected=0):
        argv = [*args, '--home', str(self.home)]
        if cycle:
            self.file.write_text(json.dumps(cycle))
            argv.extend(['--graph', str(self.file)])
        if inputs is not None:
            argv.extend(['--input', '-'])
        stream = io.StringIO('' if inputs is None else json.dumps(inputs))
        out, err = io.StringIO(), io.StringIO()
        with patch('sys.stdin', stream), patch('sys.stdout', out), patch('sys.stderr', err):
            code = cli.main(argv)
        self.assertEqual(code, expected, err.getvalue())
        if code == 1:
            self.assertFalse(out.getvalue())
            self.assertTrue(err.getvalue())
        else:
            self.assertFalse(err.getvalue())
        return out.getvalue()

    def test_describe_follows_bridge_schema(self):
        text = self.invoke('describe', 'select-provider', '--summary')
        self.assertIn('revision  string or null  (required)', text)
        self.assertIn('credits  boolean  (optional)', text)
        self.assertIn('No arguments.', self.invoke('describe', 'provider', '--summary'))
        self.assertFalse(self.home.exists())

    def test_validate_reports_interface_and_inference_without_prompts(self):
        text = self.invoke('validate', '--summary', cycle=self.title)
        self.assertIn('title (text)', text)
        self.assertIn('card (text)', text)
        self.assertIn('nested Cycles  8', text)
        text = self.invoke('validate', '--summary', cycle=self.mixed)
        self.assertIn('Offline run unavailable', text)
        self.assertIn('inference', text)
        self.assertNotIn('Choose spring', text)
        self.assertFalse(list((self.home / 'runs').iterdir()))

    def test_run_redacts_values_and_preserves_json_modes(self):
        inputs = {'title': 'PRIVATE'}
        text = self.invoke('run', '--summary', cycle=self.title, inputs=inputs)
        self.assertIn('completed', text)
        self.assertIn('Outputs  card', text)
        self.assertNotIn('PRIVATE', text)
        for flags in [(), ('--json',), ('--stable', '--json')]:
            report = json.loads(self.invoke('run', *flags, cycle=self.title, inputs=inputs))
            self.assertIn('PRIVATE', report['outputs']['card'])
            self.assertEqual('id' in report, '--stable' not in flags)

    def test_hold_failure_and_recovery(self):
        text = self.invoke('run', '--summary', cycle=self.router, inputs={'ready': True}, expected=2)
        self.assertIn('gate  waiting', text)
        self.assertIn('Run ID', text)
        text = self.invoke('run', '--summary', cycle=self.title, inputs={'title': ' '}, expected=3)
        self.assertIn('clean/valid  failed', text)
        self.assertNotIn('Outputs', text)
        text = self.invoke('run', '--summary', cycle=self.router, inputs={'ready': False})
        self.assertIn('completed', text)

    def test_provider_does_not_assume_an_account_or_policy(self):
        self.assertIn('cannot confirm', self.invoke('provider', '--summary'))
        self.assertIn('unknown', cli_human.render('provider', {'configured': True}))
        self.assertIn('allows usage credits', cli_human.render('provider', dict(configured=True, credits=True)))
        self.assertIn('Reserve  35%', cli_human.render('provider', dict(configured=True, credits=False, reserve=35)))

    def test_summary_rejected_before_dispatch(self):
        for args in [('run', '--json'), ('run', '--stable'), ('session',), ('mcp',),
                     ('ask', '--send-codex'), ('save',), ('start',), ('commands',)]:
            self.invoke('--summary', *args, expected=1)
        self.assertFalse(self.home.exists())

    def test_temporary_hold_and_control_characters(self):
        report = dict(status='waiting', retained=False, outputs={},
                      issues=[dict(node='bad\n\x1b[31m', status='waiting', error='PRIVATE')])
        text = cli_human.render('run', report)
        self.assertIn('did not keep', text)
        self.assertIn('--home DIR', text)
        self.assertNotIn('PRIVATE', text)
        self.assertNotIn('bad\n', text)
        self.assertNotIn('\x1b', text)

    def test_handoff_summaries_keep_private_fields_out(self):
        receipt = 'b' * 64
        args = dict(note='PRIVATE', token='TOKEN', command='approve', node='gate', id='run')
        record = dict(receipt=receipt, status='pending', arguments=args)
        for op, result, expected in [
                ('handoff-submit', record, 'Studio did not apply it'),
                ('handoff-open', record, 'Suggested action  approve'),
                ('handoff-open', dict(record, status='unavailable'), 'Decision  unavailable'),
                ('handoff-list', dict(items=[record], warnings=['Partial list']), 'unchecked  ' + receipt)]:
            with patch('bridge.Session') as session:
                session.return_value.call.return_value = result
                text = self.invoke(op, '--summary')
                session.return_value.call.assert_called_once_with(op, {})
            self.assertIn(expected, text)
            self.assertIn(receipt, text)
            self.assertNotIn('PRIVATE', text)
            self.assertNotIn('TOKEN', text)
            if op == 'handoff-list':
                self.assertIn('Partial list', text)
            if result.get('status') == 'unavailable':
                self.assertNotIn('approve', text)
        partial = cli_human.render('handoff-list', dict(items=[], warnings=['Unreadable']))
        self.assertNotIn('No saved suggestions', partial)
