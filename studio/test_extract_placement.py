"""Generated return cards must leave existing cards visible and in place."""
from copy import deepcopy
from itertools import combinations
import unittest

import cycles
from examples import cycle, node
import graph


class ExtractPlacement(unittest.TestCase):
    def check_returns(self, original, selected):
        before = deepcopy(original)
        result = cycles.extract(original, selected, 'Transform')
        self.assertEqual(result, cycles.extract(original, selected[::-1], 'Transform'))
        self.assertEqual(original, before)
        parent = graph.validate(result['graph'])
        self.assertEqual(graph.interface(parent), graph.interface(before))
        cards = {n['id']: n for n in parent['nodes']}
        child = parent['packages'][result['pin']]
        for n in before['nodes']:
            key = n['id']
            if key not in selected:
                self.assertEqual(cards[key], n)
                continue
            self.assertIn(n, child['nodes'])
            self.assertEqual(cards[key]['config'], {'op': 'identity', 'arg': ''})
            links = [e for e in parent['edges'] if e['to'] == key]
            self.assertEqual(len(links), 1)
            self.assertEqual(links[0]['from'], result['id'])
            self.assertEqual(links[0].get('outlet'), key if len(selected) > 1 else None)

        # The canvas draws each card at 208 by 118 pixels (studio.css).
        for a, b in combinations(cards.values(), 2):
            self.assertTrue(abs(a['x'] - b['x']) >= 208 or abs(a['y'] - b['y']) >= 118,
                            f"Overlapping cards: {a['id']} and {b['id']}")

    def test_clear_space_beside_branch(self):
        g = cycle('Branches', [
            node('text', 'Text', 'input', 0),
            node('upper', 'Uppercase', 'script', 1, op='upper', arg=''),
            node('clean', 'Trim', 'script', 2, 320, op='trim', arg=''),
        ], [('text', 'upper'), ('text', 'clean')])
        self.check_returns(g, ['upper'])

    def test_uppercase_return_beside_loop(self):
        g = cycle('Branches', [
            node('text', 'Text', 'input', 0),
            node('upper', 'Uppercase', 'script', 1, op='upper', arg=''),
            node('loop', 'Append', 'loop', 2, op='append', arg='!', until='!!', limit=2),
        ], [('text', 'upper'), ('text', 'loop')])
        self.check_returns(g, ['upper'])

    def test_multiple_returns_in_negative_coordinates(self):
        g = cycle('Branches', [
            node('text', 'Text', 'input', -4, -480),
            node('upper', 'Uppercase', 'script', -3, -480, op='upper', arg=''),
            node('clean', 'Trim', 'script', -3, -320, op='trim', arg=''),
            node('left', 'First', 'script', -2, -480, op='identity', arg=''),
            node('right', 'Second', 'script', -2, -320, op='identity', arg=''),
        ], [('text', key) for key in ('upper', 'clean', 'left', 'right')])
        self.check_returns(g, ['upper', 'clean'])

    def test_child_inputs_and_tapped_exit_at_canvas_limits(self):
        for bound in (-100000, 100000):
            with self.subTest(bound=bound):
                direction = 1 if bound < 0 else -1
                g = cycle('Branches', [
                    node('text', 'Text', 'input', 0),
                    dict(node('clean', 'Trim', 'script', 1, op='trim', arg=''), x=bound, y=bound),
                    dict(node('upper', 'Upper', 'script', 2, op='upper', arg=''),
                         x=bound, y=bound + direction * 176),
                    node('other', 'Copy', 'script', 3, op='identity', arg=''),
                ], [('text', 'clean'), ('clean', 'upper'), ('clean', 'other')])
                result = cycles.extract(g, ['clean', 'upper'], 'Transform')
                child = result['graph']['packages'][result['pin']]
                self.assertEqual(result['pin'], graph.digest(child))
                self.assertEqual(set(graph.interface(child)[1]), {'upper', 'exit_clean'})
                for scope in (result['graph'], child):
                    for a, b in combinations(scope['nodes'], 2):
                        self.assertTrue(abs(a['x'] - b['x']) >= 232 or abs(a['y'] - b['y']) >= 142)
