"""Two conversational edits around a manual change, then both guarded routes."""
import copy
import tempfile
import unittest
from pathlib import Path

import builder
import engine
import graph
import packet
from examples import cycle, node


CONTRACT = dict(version=1, schema=dict(
    type='object', additionalProperties=False, required=['tone'],
    properties=dict(tone=dict(type='string', enum=['warm', 'cool']))))


def apply_proposal(current, proposal):
    """Emulate the client digest check. This test does not exercise the UI."""
    graph.require(proposal['base'] == graph.digest(current), 'Stale proposal')
    return graph.validate(copy.deepcopy(proposal['graph']))


class OperatorFlow(unittest.TestCase):
    def test_manual_edit_between_proposals_and_guarded_inference(self):
        initial = cycle('Color desk', [node('note', 'Note', 'input', 0)], [])
        first_request = 'Add a boolean switch and classify the note only when enabled.'
        second_request = 'Uppercase the tone, otherwise keep the note, and collect the result.'
        requests = []
        records = []
        manual_prompt = 'Choose the tone of the note. ' + 'Use the supplied note only. ' * 45

        def keep(record):
            records.append(copy.deepcopy(record))
            return len(records)

        def propose_model(prompt, schema):
            self.assertEqual(schema, builder.SCHEMA)
            request = graph.loads(prompt[len(builder.RULES):])
            requests.append(request['request'])
            draft = request['current']
            if len(requests) == 1:
                self.assertEqual(request['request'], first_request)
                self.assertEqual(draft, initial)
                draft = cycle(draft['name'], draft['nodes'] + [
                    node('enabled', 'Classify?', 'input', 0, 370, 'boolean'),
                    node('classify', 'Tone', 'agent', 1, out='object',
                         prompt='Choose warm or cool.', fields=['tone'], contract=CONTRACT),
                ], [('note', 'classify'), ('enabled', 'classify', 'gate', 'only-true')])
            else:
                self.assertEqual(request['request'], second_request)
                agent = next(n for n in draft['nodes'] if n['id'] == 'classify')
                self.assertEqual(agent['label'], 'Operator tone')
                self.assertEqual(agent['config'], {'retainedConfig': graph.digest(manual_config)})
                self.assertNotIn(manual_prompt, prompt)
                draft['nodes'].extend([
                    node('tone', 'Extract tone', 'script', 2, op='field', arg='tone'),
                    node('upper', 'Uppercase', 'script', 3, op='upper', arg=''),
                    node('original', 'Keep note', 'script', 3, 370,
                         op='template', arg='{note}'),
                    node('result', 'Result', 'script', 4, out='object', op='collect', arg=''),
                ])
                types = {n['id']: n['out'] for n in draft['nodes']}
                for source, target, when in [
                    ('classify', 'tone', 'always'), ('tone', 'upper', 'always'),
                    ('note', 'original', 'always'), ('enabled', 'original', 'only-false'),
                    ('upper', 'result', 'always'), ('original', 'result', 'always'),
                ]:
                    draft['edges'].append({'from': source, 'to': target, 'port': source,
                                           'type': types[source], 'when': when})
            return dict(graph=graph.encode(draft).decode(), summary=request['request'],
                        question=''), dict(simulated=True)

        first = builder.propose(initial, first_request, propose_model, keep)
        self.assertEqual(first['effects'], ['inference'])
        current = apply_proposal(initial, first)
        agent = next(n for n in current['nodes'] if n['id'] == 'classify')
        agent['label'] = 'Operator tone'
        agent['config']['prompt'] = manual_prompt
        manual_config = copy.deepcopy(agent['config'])
        frozen = graph.encode(graph.validate(current))
        with self.assertRaisesRegex(ValueError, 'Stale'):
            apply_proposal(current, builder.reopen(records[0]))
        self.assertEqual(graph.encode(current), frozen)

        second = builder.propose(current, second_request, propose_model, keep)
        self.assertEqual(requests, [first_request, second_request])
        self.assertEqual(graph.encode(current), frozen)
        recovered = builder.reopen(records[1])
        self.assertTrue(recovered['sameInstructions'])
        self.assertEqual(recovered['graph'], second['graph'])
        with self.assertRaisesRegex(ValueError, 'Stale'):
            apply_proposal(first['graph'], recovered)
        final = apply_proposal(current, recovered)
        restored = next(n for n in final['nodes'] if n['id'] == 'classify')
        self.assertEqual(restored['config'], manual_config)
        self.assertEqual(restored['label'], 'Operator tone')
        calls = []

        def infer(prompt, schema, cancel):
            self.assertFalse(cancel())
            self.assertEqual(schema, CONTRACT['schema'])
            self.assertIn(manual_prompt.strip(), prompt)
            calls.append(prompt)
            return {'tone': 'warm'}, {'simulated': True}

        with tempfile.TemporaryDirectory() as folder:
            service = engine.Engine(Path(folder), infer)
            for enabled, expected in [(False, {'original': 'Amber'}), (True, {'upper': 'WARM'})]:
                with self.subTest(enabled=enabled):
                    before = len(calls)
                    inputs = dict(note='Amber', enabled=enabled)
                    key = service.create(final, inputs, ['inference'])
                    run = service.advance(key)
                    self.assertEqual(run['status'], 'completed', run['states'])
                    proof = packet.evidence(run)
                    packet.verify(proof, packet.sha(proof))
                    states = run['states']
                    self.assertEqual(states['result']['output'], expected)
                    self.assertEqual(len(calls) - before, int(enabled))
                    self.assertEqual(states['classify']['attempts'], int(enabled))
                    self.assertNotIn('output', states['original' if enabled else 'upper'])


if __name__ == '__main__':
    unittest.main()
