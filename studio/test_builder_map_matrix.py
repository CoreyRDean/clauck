"""Exercise ZIP attachments through the builder with a simulated provider."""
import unittest

import builder
from examples import cycle, node
import graph


class MapMatrix(unittest.TestCase):
    def setUp(self):
        self.source = cycle('Book', [node('note', 'Note', 'input', 0)], [])
        self.step = 'New script pack receives note. Use op documents. Set the exact JSON below.\n'
        self.raw = '{ "version": 1, "documents": {"00-START.md":"/note","01-Notes.txt":"/note"} }'
        self.calls = []
        self.records = []

    def model(self, prompt, schema):
        self.calls.append(prompt)
        draft = cycle('Book', self.source['nodes'] + [
            node('pack', 'Pack', 'script', 1, out='object', op='documents',
                 arg=self.raw)], [('note', 'pack')])
        draft['nodes'][-1]['config']['arg'] = self.raw.replace('00-START.md', '../Other.md')
        return dict(graph=graph.encode(draft).decode(), question='', summary=''), dict(simulated=True)

    def test_long_checklist_and_clarification(self):
        def clarify(prompt, schema):
            self.calls.append(prompt)
            return dict(graph=graph.encode(self.source).decode(), question='Which tone?', summary=''), dict(simulated=True)
        for lead in ['- ', '* ', '• ', 'Step 3: ', '3) Please add a ', '3. ']:
            with self.subTest(lead=lead):
                prose = ('Keep the example node and existing labels. ' * 90) + '\n'
                intent = prose + lead + self.step + '```json\n' + self.raw + '\n```'
                question = builder.propose(self.source, intent, clarify, self.records.append)
                attached = builder.reopen(self.records[-1])['attachment']
                followup = '\n'.join([attached['instructions'], question['question'], 'Neutral.', attached['raw']])
                result = builder.propose(self.source, followup, self.model, self.records.append)
                self.assertEqual(result['graph']['nodes'][-1]['config']['arg'], self.raw)
                self.assertEqual(builder.reopen(self.records[-1])['graph'], result['graph'])
                self.assertIn('Neutral.', self.calls[-1])
                for prompt in self.calls[-2:]:
                    self.assertNotIn('01-Notes.txt', prompt)
                    self.assertEqual(graph.loads(prompt[len(builder.RULES):])['attachedFiles']['count'], 2)

    def test_conflicting_maps_and_self_reference_hold_before_call(self):
        for intent in [
            'Example. ' + self.step + self.step + self.raw.replace('01-Notes.txt', '../Notes.txt'),
            'Example. ' + self.step + '- ' + self.step + self.raw.replace('01-Notes.txt', '00-start.md'),
            'Do not add a new script. Instead,\n- ' + self.step.replace('receives','uses') + self.raw,
            self.step.replace('receives note', 'receives pack as note') + self.raw,
            self.step + self.raw.replace('01-Notes.txt', '00-START.md'),
            self.step + self.raw.replace('/note', '/missing'),
        ]:
            with self.subTest(intent=intent):
                with self.assertRaises(ValueError):
                    builder.preview(self.source, intent, False, False)
                with self.assertRaises(ValueError):
                    builder.propose(self.source, intent, self.model, self.records.append)
                self.assertEqual(self.calls, [])
                self.assertEqual(self.records, [])

    def test_example_labels_do_not_force_a_new_step(self):
        for lead in ('For example:\n', 'Example:\n- ', 'This is an example. ', 'Do not add a '):
            with self.subTest(lead=lead):
                view = builder.preview(self.source, lead + self.step + self.raw, False, False)
                self.assertEqual(view['files'], 0)
        self.assertEqual(builder.preview(self.source, 'Keep the example.\n' + self.step + self.raw,
                                         False, False)['files'], 2)

    def test_format_three_reopens_under_original_example_rules(self):
        # A format 3 request beginning with this label still bound the list.
        intent = 'For example:\n' + self.step + self.raw
        reply, provenance = self.model('', builder.SCHEMA)
        original = graph.loads(reply['graph'])
        original['nodes'][-1]['config']['arg'] = self.raw
        receipt = dict(format=3, source=self.source, base=graph.digest(self.source),
                       intent=intent, requestBinding=graph.digest([intent, False, None, None]),
                       share=False, reply=reply, response=graph.digest(reply), provenance=provenance,
                       request='67d2a2852f736649cc60013eedba1d94af2cefe35fcf42c1a2fb1081ae426568',
                       result=graph.digest(original))
        self.assertEqual(builder.reopen(receipt)['graph'], original)

    def test_direct_send_obeys_preview_size_limit(self):
        keys = ['match' + str(i) for i in range(70)]
        nodes = [node(key, 'Match', 'script', 1, out='boolean', op='contains', arg='x'*900) for key in keys]
        large = cycle('Book', self.source['nodes'] + nodes, [('note', key) for key in keys])
        intent = self.step + self.raw
        with self.assertRaisesRegex(ValueError, '64 KiB'):
            builder.preview(large, intent, True, False)
        with self.assertRaisesRegex(ValueError, '64 KiB'):
            builder.propose(large, intent, self.model, share=True)
        self.assertFalse(self.calls)
        self.assertEqual(builder.preview(large, intent, False, False)['files'], 2)

    def test_edit_while_waiting_cannot_rebase_the_reply(self):
        def stale(prompt, schema):
            reply = self.model(prompt, schema)
            self.source['nodes'][0]['label'] = 'Edited'
            return reply
        with self.assertRaisesRegex(ValueError, 'changed'):
            builder.propose(self.source, self.step + self.raw, stale, self.records.append)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(self.records)
