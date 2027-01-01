"""Keep the same text requirement in schedule requests and proposals."""
import unittest

import builder
import examples
import graph
import schedules


class RequiredTooling(unittest.TestCase):
    def setUp(self):
        self.cycle = examples.cycle('Example', [
            examples.node('title', 'Title', 'input', 0, required=True),
            examples.node('note', 'Note', 'input', 1),
        ], [])

    def test_schedule_admission(self):
        data = dict(id='example', revision=1, graph=self.cycle, grants=[], rule=dict(type='manual'),
                    confirmed=True, step=False)
        for field in ('inputs', 'rawInputs'):
            with self.subTest(field=field):
                values = dict(title=' \t\u2003', note='')
                with self.assertRaisesRegex(ValueError, 'nonblank text for title'):
                    schedules._configuration(dict(data, **{field: values}), 0)
                values['title'] = ' A '
                result = schedules._configuration(dict(data, **{field: values}), 0)
                self.assertEqual(result['id'], data['id'])
                self.assertEqual(result['inputs'], dict(title=' A ', note=''))

    def test_builder_preserves_requirement(self):
        receipts = []

        def reply(prompt, schema):
            self.assertIn('{required:true}', builder.RULES)
            current = graph.loads(prompt[len(builder.RULES):])['current']
            return dict(graph=graph.encode(current).decode(), summary='', question='Which step?'), {}

        builder.propose(self.cycle, 'Change it', reply, receipts.append)
        reopened = builder.reopen(receipts[0])
        self.assertEqual(reopened['graph'], self.cycle)
        self.assertTrue(reopened['sameInstructions'])

    def test_mcp_and_cli_start_reject_before_creating_a_run(self):
        import tempfile
        from unittest.mock import Mock
        import app
        import bridge
        import mcp

        with tempfile.TemporaryDirectory() as home:
            invoke = Mock(side_effect=AssertionError('Unexpected model request'))
            studio = app.Studio(home, invoke)
            try:
                cli = bridge.Session(actor='cli', home=home)
                tools = mcp.StudioTools(home)
                tools.session = bridge.Session(actor='mcp', home=home)
                cli.studio = tools.session.studio = studio
                for field in ('inputs', 'rawInputs'):
                    request = dict(graph=self.cycle, grants=[], occurrence='d' * 32,
                                   **{field: dict(title=' \t', note='')})
                    with self.assertRaisesRegex(ValueError, 'nonblank text for title'):
                        cli.call('start', request)
                    error = tools.call_tool('studio_start', request)
                    self.assertTrue(error['isError'])
                    self.assertIn('nonblank text for title', error['content'][0]['text'])
                self.assertEqual(list(studio.runs.iterdir()), [])
                invoke.assert_not_called()
            finally:
                studio.stop()
