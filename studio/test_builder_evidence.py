"""Offline synthetic proposals. The fake adapter can return only the supplied graph."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import builder
import builder_evidence
from examples import cycle, node
import graph


def start():
    return cycle('Brief', [node('topic', 'Topic', 'input', 0)], [])


def agent(prompt):
    return node('find', 'Research', 'agent', 2, out='object', fields=['notes'], prompt=prompt)


def task(prompt, access=None):
    n = agent(prompt)
    if access is not None:
        n['config']['access'] = dict(tools=access, instructions=[])
    return cycle('Brief', [node('topic', 'Topic', 'input', 0), n], [('topic','find')])


def scoped(prompt):
    return cycle('Brief', [
        node('docs', 'Sources', 'input', 0, out='object'),
        node('check', 'Validate', 'check', 1, out='object', op='sources', arg=''),
        agent(prompt)
    ], [('docs','check'), ('check','find')])


def guarded(when):
    return cycle('Brief', [
        node('choice', 'Choice', 'input', 0, out='boolean'),
        node('pass', 'Pass', 'script', 1, out='boolean', op='identity', arg=''),
        agent('Search the web.')
    ], [('choice','pass','flag','only-true'), ('pass','find'), ('choice','find','flag',when)])


class EvidenceRepair(unittest.TestCase):
    def setUp(self):
        self.records, self.calls = [], []

    def send(self, source, draft, question='', **options):
        reply = dict(graph=graph.encode(draft).decode(), summary='Private rejected answer.', question=question)
        def fake(prompt, schema):
            self.calls.append(prompt)
            return reply, dict(adapter='codex', outputDigest=graph.digest(reply))
        return builder.propose(source, 'Revise the task.', fake, self.records.append, **options)

    def reject(self, source, draft, **options):
        baseline = deepcopy((source, draft))
        start_count = len(self.calls)
        with self.assertRaises(builder.InvalidProposal) as problem:
            self.send(source, draft, **options)
        self.assertEqual(problem.exception.repair, 'evidence')
        self.assertNotIn('secret', str(problem.exception))
        self.assertEqual(len(self.calls), start_count + 1)
        self.assertEqual((source,draft), baseline)
        self.assertFalse(self.records)

    def test_fixed_search_cannot_open_originals_but_can_find_leads(self):
        for prompt in ('Use only the preset search queries. Open every URL.',
                       'Use search_web to clone the repository.',
                       'Use search_web to fetch the full page.'):
            self.reject(start(), task(prompt))
        for prompt in ('Use only approved queries. Summarize leads.',
                       'Use only preset search queries. Explain how to open URLs.',
                       'Investigate using the provided evidence packet.',
                       'Use search_web results as leads.', 'If permitted, call read_source.',
                       'Do not call read_source.', 'Use read_source or ask the owner.'):
            self.send(start(), task(prompt))

    def test_missing_selection_and_fresh_access(self):
        self.reject(start(), task('Call read_source to inspect secret material.'))
        self.send(start(), scoped('Call read_source.'))

    def test_denied_tools_preserved_and_fixed_reminder_does_not_echo_output(self):
        source = task('Summarize the input.', [])
        self.reject(source, task('Search the web. Find secret material.'), share=True)
        revised = self.send(source, task('Summarize the supplied excerpts.'), share=True, repair='evidence')
        self.assertEqual(revised['graph']['nodes'][1]['config']['access'], dict(tools=[],instructions=[]))
        body = graph.loads(self.calls[-1][len(builder.RULES):])
        self.assertEqual(body['correction'], builder_evidence.GUIDE)
        self.assertNotIn('secret', self.calls[-1])
        self.assertNotIn('Private rejected answer.', self.calls[-1])
        self.assertNotIn('access', body['current']['nodes'][1]['config'])
        self.assertEqual(builder.reopen(self.records[-1])['graph'], revised['graph'])
        for prompt in ('Use search_web findings as background.', 'Search the web excerpts supplied as input.',
                       'Use read_source outputs to draft notes.', 'Review the supplied evidence.'):
            self.send(source, task(prompt), share=True)

    def test_required_contradiction_not_unknown_optional_or_skippable_data(self):
        draft = guarded('only-false')
        draft['edges'][1]['when'] = 'only-true'
        self.reject(start(), draft)
        for mode in ('only-true', 'false', 'only-false'):
            self.send(start(), guarded(mode))

    def test_retained_settings_question_and_unchanged_prompts(self):
        source = task('Call read_source.', [])
        redacted = deepcopy(source)
        redacted['nodes'][1]['config'] = dict(retainedConfig=graph.digest(source['nodes'][1]['config']))
        self.send(source, redacted)
        self.send(source, redacted, question='Which sources should be supplied?')
        draft = task('Call read_source.')
        draft['nodes'][1]['x'] += 10
        self.send(source, draft, share=True)

    def test_nested_scope_considers_root_selection(self):
        child = cycle('Body', [node('docs', 'Docs', 'input', 0, out='object'),
                               agent('Use the input.')], [('docs','find')])
        root = cycle('Root', [
            node('docs', 'Sources', 'input', 0, out='object'),
            node('check', 'Validate', 'check', 1, out='object', op='sources', arg=''),
            node('body', 'Body', 'cycle', 2, out='object', pin=graph.digest(child))],
            [('docs','check'), ('check','body')], [child])
        draft = deepcopy(child)
        draft['nodes'][1]['config']['prompt'] = 'Call read_source.'
        self.send(root, draft, share=True, path=['body'])

    def test_historical_receipt_reopens_and_preview_bounds_the_extra_bytes(self):
        with patch.object(builder_evidence, 'conflict', return_value=None):
            result = self.send(start(), task('Call read_source.'))
        self.assertEqual(builder.reopen(self.records[0])['graph'], result['graph'])
        base = builder.preview(start(), 'Revise the task.', False, True)
        revised = builder.preview(start(), 'Revise the task.', False, True, repair='evidence')
        self.assertNotEqual(base['material'], revised['material'])
        self.assertLessEqual(revised['bytes'] - base['bytes'], base['repairMargins'][0])


if __name__ == '__main__':
    unittest.main()
