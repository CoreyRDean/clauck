"""A failed local Check can return a draft to its author twice."""
import json
import tempfile
import unittest

from engine import Engine
from examples import cycle, node


class CheckRevision(unittest.TestCase):
    def start(self, titles, limit):
        directory = tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(directory.cleanup)
        self.root = directory.name
        self.requests = []

        def invoke(prompt, schema, cancel):
            self.requests.append(json.loads(prompt.splitlines()[-1]))
            return {'title': titles[len(self.requests) - 1]}, {'synthetic': True}

        self.invoke = invoke
        self.engine = Engine(self.root, invoke)
        graph = cycle('Garden title', [
            node('source', 'Plant', 'input', 0),
            node('draft', 'Draft', 'agent', 1, out='object', fields=['title'],
                 prompt='Name the plant.'),
            node('title', 'Read title', 'script', 2, op='field', arg='title'),
            node('verify', 'Match plant', 'check', 3, op='equals', arg='Mint', target='draft'),
        ], [('source', 'draft'), ('draft', 'title'), ('title', 'verify')])
        self.key = self.engine.create(graph, {'source': 'Mint'}, ['inference'], call_limit=limit)
        return self.engine.advance(self.key)

    def revise(self, run, note):
        self.assertEqual(run['status'], 'failed')
        check = run['states']['verify']
        self.assertTrue(check['denied'])
        self.assertNotIn('output', check)
        self.engine.action(self.key, 'revise', 'verify', check['token'], note)
        self.engine = Engine(self.root, self.invoke)
        return self.engine.advance(self.key)

    def test_last_revision_can_pass_and_keeps_both_prior_drafts(self):
        first = self.start(['Sage', 'mint', 'Mint'], 3)
        second = self.revise(first, 'Use the supplied plant.')
        final = self.revise(second, 'Capitalize the first letter.')
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['states']['verify']['output'], 'Mint')
        self.assertEqual(final['states']['source'], first['states']['source'])
        self.assertEqual(final['callBudget']['used'], 3)
        history = [dict(node='verify', version=run['states']['draft']['version'],
                        previous={'title': title}, note=note, findings=[])
                   for run, title, note in [(first, 'Sage', 'Use the supplied plant.'),
                                            (second, 'mint', 'Capitalize the first letter.')]]
        self.assertEqual([r['feedback'] for r in self.requests], [[], history[:1], history])
        saved = self.engine.read(self.key)
        self.assertEqual(saved['states']['draft']['feedback'], history)
        for key in ('draft', 'title', 'verify'):
            previous = [e['previous'] for e in saved['events']
                        if e['event'] == 'invalidated' and e['node'] == key]
            self.assertEqual(previous, [first['states'][key], second['states'][key]])

    def test_third_return_is_refused_even_with_attempts_left(self):
        first = self.start(['Sage', 'Thyme', 'Basil'], 4)
        token = first['states']['verify']['token']
        with self.assertRaisesRegex(ValueError, 'revision needs feedback'):
            self.engine.action(self.key, 'revise', 'verify', token, '  ')
        second = self.revise(first, 'Read the input.')
        with self.assertRaisesRegex(ValueError, 'stale gate token'):
            self.engine.action(self.key, 'revise', 'verify', token, 'Old request')
        last = self.revise(second, 'Use the exact name.')
        self.assertEqual(last['status'], 'failed')
        self.assertEqual(last['states']['draft']['revisions'], 2)
        self.assertEqual(last['callBudget'], dict(initial=4, maximum=4, used=3))
        with self.assertRaisesRegex(ValueError, 'revision limit reached'):
            self.revise(last, 'One more time.')
        with self.assertRaisesRegex(ValueError, 'only failed attempts can retry'):
            self.engine.action(self.key, 'retry', 'verify', expected=last['events'][-1]['seq'])
        self.assertEqual(self.engine.read(self.key), last)
        self.assertEqual(len(self.requests), 3)

    def test_return_holds_before_an_extra_model_attempt(self):
        first = self.start(['Sage', 'Mint'], 1)
        held = self.revise(first, 'Use Mint.')
        self.assertEqual(held['status'], 'limited')
        self.assertEqual(held['callHold']['node'], 'draft')
        self.assertEqual(held['states']['draft']['revisions'], 1)
        self.assertEqual(len(self.requests), 1)
        self.engine.action(self.key, 'extend', token=held['callHold']['token'], add=1)
        final = self.engine.advance(self.key)
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['callBudget'], dict(initial=1, maximum=2, used=2))
        self.assertEqual(len(self.requests), 2)
