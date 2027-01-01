"""A failed local Check can return a draft to its author twice."""
from copy import deepcopy
import json
import tempfile
import unittest

import run_repair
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


class TextDifference(unittest.TestCase):
    def failure(self, expected='Mint', actual='mint', *, pair=True, reverse=False, unrelated=False):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.engine = Engine(temp.name, lambda prompt, schema, cancel: ({'title': actual}, {'synthetic': True}))
        nodes = [node('source', 'Plant', 'input', 0),
                 node('draft', 'Writer', 'agent', 2, out='object', fields=['title'], prompt='Name it.'),
                 node('title', 'Read title', 'script', 3, op='field', arg='title'),
                 node('verify', 'Match plant', 'check', 4, op='equals_input' if pair else 'equals',
                      arg='' if pair else expected, target='draft')]
        wires = [('draft', 'title'), ('title', 'verify', 'left')]
        if pair:
            nodes.append(node('owner', 'Confirm title', 'human', 1, prompt='Use this title?'))
            wires.extend([('source', 'owner'), ('owner', 'verify', 'right')])
        wires.append(('owner' if pair and not unrelated else 'source', 'draft'))
        definition = cycle('Compare', nodes, wires[::-1] if reverse else wires)
        self.key = self.engine.create(definition, {'source': expected}, ['inference'], call_limit=1)
        run = self.engine.advance(self.key)
        if pair:
            self.engine.action(self.key, 'approve', 'owner', run['states']['owner']['token'])
            run = self.engine.advance(self.key)
        self.assertTrue(run['states']['verify']['denied'])
        return run

    def preview(self, run):
        scope = run_repair._scope(run, 'verify', run['events'][-1]['seq'])
        return run_repair._view(run, 'verify', *scope)

    def test_literal_exact_code_points_and_bounded_excerpts(self):
        prefix = '🌱' * 550
        for expected, actual in [('é', 'e\u0301'), ('\n', ' '), ('', 'X'), ('Y', '')]:
            run = self.failure(prefix + expected, prefix + actual, pair=False)
            view = self.preview(run)
            self.assertEqual(view['checkDetail']['expected'], view['checkDetail']['actual'])
            diff = view['textDifference']
            self.assertEqual((diff['op'], diff['field'], diff['offset'], diff['approval']),
                             ('equals', 'title', len(prefix), None))
            for key, tail in [('expected', expected), ('actual', actual)]:
                self.assertEqual(diff[key], dict(start=518, length=550 + len(tail), text=prefix[-32:] + tail))

    def test_approval_order_and_current_edit(self):
        for reverse in (True, False):
            run = self.failure(reverse=reverse)
            view = self.preview(run)
            self.assertIsNone(view['checkDetail'])
            diff = view['textDifference']
            seq = next(e['seq'] for e in run['events'] if e['event'] == 'approve')
            self.assertEqual(diff['approval'], dict(node='owner', label='Confirm title', seq=seq,
                                                    version=run['states']['owner']['version']))
            self.assertEqual((diff['op'], diff['expected']['text'], diff['actual']['text'], diff['offset']),
                             ('equals_input', 'Mint', 'mint', 0))
            data = dict(node='verify', mode='edit', raw='{"title":"Mine"}', expected=view['expected'],
                        version=view['version'], extra=False, confirmed=True, note='')
            with self.engine._edit(self.engine._path(self.key)) as stored:
                run_repair._change(stored, data, '')
            edited = self.preview(self.engine.advance(self.key))
            self.assertNotEqual(edited['version'], view['version'])
            self.assertEqual(edited['textDifference']['approval'], diff['approval'])
            self.assertEqual(edited['textDifference']['offset'], 3)
            self.assertEqual(edited['textDifference']['actual']['text'], 'Mine')

    def test_no_unbound_or_unrelated_approval(self):
        self.assertIsNone(self.preview(self.failure(unrelated=True))['textDifference'])
        run = self.failure()
        plan = run_repair.engine._Plan.for_run(run)
        for change in (dict(event='respond'), dict(version='stale'), dict(graph='other'), dict(node='draft'),
                       dict(seq=9999), dict(actor='elsewhere')):
            altered = deepcopy(run)
            next(e for e in altered['events'] if e['event'] == 'approve').update(change)
            self.assertIsNone(run_repair._text_difference(altered, plan, 'verify', 'draft'))
        for key in ('title', 'owner', 'draft', 'verify'):
            altered = deepcopy(run)
            altered['states'][key]['versions'] = {}
            self.assertIsNone(run_repair._text_difference(altered, plan, 'verify', 'draft'))
        self.assertIsNone(run_repair._text_difference(run, plan, 'verify', 'title'))

        for event, field in [('waiting', 'candidate'), ('started', 'versions'), ('completed', 'version')]:
            altered = deepcopy(run)
            who = 'draft' if event == 'started' else 'owner'
            next(e for e in altered['events'] if e['event'] == event and e['node'] == who)[field] = 'wrong'
            self.assertIsNone(run_repair._text_difference(altered, plan, 'verify', 'draft'))
        altered = deepcopy(run)
        altered['events'].append(next(e for e in altered['events'] if e['event'] == 'approve'))
        self.assertIsNone(run_repair._text_difference(altered, plan, 'verify', 'draft'))

    def test_require_reproducible_failure_and_match_full_text(self):
        run = self.failure('a' * 100, 'A' + 'a' * 99, pair=False)
        before = deepcopy(run)
        diff = self.preview(run)['textDifference']
        self.assertEqual(run, before)
        self.assertEqual(diff['offset'], 0)
        self.assertEqual(diff['expected'], dict(start=0, length=100, text='a' * 33))
        plan = run_repair.engine._Plan.for_run(run)
        plan.nodes['verify']['config']['arg'] = run['states']['title']['output']
        self.assertIsNone(run_repair._text_difference(run, plan, 'verify', 'draft'))
