"""Check proposal effects and typed edits with in-memory replies and receipts."""
from copy import deepcopy
import unittest

import builder
import graph
from examples import cycle, node


class EffectCases(unittest.TestCase):
    def setUp(self):
        self.source = cycle('Note', [node('raw', 'Note', 'input', 0)], [])

    def check_turn(self, intent, draft, *, error=None, effects=()):
        original = graph.encode(self.source)
        calls, receipts = [], []

        def invoke(prompt, schema):
            calls.append((prompt, schema))
            return dict(graph=graph.encode(draft).decode(), summary='Proposal', question=''), dict(simulated=True)

        def keep(record):
            receipts.append(record)
            return graph.digest(record)

        if error:
            with self.assertRaisesRegex(builder.InvalidProposal, error):
                builder.propose(self.source, intent, invoke, keep)
        else:
            result = builder.propose(self.source, intent, invoke, keep)
            self.assertEqual(result['graph'], draft)
            self.assertEqual(result['effects'], list(effects))
            self.assertEqual(result['receipt'], graph.digest(receipts[0]))
            reopened = builder.reopen(receipts[0])
            self.assertEqual(reopened['graph'], draft)
            self.assertEqual(reopened['effects'], list(effects))
        self.assertEqual((len(calls), len(receipts)), (1, 0 if error else 1))
        self.assertEqual(graph.encode(self.source), original)

    def test_unsupported_actions_and_embedded_grants_leave_no_receipt(self):
        draft = cycle('Note', [*self.source['nodes'], node('tidy', 'Trim', 'script', 1, op='trim', arg='')],
                      [('raw', 'tidy')])
        self.check_turn('Trim the note.', dict(draft, grants=['inference']), error='Graph requires')
        for op in ('send_email', 'write_file'):
            with self.subTest(op=op):
                invalid = deepcopy(draft)
                invalid['nodes'][1]['config']['op'] = op
                self.check_turn('Trim the note.', invalid, error='supported script action')
        self.check_turn('Trim the note.', draft)

    def test_wrong_wire_type_then_incompatible_destination(self):
        draft = cycle('Note', [*self.source['nodes'],
                               node('count', 'Length', 'script', 1, out='number', op='count', arg=''),
                               node('show', 'Show', 'script', 2, op='template', arg='{count}')],
                      [('raw', 'count'), ('count', 'show')])
        intent = 'Show the number of characters.'
        invalid = deepcopy(draft)
        invalid['edges'][1]['type'] = 'text'
        self.check_turn(intent, invalid, error='wire type')
        invalid['edges'][1]['type'] = 'number'
        invalid['nodes'][2]['config'] = dict(op='upper', arg='')
        self.check_turn(intent, invalid, error='needs text')
        self.check_turn(intent, draft)

    def test_rename_add_agent_extract_field_and_require_approval(self):
        draft = cycle('Headline', [*self.source['nodes'],
                                  node('draft', 'Draft', 'agent', 1, out='object',
                                       prompt='Write a headline.', fields=['shortTitle']),
                                  node('title', 'Title', 'script', 2, op='field', arg='shortTitle'),
                                  node('check', 'Approve', 'human', 3, prompt='Use this title?', target='draft')],
                      [('raw', 'draft'), ('draft', 'title'), ('title', 'check')])
        self.check_turn('Rename to Headline. Draft a headline and ask me to approve the title.',
                        draft, effects=['inference'])

    def test_external_action_words_are_valid_as_literal_text(self):
        draft = cycle('Note', [*self.source['nodes'],
                               node('flag', 'Detect label', 'script', 1, out='boolean',
                                    op='contains', arg='send_email')],
                      [('raw', 'flag')])
        self.check_turn('Check whether the note contains the literal text send_email.', draft)
