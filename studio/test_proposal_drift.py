"""Compare saved proposals to today's preview without another model call."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import app
import builder
import graph
from examples import cycle, node


class ProposalDrift(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = cycle('Book', [node('note', 'Note', 'input', 0)], [])
        self.reply = dict(graph=graph.encode(self.source).decode(), question='Which tone?', summary='')
        self.model = Mock(return_value=(self.reply, dict(simulated=True)))
        self.studio = app.Studio(Path(folder.name), invoke=self.model)
        self.addCleanup(self.studio.stop)
        self.request = self.studio.request

    def legacy(self, intent):
        prompt = builder._preview_input(self.source, intent, attachments=3)[0]
        return self.studio.keep_proposal(dict(
            format=3, source=self.source, base=graph.digest(self.source), intent=intent,
            requestBinding=graph.digest([intent, False, None, None]), share=False,
            reply=self.reply, response=graph.digest(self.reply), provenance=dict(simulated=True),
            request=graph.digest([prompt, builder.SCHEMA]), result=graph.digest(self.source)))

    def test_example_label_changes_what_the_model_would_receive(self):
        raw = '{"version":1,"documents":{"Local.txt":"/note"}}'
        intent = ('For example:\nNew script pack receives note. Use op documents. '
                  'Set the exact JSON below.\n' + raw)
        key = self.legacy(intent)
        data = dict(mode='codex', intent=intent, graph=self.source, keep=True)
        view = self.request('build-preview', data)
        self.assertIn('Local.txt', view['prompt'])
        saved = self.request('proposal', dict(receipt=key))
        self.assertEqual(saved['attachment']['raw'], raw)
        self.assertNotEqual(saved['request'], graph.digest([view['prompt'], view['schema']]))
        self.assertFalse(saved['sameInstructions'])
        self.model.assert_not_called()
        fresh = self.request('build', dict(data, confirmed=True, ticket=view['ticket'], material=view['material']))
        current = self.request('proposal', dict(receipt=fresh['receipt']))
        self.assertTrue(current['sameInstructions'])
        self.assertNotIn('attachment', current)
        self.model.assert_called_once()

    def test_old_request_now_rejected_still_opens(self):
        intent = ('New script pack receives pack as note. Use op documents. '
                  'Set the exact JSON below.\n{"version":1,"documents":{"Local.txt":"/note"}}')
        key = self.legacy(intent)
        with self.assertRaisesRegex(ValueError, 'itself'):
            self.request('build-preview', dict(mode='codex', intent=intent, graph=self.source))
        saved = self.request('proposal', dict(receipt=key))
        self.assertFalse(saved['sameInstructions'])
        self.assertEqual(saved['graph'], self.source)
        other = self.legacy('Keep it.')
        self.assertTrue(self.request('proposal', dict(receipt=other))['sameInstructions'])
        self.assertEqual(len(self.request('proposals', {})['items']), 2)
        self.model.assert_not_called()
