"""Check nested input validation and loop results against offline execution."""
import tempfile
import unittest

import engine
import graph
import rehearsal
from examples import cycle, node


class NestedRehearsal(unittest.TestCase):
    def test_required_text_inside_a_repeated_pinned_cycle(self):
        inner = cycle('Mark twice', [
            node('word', 'Required word', 'input', 0, required=True),
            node('mark', 'Append marks', 'loop', 1, op='append', arg='!', until='', limit=2),
        ], [('word', 'mark')])
        body = cycle('Apply marks', [
            node('text', 'Text', 'input', 0),
            node('apply', 'Apply', 'cycle', 1, pin=graph.digest(inner)),
        ], [('text', 'apply')], [inner])
        outer = cycle('Repeat', [
            node('seed', 'Seed', 'input', 0),
            node('repeat', 'Repeat twice', 'repeat', 1, pin=graph.digest(body), limit=2),
        ], [('seed', 'repeat')], [body])

        for seed, expected in [('mint', 'completed'), (' \t', 'failed')]:
            with self.subTest(seed=seed), tempfile.TemporaryDirectory() as directory:
                inputs = {'seed': seed}
                preview = rehearsal.preview(outer, inputs, target='repeat')
                runtime = engine.Engine(directory, None)
                run = runtime.advance(runtime.create(outer, inputs, []))
                self.assertEqual(run['status'], expected)
                self.assertEqual(preview['status'], expected)
                self.assertFalse(preview['simulated'])
                step = next(s for s in preview['steps'] if s['id'] == 'repeat')
                if expected == 'completed':
                    self.assertEqual(run['states']['repeat']['output'], 'mint!!!!')
                    self.assertEqual(step['output'], run['states']['repeat']['output'])
                else:
                    invalid = run['states']['repeat:1/apply/word']
                    self.assertEqual(invalid['status'], 'failed')
                    self.assertIn('nonblank', invalid['error'])
                    self.assertEqual(step['status'], 'blocked')
                    self.assertIn(invalid['error'], step['reason'])
                    self.assertNotIn('output', step)
                    self.assertEqual(run['states']['repeat:1/apply/mark']['attempts'], 0)
