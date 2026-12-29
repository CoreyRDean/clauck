"""Start on an empty canvas with scripted model replies and run only a local script."""
from pathlib import Path
import tempfile
import unittest

import app
import builder
import graph
from examples import cycle, node


class BlankBuilder(unittest.TestCase):
    def test_empty_question_needs_a_graph_before_studio_keeps_a_receipt(self):
        blank = dict(format=1, name='Untitled graph', version='1.0.0', nodes=[], edges=[], packages={})
        ready = cycle('Clean note', [
            node('note', 'Note', 'input', 0),
            node('trim', 'Trim', 'script', 1, op='trim', arg=''),
        ], [('note', 'trim')])
        intent = 'Clean a note.'
        question = 'Which change?'
        padding = ' \t\n\u00a0'
        calls = []

        def invoke(prompt, schema, cancel):
            self.assertEqual(schema, builder.SCHEMA)
            payload = graph.loads(prompt[len(builder.RULES):])
            self.assertEqual(payload['current'], blank)
            calls.append(payload['request'])
            return reply, dict(simulated=True)

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        studio = app.Studio(Path(folder.name), invoke)
        self.addCleanup(studio.stop)
        request = studio.request

        def turn(text, draft, answer):
            nonlocal reply
            reply = dict(graph=graph.encode(draft).decode(), summary='', question=answer)
            data = dict(graph=blank, mode='codex', keep=True, intent=text)
            preview = request('build-preview', data)
            return request('build', dict(data, confirmed=True, material=preview['material'],
                                         ticket=preview['ticket']))

        reply = None
        with self.assertRaises(builder.InvalidProposal):
            turn(intent, blank, padding)
        self.assertFalse(list(studio.proposals.iterdir()))
        first = turn(intent, blank, question)
        reopened = request('proposal', dict(receipt=first['receipt']))
        self.assertEqual(reopened['graph'], blank)
        followup = '\n'.join([intent, reopened['question'], 'Trim whitespace.'])
        result = turn(followup, ready, '')
        self.assertEqual(result['question'], '')
        saved = request('proposal', dict(receipt=result['receipt']))
        self.assertEqual(saved['response'], graph.digest(reply))
        self.assertEqual(saved['question'], '')
        self.assertEqual(saved['graph'], ready)
        self.assertFalse(list(studio.library.iterdir()))
        self.assertFalse(list(studio.runs.iterdir()))
        run = request('start', dict(graph=saved['graph'], inputs=dict(note='  leaf  '), grants=[]))
        with studio.changed:
            self.assertTrue(studio.changed.wait_for(lambda: not studio.active, 10))
        state = request('read', dict(id=run['id']))
        self.assertEqual(state['status'], 'completed')
        self.assertEqual(state['states']['trim']['output'], 'leaf')
        self.assertEqual(calls, [intent, intent, followup])
