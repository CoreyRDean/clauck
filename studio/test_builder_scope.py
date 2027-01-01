"""Synthetic Builder turns. No provider, live library, save or run beyond fixture snapshots."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import app
import builder
import graph
from examples import cycle, node


def wrap(name, child, kind='cycle'):
    settings = {'pin':graph.digest(child)}
    if kind == 'repeat':
        settings['limit'] = 2
    return cycle(name, [node('text', 'Text', 'input', 0),
                        node('first', 'First', kind, 1, **settings),
                        node('other', 'Other', 'cycle', 2, pin=settings['pin'])],
                 [('text', 'first'), ('first', 'other')], [child])


def target(g, *path):
    for key in path:
        n = next(n for n in g['nodes'] if n['id'] == key)
        g = g['packages'][n['config']['pin']]
    return g


class Scope(unittest.TestCase):
    def setUp(self):
        self.leaf = cycle('Check', [node('text', 'Text', 'input', 0),
                                    node('ask', 'Approve', 'human', 1, prompt='Hidden note'),
                                    node('end', 'Clean', 'script', 2, op='trim', arg='')],
                          [('text', 'ask'), ('ask', 'end')])
        self.group = wrap('Middle', self.leaf, 'repeat')
        self.source = wrap('Private root', self.group)
        self.before = deepcopy(self.source)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.studio = app.Studio(Path(tmp.name), self.invoke)
        self.addCleanup(self.studio.stop)
        self.request = self.studio.request
        self.calls = []
        self.question = ''
        self.edit = lambda g: g['nodes'][-1].update(label='Trim here')
        self.data = dict(graph=self.source, mode='codex', intent='Change label', keep=True,
                         path=['first', 'first'])

    def invoke(self, prompt, schema, cancel):
        self.calls.append(prompt)
        draft = graph.loads(prompt[len(builder.RULES):])['current']
        self.edit(draft)
        return dict(graph=graph.encode(draft).decode(), summary='Proposed', question=self.question), dict(simulated=True)

    def send(self, **options):
        data = dict(self.data, **options)
        view = self.request('build-preview', data)
        result = self.request('build', dict(data, confirmed=True, material=view['material'], ticket=view['ticket']))
        self.assertEqual(self.calls[-1], view['prompt'])
        self.assertEqual(self.source, self.before)
        self.assertFalse(list(self.studio.runs.iterdir()))
        self.assertFalse(list(self.studio.versions.root.iterdir()))
        return result

    def test_nested_fork(self):
        result = self.send()
        self.assertNotIn('Private root', self.calls[0])
        self.assertNotIn('Hidden note', self.calls[0])
        g = graph.validate(result['graph'])
        group = target(g, 'first')
        leaf = target(group, 'first')
        self.assertEqual(target(g, 'other'), self.group)
        self.assertEqual(target(group, 'other'), self.leaf)
        self.assertEqual(group['nodes'][1]['config']['limit'], 2)
        self.assertEqual(group['version'], '1.0.1')
        self.assertEqual(leaf['version'], '1.0.1')
        self.assertEqual(leaf['nodes'][-1]['label'], 'Trim here')
        self.assertEqual(leaf['nodes'][1], self.leaf['nodes'][1])
        self.assertEqual(result['base'], graph.digest(self.source))
        saved = self.request('proposal', dict(receipt=result['receipt']))
        self.assertEqual(saved['graph'], g)
        self.assertEqual(saved['scope'], result['scope'])
        self.assertEqual(saved['scope']['path'], ['first', 'first'])
        self.assertEqual(saved['scope']['forks'], [
            dict(id='first', before=graph.digest(self.leaf), after=graph.digest(leaf)),
            dict(id='first', before=graph.digest(self.group), after=graph.digest(group))])
        self.assertFalse(list(self.studio.library.iterdir()))

    def test_selected_snapshot_only_and_independent_replay(self):
        selected = cycle('Proofread', [node('source', 'Text', 'input', 0),
                                        node('confirm', 'Private label', 'human', 1, prompt='Private prompt')],
                         [('source', 'confirm')])
        pin = self.request('save', dict(graph=selected))['digest']
        self.request('save', dict(graph=dict(selected, name='Unrelated library entry')))

        def add(g):
            g['nodes'].append(node('check', 'Use pin', 'cycle', 3, pin=pin))
            g['edges'].append({'from':'end', 'to':'check', 'port':'text', 'when':'always', 'type':'text'})

        self.edit = add
        result = self.send(reuse=pin, share=True)
        self.assertIn('Hidden note', self.calls[0])
        self.assertIn('Proofread', self.calls[0])
        for text in ('Private label', 'Private prompt', 'Unrelated library entry', 'Private root'):
            self.assertNotIn(text, self.calls[0])
        self.assertEqual(target(result['graph'], 'first', 'first', 'check'), selected)
        self.assertEqual(self.studio.versions.read(pin), selected)
        (self.studio.library / (pin + '.json')).unlink()
        replay = self.request('proposal', dict(receipt=result['receipt']))
        self.assertEqual(replay['graph'], result['graph'])
        self.assertTrue(replay['sameInstructions'])
        self.assertEqual(len(self.calls), 1)
        with self.assertRaisesRegex(ValueError, 'missing'):
            self.request('build-preview', dict(self.data, reuse=pin))

    def test_no_implicit_snapshot_and_no_alternate_scope(self):
        pin = self.request('save', dict(graph=self.leaf))['digest']
        for change in [dict(path=['other','first']), dict(reuse=pin), dict(share=True), dict(path=[])]:
            view = self.request('build-preview', dict(self.data, path=['first']))
            self.assertNotIn('Hidden note', view['prompt'])
            with self.assertRaisesRegex(ValueError, 'Review the current request'):
                self.request('build', dict(dict(self.data, path=['first']), confirmed=True,
                                           material=view['material'], ticket=view['ticket'], **change))
        for path in [['missing'], ['text'], ['first'] * 8, 3, ['first', 2]]:
            with self.assertRaisesRegex(ValueError, 'Choose'):
                self.request('build-preview', dict(self.data, path=path))
        self.assertFalse(self.calls)
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_reject_changed_approvals_and_invalid_repin(self):
        def bypass(g):
            g['nodes'][1]['config']['prompt'] = 'Changed'
        self.edit = bypass
        with self.assertRaisesRegex(builder.InvalidProposal, 'approvals'):
            self.send(share=True)

        def wrong_type(g):
            g['nodes'][-1].update(out='number', config=dict(op='count', arg=''))
        self.edit = wrong_type
        with self.assertRaisesRegex(builder.InvalidProposal, 'break the parent'):
            self.send(share=True)
        self.assertEqual(self.source, self.before)
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_no_op_question_and_changed_receipt(self):
        self.edit = lambda g: None
        for self.question in ('', 'Which label?'):
            result = self.send()
            self.assertEqual(result['graph'], self.source)
            file = self.studio.proposals / (result['receipt'] + '.json')
            record = graph.loads(file.read_bytes())
            with self.assertRaisesRegex(ValueError, 'original request changed'):
                builder.reopen(dict(record, path=['other','first']))
        self.edit = lambda g: g['nodes'][-1].update(label='Changed')
        with self.assertRaisesRegex(builder.InvalidProposal, 'clarification'):
            self.send()

    def test_full_opt_in_and_size_limit(self):
        def agent_graph(prompt):
            child = cycle('Writer', [node('input', 'Message', 'input', 0),
                                     node('ask', 'Compose', 'agent', 1, out='object', prompt=prompt, fields=['text']),
                                     node('end', 'Text', 'script', 2, out='text', op='field', arg='text')],
                          [('input', 'ask'), ('ask', 'end')])
            return wrap('Outer', child)
        prompt = '文' * 1500
        data = dict(graph=agent_graph(prompt), path=['first'])
        self.send(**data, share=True)
        self.assertNotIn(prompt, self.calls[0])
        result = self.send(**data, share=True, shareLarge=True)
        self.assertIn(prompt, self.calls[-1])
        self.assertTrue(self.request('proposal', dict(receipt=result['receipt']))['sameInstructions'])
        with self.assertRaisesRegex(ValueError, 'Choose how much'):
            self.send(**data, shareLarge=True)
        with self.assertRaisesRegex(ValueError, '64 KiB'):
            self.send(graph=agent_graph(prompt*20), path=['first'], share=True, shareLarge=True)
        self.assertEqual(len(self.calls), 2)

    def test_second_edit_avoids_embedded_version_collision(self):
        first = self.send()['graph']
        self.edit = lambda g: g['nodes'][-1].update(label='Second edit')
        second = self.send(graph=first, path=['other', 'first'])['graph']
        self.assertEqual(target(second, 'first'), target(first, 'first'))
        self.assertEqual(target(second, 'other')['version'], '1.0.2')
        self.assertEqual(target(second, 'other', 'first')['version'], '1.0.2')
        self.assertEqual(target(second, 'other', 'other'), self.leaf)

    def test_reuse_from_root_requires_selected_pin_and_valid_snapshot(self):
        pin = self.request('save', dict(graph=self.leaf))['digest']
        other = self.request('save', dict(graph=dict(self.leaf, name='Different')))['digest']
        root = cycle('New', [node('text', 'Message', 'input', 0)], [])
        data = dict(graph=root, path=[], reuse=pin)
        with self.assertRaisesRegex(builder.InvalidProposal, 'did not use'):
            self.send(**data)

        def add(g, key):
            g['nodes'].append(node('check', 'Check', 'cycle', 1, pin=key))
            g['edges'].append({'from':'text', 'to':'check', 'port':'text', 'when':'always', 'type':'text'})
        self.edit = lambda g: add(g, other)
        with self.assertRaisesRegex(builder.InvalidProposal, 'Unknown package'):
            self.send(**data)
        self.assertFalse(list(self.studio.proposals.iterdir()))
        self.edit = lambda g: add(g, pin)
        result = self.send(**data)
        self.assertEqual(target(result['graph'], 'check'), self.leaf)
        self.assertNotIn('Different', self.calls[-1])
        view = self.request('build-preview', dict(self.data, **data))
        (self.studio.library / (pin + '.json')).write_bytes(graph.encode(dict(self.leaf, name='Different')))
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.request('build', dict(self.data, **data, confirmed=True, material=view['material'], ticket=view['ticket']))
        self.assertEqual(len(self.calls), 3)

    def test_review_criteria_are_visible_only_with_full_opt_in_and_stay_protected(self):
        criteria = 'Long criterion ' * 100
        child = cycle('Writer', [node('input', 'Message', 'input', 0),
                                 node('ask', 'Compose', 'agent', 1, out='object', prompt='Write', fields=['text']),
                                 node('review', 'Review', 'review', 2, out='object', target='ask', criteria=[criteria]),
                                 node('end', 'Text', 'script', 3, out='text', op='field', arg='text')],
                      [('input', 'ask'), ('ask', 'review'), ('review', 'end')])
        data = dict(graph=wrap('Outer', child), path=['first'], share=True)
        self.send(**data)
        self.assertNotIn(criteria, self.calls[-1])
        self.send(**data, shareLarge=True)
        self.assertIn(criteria, self.calls[-1])
        self.edit = lambda g: g['nodes'][2]['config'].update(criteria=['Replacement'])
        with self.assertRaisesRegex(builder.InvalidProposal, 'approvals'):
            self.send(**data, shareLarge=True)
