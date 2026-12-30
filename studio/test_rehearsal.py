"""Rehearse only supplied data. No workspace, inference or scheduling."""
import copy
import unittest
from unittest.mock import patch

import graph
import rehearsal
from examples import cycle, node


def tidy():
    return cycle('Prepare a label', [
        node('text', 'Label', 'input', 0),
        node('trim', 'Trim', 'script', 1, op='trim', arg=''),
        node('check', 'Check', 'check', 2, op='nonempty', arg=''),
        node('mark', 'Mark', 'loop', 3, op='append', arg='!', until='!!', limit=2),
        node('extra', 'Independent', 'input', 0, 320, out='number'),
    ], [('text', 'trim'), ('trim', 'check'), ('check', 'mark')])


class Rehearsal(unittest.TestCase):
    def test_equals_ignores_only_an_unrelated_unwired_check(self):
        g = cycle('Try equals', [
            node('word', 'Word', 'input', 0),
            node('equal', 'Equals text', 'script', 1, out='boolean', op='equals', arg='mint')
        ], [('word', 'equal')])
        g['nodes'].insert(0, node('check', 'Check', 'check', 2, op='nonempty', arg=''))
        original = copy.deepcopy(g)
        request = dict(graph=g, rawInputs={'word': 'mint'}, target='equal')
        with patch('engine.Engine', side_effect=AssertionError), patch('intake.capture', side_effect=AssertionError):
            result = rehearsal.request(request)
            self.assertEqual(result['status'], 'completed')
            self.assertEqual([s['id'] for s in result['steps']], ['word', 'equal'])
            self.assertIs(result['steps'][-1]['output'], True)
            self.assertIs(rehearsal.preview(g, {'word': 'tea'}, target='equal')['steps'][-1]['output'], False)
        self.assertEqual(g, original)
        for target in (None, 'check'):
            with self.assertRaisesRegex(ValueError, 'check: connect an input'):
                rehearsal.request(dict(request, target=target))
        with self.assertRaisesRegex(ValueError, 'check: connect an input'):
            graph.validate(g)
        for change in [{'grants': ['inference']}, {'rawInputs': {'check': 'mint'}}, {'target': 'missing'}]:
            with self.assertRaises(ValueError):
                rehearsal.request({**request, **change})
        g['edges'][0]['from'] = 'check'
        with self.assertRaisesRegex(ValueError, 'check: connect an input'):
            rehearsal.request(request)
        g['edges'][0]['from'] = 'word'
        g['edges'].append({'from':'word', 'to':'check', 'port':'word', 'type':'text', 'when':'always'})
        self.assertEqual(rehearsal.request(dict(request, target=None))['status'], 'completed')

    def test_unwired_check_still_costs_bytes_and_expanded_nodes(self):
        child = cycle('Inner', [node('value', 'Value', 'input', 0)], [])
        g = cycle('Outer', [node('word', 'Word', 'input', 0),
                            node('nested', 'Nested', 'cycle', 1, pin=graph.digest(child))],
                  [('word', 'nested')], [child])
        loose = node('check', 'Check', 'check', 2, op='nonempty', arg='')
        g['nodes'].append(loose)
        with patch.object(graph, 'LIMIT', len(graph.encode(g))-1), self.assertRaisesRegex(ValueError, 'Graph exceeds'):
            rehearsal.preview(g, {}, target='word')
        g['nodes'].append(loose.copy())
        with self.assertRaisesRegex(ValueError, 'duplicate node ID'):
            rehearsal.preview(g, {}, target='word')
        g['nodes'].pop()
        g['nodes'].extend(dict(loose, id='check'+str(i)) for i in range(252))
        self.assertEqual(rehearsal.preview(g, {'word':'ok'}, target='word')['status'], 'completed')
        g['nodes'].append(dict(loose, id='overflow'))
        with self.assertRaisesRegex(ValueError, '256 expanded nodes'):
            rehearsal.preview(g, {}, target='word')
        g['nodes'].pop()
        child['name'] = 'Changed'
        with self.assertRaisesRegex(ValueError, 'changed package'):
            rehearsal.preview(g, {}, target='word')

    def test_target_and_partial_inputs_without_any_dispatch(self):
        g = tidy()
        g['nodes'].reverse()
        before = copy.deepcopy(g)
        inputs = {'text': '  mint  '}
        with patch('engine.Engine', side_effect=AssertionError), \
             patch('subprocess.Popen', side_effect=AssertionError), \
             patch('intake.capture', side_effect=AssertionError), \
             patch('builtins.open', side_effect=AssertionError):
            trial = rehearsal.request(dict(graph=g, rawInputs=inputs, target='mark'))
            whole = rehearsal.preview(g, inputs)
        self.assertEqual(g, before)
        self.assertEqual(inputs, {'text': '  mint  '})
        self.assertEqual(trial['status'], 'completed')
        self.assertEqual(trial['mode'], 'rehearsal')
        self.assertEqual([s['id'] for s in trial['steps']], ['text', 'trim', 'check', 'mark'])
        self.assertEqual(trial['steps'][-1]['output'], 'mint!!')
        self.assertEqual({s['id'] for s in trial['steps']}, {'text', 'trim', 'check', 'mark'})
        self.assertEqual(whole['status'], 'blocked')
        self.assertEqual(whole['steps'][0]['status'], 'blocked')
        self.assertNotIn('output', whole['steps'][0])

    def test_object_input_before_earlier_created_schema_check(self):
        contract = dict(version=1, schema=dict(type='object', additionalProperties=False,
                        properties={'title': {'type': 'string'}}, required=['title']))
        g = cycle('Read object', [
            node('check', 'Check', 'check', 1, out='object', op='schema', arg=graph.encode(contract).decode()),
            node('data', 'Input', 'input', 0, out='object'),
        ], [('data', 'check')])
        for values, expected in [({'data':'{"title":"ok"}'}, 'completed'), ({'data':'{}'}, 'failed'),
                                 ({}, 'blocked')]:
            report = rehearsal.request(dict(graph=g, rawInputs=values, target='check'))
            self.assertEqual([s['id'] for s in report['steps']], ['data', 'check'])
            self.assertEqual(report['steps'][1]['status'], expected)
        # Sorting cannot change which output was omitted at the display limit.
        value = {'title': 'ok'}
        with patch.object(rehearsal, 'DISPLAY_BYTES', len(graph.encode(value))):
            first, second = rehearsal.preview(g, {'data': value})['steps']
        self.assertTrue(first['outputOmitted'])
        self.assertEqual(second['output'], value)

    def test_ready_peers_keep_saved_order_even_with_samples_and_skips(self):
        g = cycle('Route', [
            node('gate', 'Approve', 'human', 2, out='object', prompt='Proceed?'),
            node('write', 'Write', 'agent', 1, out='object', prompt='Draft.', fields=['title']),
            node('hold', 'Wait', 'script', 1, out='boolean', op='identity', arg=''),
            node('ready', 'Ready', 'input', 0, out='boolean'),
        ], [('ready','hold','no','false'), ('ready','write','yes','true'), ('write','gate')])
        for ready, expected in [(True, [('write','simulated'), ('gate','blocked'), ('hold','skipped')]),
                                (False, [('write','skipped'), ('gate','skipped'), ('hold','completed')])]:
            report = rehearsal.preview(g, {'ready': ready}, samples={'write': {'title':'ok'}})
            self.assertEqual([(s['id'], s['status']) for s in report['steps']],
                             [('ready','completed')] + expected)

    def test_failure_and_recovery(self):
        g = tidy()
        bad = rehearsal.preview(g, {'text': '   ', 'extra': 0})
        self.assertEqual(bad['status'], 'failed')
        self.assertEqual([s['status'] for s in bad['steps']],
                         ['completed', 'completed', 'failed', 'blocked', 'completed'])
        self.assertEqual(bad['steps'][-1]['output'], 0)
        wrong = rehearsal.preview(g, {'text': False}, target='text')
        self.assertEqual(wrong['status'], 'failed')
        g['nodes'][3]['config']['limit'] = 1
        self.assertEqual(rehearsal.preview(g, {'text': 'mint'}, target='mark')['status'], 'failed')
        ok = rehearsal.preview(g, {'text': 'mint!', 'extra': 0})
        self.assertEqual(ok['status'], 'completed')
        self.assertEqual(ok['steps'][3]['output'], 'mint!!')
        self.assertFalse(ok['simulated'])

    def test_closed_request_and_raw_json(self):
        g = tidy()
        for changes in [dict(target='unknown'), dict(inputs={}), dict(grants=['inference']),
                        dict(rawInputs={'extra': '9007199254740992'}), dict(rawInputs={'extra': 'NaN'}),
                        dict(rawInputs={'unknown': 'text'}), dict(reference='local'),
                        dict(samples={}, rawSamples={}), dict(rawSamples={'trim': '{}'})]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                rehearsal.request({**dict(graph=g, rawInputs={}), **changes})
        sample = cycle('Draft', [
            node('idea', 'Idea', 'input', 0),
            node('draft', 'Write', 'agent', 1, out='object', prompt='Draft.', fields=['title'])
        ], [('idea', 'draft')])
        data = dict(graph=sample, rawInputs={'idea': 'mint'})
        with self.assertRaises(ValueError):
            rehearsal.request(dict(data, rawSamples={'draft': '{"title":"one","title":"two"}'}))
        reply = rehearsal.request(dict(data, rawSamples={'draft': '{"title":"Mint"}'}))
        self.assertTrue(reply['simulated'])
        self.assertEqual(reply['status'], 'simulated')
        self.assertEqual(reply['steps'][-1]['output'], {'title':'Mint'})

    def test_preview_limits_do_not_substitute_truncated_input(self):
        data = {'text':'mint', 'extra':0}
        with patch.object(rehearsal, 'STEP_BYTES', 2):
            report = rehearsal.preview(tidy(), data)
        self.assertTrue(report['steps'][0]['outputOmitted'])
        self.assertNotIn('output', report['steps'][0])
        self.assertEqual(report['steps'][3]['outputBytes'], len(graph.encode('mint!!')))
        with patch.object(rehearsal, 'WORK_BYTES', 5):
            held = rehearsal.preview(tidy(), data)
        self.assertEqual(held['status'], 'blocked')
        self.assertFalse(any(s['id']=='mark' and 'output' in s for s in held['steps']))


if __name__ == '__main__':
    unittest.main()
