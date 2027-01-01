"""No model calls, disk receipts or execution of proposed code."""
import unittest

import builder
import graph
from examples import cycle, node


class EscapeTests(unittest.TestCase):
    def setUp(self):
        self.base = cycle('Example', [node('idea', 'Idea', 'input', 0)], [])
        self.draft = cycle('Example', self.base['nodes'] + [
            node('build', 'Build', 'program', 1, language='python',
                 source='print("quoted")\n' + r"pattern = r'\d+\s+\\d'",
                 stdin='idea', argv=[], timeout=5, maxBytes=65536)], [('idea', 'build')])
        self.raw = graph.encode(self.draft).decode()
        self.calls, self.saved = [], []

    def send(self, raw, question=''):
        def invoke(prompt, schema):
            self.calls.append(prompt)
            reply = dict(graph=raw, question=question, summary='Proposed')
            return reply, dict(adapter='codex', outputDigest=graph.digest(reply))
        return builder.propose(self.base, 'Add a Python Script node', invoke, self.saved.append)

    def test_recover_multiple_literals_and_replay_original_reply(self):
        damaged = self.raw.replace(r'\\d', r'\d', 1).replace(r'\\s', r'\s')
        result = self.send(damaged)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result['graph'], self.draft)
        self.assertIn('backslash', result['summary'])
        self.assertEqual(self.saved[0]['reply']['graph'], damaged)
        self.assertEqual(builder.reopen(self.saved[0])['graph'], self.draft)
        with self.assertRaises(ValueError):
            graph.loads(damaged)

    def test_old_receipts_and_clarifications_keep_strict_json(self):
        damaged = self.raw.replace(r'\\d', r'\d', 1)
        self.send(damaged)
        prior = dict(self.saved[0], format=11)
        original = builder._preview_input(self.base, prior['intent'], attachments=11)[0]
        prior['request'] = graph.digest([original, builder.SCHEMA])
        with self.assertRaises(ValueError):
            builder.reopen(prior)
        with self.assertRaises(builder.InvalidProposal):
            self.send(damaged, 'Which format?')
        self.assertEqual(len(self.saved), 1)

    def test_strict_for_other_errors(self):
        for raw in [self.raw[:-1], self.raw.replace(r'\\d', r'\uZZZZ'),
                    self.raw.replace(r'\\d', r'\d')[:-1],
                    '{"name":"duplicate",' + self.raw.replace(r'\\d',r'\d')[1:]]:
            with self.assertRaises(builder.InvalidProposal):
                self.send(raw)
        self.assertFalse(self.saved)

    def test_valid_reply_unchanged(self):
        result = self.send(self.raw)
        self.assertEqual(result['graph'], self.draft)
        self.assertNotIn('backslash', result['summary'])

    def test_large_proposal_repairs_one_reply_without_losing_the_private_agent(self):
        from copy import deepcopy
        from test_builder_checks import two_failures
        draft = two_failures()
        private = 'Private instruction stays here.'
        agent = node('author', 'Author', 'agent', 1, out='object', prompt=private, fields=['result'])
        self.base = cycle('Example', draft['nodes'][:2] + [agent], [('left', 'author')])
        before = deepcopy(self.base)
        program = node('build', 'Build', 'program', 1, language='python',
                       source=r"pattern = r'\d+'", stdin='left', argv=[], timeout=5, maxBytes=2097152)
        draft['nodes'].extend([dict(agent, config={}), program])
        draft['edges'].extend([dict(edge, to=key) for key in ('author', 'build')
                               for edge in self.base['edges']])
        for index in range(39):
            key = f'part{index}'
            pair = index < 19
            draft['nodes'].append(node(key, key, 'script', 2, out='object' if pair else 'text',
                                       op='collect' if pair else 'identity', arg=''))
            for src in (['left', 'right'] if pair else ['left']):
                draft['edges'].append({'from': src, 'to': key, 'port': src, 'type': 'text', 'when': 'always'})
        self.assertEqual((len(draft['nodes']), len(draft['edges'])), (45, 64))

        def malformed():
            return graph.encode(draft).decode().replace(r'\\d', r'\d', 1)

        raw = malformed()
        result = self.send(raw)
        repaired = result['graph']
        graph.validate(repaired)
        self.assertEqual(self.base, before)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(repaired['nodes'][4], agent)
        self.assertEqual(repaired['nodes'][5]['config'], dict(program['config'], maxBytes=2000000))
        self.assertEqual(repaired['nodes'][6:], draft['nodes'][6:])
        self.assertEqual(repaired['edges'], draft['edges'])
        self.assertNotIn(private, self.calls[0]+result['summary'])
        self.assertEqual(len(result['localFixes']), 5)
        self.assertEqual(self.saved[0]['reply']['graph'], raw)
        self.assertEqual(builder.reopen(self.saved[0])['graph'], repaired)
        with self.assertRaises(ValueError):
            graph.loads(raw)

        with self.assertRaises(builder.InvalidProposal):
            self.send('{"name":"duplicate",' + raw[1:])
        draft['edges'][-1]['from'] = 'missing'
        with self.assertRaises(builder.InvalidProposal):
            self.send(malformed())
        self.assertEqual(self.base, before)
        self.assertEqual(len(self.saved), 1)
