"""Synthetic comparisons of graph structure and turn counts."""
import copy
import tempfile
import unittest
from pathlib import Path

import engine
import examples
import graph
import inspection
import packet


CASES = (
    ('April flowers', 'spring', 'buds'),
    ('July sunshine', 'summer', 'shade'),
    ('October trees', 'autumn', 'leaves'),
    ('January ice', 'winter', 'frost'),
)
CEILING = 3


def manual(note):
    seasons = {'April': 'spring', 'July': 'summer', 'October': 'autumn', 'January': 'winter'}
    cues = {'spring': 'buds', 'summer': 'shade', 'autumn': 'leaves', 'winter': 'frost'}
    season = seasons[note.split()[0]]
    return {'sentence': note + ' signals ' + cues[season] + '.'}


def score(result, note, cue):
    # Fixed binary rubric: exact shape, observation, cue and sentence.
    return int(type(result) is dict and set(result) == {'sentence'} and
               type(result['sentence']) is str and
               result['sentence'] == note + ' signals ' + cue + '.')


def all_model(source):
    # Replace all four local processing steps, retaining review and approval.
    g = copy.deepcopy(source)
    g['name'] = 'Synthetic all-model field notes'
    for n in g['nodes']:
        if n['kind'] in ('check', 'script'):
            field = 'season' if n['id'] in ('valid', 'season') else 'cue'
            n.update(kind='agent', out='object', config=dict(prompt=n['label'], fields=[field]))
    for edge in g['edges']:
        if edge['from'] == 'season':
            edge['type'] = 'object'
    return graph.validate(g)


class MixedParity(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []
        self.service = engine.Engine(Path(folder.name), self.fake)
        self.mixed = examples.library()[2]
        self.original = graph.encode(self.mixed)
        self.synthetic = all_model(self.mixed)
        self.wrong = False

    def fake(self, prompt, schema, cancel):
        self.assertFalse(cancel())
        note, season, cue = self.case
        fields = schema['properties']
        if 'season' in fields:
            field, value = 'season', {'season': season}
        elif 'cue' in fields:
            field, value = 'cue', {'cue': cue}
        elif 'sentence' in fields:
            self.assertIn(note, prompt)
            self.assertIn(cue, prompt)
            word = 'shade' if self.wrong else cue
            field, value = 'sentence', {'sentence': f'{note} signals {word}.'}
        elif 'pass' in fields:
            word = 'shade' if self.wrong else cue
            field = 'review'
            value = {'pass': True, 'evidence': word, 'feedback': 'Synthetic pass'}
        else:
            self.fail('Unexpected inference schema')
        self.calls.append(field)
        return value, {'simulated': True}

    def execute_case(self, g, case):
        self.case = case
        self.calls.clear()
        note, season, cue = case
        before = graph.encode(g)
        key = self.service.create(g, {'note': note}, ['inference'])
        waiting = self.service.advance(key)
        self.assertEqual(waiting['status'], 'waiting')
        token = waiting['states']['accept']['token']
        decision = inspection.decision(waiting, 'accept', token)
        self.assertEqual(decision['originals'][0]['value'], note)
        self.assertEqual(decision['originals'][0]['digest'], graph.digest(note))
        self.assertEqual(decision['graphDigest'], graph.digest(g))
        self.assertEqual(waiting['states']['valid']['output'], {'season': season})
        self.assertEqual(waiting['states']['reply']['output'], {'cue': cue})
        self.assertEqual(len(self.calls), inspection.summary(g)['turns'])
        self.service.action(key, 'approve', 'accept', token)
        done = self.service.advance(key)
        self.assertEqual(done['status'], 'completed')
        result = done['states']['accept']['output']
        self.assertEqual(result, decision['candidate'])
        calls = self.calls[:]
        replay = self.service.advance(key)
        self.assertEqual(replay['states'], done['states'])
        self.assertEqual(replay['events'], done['events'])
        proof = packet.evidence(done)
        self.assertEqual(packet.verify(proof, packet.sha(proof))['graph.json'], before)
        self.assertEqual(self.calls, calls)
        self.assertEqual(graph.encode(g), before)
        return result, calls

    def test_parity_and_turns(self):
        for case in CASES:
            note, _, cue = case
            with self.subTest(note=note):
                self.calls.clear()
                reference = manual(note)
                self.assertEqual(self.calls, [])
                mixed, calls = self.execute_case(self.mixed, case)
                synthetic, extra = self.execute_case(self.synthetic, case)
                self.assertEqual(calls, ['season', 'sentence', 'review'])
                self.assertEqual(extra, ['season'] * 3 + ['cue'] * 2 + ['sentence', 'review'])
                self.assertEqual([score(x, note, cue) for x in (reference, mixed, synthetic)], [1, 1, 1])
                self.assertEqual(reference, mixed)
                self.assertEqual(mixed, synthetic)
        self.assertEqual(graph.encode(self.mixed), self.original)

    def test_ceiling_and_grant(self):
        self.assertLessEqual(inspection.summary(self.mixed)['turns'], CEILING)
        self.assertGreater(inspection.summary(self.synthetic)['turns'], CEILING)
        with self.assertRaises(ValueError):
            self.service.create(self.mixed, {'note': CASES[0][0]}, [])
        self.assertEqual(self.calls, [])

    def test_malformed_and_limits(self):
        note, _, cue = CASES[0]
        for bad in (None, [], {}, {'sentence': 1}, dict(manual(note), extra=True)):
            self.assertEqual(score(bad, note, cue), 0)
        nodes = {n['id']: n for n in self.mixed['nodes']}
        for key, bad in [('valid', {'season': 'rain'}), ('reply', {'cue': 1}),
                         ('reply', {'cue': cue, 'extra': True}), ('guide', 'unknown')]:
            with self.assertRaises(ValueError):
                graph.compute(nodes[key], {'value': bad})
        with self.assertRaises(ValueError):
            graph.compute(nodes['guide'], {'season': 'x' * graph.LIMIT})

    def test_observed_synthetic_false_positive(self):
        # A permissive simulated critic and approval can admit the wrong cue.
        self.wrong = True
        result, calls = self.execute_case(self.mixed, CASES[0])
        self.assertEqual(result, {'sentence': 'April flowers signals shade.'})
        self.assertEqual(score(result, 'April flowers', 'buds'), 0)
        self.assertLessEqual(len(calls), CEILING)


if __name__ == '__main__':
    unittest.main()
