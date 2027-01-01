"""Quoted names are data even if the title contains words used in instructions."""
from pathlib import Path
import tempfile
import unittest

import app
import builder
import graph
from examples import cycle, node


class BuilderTitles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []
        self.draft = None
        self.studio = app.Studio(Path(folder.name), self.invoke)
        self.addCleanup(self.studio.stop)
        self.source = cycle('Draft', [node('A-7_x', 'Entrée', 'input', 0)], [])
        self.title = '例 • Never Stop 🌙'
        self.intent = f'Copy as “{self.title}” version 2.1.3.'

    def invoke(self, prompt, schema, cancel):
        self.calls.append(graph.loads(prompt[len(builder.RULES):]))
        return dict(graph=graph.encode(self.draft or dict(self.source, name=self.name)).decode(),
                    question='', summary=''), dict(simulated=True)

    def send(self, name):
        self.name = name
        data = dict(graph=self.source, intent=self.intent, mode='codex', keep=True)
        view = self.studio.request('build-preview', data)
        return self.studio.request('build', dict(data, confirmed=True, ticket=view['ticket'],
                                                 material=view['material']))

    def test_wrong_name_then_recovery_with_requested_version(self):
        with self.assertRaisesRegex(builder.InvalidProposal, 'requested graph name'):
            self.send('Other')
        self.assertFalse(list(self.studio.proposals.iterdir()))
        result = self.send(self.title)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[-1]['requestedGraph'], dict(name=self.title, version='2.1.3'))
        self.assertEqual(result['graph'], dict(self.source, name=self.title, version='2.1.3'))
        reopened = self.studio.request('proposal', dict(receipt=result['receipt']))
        self.assertEqual(reopened['graph'], result['graph'])
        self.assertTrue(reopened['sameInstructions'])
        self.assertFalse(list(self.studio.runs.iterdir()))

    def test_words_inside_and_outside_quotes(self):
        for title in ('Never Stop', 'Not Now', 'Example', "Don’t Panic"):
            request = f'Copy as "{title}" version 2.1.3.'
            self.assertEqual(builder._literals(request), dict(name=title, version='2.1.3'))
            for older in (2, 3, 4):
                self.assertEqual(builder._literals(request, attachments=older), {})
        for request in ('Copy an example as "Never Stop" version 2.1.3.',
                        'Copy but never save as “Never Stop” version 2.1.3.',
                        'Copy but do not save as "Never Stop" version 2.1.3.',
                        'Copy as “Never Stop" version 2.1.3.',
                        'Copy as "Never Stop" version 2.1.3-beta.'):
            self.assertEqual(builder._literals(request), {}, request)

    def test_changed_title_cannot_use_an_earlier_preview(self):
        data = dict(graph=self.source, intent=self.intent, mode='codex', keep=True)
        view = self.studio.request('build-preview', data)
        data.update(intent=self.intent.replace('Stop', 'Start'), confirmed=True,
                    ticket=view['ticket'], material=view['material'])
        with self.assertRaisesRegex(ValueError, 'Review the current request'):
            self.studio.request('build', data)
        self.assertFalse(self.calls)
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_title_does_not_permit_an_unbounded_loop(self):
        loop = node('repeat', 'Repeat', 'loop', 1, op='trim', arg='', limit=25, until='')
        self.draft = cycle(self.title, self.source['nodes'] + [loop], [('A-7_x', 'repeat')])
        for limit in (257, None):
            loop['config']['limit'] = limit
            with self.assertRaisesRegex(builder.InvalidProposal, 'repeat:'):
                self.send(self.title)
        self.assertFalse(list(self.studio.proposals.iterdir()))
        self.assertFalse(list(self.studio.runs.iterdir()))

    def test_prose_example_does_not_bind(self):
        self.intent = 'Copy the example as "例" version 2.1.3.'
        self.assertEqual(self.send('Other')['graph']['name'], 'Other')
        self.assertNotIn('requestedGraph', self.calls[0])

    def test_format_four_keeps_prior_result(self):
        reply = dict(graph=graph.encode(self.source).decode(), question='', summary='')
        prompt = builder._preview_input(self.source, self.intent, attachments=4)[0]
        self.assertNotIn('requestedGraph', graph.loads(prompt[len(builder.RULES):]))
        receipt = dict(format=4, source=self.source, base=graph.digest(self.source),
                       intent=self.intent, requestBinding=graph.digest([self.intent, False, None, None]),
                       share=False, reply=reply, response=graph.digest(reply), provenance=dict(simulated=True),
                       request=graph.digest([prompt, builder.SCHEMA]), result=graph.digest(self.source))
        reopened = builder.reopen(receipt)
        self.assertEqual(reopened['graph'], self.source)
        self.assertFalse(reopened['sameInstructions'])
