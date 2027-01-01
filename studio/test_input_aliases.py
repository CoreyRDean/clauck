"""Format 1 input aliases remain readable, but new wires use child IDs."""
from contextlib import redirect_stdout
import io
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import bridge
import cli
import graph
import mcp
from examples import cycle, node


class InputAliases(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.invoke = Mock(side_effect=AssertionError('Unexpected model request'))
        self.studio = app.Studio(home.name, self.invoke)
        self.addCleanup(self.studio.stop)
        self.child = cycle('Clean', [
            node('raw', 'Raw', 'input', 0),
            node('trim', 'Trim', 'script', 1, op='trim', arg=''),
        ], [('raw', 'trim')])
        self.pin = graph.digest(self.child)

    def test_aliases_in_skipped_child_and_parent_across_clients(self):
        body = cycle('Body', [
            node('text', 'Text', 'input', 0),
            node('clean', 'Clean', 'cycle', 1, pin=self.pin),
        ], [('text', 'clean', 'old')], [self.child])
        pin = graph.digest(body)
        source = cycle('Parent', [
            node('value', 'Value', 'input', 0),
            node('loop', 'Repeat', 'repeat', 1, pin=pin, limit=0),
            node('write', 'Write', 'agent', 2, out='object', prompt='Write', fields=['title']),
        ], [('value', 'loop'), ('loop', 'write')], [body])
        data = dict(graph=source)
        before = graph.digest(source)
        result = self.studio.request('validate', data)
        session = bridge.Session(actor='cli')
        session.studio = self.studio
        args = cli.parser().parse_args(['--json', 'validate', '--input', '-'])
        output = io.StringIO()
        with patch('sys.stdin', io.BytesIO(graph.encode(data))), redirect_stdout(output):
            self.assertEqual(0, cli.dispatch(session, args))
        self.assertEqual(result, graph.loads(output.getvalue()))
        tools = mcp.StudioTools(self.studio.home)
        tools.session = bridge.Session(actor='mcp')
        tools.session.studio = self.studio
        self.assertEqual(result, tools.call_tool('studio_validate', data)['structuredContent'])
        self.assertEqual(before, result['digest'])
        self.assertEqual(before, graph.digest(source))
        self.assertEqual(result['plan']['turns'], 1)
        self.invoke.assert_not_called()
        self.assertEqual(list(self.studio.runs.iterdir()), [])
        self.assertCountEqual(result['plan']['inputAliases'], [
            dict(node='loop', kind='repeat', port='value', expected='text', pin=pin, graphDigest=before),
            dict(node='clean', kind='cycle', port='old', expected='raw', pin=self.pin, graphDigest=pin),
        ])

    def test_reconnect_and_run(self):
        for kind in ('cycle', 'repeat'):
            config = dict(pin=self.pin)
            if kind == 'repeat':
                config['limit'] = 1
            source = cycle('Parent', [
                node('value', 'Value', 'input', 0),
                node('step', 'Step', kind, 1, **config),
            ], [('value', 'step', 'legacy')], [self.child])
            before = graph.digest(source)
            def edit(*changes):
                return self.studio.request('graph-edit', dict(graph=source, expected=before,
                                                              changes=list(changes)))

            moved = edit(dict(op='move', id='step', x=30, y=40))
            self.assertEqual(moved['graph']['edges'], source['edges'])
            remove = dict(op='disconnect', to='step', port='legacy')
            wire = source['edges'][0]
            with self.assertRaisesRegex(ValueError, 'Change 2.*raw'):
                edit(remove, dict(op='connect', edge=dict(wire, port='typo')))
            fixed = edit(remove, dict(op='connect', edge=dict(wire, port='raw')))['graph']
            self.assertEqual(graph.digest(source), before)
            self.assertEqual(self.studio.request('validate', dict(graph=fixed))['plan']['inputAliases'], [])
            for g in (source, fixed):
                engine = self.studio.engine
                key = engine.create(g, {'value': '  hi  '}, [], call_limit=0)
                self.assertEqual(engine.advance(key)['states']['step']['output'], 'hi')
            self.invoke.assert_not_called()

    def test_multi_input_ids_are_required_even_on_import(self):
        pair = cycle('Pair', [node(k, k, 'input', 0) for k in ('left', 'right')], [])
        source = cycle('Parent', [
            node('value', 'Value', 'input', 0),
            node('step', 'Step', 'cycle', 1, out='object', pin=graph.digest(pair)),
        ], [('value', 'step', 'left'), ('value', 'step', 'right')], [pair])
        self.assertEqual(self.studio.request('validate', dict(graph=source))['plan']['inputAliases'], [])
        change = dict(op='connect', edge=dict(source['edges'][0], port='typo'))
        with self.assertRaisesRegex(ValueError, 'Change 2.*left.*right'):
            self.studio.request('graph-edit', dict(graph=source, expected=graph.digest(source),
                changes=[dict(op='disconnect', to='step', port='left'), change]))
        source['edges'][0]['port'] = 'typo'
        with self.assertRaisesRegex(ValueError, 'left.*right'):
            self.studio.request('validate', dict(graph=source))
        self.invoke.assert_not_called()
