"""Rehearse pinned children through the same typed ports used by the engine."""
import unittest

import graph
import rehearsal
from examples import cycle, node


def repeated(count):
    child = cycle('Add a mark', [
        node('word', 'Word', 'input', 0),
        node('mark', 'Add a mark', 'script', 1, op='template', arg='{word}!'),
    ], [('word', 'mark')])
    return cycle('Repeat marks', [
        node('seed', 'Seed', 'input', 0),
        node('repeat', 'Repeat', 'repeat', 1, pin=graph.digest(child), limit=count),
        node('end', 'Read result', 'script', 2, op='identity', arg=''),
    ], [('seed', 'repeat'), ('repeat', 'end')], [child])


def branching():
    child = cycle('Prepare text', [
        node('word', 'Word', 'input', 0),
        node('clean', 'Trim', 'script', 1, op='trim', arg=''),
        node('gate', 'Approval', 'human', 1, 300, prompt='Approve this text?'),
    ], [('word', 'clean'), ('word', 'gate')])
    parent = cycle('Use one outlet', [
        node('seed', 'Seed', 'input', 0),
        node('prepare', 'Prepare', 'cycle', 1, out='object', pin=graph.digest(child)),
    ], [('seed', 'prepare')], [child])
    parent['nodes'].append(node('end', 'Capitalize', 'script', 2, op='upper', arg=''))
    parent['edges'].append({'from': 'prepare', 'outlet': 'clean', 'to': 'end',
                            'type': 'text', 'port': 'title', 'when': 'always'})
    return graph.validate(parent)


class RehearsalPaths(unittest.TestCase):
    def test_repeat_passes_each_result_forward(self):
        for count in (0, 3, 25):
            with self.subTest(count=count):
                result = rehearsal.preview(repeated(count), {'seed': 'a'})
                steps = {s['id']: s for s in result['steps']}
                for key in ('repeat', 'end'):
                    self.assertEqual(steps[key]['status'], 'completed')
                    self.assertEqual(steps[key]['output'], 'a' + '!' * count)
                    self.assertFalse(steps[key]['simulated'])

    def test_zero_repeats_still_verify_the_pin(self):
        definition = repeated(0)
        child = next(iter(definition['packages'].values()))
        child['nodes'][1]['config']['arg'] = '{word}?'
        with self.assertRaises(ValueError):
            rehearsal.preview(definition, {'seed': 'a'}, target='end')

    def test_named_outlet_does_not_wait_for_unrelated_approval(self):
        definition = branching()
        definition['nodes'].reverse()
        inputs = {'seed': '  mixed Case  '}
        result = rehearsal.preview(definition, inputs, target='end')
        self.assertEqual([s['id'] for s in result['steps']], ['seed', 'end'])
        end = result['steps'][-1]
        self.assertEqual(end['status'], 'completed')
        self.assertEqual(end['output'], 'MIXED CASE')
        self.assertFalse(end['simulated'])
        definition['edges'][-1]['outlet'] = 'gate'
        blocked = rehearsal.preview(definition, inputs, target='end')
        end = next(s for s in blocked['steps'] if s['id'] == 'end')
        self.assertEqual(end['status'], 'blocked')
        self.assertNotIn('output', end)


if __name__ == '__main__':
    unittest.main()
