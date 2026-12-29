"""Regression coverage for shared cycle definitions and independent instances."""
import copy
import tempfile
import unittest
from pathlib import Path

import builder
import engine
import graph
import packet
from examples import cycle, node


CASES = (('  Alpha  ', ' Beta ', 'Alpha', 'Beta'),
         ('  ß  ', ' MiXeD ', 'ß', 'MiXeD'))


def child(op='trim', version='1.0.0'):
    g = cycle('Normalize', [
        node('raw', 'Raw', 'input', 0),
        node('clean', 'Normalize', 'script', 1, op=op, arg=''),
    ], [('raw', 'clean')])
    return graph.validate(dict(g, version=version))


def pair(left, right, expanded=False):
    nodes = [node('a', 'First', 'input', 0, 60),
             node('b', 'Second', 'input', 0, 270)]
    for key, row, package in [('left', 60, left), ('right', 270, right)]:
        if expanded:
            config = package['nodes'][1]['config'].copy()
            nodes.append(node(key, key, 'script', 1, row, **config))
        else:
            nodes.append(node(key, key, 'cycle', 1, row, pin=graph.digest(package)))
    nodes.append(node('result', 'Pair', 'script', 2, out='object', op='collect', arg=''))
    return cycle('Pair', nodes, [('a', 'left'), ('b', 'right'),
                                 ('left', 'result'), ('right', 'result')],
                 [] if expanded else [left, right])


class Composition(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.service = engine.Engine(Path(folder.name), None)
        self.original = child()
        self.pin = graph.digest(self.original)

    def test_trace_all_saved_and_frozen_instances_without_editing(self):
        import app
        import consumers
        outer = cycle('Outer', [
            node('raw', 'Raw', 'input', 0),
            node('step', 'Run twice', 'repeat', 1, pin=self.pin, limit=2)
        ], [('raw','step')], [self.original])
        a = pair(self.original, self.original)
        b = pair(outer, outer)
        c = pair(self.original, child('upper','1.1.0'))
        host = app.Studio(self.service.root/'impact')
        self.addCleanup(host.stop)
        for g in (a, self.original):
            host.request('save', dict(graph=g))
        rid = host.engine.create(b, dict(a='alpha',b='beta'), [])
        before = host.engine.read(rid)
        report = host.request('consumers', dict(pin=self.pin, graph=c))
        entries = {entry['digest']:entry for entry in report['consumers']}
        self.assertEqual((report['instances'],report['warnings']), (5,[]))
        self.assertEqual(entries[graph.digest(a)]['paths'], [['left'],['right']])
        self.assertTrue(entries[graph.digest(a)]['saved'])
        self.assertEqual(entries[graph.digest(b)]['paths'], [['left','step'],['right','step']])
        self.assertEqual(entries[graph.digest(b)]['runs'], [dict(id=rid,status='ready')])
        self.assertEqual(entries[report['current']]['paths'], [['left']])
        self.assertEqual(before, host.engine.read(rid))
        self.assertNotIn('alpha', str(report))
        self.assertNotIn(self.pin, entries)
        self.assertEqual(consumers.impact([a,a],self.pin)['instances'], 2)
        self.assertEqual(consumers.impact([a],'0'*64)['instances'], 0)
        (host.library/'broken.json').write_text('invalid')
        self.assertTrue(host.request('consumers', dict(pin=self.pin,graph=a))['warnings'])
        for bad in (None,False,'not-a-digest'):
            with self.assertRaises(ValueError):
                consumers.impact([a],bad)

    def proposed(self):
        source = cycle('Pair', [node('a', 'First', 'input', 0, 60),
                                node('left', 'left', 'cycle', 1, 60, pin=self.pin)],
                       [('a', 'left')], [self.original])
        frozen = graph.encode(source)

        def simulate(prompt, schema):
            request = graph.loads(prompt[len(builder.RULES):])
            draft = request['current']
            self.assertEqual(draft['packages'], {})
            self.assertEqual(set(request['catalog']), {self.pin})
            draft['nodes'].insert(1, node('b', 'Second', 'input', 0, 270))
            draft['nodes'].extend([
                node('right', 'right', 'cycle', 1, 270, pin=self.pin),
                node('result', 'Pair', 'script', 2, out='object', op='collect', arg='')])
            for a, b in [('b', 'right'), ('left', 'result'), ('right', 'result')]:
                draft['edges'].append({'from': a, 'to': b, 'port': a,
                                       'type': 'text', 'when': 'always'})
            return dict(graph=graph.encode(draft).decode(), summary='Pair', question=''), {'simulated': True}

        proposal = builder.propose(source, 'Add a second parallel instance', simulate)
        self.assertEqual(graph.encode(source), frozen)
        self.assertEqual(proposal['base'], graph.digest(source))
        self.assertEqual(proposal['effects'], [])
        return proposal['graph']

    def execute(self, g, a, b, expected):
        frozen = graph.encode(g)
        run = self.service.advance(self.service.create(g, {'a': a, 'b': b}, []))
        self.assertEqual(run['status'], 'completed')
        states = run['states']
        result = states['result']['output']
        self.assertEqual(result, expected)
        if g['packages']:
            for key, raw in [('left', a), ('right', b)]:
                self.assertEqual(states[key + '/raw']['output'], raw)
                self.assertEqual(states[key + '/clean']['output'], expected[key])
            self.assertNotIn('clean', states)
            self.assertFalse(any('/' in n['id'] for n in g['nodes']))
        archive = packet.evidence(run)
        files = packet.verify(archive, packet.sha(archive))
        self.assertEqual(files['graph.json'], frozen)
        self.assertEqual(graph.encode(g), frozen)
        return graph.encode(result)

    def test_proposal_explicit_and_expanded(self):
        proposed = self.proposed()
        explicit = pair(self.original, self.original)
        expanded = pair(self.original, self.original, expanded=True)
        self.assertEqual(proposed, explicit)
        self.assertEqual(set(proposed['packages']), {self.pin})
        self.assertEqual([n['config']['pin'] for n in proposed['nodes']
                          if n['kind'] == 'cycle'], [self.pin, self.pin])
        for a, b, left, right in CASES:
            with self.subTest(a=a, b=b):
                expected = dict(left=left, right=right)
                outputs = [self.execute(g, a, b, expected)
                           for g in (proposed, explicit, expanded, proposed)]
                self.assertEqual(len(set(outputs)), 1)

    def test_isolated_fork_upgrade_and_rollback(self):
        source = self.proposed()
        frozen = graph.encode(source)
        fork = copy.deepcopy(source)
        replacement = child('upper', '1.1.0')
        new_pin = graph.digest(replacement)
        fork['packages'][new_pin] = replacement
        right = next(n for n in fork['nodes'] if n['id'] == 'right')
        right['config']['pin'] = new_pin
        self.assertEqual(graph.validate(fork), pair(self.original, replacement))
        self.assertEqual(fork['packages'][self.pin], self.original)
        self.assertEqual(graph.encode(source), frozen)
        a, b, left, right_text = CASES[1]
        original = dict(left=left, right=right_text)
        upgraded = dict(left=left, right=' MIXED ')
        baseline = self.execute(source, a, b, original)
        changed = self.execute(fork, a, b, upgraded)
        flat = pair(self.original, replacement, expanded=True)
        self.assertEqual(changed, self.execute(flat, a, b, upgraded))
        self.assertNotEqual(changed, baseline)
        right['config']['pin'] = self.pin
        del fork['packages'][new_pin]
        self.assertEqual(graph.encode(graph.validate(fork)), frozen)
        self.assertEqual(self.execute(fork, a, b, original), baseline)
        self.assertEqual(graph.encode(source), frozen)


if __name__ == '__main__':
    unittest.main()
