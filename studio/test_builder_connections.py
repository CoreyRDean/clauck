"""One explicit wire edit to an otherwise rejected proposal. No live inference."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import app
import builder
import graph
from examples import cycle, node


class ConnectionRepair(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.left = node('left', 'First idea', 'input', 0)
        self.right = node('right', 'Second idea', 'input', 0, row=320)
        self.private = node('writer', 'Writer', 'agent', 1, out='object',
                            prompt='Private synthetic note', fields=['result'])
        self.base = cycle('Example', [self.left, self.right, self.private], [('left', 'writer')])
        self.draft = cycle('Example', [self.left, self.right, deepcopy(self.private),
                                    node('trim', 'Clean up', 'script', 1, op='trim', arg=''),
                                    node('result', 'Ready to review', 'script', 2, op='upper', arg='')],
                           [('left', 'writer'), ('left', 'trim'), ('trim', 'result')])
        self.draft['nodes'][2]['config'] = {}
        self.draft['edges'][1]['from'] = 'absent'
        self.calls = []
        self.editor = 'd' * 32
        self.studio = app.Studio(self.home, self.reply)
        self.addCleanup(self.studio.stop)

    def reply(self, prompt, schema, cancel=None):
        self.calls.append(prompt)
        return dict(graph=self.raw, summary='Added a result', question=''), dict(simulated=True)

    def build(self, *, local=True, offer=True, keep=True, raw=None):
        self.raw = graph.encode(self.draft).decode() if raw is None else raw
        data = dict(graph=deepcopy(self.base), intent='Add a result', mode='codex', keep=keep)
        p = self.studio.request('build-preview', data, local_log=local)
        if offer:
            data['wireEditor'] = self.editor
        return self.studio.request('build', dict(data, ticket=p['ticket'], material=p['material'], confirmed=True),
                                   local_log=local)

    def fail_build(self, **kw):
        with self.assertRaises(builder.InvalidProposal) as rejected:
            self.build(**kw)
        return getattr(rejected.exception, 'connection', None)

    def choice(self, source='right', **kw):
        issue = self.fail_build(**kw)
        self.assertEqual([n['id'] for n in issue['choices']], ['left', 'right'])
        self.assertEqual((issue['target'], issue['port'], issue['type'], issue['missing']),
                         ('trim', 'left', 'text', 'absent'))
        self.assertNotIn('Private synthetic note', str(issue) + self.calls[-1])
        return dict(editor=self.editor, token=issue['token'], base=issue['base'], source=source)

    def connect(self, choice, local=True):
        return self.studio.request('build-connect', choice, local_log=local)

    def test_exact_saved_reply_and_separate_choice_survive_a_new_window(self):
        decision = self.choice()
        self.assertFalse(list(self.studio.proposals.iterdir()))
        self.assertNotIn('connection', self.draft)
        result = self.connect(decision)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result['graph']['nodes'][2], self.private)
        expected = deepcopy(self.draft['edges'])
        expected[1]['from'] = 'right'
        self.assertEqual(result['graph']['edges'], expected)
        self.assertIn('right', result['localFixes'][0])
        self.assertIn('absent', result['localFixes'][0])
        self.assertFalse(list(self.studio.library.iterdir()))
        self.assertFalse(list(self.studio.runs.iterdir()))
        # The window can close after dispatch but before showing the result.
        self.assertEqual(result, self.connect(decision))
        self.assertEqual(len(list(self.studio.proposals.glob('*.json'))), 1)
        self.assertEqual(len(self.calls), 1)
        path = self.studio.proposals / (result['receipt'] + '.json')
        record = graph.loads(path.read_bytes())
        self.assertEqual(record['reply']['graph'], self.raw)
        self.assertEqual(record['connection']['source'], 'right')
        self.assertEqual(record['format'], builder.CONNECTION_FORMAT)
        second = app.Studio(self.home, self.reply)
        self.addCleanup(second.stop)
        opened = second.proposal(result['receipt'])
        self.assertEqual(opened['graph'], result['graph'])
        self.assertEqual(opened['localFixes'], result['localFixes'])
        self.assertTrue(opened['sameInstructions'])
        self.assertEqual(len(self.calls), 1)
        for k, value in [('source', 'left'), ('target', 'result'), ('port', 'right'), ('missing', 'gone')]:
            changed = deepcopy(record)
            changed['connection'][k] = value
            with self.assertRaises(ValueError):
                builder.reopen(changed)
        with self.assertRaises(ValueError):
            builder.reopen(dict(record, format=builder.RECEIPT_FORMAT))

    def test_wrong_window_and_invalid_edits_are_refused_without_consuming_the_choice(self):
        choice = self.choice(keep=False)
        with self.assertRaises(ValueError):
            self.connect(choice, local=False)
        for change in (dict(editor='e'*32), dict(token='f'*32), dict(base='a'*64), dict(source='trim'),
                       dict(source='result'), dict(source='writer'), dict(source=['left']), dict(keep=True)):
            with self.assertRaises(ValueError):
                self.connect(dict(choice, **change))
        result = self.connect(choice)
        self.assertNotIn('receipt', result)
        self.assertFalse(list(self.studio.proposals.iterdir()))
        self.assertEqual(len(self.calls), 1)

    def test_windows_keep_separate_drafts_and_a_new_turn_replaces_the_old_one(self):
        old = self.choice()
        self.editor = 'e' * 32
        other = self.choice('left')
        self.editor = old['editor']
        new = self.choice()
        with self.assertRaises(ValueError):
            self.connect(old)
        self.assertEqual(self.connect(other)['graph']['edges'][1]['from'], 'left')
        self.assertEqual(self.connect(new)['graph']['edges'][1]['from'], 'right')
        self.assertEqual(len(self.calls), 3)

    def test_duplicate_keys_multiple_missing_sources_and_conditions_still_stop(self):
        self.assertIsNone(self.fail_build(raw='{"name":"duplicate",'+graph.encode(self.draft).decode()[1:]))
        self.assertIsNone(self.fail_build(offer=False))
        self.assertIsNone(self.fail_build(local=False, offer=False))
        with self.assertRaises(ValueError):
            self.build(local=False)
        before = deepcopy(self.draft)
        for replacement in ({'to':'unknown'}, {'when':'only-true'}, {'outlet':'part'}, {'port':None}):
            self.draft = deepcopy(before)
            self.draft['edges'][1].update(replacement)
            self.assertIsNone(self.fail_build())
        self.draft = deepcopy(before)
        self.draft['edges'][2]['from'] = 'other'
        self.assertIsNone(self.fail_build())
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_source_choice_cannot_suppress_another_validation_failure(self):
        self.draft['edges'][2]['type'] = 'boolean'
        choice = self.choice()
        with self.assertRaisesRegex(builder.InvalidProposal, 'wire type'):
            self.connect(choice)
        self.assertFalse(list(self.studio.proposals.iterdir()))
        self.assertEqual(len(self.calls), 1)

    def test_a_source_selection_cannot_remove_or_rewire_existing_approvals(self):
        gate = node('owner', 'Approve', 'human', 2, prompt='Check this idea.')
        self.base = cycle('Example', [self.left, self.right, self.private, gate],
                          [('left', 'writer'), ('left', 'owner')])
        with self.assertRaisesRegex(builder.InvalidProposal, 'approvals'):
            self.connect(self.choice())
        self.draft['nodes'].append(dict(gate, config={}))
        self.draft['edges'].append(dict(self.base['edges'][-1], **{'from':'right'}))
        with self.assertRaisesRegex(builder.InvalidProposal, 'approvals'):
            self.connect(self.choice())
        self.assertFalse(list(self.studio.proposals.iterdir()))
        self.draft['edges'][-1]['from'] = 'left'
        graph.validate(self.connect(self.choice())['graph'])
        self.assertEqual(len(self.calls), 3)

    def test_changed_reply_and_closed_window_cannot_reuse_local_work(self):
        seen = []
        old = self.choice()
        self.assertIsNone(self.fail_build(raw='{}'))
        self.assertFalse(self.studio.connection_drafts)
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.connect(old)
        raw = graph.encode(self.draft).decode()
        reply = dict(graph=raw, summary='Keep this', question='')
        def offer(wire, base, check):
            seen.append(check)
        with self.assertRaises(builder.InvalidProposal):
            builder.propose(self.base, 'Add a result', lambda *a: (reply, {}), offer_connection=offer)
        reply['summary'] = 'Changed'
        with self.assertRaisesRegex(ValueError, 'changed'):
            seen[0]('left')
        current = self.choice()
        self.studio.stop()
        self.assertFalse(self.studio.connection_drafts)
        with self.assertRaisesRegex(ValueError, 'changed|closing'):
            self.connect(current)

    def test_regular_proposals_keep_the_prior_format(self):
        self.draft['edges'][1]['from'] = 'left'
        result = self.build()
        saved = graph.loads((self.studio.proposals / (result['receipt']+'.json')).read_bytes())
        self.assertEqual(saved['format'], 12)
        self.assertNotIn('connection', saved)
        self.assertEqual(self.studio.proposal(result['receipt'])['graph'], result['graph'])
