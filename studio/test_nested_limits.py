"""Pinned model repeats share admission and replay across both authoring paths."""
import json
from pathlib import Path
import tempfile
import unittest

import builder
import engine
from examples import cycle, node
import graph
import packet


MAX_REPEAT = 84  # 3 parent nodes plus 3 per pass, under 256.


def model_child():
    return cycle('Mark text', [
        node('text', 'Text', 'input', 0),
        node('mark', 'Mark', 'agent', 1, out='object',
             prompt='Append one exclamation mark to the text.', fields=['value']),
        node('value', 'Extract text', 'script', 2, op='field', arg='value'),
    ], [('text', 'mark'), ('mark', 'value')])


def manual(child, count):
    return cycle('Repeated marks', [
        node('start', 'Start', 'input', 0),
        node('repeat', 'Repeat', 'repeat', 1, pin=graph.digest(child), limit=count),
        node('done', 'Finish', 'script', 2, op='identity', arg=''),
    ], [('start', 'repeat'), ('repeat', 'done')], [child])


class NestedLimits(unittest.TestCase):
    def setUp(self):
        self.child = model_child()
        self.pin = graph.digest(self.child)

    def proposed(self, count):
        base = manual(self.child, 1)

        def reply(prompt, schema):
            request = json.loads(prompt[len(builder.RULES):])
            draft = request['current']
            self.assertEqual(draft['packages'], {})
            self.assertEqual(set(request['catalog']), {self.pin})
            config = draft['nodes'][1]['config']
            self.assertEqual(config['pin'], self.pin)
            config['limit'] = count
            return dict(graph=json.dumps(draft), summary='Set repeat count',
                        question=''), dict(simulated=True)

        proposal = builder.propose(base, f'Repeat {count} times', reply)
        self.assertEqual(proposal['graph']['packages'], {self.pin: self.child})
        self.assertEqual(proposal['effects'], ['inference'] if count else [])
        return proposal['graph']

    def attempts(self, run, count, used):
        keys = [f'repeat:{i}/mark' for i in range(1, count + 1)]
        states = run['states']
        self.assertEqual({k for k in states if k.endswith('/mark')}, set(keys))
        attempts = [states[k]['attempts'] for k in keys]
        self.assertEqual(attempts, [1] * used + [0] * (count - used))
        starts = [e['node'] for e in run['events'] if e['event'] == 'started'
                  and e['node'].endswith('/mark')]
        self.assertEqual(starts, keys[:used])
        self.assertEqual(run['callBudget']['used'], used)
        return attempts

    def exercise(self, g, count, cap):
        calls = []

        def answer(prompt, schema, cancel):
            calls.append(prompt)
            return {'value': 'x' + '!' * len(calls)}, {'simulated': True}

        grants = ['inference'] if count else []
        self.assertEqual(graph.effects(g), grants)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            service = engine.Engine(root, answer)
            rid = service.create(g, {'start': 'x'}, grants, call_limit=cap)
            run = service.advance(rid)
            if cap < count:
                self.assertEqual(run['status'], 'limited')
                self.assertEqual(run['callHold']['node'], f'repeat:{count}/mark')
                self.attempts(run, count, cap)
                self.assertEqual(len(calls), cap)
                service = engine.Engine(root, answer)
                held = service.advance(rid)
                self.assertEqual(held['callHold'], run['callHold'])
                self.attempts(held, count, cap)
                self.assertEqual(len(calls), cap)
                service.action(rid, 'extend', token=held['callHold']['token'], add=1)
                run = service.advance(rid)
            self.assertEqual(run['status'], 'completed')
            self.assertEqual(run['callBudget'], dict(initial=cap, maximum=count, used=count))
            attempts = self.attempts(run, count, count)
            output = run['states']['done']['output']
            self.assertEqual(output, 'x' + '!' * count)
            for i in range(1, count + 1):
                self.assertEqual(run['states'][f'repeat:{i}/text']['output'], 'x' + '!' * (i - 1))
            if not count:
                self.assertEqual(set(run['states']), {'start', 'repeat', 'done'})
            proof = packet.evidence(run)
            replay = graph.loads(packet.verify(proof, packet.sha(proof))['journal.json'])
            self.assertEqual(packet.evidence(replay), proof)
            self.assertEqual(replay['states']['done']['output'], output)
            self.assertEqual(self.attempts(replay, count, count), attempts)
            self.assertEqual(len(calls), count)
            return output, attempts, replay['callBudget']

    def test_pinned_admission_and_recovery(self):
        for count in (0, 1, 25):
            direct = manual(self.child, count)
            draft = self.proposed(count)
            self.assertEqual(draft, direct)
            for cap in ([count, count - 1] if count else [0]):
                with self.subTest(count=count, cap=cap):
                    self.assertEqual(self.exercise(direct, count, cap),
                                     self.exercise(draft, count, cap))

    def test_over_max_rejected_on_both_paths(self):
        self.assertEqual(manual(self.child, MAX_REPEAT), self.proposed(MAX_REPEAT))
        with self.assertRaisesRegex(ValueError, '256 expanded nodes'):
            manual(self.child, MAX_REPEAT + 1)
        with self.assertRaisesRegex(ValueError, '256 expanded nodes'):
            self.proposed(MAX_REPEAT + 1)
