"""Synthetic Builder proposals only. Never run the proposed scripts."""
import unittest
from copy import deepcopy

import builder
import graph
from examples import cycle, node


class ScriptLimits(unittest.TestCase):
    def setUp(self):
        self.base = cycle('Example', [node('idea', 'Idea', 'input', 0)], [])
        self.draft = cycle('Example', self.base['nodes'] + [
            node('build', 'Build', 'program', 1, language='python', source='print(1)',
                 stdin='idea', argv=[], timeout=5, maxBytes=65536)], [('idea', 'build')])
        self.saved = []

    def propose(self, limit):
        self.draft['nodes'][1]['config']['maxBytes'] = limit
        reply = dict(graph=graph.encode(self.draft).decode(), summary='Build', question='')
        return builder.propose(self.base, 'Add a Python Script node',
                               lambda *_: (reply, dict(adapter='codex', outputDigest=graph.digest(reply))),
                               self.saved.append)

    def test_large_new_limit_repaired_before_review_and_replays(self):
        result = self.propose(2097152)
        self.assertEqual(result['graph']['nodes'][1]['config']['maxBytes'], 2000000)
        self.assertIn('2000000', result['summary'])
        self.assertEqual(graph.loads(self.saved[0]['reply']['graph']), self.draft)
        self.assertEqual(builder.reopen(self.saved[0])['graph'], result['graph'])
        with self.assertRaisesRegex(ValueError, 'stdout limit'):
            graph.validate(self.draft)

    def test_bad_types_and_nonpositive_limits_need_specific_repair(self):
        for limit in (False, 0, -1, '65536', 12.5):
            with self.assertRaisesRegex(builder.InvalidProposal, 'stdout limit') as caught:
                self.propose(limit)
            self.assertEqual(caught.exception.repair, 'stdout')
        self.assertFalse(self.saved)
        for repair in (None, 'stdout'):
            prompt = builder.preview(self.base, 'Add a Python Script node', False, False, repair=repair)['prompt']
            self.assertIn('2000000', prompt)
            self.assertIn('maxBytes', prompt)

    def test_previous_receipt_keeps_original_instructions(self):
        result = self.propose(65536)
        record = dict(self.saved[0], format=11)
        old = builder._preview_input(self.base, record['intent'], attachments=11)[0]
        self.assertNotIn('2000000', old)
        record['request'] = graph.digest([old, builder.SCHEMA])
        restored = builder.reopen(record)
        self.assertFalse(restored['sameInstructions'])
        self.assertEqual(restored['graph'], result['graph'])

    def test_valid_limits_unchanged(self):
        for limit in (1, 65536, 2000000):
            self.assertEqual(self.propose(limit)['graph'], self.draft)

    def test_existing_script_not_normalized(self):
        self.base = deepcopy(self.draft)
        self.draft['nodes'][1]['config']['maxBytes'] = 2097152
        with self.assertRaisesRegex(ValueError, 'stdout limit'):
            builder.proposal(self.base, dict(graph=graph.encode(self.draft).decode(), summary='', question=''),
                             {}, {}, {})
