"""Offline rehearsal through the CLI and through a reused bridge session."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import bridge
import cli
import examples


class RehearsalCLI(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / 'absent'
        self.file = self.home.with_name('cycle.json')
        self.graph = examples.cycle('Example', [
            examples.node('graph', 'Private label', 'input', 0),
            examples.node('trim', 'Trim', 'script', 1, op='trim', arg=''),
            examples.node('check', 'Review', 'human', 2, prompt='Approve?'),
        ], [('graph', 'trim'), ('trim', 'check')])
        self.file.write_text(json.dumps(self.graph))
        self.flags = ['rehearse', '--graph', str(self.file), '--input', '-']
        self.data = {'graph': '  Private input  '}

    def test_plan_without_reading_piped_input_or_creating_a_workspace(self):
        plan = ['run-to-plan', '--graph', str(self.file), '--target', 'trim']
        result = json.loads(self.invoke(*plan, '--json', data='invalid stdin'))
        self.assertEqual([n['id'] for n in result['graph']['nodes']], ['graph','trim'])
        self.assertEqual(result, json.loads(self.invoke('run-to-plan', '--json',
                                                       data=dict(graph=self.graph, target='trim'))))
        view = self.invoke(*plan, '--summary')
        self.assertIn('through trim', view)
        self.assertIn('No steps ran', view)
        self.assertNotIn('Private label', view)
        for bad in [plan[:-2], plan + ['--target','graph'], plan + ['--input','-']]:
            self.assertIn('run-to-plan', self.invoke(*bad, code=1))

    def invoke(self, *flags, data=None, code=0):
        out, err = io.StringIO(), io.StringIO()
        raw = data if type(data) is str else json.dumps(self.data if data is None else data)
        with patch.object(bridge.app, 'Studio', side_effect=AssertionError('Opened workspace')), \
                patch('sys.stdin', io.StringIO(raw)), redirect_stdout(out), redirect_stderr(err):
            actual = cli.main(['--home', str(self.home), *flags])
        self.assertEqual(actual, code, err.getvalue())
        self.assertFalse(out.getvalue() if code else err.getvalue())
        self.assertFalse(self.home.exists())
        return err.getvalue() if code else out.getvalue()

    def test_target_full_request_and_summary(self):
        report = json.loads(self.invoke(*self.flags, '--target', 'trim', '--json'))
        self.assertEqual(report['status'], 'completed')
        self.assertEqual({s['id']: s['output'] for s in report['steps']},
                         dict(self.data, trim='Private input'))
        request = dict(graph=self.graph, rawInputs=self.data, target='trim')
        self.assertEqual(json.loads(self.invoke('rehearse', '--next', data=request))['result'], report)
        summary = self.invoke(*self.flags, '--summary')
        self.assertIn('blocked', summary)
        self.assertNotIn('Private', summary)
        self.assertIn('--target', cli.parser().format_help())
        self.assertIn('rawInputs', self.invoke('describe', 'rehearse', '--summary'))

    def test_supplied_replies_do_not_unlock_agent_review(self):
        data = dict(graph=examples.library()[2], inputs={'note': 'buds'},
                    samples={'classify': {'season': 'spring'}, 'draft': {'sentence': 'Buds appear.'}})
        summary = self.invoke('rehearse', '--summary', data=data)
        self.assertIn('critic  blocked', summary)
        self.assertIn('cannot perform agent reviews', summary)
        self.assertNotIn('Buds appear.', summary)

    def test_invocation_errors_are_repairable(self):
        for flags, data, expected in [
                (['validate', '--target', 'trim'], {}, 'options'),
                (self.flags + ['--target', 'trim', '--target', 'graph'], {}, 'options'),
                (self.flags + ['-i', 'Private'], {}, 'options'),
                (self.flags, '{"graph":1,"graph":2}', 'invalid_json'),
                (self.flags + ['--target', 'Private'], self.data, 'rehearsal_rejected'),
                (['rehearse'], dict(graph=self.graph, inputs={}, rawInputs={}), 'rehearsal_rejected')]:
            with self.subTest(flags=flags):
                error = json.loads(self.invoke(*flags, '--json-errors', data=data, code=1))
                self.assertEqual(error['code'], expected)
                self.assertNotIn('Private', str(error))
                self.assertTrue(error['repair'])

    def test_raw_boolean_and_typed_text_stay_distinct(self):
        data = dict(graph=examples.library()[1], target='ready')
        raw = dict(data, rawInputs={'ready': 'false'})
        typed = dict(data, inputs={'ready': False})
        result = json.loads(self.invoke('rehearse', data=raw))
        self.assertEqual(result, json.loads(self.invoke('rehearse', data=typed)))
        self.assertIs(result['steps'][0]['output'], False)
        wrong = dict(data, inputs={'ready': 'false'})
        self.assertEqual(json.loads(self.invoke('rehearse', data=wrong))['status'], 'failed')
        for value in ('NaN', '9007199254740992'):
            self.invoke('rehearse', data=dict(data, rawInputs={'ready': value}), code=1)

    def test_rejection_cannot_inject_terminal_text(self):
        self.graph['nodes'][0]['id'] = 'Private\x1b[31m\n'
        data = dict(graph=self.graph, inputs={})
        self.assertNotIn('Private', self.invoke('rehearse', '--summary', data=data, code=1))
        self.assertNotIn('\x1b', self.invoke('rehearse', data=data, code=1))

    def test_agent_sample_cannot_leak_across_session_requests(self):
        data = dict(graph=examples.library()[2], inputs={'note': 'shade'}, target='classify')
        session = bridge.Session(home=self.home, actor='mcp')
        session.studio = Mock()
        self.addCleanup(session.close)
        with patch.object(bridge.activity_store, 'append') as record:
            for samples in (dict(samples={'classify': {'season': 'summer'}}),
                            dict(rawSamples={'classify': '{"season":"summer"}'})):
                trial = session.call('rehearse', dict(data, **samples))
                self.assertEqual(trial['status'], 'simulated')
                self.assertTrue(trial['simulated'])
                self.assertEqual(session.call('rehearse', data)['status'], 'blocked')
            self.assertFalse(session.studio.mock_calls)
            record.assert_not_called()
