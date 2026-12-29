"""Enforce required text when each input receives its value."""
import tempfile
import unittest
from pathlib import Path

import graph
from engine import Engine
from examples import cycle, node


def parent(child, count=None):
    kind = 'cycle' if count is None else 'repeat'
    config = {} if count is None else {'limit': count}
    return cycle('Parent', [
        node('source', 'Source', 'input', 0),
        node('inner', 'Run child', kind, 1, pin=graph.digest(child), **config),
    ], [('source', 'inner', 'title')], [child])


class RequiredInputs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.engine = Engine(self.root, None)
        self.title = node('title', 'Title', 'input', 0, required=True)

    def test_reject_before_writing_then_reuse_occurrence(self):
        definition = cycle('Required', [self.title], [])
        occurrence = 'a' * 32
        for blank in ('', ' \t\r\n', '\u00a0\u2003'):
            with self.assertRaisesRegex(ValueError, 'nonblank text for title'):
                self.engine.create_once(definition, {'title': blank}, [], occurrence)
            self.assertEqual(list(self.root.iterdir()), [])
        original = ' \tCafe\u0301\r\n'
        args = (definition, {'title': original}, [], occurrence)
        self.assertEqual(self.engine.create_once(*args), (occurrence, True))
        self.assertEqual(self.engine.create_once(*args), (occurrence, False))
        run = self.engine.advance(occurrence)
        self.assertEqual(run['status'], 'completed')
        self.assertEqual(run['states']['title']['output'], original)
        self.assertEqual(self.engine.read(occurrence)['inputs']['title'], original)

    def test_legacy_blank_values_round_trip(self):
        definition = cycle('Legacy', [node('text', 'Text', 'input', 0)], [])
        before = graph.encode(definition)
        for original in ('', ' \t\r\n\u00a0'):
            key = self.engine.create(definition, {'text': original}, [])
            run = self.engine.advance(key)
            self.assertEqual(run['status'], 'completed')
            self.assertEqual(run['states']['text']['output'], original)
            self.assertEqual(self.engine.read(key)['inputs']['text'], original)
            self.assertEqual(graph.encode(run['graph']), before)

    def test_pinned_input_only_checks_executed_passes(self):
        child = cycle('Child', [self.title], [])
        for count, path in ((None, 'inner/title'), (1, 'inner:1/title'), (0, None)):
            with self.subTest(count=count):
                key = self.engine.create(parent(child, count), {'source': ' '}, [])
                run = self.engine.advance(key)
                states = run['states']
                if path is None:
                    self.assertEqual(run['status'], 'completed')
                    self.assertEqual(states['inner']['output'], ' ')
                    self.assertEqual(set(states), {'source', 'inner'})
                else:
                    self.assertEqual(run['status'], 'failed')
                    self.assertEqual(states[path]['status'], 'failed')
                    self.assertIn('nonblank', states[path]['error'])
                    self.assertEqual(states['inner']['attempts'], 0)

    def test_second_pass_checks_generated_value(self):
        child = cycle('Child', [
            self.title, node('blank', 'Blank', 'script', 1, op='template', arg=' '),
        ], [('title', 'blank')])
        key = self.engine.create(parent(child, 2), {'source': 'start'}, [])
        run = self.engine.advance(key)
        states = run['states']
        self.assertEqual(run['status'], 'failed')
        self.assertEqual(states['inner:1/blank']['output'], ' ')
        self.assertEqual(states['inner:2/title']['status'], 'failed')
        self.assertIn('nonblank', states['inner:2/title']['error'])
        self.assertEqual(states['inner:2/blank']['attempts'], 0)

    def test_extract_preserves_the_original_run_input(self):
        import cycles
        definition = cycle('Root', [
            self.title, node('trim', 'Trim', 'script', 1, op='trim', arg=''),
        ], [('title', 'trim')])
        before = graph.encode(definition)
        parent_graph = cycles.extract(definition, ['title', 'trim'], 'Clean')['graph']
        restored = graph.validate(graph.loads(graph.encode(parent_graph)))
        self.assertEqual(graph.encode(definition), before)
        self.assertEqual(graph.input_nodes(restored)['title']['config'], {'required': True})
        with self.assertRaisesRegex(ValueError, 'nonblank text for title'):
            self.engine.create(restored, {'title': ' '}, [])
        self.assertEqual(list(self.root.iterdir()), [])
