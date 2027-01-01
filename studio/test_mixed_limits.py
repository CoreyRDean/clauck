"""Field notes admission, approval and evidence parity across authoring paths."""
import tempfile
import unittest
from pathlib import Path

import builder
import engine
import examples
import graph
import inspection
import packet


NOTE = 'April flowers'
ARTIFACT = {'sentence': 'April flowers signal buds.'}
DISPATCHES = ['classify', 'draft', 'critic']
MAXIMUM = 3


class MixedLimits(unittest.TestCase):
    def proposed(self):
        source = examples.cycle('Observation draft', [
            examples.node('note', 'Observation', 'input', 0)
        ], [])
        frozen = graph.encode(source)

        def reply(prompt, schema):
            self.assertEqual(schema, builder.SCHEMA)
            request = graph.loads(prompt[len(builder.RULES):])
            draft = request['current']
            self.assertEqual(draft['name'], 'Observation draft')
            # Simulate a full proposal from the single input. Manual and
            # simulated paths share the same frozen target for scoring.
            answer = examples.library()[2]
            self.assertEqual(draft['nodes'][0], answer['nodes'][0])
            return dict(graph=graph.encode(answer).decode(), summary='Build field note workflow',
                        question=''), {'simulated': True}

        result = builder.propose(source, 'Classify a season, look up its cue, draft a field note, check and request approval.', reply)
        self.assertEqual(graph.encode(source), frozen)
        self.assertEqual(result['base'], graph.digest(source))
        self.assertEqual(result['effects'], ['inference'])
        return result['graph']

    def check_calls(self, run, calls, used):
        starts = [e['node'] for e in run['events'] if e['event'] == 'started'
                  and e['node'] in DISPATCHES]
        self.assertEqual(starts, DISPATCHES[:used])
        self.assertEqual(calls, starts)
        self.assertEqual(run['callBudget']['used'], used)
        attempts = [run['states'][key]['attempts'] for key in DISPATCHES]
        self.assertEqual(attempts, [1] * used + [0] * (MAXIMUM - used))

    def exercise(self, g, cap):
        calls = []
        inputs = {'note': NOTE}
        frozen = graph.encode(g)
        digest = graph.digest(g)

        def answer(prompt, schema, cancel):
            self.assertFalse(cancel())
            fields = schema['properties']
            if 'season' in fields:
                key, value = 'classify', {'season': 'spring'}
            elif 'sentence' in fields:
                self.assertIn(NOTE, prompt)
                self.assertIn('buds', prompt)
                key, value = 'draft', ARTIFACT.copy()
            elif 'pass' in fields:
                key = 'critic'
                value = {'pass': True, 'feedback': 'Synthetic pass', 'evidence': 'buds'}
            else:
                self.fail('Unexpected dispatch')
            calls.append(key)
            return value, {'simulated': True}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            service = engine.Engine(root, answer)
            with self.assertRaises(ValueError):
                service.create(g, inputs, [], call_limit=cap)
            self.assertEqual(calls, [])
            rid = service.create(g, inputs, ['inference'], call_limit=cap)
            run = service.advance(rid)
            self.assertEqual(run['states']['note']['output'], NOTE)
            self.assertEqual(run['states']['valid']['output'], {'season': 'spring'})
            self.assertEqual(run['states']['reply']['output'], {'cue': 'buds'})
            self.check_calls(run, calls, cap)
            if cap < MAXIMUM:
                self.assertEqual(run['status'], 'limited')
                hold = run['callHold']
                self.assertEqual(hold['node'], DISPATCHES[cap])
                self.assertEqual(run['callBudget'], dict(initial=cap, maximum=cap, used=cap))
                service = engine.Engine(root, answer)
                held = service.advance(rid)
                self.assertEqual(held['callHold'], hold)
                self.check_calls(held, calls, cap)
                checkpoint = service.read(rid)
                self.assertEqual(checkpoint['grants'], ['inference'])
                with self.assertRaises(ValueError):
                    service.action(rid, 'extend', token='invalid', add=1)
                self.assertEqual(checkpoint, service.read(rid))
                self.check_calls(service.read(rid), calls, cap)
                service.action(rid, 'extend', token=hold['token'], add=MAXIMUM - cap)
                run = service.advance(rid)
            self.assertEqual(run['status'], 'waiting')
            self.check_calls(run, calls, MAXIMUM)
            token = run['states']['accept']['token']
            decision = inspection.decision(run, 'accept', token)
            self.assertEqual(decision['graphDigest'], digest)
            original = decision['originals'][0]
            self.assertEqual((original['value'], original['digest']), (NOTE, graph.digest(NOTE)))
            self.assertEqual(decision['candidate'], ARTIFACT)
            service.action(rid, 'approve', 'accept', token)
            done = service.advance(rid)
            self.assertEqual(done['status'], 'completed')
            self.check_calls(done, calls, MAXIMUM)
            budget = dict(initial=cap, maximum=MAXIMUM, used=MAXIMUM)
            self.assertEqual(done['callBudget'], budget)
            extensions = [e['add'] for e in done['events'] if e['event'] == 'extend']
            self.assertEqual(extensions, [MAXIMUM - cap] if cap < MAXIMUM else [])
            output = done['states']['accept']['output']
            self.assertEqual(output, decision['candidate'])
            proof = packet.evidence(done)
            files = packet.verify(proof, packet.sha(proof))
            self.assertEqual(files['graph.json'], frozen)
            replay = graph.loads(files['journal.json'])
            self.assertEqual(packet.evidence(replay), proof)
            self.assertEqual(replay['states'], done['states'])
            self.assertEqual(replay['callBudget'], budget)
            self.check_calls(replay, calls, MAXIMUM)
            self.assertEqual(graph.encode(g), frozen)
            return digest, inputs, decision['candidate'], output, calls, budget, extensions

    def test_field_notes_limits(self):
        manual = examples.library()[2]
        proposed = self.proposed()
        self.assertEqual(proposed, manual)
        self.assertEqual(graph.digest(proposed), graph.digest(manual))
        self.assertEqual(inspection.summary(manual)['turns'], MAXIMUM)
        for cap in (1, MAXIMUM, MAXIMUM - 1):
            with self.subTest(call_limit=cap):
                self.assertEqual(self.exercise(manual, cap), self.exercise(proposed, cap))


if __name__ == '__main__':
    unittest.main()
