"""Exercise the onboarding examples with Studio's local builder and pure graph operations."""
from pathlib import Path
import unittest

import builder
import examples
import graph


class FirstStepExamples(unittest.TestCase):
    def check_chain(self, cycle, operations):
        graph.validate(cycle)
        self.assertEqual(graph.effects(cycle), [])
        source, middle, last = cycle['nodes']
        self.assertEqual((source['kind'], source['out']), ('input', 'text'))
        self.assertEqual([(node['kind'], node['config']['op'], node['out'])
                          for node in (middle, last)], operations)
        self.assertCountEqual([(e['from'], e['to'], e['when']) for e in cycle['edges']],
                              [(source['id'], middle['id'], 'always'),
                               (middle['id'], last['id'], 'always')])
        return middle, last

    def test_empty_canvas_prompt_proposes_a_local_character_count(self):
        page = Path(__file__).with_name('web') / 'empty.js'
        prompt = 'Trim text, then count characters'
        self.assertIn(prompt, page.read_text(encoding='utf-8'))
        blank = dict(format=1, name='Untitled graph', version='1.0.0', nodes=[], edges=[], packages={})
        before = graph.digest(blank)
        unclear = builder.local(blank, prompt + ', then improvise')
        self.assertTrue(unclear['question'])
        self.assertEqual(graph.digest(unclear['graph']), before)
        proposal = builder.local(blank, prompt)
        self.assertEqual(proposal['base'], before)
        self.assertEqual(graph.digest(blank), before)
        self.assertFalse(proposal['question'])
        trim, count = self.check_chain(proposal['graph'],
                                       [('script', 'trim', 'text'), ('script', 'count', 'number')])
        value = graph.compute(trim, {'value': '  A B  '})
        self.assertEqual(graph.compute(count, {'value': value}), 3)

    def test_clean_text_keeps_inner_spaces_and_rejects_a_blank_title(self):
        (cycle, sample), = [(g, s) for g, s in examples.entries() if g['name'] == 'Clean text']
        trim, check = self.check_chain(cycle, [('script', 'trim', 'text'), ('check', 'nonempty', 'text')])
        key = cycle['nodes'][0]['id']
        self.assertEqual(set(sample['inputs']), {key})
        for title in (sample['inputs'][key], '  Two  words  '):
            value = graph.compute(trim, {key: title})
            self.assertEqual(graph.compute(check, {trim['id']: value}), title.strip())
        with self.assertRaises(ValueError):
            graph.compute(check, {trim['id']: graph.compute(trim, {key: '   '})})
