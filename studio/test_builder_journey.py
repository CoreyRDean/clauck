"""Exercise Studio copy and pin repair with scripted replies and no provider."""
from pathlib import Path
import tempfile
import unittest

import app
import builder
import graph
from examples import cycle, node


class BuilderJourney(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []
        self.studio = app.Studio(Path(folder.name), self.invoke)
        self.addCleanup(self.studio.stop)

        def child(version, exit_id):
            return dict(cycle('Two styles', [
                node('raw', 'Text', 'input', 0),
                node(exit_id, 'Upper', 'script', 1, op='upper', arg=''),
                node('soft', 'Lower', 'script', 1, 380, op='lower', arg='')
            ], [('raw', exit_id), ('raw', 'soft')]), version=version)

        old, new = child('1.0.0', 'loud'), child('2.0.0', 'headline')
        self.old, self.new = graph.digest(old), graph.digest(new)
        request = self.studio.request
        request('save', dict(graph=old))
        request('version-save', dict(previous=old, graph=new))
        source = cycle('Two columns', [
            node('text', 'Text', 'input', 0),
            node('left', 'Left', 'cycle', 1, out='object', pin=self.old),
            node('right', 'Right', 'cycle', 1, 380, out='object', pin=self.old),
        ], [('text', 'left'), ('text', 'right')], [old])
        source['nodes'].append(node('print', 'Print', 'script', 2, op='join', arg=' | '))
        for side in ('left', 'right'):
            source['edges'].append({'from':side, 'to':'print', 'port':side, 'when':'always',
                                    'type':'text', 'outlet':'loud'})
        self.source = source
        self.base = request('save', dict(graph=source))['digest']
        self.update = dict(id='left', pin=self.new)

    def invoke(self, prompt, schema, cancel):
        self.assertEqual(schema, builder.SCHEMA)
        body = graph.loads(prompt[len(builder.RULES):])
        self.calls.append(body)
        draft = body['current']
        if self.rename:
            draft['name'] = 'Other workspace'
        for n in draft['nodes']:
            if n['id'] in self.edits:
                n['config']['pin'] = self.new
        for edge in draft['edges']:
            if edge['from'] in self.edits:
                edge['outlet'] = 'headline'
        if self.modify:
            self.modify(draft)
        return dict(graph=graph.encode(draft).decode(), summary='Preview',
                    question=self.question), dict(simulated=True)

    def turn(self, source, intent, *, edits=(), question='', rename=False, repair=True,
             modify=None, share=False):
        self.modify = modify
        self.question, self.edits, self.rename = question, edits, rename
        data = dict(graph=source, intent=intent, mode='codex', keep=True, share=share)
        if repair:
            data['update'] = self.update
        request = self.studio.request
        view = request('build-preview', data)
        return request('build', dict(data, confirmed=True, material=view['material'], ticket=view['ticket']))

    def test_repair_after_a_question_preserves_the_original_and_other_instance(self):
        request = self.studio.request
        original = graph.encode(self.source)
        copied = request('copy-graph', dict(graph=self.source, name='Trial', version='1.0.0'))
        draft = copied['graph']
        self.assertTrue(request('update-preview', dict(graph=draft, **self.update))['error'])
        intent = 'Repair the left column.'
        first = self.turn(draft, intent, question='Which exit should replace loud?')
        self.assertEqual(first['graph'], draft)
        reopened = request('proposal', dict(receipt=first['receipt']))
        self.assertEqual(reopened['update'], self.update)
        followup = intent + '\n' + first['question'] + '\nUse headline.'
        second = self.turn(draft, followup, edits=('left',))
        self.assertEqual([c['requiredUpdate'] for c in self.calls], [self.update] * 2)
        self.assertEqual(self.calls[-1]['request'], followup)
        result = second['graph']
        self.assertEqual([n['config']['pin'] for n in result['nodes'] if n['kind']=='cycle'],
                         [self.new, self.old])
        self.assertEqual(request('proposal', dict(receipt=second['receipt']))['graph'], result)
        self.assertEqual(self.studio.versions.read(copied['digest']), draft)
        self.assertEqual(graph.encode(self.studio.versions.read(self.base)), original)
        self.assertFalse(list(self.studio.runs.iterdir()))

    def test_repair_cannot_upgrade_another_instance(self):
        with self.assertRaisesRegex(builder.InvalidProposal, 'other pinned'):
            self.turn(self.source, 'Repair only the left column.', edits=('left', 'right'))
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_pin_repair_preserves_existing_approval(self):
        source = self.source
        source['nodes'].append(node('accept', 'Accept', 'human', 3, prompt='Approve both columns?'))
        source['edges'].append({'from':'print', 'to':'accept', 'port':'value', 'type':'text', 'when':'always'})

        def remove(draft):
            draft['nodes'].pop()
            draft['edges'].pop()

        def reroute(draft):
            draft['edges'][-1]['from'] = 'text'

        def alter(draft):
            draft['nodes'][-1]['config']['prompt'] = 'Approve the first column?'

        for edit in (remove, reroute, alter):
            with self.subTest(edit=edit.__name__), self.assertRaisesRegex(builder.InvalidProposal, 'approval'):
                self.turn(source, 'Repair only the left column.', edits=('left',), modify=edit, share=True)
        self.assertFalse(list(self.studio.proposals.iterdir()))
        result = self.turn(source, 'Repair only the left column.', edits=('left',))
        reopened = self.studio.request('proposal', dict(receipt=result['receipt']))
        self.assertEqual(reopened['graph']['nodes'][-1], source['nodes'][-1])
        self.assertEqual(reopened['graph']['edges'][-1], source['edges'][-1])
        self.assertFalse(list(self.studio.runs.iterdir()))

    def test_pin_repair_can_rename_the_outlet_feeding_an_approval(self):
        source = self.source
        source['nodes'].append(node('accept', 'Accept', 'human', 2, prompt='Approve the title?'))
        source['edges'].append({'from':'left', 'to':'accept', 'port':'value', 'type':'text',
                                'when':'always', 'outlet':'loud'})
        result = self.turn(source, 'Repair only the left column.', edits=('left',))
        self.assertEqual(result['graph']['edges'][-1], dict(source['edges'][-1], outlet='headline'))

    def test_a_pin_repair_question_cannot_already_apply_the_update(self):
        with self.assertRaisesRegex(builder.InvalidProposal, 'clarification'):
            self.turn(self.source, 'Repair the left column.', edits=('left',), question='Which exit?')
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_a_repair_must_apply_the_selected_pin(self):
        with self.assertRaisesRegex(builder.InvalidProposal, 'requested pin'):
            self.turn(self.source, 'Repair the left column.', edits=('right',))
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_a_clarification_cannot_change_the_graph(self):
        with self.assertRaisesRegex(builder.InvalidProposal, 'clarification'):
            self.turn(self.source, 'Change the title.', question='Which title?', rename=True, repair=False)
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_first_question_can_preserve_an_empty_draft(self):
        blank = dict(self.source, nodes=[], edges=[], packages={})
        first = self.turn(blank, 'Make a filter.', question='What should it filter?', repair=False)
        self.assertEqual(self.studio.proposal(first['receipt'])['graph'], blank)

        with self.assertRaisesRegex(builder.InvalidProposal, 'graph is empty'):
            self.turn(blank, 'Make a filter.', repair=False)

    def test_editing_proposal_data_does_not_mutate_the_source(self):
        draft = self.turn(self.source, 'Rename the workspace.', rename=True, repair=False)['graph']
        draft['nodes'][-1]['config']['arg'] = ' / '
        draft['packages'][self.old]['name'] = 'Local edit'
        self.assertEqual(graph.digest(self.source), self.base)
