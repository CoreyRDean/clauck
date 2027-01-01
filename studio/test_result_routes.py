"""Static result routes. All jobs below are synthetic. No model or Script runs."""
import itertools
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import dynamic_cycle
import engine
from examples import cycle, node
import graph
import inspection
import rehearsal
import run_to
from test_api_call import node as sample_api
from test_dynamic_cycle import request
from test_required_results import required


def report(g):
    return inspection.summary(g).get('resultRoutes', [])


def merge(first='only-true', second='only-false', *, author=True, finish=True):
    nodes = [node('flag', 'Send long edition', 'input', 0, out='boolean'),
             node('brief', 'Topic', 'input', 0, 400)]
    edges = [('flag', 'merge', 'long', first), ('flag', 'merge', 'short', second)]
    if author:
        nodes.append(node('author', 'Write', 'agent', 1, out='object',
                          prompt='Summarize the topic.', fields=['text']))
        edges.append(('brief', 'author'))
    nodes.append(node('merge', 'Assemble the release', 'script', 2, out='object', op='collect', arg=''))
    edges.append(('author' if author else 'brief', 'merge', 'body'))
    if finish:
        nodes.append(required('finish', 'object'))
        edges.append(('merge', 'finish'))
    return cycle('Notice', nodes, edges)


def child(single=True):
    items = [node('flag', 'Flag', 'input', 0, out='boolean'),
             node('read', 'Draft', 'agent', 1, out='object', prompt='Write a title.', fields=['text']),
             node('name', 'Title', 'script', 2, op='field', arg='text'),
             node('has', 'Has A', 'script', 3, out='boolean', op='contains', arg='A'),
             required(out='boolean')]
    edges = [('flag', 'read', 'yes', 'only-true'), ('flag', 'read', 'no', 'only-false'),
             ('read', 'name'), ('name', 'has'), ('has', 'ready')]
    if not single:
        items.append(node('second', 'Alternate', 'input', 0, 360, out='boolean'))
        edges.append(('second', 'read'))
    return cycle('Inner', items, edges)


def wrap(part, when='always', count=None, other=None):
    config = dict(pin=graph.digest(part))
    if count is not None:
        config['limit'] = count
    nodes = [node('x', 'X', 'input', 0, out='boolean'),
             node('part', 'Child', 'repeat' if count is not None else 'cycle', 1, out='boolean', **config)]
    wires = [('x', 'part', 'flag', when)]
    if other:
        nodes.append(node('y', 'Y', 'input', 0, 360, out='boolean'))
        wires.append(('y', 'part', 'second', other))
    return cycle('Parent', nodes, wires, [part])


class Routes(unittest.TestCase):
    def test_all_boolean_wire_pairs_against_rehearsal(self):
        modes = ['always', 'true', 'false', 'only-true', 'only-false']
        for a, b in itertools.product(modes, repeat=2):
            with self.subTest(a=a, b=b):
                g = merge(a, b, author=False)
                ends = [rehearsal.preview(g, dict(flag=value, brief='A'))['status'] for value in (True, False)]
                impossible = ends == ['failed', 'failed']
                self.assertEqual(impossible, {a, b} == {'only-false', 'only-true'})
                self.assertEqual(bool(report(g)), impossible)
                self.assertEqual(any(r['blocked'] for r in report(merge(a, b))), impossible)
                self.assertFalse(report(merge(a, b, finish=False)))

    def test_one_conflict_and_an_independent_milestone(self):
        g = merge()
        expected = graph.digest(g)
        issue, = report(g)
        self.assertEqual((issue['node'], issue['source'], issue['conflict'], issue['flag']),
                         ('finish', 'merge', 'merge', 'flag'))
        self.assertTrue(issue['blocked'])
        self.assertNotIn('resultRoutes', run_to.plan(dict(graph=g, target='author'))['plan'])
        self.assertEqual(run_to.plan(dict(graph=g, target='finish'))['plan']['resultRoutes'], [issue])
        self.assertEqual(graph.digest(g), expected)
        self.assertFalse(report(merge(author=False))[0]['blocked'])

    def test_app_and_engine_stop_before_work_and_recover_old_occurrences(self):
        g = merge()
        values = dict(flag=True, brief='Private value')
        invoke = Mock(side_effect=AssertionError('No model'))
        with tempfile.TemporaryDirectory() as home:
            host = app.Studio(Path(home), invoke)
            try:
                store = host.engine
                stamp = 'a'*32
                for op in (lambda: host.request('start', dict(graph=g, inputs=values, grants=['inference'])),
                           lambda: store.create_once(g, values, ['inference'], stamp)):
                    with self.assertRaisesRegex(ValueError, 'merge requires flag to be both') as caught:
                        op()
                    self.assertNotIn('Private', str(caught.exception))
                    self.assertFalse(store._path(stamp).exists())
                with patch('result_routes.missing', return_value=[]):
                    key, new = store.create_once(g, values, ['inference'], stamp)
                self.assertTrue(new)
                old = store._path(stamp).read_bytes()
                self.assertEqual(store.create_once(g, values, ['inference'], stamp), (key, False))
                self.assertEqual(old, store._path(stamp).read_bytes())
                self.assertRaises(ValueError, store.create_once, g, dict(values, flag=False), ['inference'], stamp)
            finally:
                host.stop()
        invoke.assert_not_called()

    def test_child_activation_and_repeats(self):
        one = child()
        self.assertTrue(report(wrap(one))[0]['blocked'])
        self.assertTrue(report(wrap(one, 'only-true'))[0]['conditional'])
        self.assertFalse(report(wrap(one, 'only-true'))[0]['blocked'])
        self.assertEqual(report(wrap(one, count=0)), [])
        self.assertTrue(report(wrap(one, count=2))[0]['blocked'])
        many = child(False)
        self.assertTrue(report(wrap(many, 'true', other='always'))[0]['blocked'])
        self.assertFalse(report(wrap(many, 'true', other='false'))[0]['blocked'])

    def test_a_deliberate_stop_keeps_the_warning_advisory(self):
        from test_halts import stop
        g = merge()
        g['nodes'].append(stop())
        g['edges'].append(dict(g['edges'][0], to='stop', when='true'))
        issue, = report(graph.validate(g))
        self.assertTrue(issue['conditional'])
        self.assertFalse(issue['blocked'])

    def test_an_inactive_child_owes_no_result(self):
        g = wrap(child())
        g['nodes'].insert(1, node('never', 'Unavailable choice', 'script', 1, out='boolean',
                                  op='contains', arg='x'))
        g['nodes'].insert(1, node('name', 'Text', 'input', 0, 480))
        g['nodes'].insert(2, node('choice', 'Which edition', 'script', 1, op='template', arg='{name}'))
        g['edges'] = [
            {'from':'name', 'to':'choice', 'type':'text', 'port':'name', 'when':'always'},
            {'from':'choice', 'to':'never', 'type':'text', 'port':'name', 'when':'always'},
            {'from':'never', 'to':'part', 'type':'boolean', 'port':'flag', 'when':'always'},
        ] + [{'from':'x', 'to':'choice', 'type':'boolean', 'port':f'test{i}', 'when':when}
             for i, when in enumerate(('only-true', 'only-false'))]
        self.assertEqual(report(graph.validate(g)), [])

    def test_dynamic_proposal_and_read_only_history(self):
        parent = request(out='boolean', allowInference=True, allowScripts=True)
        g = child()
        with self.assertRaisesRegex(ValueError, 'both true and false'):
            dynamic_cycle.admit(parent, 'boolean', g)
        dynamic_cycle.admit(parent, 'boolean', g, recorded=True)

    def test_forwarding_does_not_conflate_two_different_flags(self):
        g = merge()
        g['nodes'].insert(2, node('copy', 'Same value', 'script', 1, out='boolean', op='identity', arg=''))
        g['edges'][1]['from'] = 'copy'
        g['edges'].append(dict(g['edges'][0], to='copy', when='always'))
        self.assertTrue(report(graph.validate(g))[0]['blocked'])
        g['nodes'][2] = node('copy', 'Other choice', 'input', 0, out='boolean')
        g['edges'].pop()
        self.assertEqual(report(graph.validate(g)), [])

    def test_named_script_and_api_ports_cannot_compensate_for_each_other(self):
        items = [node('flag', 'Flag', 'input', 0, out='boolean'),
                 node('left', 'Left', 'script', 1, op='template', arg='A'),
                 node('right', 'Right', 'script', 1, 360, op='template', arg='B')]
        edges = [('flag', 'left', 'enable', 'only-true'), ('flag', 'right', 'enable', 'only-false'),
                 ('left', 'worker', 'item'), ('right', 'worker', 'other'), ('worker', 'ready')]
        for operation in [node('worker', 'Script', 'program', 2, language='python', source='print(1)',
                               stdin='item', argv=['other'], maxBytes=1024, timeout=5),
                          dict(sample_api(headers={'X-Title': '{other}'}), id='worker', label='Sample', x=820, y=160)]:
            with self.subTest(kind=operation['kind']):
                g = cycle('Only one side', items + [operation, required(out=operation['out'])], edges)
                self.assertEqual(report(g)[0]['flag'], 'flag')
                cfg = operation['config']
                if operation['kind'] == 'program':
                    cfg['argv'] = []
                else:
                    cfg['headers'] = {}
                self.assertEqual(report(graph.validate(g)), [])
