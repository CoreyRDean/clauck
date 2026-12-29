"""Equivalent raw and parsed input values share the same encoded size limit."""
import unittest
from unittest.mock import patch

import graph
import inspection
import rehearsal
from examples import cycle, node


class InputBudget(unittest.TestCase):
    def test_json_escaping_does_not_spend_the_input_budget_twice(self):
        g = cycle('One', [node('x', 'X', 'input', 0, out='object')], [])
        value = {'a': '"' * 80}
        raw = {'x': graph.encode(value).decode()}
        parsed = inspection.parse_inputs(g, raw)
        limit = len(graph.encode(parsed))
        self.assertLess(len(graph.encode(g)), limit)
        self.assertGreater(len(graph.encode(raw)), limit)
        data = dict(graph=g, rawInputs=raw)
        with patch.object(graph, 'LIMIT', limit):
            expected = rehearsal.preview(g, parsed)
            self.assertEqual(expected['status'], 'completed')
            self.assertEqual(rehearsal.request(data), expected)
            value['a'] += 'a'
            with self.assertRaisesRegex(ValueError, 'inputs'):
                rehearsal.request(dict(graph=g, rawInputs={'x': graph.encode(value).decode()}))
        with patch.object(rehearsal, 'REQUEST_BYTES', len(graph.encode(data)) - 1):
            with self.assertRaisesRegex(ValueError, 'request size'):
                rehearsal.request(data)
