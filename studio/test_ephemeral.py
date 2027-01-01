"""A one-shot run must use the same graph rules, scheduling and results as a saved run."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import engine
import examples
import graph
import portable


def repeat(child, count):
    return examples.cycle('Repeated transformation', [
        examples.node('start', 'Start', 'input', 0),
        examples.node('repeat', 'Repeat', 'repeat', 1, pin=graph.digest(child), limit=count),
    ], [('start', 'repeat')], [child])


class OneShot(unittest.TestCase):
    def compare(self, cycle, inputs):
        before = graph.digest([cycle, inputs])
        with tempfile.TemporaryDirectory() as root:
            saved_code, saved = portable.run(cycle, inputs, home=Path(root) / 'private')
        with patch.object(engine, 'fcntl', None), \
                patch.object(engine, '_lock', side_effect=AssertionError('file lock')), \
                patch.object(portable, '_journal', side_effect=AssertionError('journal')), \
                patch.object(engine.retention, 'atomic', side_effect=AssertionError('write')):
            code, report = portable.run(cycle, inputs, ephemeral=True)
        self.assertEqual(code, saved_code)
        self.assertFalse(report.pop('retained'))
        self.assertTrue(saved.pop('retained'))
        self.assertNotEqual(saved.pop('id'), report.pop('id'))
        for result in (saved, report):
            result['issues'].sort(key=lambda item: item['node'])
        self.assertEqual(report, saved)
        self.assertEqual(before, graph.digest([cycle, inputs]))
        if code:
            self.assertEqual(report['outputs'], {})
        return code, report

    def test_match_examples_and_branches(self):
        for cycle, sample in examples.entries():
            if sample and not graph.effects(cycle):
                with self.subTest(cycle=cycle['name']):
                    if graph.has_dynamic(cycle):
                        for ephemeral in (True, False):
                            with self.assertRaisesRegex(ValueError, 'review-plans'):
                                portable.run(cycle, sample['inputs'], ephemeral=ephemeral)
                    else:
                        self.compare(cycle, sample['inputs'])
        title, router, _, clean, forms = examples.library()[:5]
        self.assertEqual(self.compare(title, {'title': '  Café 🐈  '})[0], 0)
        self.assertEqual(self.compare(title, {'title': '   '})[0], 3)
        self.assertEqual(self.compare(router, {'ready': False})[0], 0)
        self.assertEqual(self.compare(router, {'ready': True})[0], 2)
        held, report = self.compare(forms, {'left': 'First', 'right': 'Second'})
        self.assertEqual((held, len(report['issues'])), (2, 2))
        for count in (0, 2, 5):
            self.compare(repeat(clean, count), {'start': '  Typed  '})

    def test_no_hidden_journal_and_no_implicit_fallback(self):
        title = examples.library()[0]
        with tempfile.TemporaryDirectory() as tmp, patch.object(engine, 'fcntl', None):
            root = Path(tmp) / 'not-created'
            with self.assertRaisesRegex(ValueError, 'POSIX'):
                engine.Engine(root, None)
            with self.assertRaisesRegex(ValueError, 'journal'):
                portable.run(title, {'title': 'test'}, home=root, ephemeral=True)
            self.assertFalse(root.exists())

    def test_reject_nested_model_invalid_input_and_over_budget(self):
        title, _, model = examples.library()[:3]
        nested = examples.cycle('Hidden model', [
            examples.node('start', 'Start', 'input', 0),
            examples.node('child', 'Child', 'cycle', 1, out='object', pin=graph.digest(model))
        ], [('start', 'child')], [model])
        for cycle, values, options in (
                (model, {'note': 'test'}, {}), (nested, {'start': 'test'}, {}),
                (title, {'title': 'text'}, {'call_limit': 1}),
                (title, {'title': 'text'}, {'max_nodes': 7}),
                (title, {'title': 7}, {})):
            with self.subTest(options=options), self.assertRaises(ValueError), \
                    patch.object(engine.Engine, '_drive', side_effect=AssertionError('dispatched')):
                portable.run(cycle, values, ephemeral=True, **options)
        with self.assertRaisesRegex(ValueError, 'grants'):
            portable._Once(model, {'note': 'no inference'})

    def test_archive_bytes_have_the_same_digest(self):
        cycle = next(g for g in examples.library() if g['name'] == 'Reading rehearsal')
        values = {'title': 'A reading list'}
        code, report = self.compare(cycle, values)
        self.assertEqual(code, 2)
        self.assertNotIn('token', json.dumps(report))
        with tempfile.TemporaryDirectory() as path:
            home = Path(path) / 'private'
            _, result = portable.run(cycle, values, home=home)
            saved = engine.Engine(home / 'runs', None).peek(result['id'])
        temporary = portable._Once(cycle, values).execute()
        self.assertIn('output', saved['states']['archive'])
        self.assertEqual(saved['states']['archive']['output'], temporary['states']['archive']['output'])

    def test_many_independent_steps_settle_once(self):
        steps = [examples.node('start', 'Start', 'input', 0)]
        wires = []
        for i in range(12):
            key = 'branch' + str(i)
            steps.append(examples.node(key, 'Branch', 'script', 1, op='upper', arg=''))
            wires.append(('start', key))
        cycle = examples.cycle('Parallel branches', steps, wires)
        code, report = self.compare(cycle, {'start': 'mint'})
        self.assertEqual(code, 0)
        self.assertEqual(report['outputs'], {'branch' + str(i): 'MINT' for i in range(12)})


if __name__ == '__main__':
    unittest.main()
