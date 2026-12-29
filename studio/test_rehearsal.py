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
        self.assertEqual(trial['steps'][0]['output'], 'mint!!')
        self.assertEqual({s['id'] for s in trial['steps']}, {'text', 'trim', 'check', 'mark'})
        self.assertEqual(whole['status'], 'blocked')
        self.assertEqual(whole['steps'][0]['status'], 'blocked')
        self.assertNotIn('output', whole['steps'][0])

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
