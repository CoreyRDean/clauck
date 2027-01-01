"""Required text is an explicit property of one input."""
import unittest

import examples
import graph


class RequiredText(unittest.TestCase):
    def test_nonblank(self):
        node = examples.node('title', 'Title', 'input', 0, required=True)
        definition = examples.cycle('Example', [node], [])
        self.assertEqual(graph.loads(graph.encode(definition)), definition)
        for value in ('', ' \r\n\t', '\u00a0\u2003', '\x1c'):
            with self.subTest(value=value), self.assertRaisesRegex(
                    ValueError, r'^Enter nonblank text for title\.$'):
                graph.require_input(node, value)
        graph.require_input(node, ' 0 ')
        with self.assertRaisesRegex(ValueError, '^title requires text$'):
            graph.require_input(node, False)

    def test_legacy_inputs(self):
        for kind, valid, invalid in (('text', '', None), ('number', 0, False),
                                     ('boolean', False, 0), ('object', {}, []), ('array', [], {})):
            with self.subTest(kind=kind):
                node = examples.node('source', 'Source', 'input', 0, out=kind)
                examples.cycle('Example', [node], [])
                graph.require_input(node, valid)
                self.assertEqual(node['config'], {})
                with self.assertRaises(ValueError):
                    graph.require_input(node, invalid)

    def test_only_true_for_text(self):
        for kind in graph.TYPES:
            for config in ({'required': False}, {'required': 1}, {'required': 'true'},
                           {'required': None}, {'other': True}, {'required': True, 'other': 1},
                           *([{'required': True}] if kind != 'text' else [])):
                with self.subTest(kind=kind, config=config), self.assertRaises(ValueError):
                    node = examples.node('source', 'Source', 'input', 0, out=kind, **config)
                    examples.cycle('Example', [node], [])

    def test_invalid_child_even_when_not_executed(self):
        node = examples.node('source', 'Source', 'input', 0)
        child = examples.cycle('Child', [node], [])
        node['config']['required'] = False
        parent = [examples.node('start', 'Start', 'input', 0),
                  examples.node('loop', 'Repeat', 'repeat', 1, pin=graph.digest(child), limit=0)]
        with self.assertRaisesRegex(ValueError, 'source'):
            examples.cycle('Parent', parent, [('start', 'loop')], [child])
