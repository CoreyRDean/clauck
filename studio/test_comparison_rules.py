"""Connected comparisons use wire order even after a portable round trip."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from examples import cycle, node
import graph
import mcp
import portable
import rehearsal
from test_mcp import request


def pair(op, kind='check', data_type='text'):
    return cycle('Compare', [
        node('z', 'Original', 'input', 0, out=data_type),
        node('a', 'Comparison', 'input', 0, 370, out=data_type),
        node('test', 'Test', kind, 1, out='boolean' if kind == 'script' else data_type,
             op=op, arg=''),
    ], [('z', 'test'), ('a', 'test')])


class ComparisonRules(unittest.TestCase):
    def test_negation_is_exact(self):
        for op, arg, yes, no in [
            ('empty', '', '', ' '), ('empty', '', [], [0]), ('empty', '', {}, {'a': False}),
            ('not_equals', '', ' ', ''), ('not_equals', 'Red', 'red', 'Red'),
            ('not_contains', ' Red ', 'Red', 'A Red Letter'),
        ]:
            out = {str: 'text', list: 'array', dict: 'object'}[type(yes)]
            step = node('test', 'Test', 'check', 1, out=out, op=op, arg=arg)
            cycle('Check', [node('x', 'X', 'input', 0, out=out), step], [('x', 'test')])
            self.assertEqual(graph.compute(step, {'x': yes}), yes)
            with self.assertRaises(ValueError):
                graph.compute(step, {'x': no})
        for value in (False, 0):
            step = node('test', 'Test', 'check', 1, out='boolean' if value is False else 'number',
                        op='empty', arg='')
            with self.assertRaises(ValueError):
                graph.compute(step, {'x': value})

    def test_invalid_rules_never_turn_failures_into_success(self):
        for op, arg in [('not_contains', ' \n'), ('not_schema', ''), ('not_sources', '')]:
            step = node('test', 'Test', 'check', 1, op=op, arg=arg)
            with self.assertRaises(ValueError):
                cycle('Check', [node('x', 'X', 'input', 0), step], [('x', 'test')])
            with self.assertRaises(ValueError):
                graph.compute(step, {'x': arg})

    def test_both_modes_comparison_and_types(self):
        for op, data_type, first, matching, failing in [
            ('equals_input', 'object', {'y': 0, 'x': 1}, {'x': 1, 'y': 0}, {'y': False, 'x': 1}),
            ('not_equals_input', 'array', [1, 2], [2, 1], [1, 2]),
            ('equals_input', 'boolean', False, False, True),
            ('not_equals_input', 'number', 0, 1, 0),
            ('contains_input', 'text', 'a Blue day', ' Blue ', 'blue'),
            ('not_contains_input', 'text', 'a Blue day', 'blue', ' Blue '),
        ]:
            for kind in ('check', 'script'):
                step = pair(op, kind, data_type)['nodes'][-1]
                result = graph.compute(step, dict(z=first, a=matching))
                if kind == 'check':
                    self.assertEqual(result, first)
                    with self.assertRaises(ValueError):
                        graph.compute(step, dict(z=first, a=failing))
                else:
                    self.assertIs(result, True)
                    self.assertIs(graph.compute(step, dict(z=first, a=failing)), False)

    def test_reject_invalid_wiring_and_partial_inputs(self):
        for kind in ('check', 'script'):
            for change, reason in [
                (lambda g: g['edges'].pop(), 'two'),
                (lambda g: g['edges'][1].update({'from': 'z'}), 'different'),
                (lambda g: g['nodes'][-1]['config'].update(arg='unused'), 'arg'),
                (lambda g: (g['edges'][1].update(type='number'), g['nodes'][1].update(out='number')), 'same type'),
                (lambda g: g['edges'].append(dict(g['edges'][0], port='third')), 'two'),
            ]:
                g = pair('not_equals_input', kind)
                change(g)
                with self.assertRaisesRegex(ValueError, reason):
                    graph.validate(g)
            step = pair('not_contains_input', kind)['nodes'][-1]
            for values in [{}, {'z': 'x'}, {'z': 'x', 'a': ' '}, {'z': 'x', 'a': 0}]:
                with self.assertRaises(ValueError):
                    graph.compute(step, values)
            g = pair('not_equals_input', kind, 'boolean')
            g['edges'][1]['when'] = 'true'
            result = rehearsal.request(dict(graph=g, inputs=dict(z=True, a=False)))
            self.assertEqual(result['steps'][-1]['status'], 'failed')

    def test_script_branches_in_rehearsal_and_execution(self):
        g = pair('not_contains_input', 'script')
        for route in ('true', 'false'):
            g['nodes'].append(node(route, route, 'script', 2, out='boolean', op='identity', arg=''))
            g['edges'].append(dict(to=route, port='result', type='boolean', when=route, **{'from': 'test'}))
        for phrase, expected in [('RED', True), ('Red', False)]:
            inputs = dict(z='Red fox', a=phrase)
            code, report = portable.run(g, inputs)
            self.assertEqual(code, 0)
            branch = str(expected).lower()
            self.assertEqual(report['outputs'], {branch: expected})
            preview = rehearsal.request(dict(graph=g, inputs=inputs))
            statuses = {step['id']: step['status'] for step in preview['steps']}
            self.assertEqual(statuses[branch], 'completed')
            self.assertEqual(statuses[str(not expected).lower()], 'skipped')
        code, report = portable.run(g, dict(z='Red fox', a=' '))
        self.assertEqual(code, 3)
        self.assertEqual(report['outputs'], {})

    def test_rehearsal_cli_and_mcp(self):
        g = pair('contains_input')
        inputs = dict(a='Blue', z='Blue Sky')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'pair.json'
            path.write_bytes(graph.encode(g))
            cli = Path(__file__).resolve().with_name('cli.py')
            reply = subprocess.run([sys.executable, '-B', cli, 'run', '--json', '--graph', path, '--input', '-'],
                                   input=graph.encode(inputs), capture_output=True, timeout=20,
                                   env=dict(os.environ, HOME=tmp, TMPDIR=tmp, PYTHONDONTWRITEBYTECODE='1'))
            self.assertEqual(reply.returncode, 0, reply.stderr)
            self.assertEqual(json.loads(reply.stdout)['outputs'], {'test': 'Blue Sky'})
            sink = io.BytesIO()
            frame = request('tools/call', 1, name='studio_rehearse', arguments=dict(graph=g, inputs=inputs))
            mcp.serve(home=Path(tmp) / 'studio', source=io.BytesIO(frame), sink=sink)
            result = json.loads(sink.getvalue())['result']['structuredContent']
            self.assertEqual(result['steps'][-1]['output'], 'Blue Sky')
        g['edges'].reverse()
        self.assertEqual(rehearsal.request(dict(graph=g, inputs=inputs))['steps'][-1]['status'], 'failed')
