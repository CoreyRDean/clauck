"""Exercise the public JSON edit contract with synthetic graphs."""
import unittest

import edits
import examples
import graph


def request(g, *changes):
    return dict(graph=g, expected=graph.digest(g), changes=list(changes))


def connect(source, target, port='source', **extra):
    edge = {'from': source, 'to': target, 'type': 'text', 'port': port, 'when': 'always'}
    return dict(op='connect', edge=dict(edge, **extra))


class EditTests(unittest.TestCase):
    def setUp(self):
        self.source = examples.node('source', 'Raw', 'input', 0)
        self.g = examples.cycle('Draft', [self.source], [])
        self.step = examples.node('trim', 'Trim', 'script', 1, op='trim', arg='')
        self.add = dict(op='add', node=self.step)
        self.wire = connect('source', 'trim')

    def test_round_trip_and_undo(self):
        data = request(self.g, self.add, self.wire,
                       dict(op='rename', name='Publish'),
                       dict(op='update', id='trim', fields=dict(label='Caps', config=dict(op='upper', arg=''))),
                       dict(op='move', id='source', x=-10, y=14))
        before = graph.encode(data)
        result = edits.edit(data)
        self.assertEqual(before, graph.encode(data))
        self.assertEqual(result, edits.edit(graph.loads(before)))
        self.assertEqual(result['previous'], graph.digest(self.g))
        self.assertEqual(result['digest'], graph.digest(result['graph']))
        expected = examples.cycle('Publish', [dict(self.source, x=-10, y=14),
            dict(self.step, label='Caps', config=dict(op='upper', arg=''))], [('source', 'trim')])
        self.assertEqual(result['graph'], expected)
        self.assertEqual(result['summary']['wires'], 1)
        self.assertEqual(result['summary']['operations']['add'], 1)
        with self.assertRaisesRegex(ValueError, 'Graph changed'):
            edits.edit(dict(data, graph=result['graph']))
        undo = edits.edit(request(result['graph'], dict(op='remove', id='trim'),
                                  dict(op='rename', name='Draft'),
                                  dict(op='move', id='source', x=self.source['x'], y=self.source['y'])))
        self.assertEqual(undo['digest'], result['previous'])
        self.assertEqual(undo['graph'], self.g)
        result['graph']['edges'].clear()
        result['graph']['nodes'][1]['config'].clear()
        result['graph']['nodes'][0]['x'] = 99
        self.assertEqual(before, graph.encode(data))

    def test_rewire_without_running_an_agent(self):
        agent = examples.node('write', 'Write', 'agent', 2, out='object', prompt='Describe the text.', fields=['description'])
        result = edits.edit(request(self.g, self.add, self.wire,
            dict(op='add', node=agent), connect('source', 'write'),
            dict(op='disconnect', to='write', port='source'), connect('trim', 'write')))
        self.assertEqual(result['summary']['effectsBefore'], [])
        self.assertEqual(result['summary']['effectsAfter'], ['inference'])
        self.assertEqual(result['graph']['edges'][-1]['from'], 'trim')

    def test_invalid_batches_leave_input_intact(self):
        for change in [
            self.add, self.wire, dict(op='disconnect', to='trim', port='other'),
            dict(op='remove', id='source'), dict(op='remove', id='missing'),
            dict(op='move', id='trim', x=True, y=1),
            dict(op='update', id='trim', fields=dict(id='other')),
            dict(op='update', id='trim', fields=dict(config={'op': 'exec', 'arg': ''})),
            dict(op='rename', name=''), dict(op='rename', name='Test', grant=True),
            dict(op='connect', edge={}), dict(op='run'), None, {'op': []},
        ]:
            with self.subTest(change=change):
                data = request(self.g, self.add, self.wire, change)
                before = graph.encode(data)
                with self.assertRaises(ValueError):
                    edits.edit(data)
                self.assertEqual(before, graph.encode(data))
        for changes in (None, [], [dict(op='rename', name='X')] * 2049):
            with self.assertRaises(ValueError):
                edits.edit(dict(request(self.g), changes=changes))
        with self.assertRaises(ValueError):
            edits.edit(dict(request(self.g, self.add, self.wire), grant=True))

    def test_shared_pin_and_named_outlet(self):
        child = examples.cycle('Child', [self.source, self.step], [('source', 'trim')])
        pin = graph.digest(child)
        first = examples.node('one', 'One', 'cycle', 1, pin=pin)
        second = dict(first, id='two')
        result = edits.edit(request(self.g, dict(op='add', node=first, child=child),
            connect('source', 'one'), dict(op='add', node=second),
            connect('one', 'two', outlet='trim')))
        g = result['graph']
        self.assertEqual(g['packages'], {pin: child})
        self.assertEqual(g['edges'][-1]['outlet'], 'trim')
        keep = edits.edit(request(g, dict(op='remove', id='two')))['graph']
        self.assertEqual(keep['packages'], {pin: child})
        self.assertEqual(edits.edit(request(keep, dict(op='remove', id='one')))['graph'], self.g)
        with self.assertRaisesRegex(ValueError, 'Child digest'):
            edits.edit(request(self.g, dict(op='add', node=first, child=dict(child, name='Changed'))))
        with self.assertRaisesRegex(ValueError, 'original child pin'):
            edits.edit(request(g, dict(op='update', id='one', fields=dict(config=dict(pin='other')))))
        other = dict(child, name='Other')
        replacement = dict(first, config=dict(pin=graph.digest(other)))
        with self.assertRaisesRegex(ValueError, 'new node ID'):
            edits.edit(request(keep, dict(op='remove', id='one'),
                               dict(op='add', node=replacement, child=other), connect('source', 'one')))
        keep['packages'][pin]['nodes'].clear()
        self.assertEqual(graph.digest(child), pin)
        self.assertEqual(graph.digest(g), result['digest'])


if __name__ == '__main__':
    unittest.main()
