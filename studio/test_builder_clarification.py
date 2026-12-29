"""Exercise a reviewed ZIP clarification and repair with no provider or server."""
from pathlib import Path
import tempfile
import unittest

import app
import builder
from examples import cycle, node
import graph


class Clarification(unittest.TestCase):
    def test_reopen_answer_reject_and_repair_keep_the_exact_attachment(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        source = cycle('Notes', [node('note', 'Note', 'input', 0)], [])
        original = graph.digest(source)
        instructions = 'New script pack receives note as draft. Use op documents. Set the exact JSON below.'
        raw = '{ "version": 1, "documents": { "01-Note.md": "/draft" } }'
        question = 'Which label should the ZIP use?'
        revised = cycle('Notes', source['nodes'] + [
            node('pack', 'Brief', 'script', 1, out='object', op='documents',
                 arg=raw.replace('01-Note.md', 'Other.md'))], [('note', 'pack', 'draft')])
        replies = iter([(source, question), (source, ''), (revised, '')])
        calls = []

        def invoke(prompt, schema, cancel):
            self.assertNotIn('01-Note.md', prompt)
            calls.append(graph.loads(prompt[len(builder.RULES):]))
            draft, ask = next(replies)
            return dict(graph=graph.encode(draft).decode(), summary='', question=ask), dict(simulated=True)

        studio = app.Studio(Path(folder.name), invoke)
        self.addCleanup(studio.stop)
        request = studio.request

        def reviewed(data):
            view = request('build-preview', data)
            return dict(data, confirmed=True, material=view['material'], ticket=view['ticket'])

        data = dict(graph=source, mode='codex', keep=True,
                    intent=instructions+'\n```json\n'+raw+'\n```')
        first = request('build', reviewed(data))
        saved = request('proposal', dict(receipt=first['receipt']))
        self.assertEqual(saved['attachment'], dict(instructions=instructions, raw=raw))
        self.assertEqual(saved['question'], question)
        self.assertEqual(saved['graph'], source)

        # Match the composer's wire format for a reply to a saved question.
        attachment = saved['attachment']
        followup = '\n'.join([attachment['instructions'], saved['question'], 'Brief.', attachment['raw']])
        answer = dict(data, intent=followup)
        sent = reviewed(answer)
        with self.assertRaises(builder.InvalidProposal) as rejected:
            request('build', sent)
        self.assertEqual(rejected.exception.repair, 'files')
        self.assertEqual(len(list(studio.proposals.glob('*.json'))), 1)
        with self.assertRaisesRegex(ValueError, 'Review'):
            request('build', sent)

        retry = dict(answer, repair=rejected.exception.repair)
        with self.assertRaisesRegex(ValueError, 'Review'):
            request('build', dict(reviewed(retry), intent=followup.replace('01-Note.md', '02-Note.md')))
        self.assertEqual(len(calls), 2)
        result = request('build', reviewed(retry))
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[1]['request'], '\n'.join([instructions, question, 'Brief.']))
        self.assertEqual(calls[2], dict(calls[1], correction=builder.REPAIR['files']))
        reopened = request('proposal', dict(receipt=result['receipt']))
        self.assertEqual(reopened['intent'], followup)
        self.assertEqual(reopened['graph'], result['graph'])
        self.assertEqual(reopened['graph']['nodes'][-1]['config']['arg'], raw)
        self.assertEqual(graph.digest(source), original)
        self.assertFalse(list(studio.runs.iterdir()))
