"""Exercise example discovery, editable values and results in private temporary runs."""
import json
import tempfile
import unittest
from unittest.mock import Mock

import app
import examples
import graph


class Gallery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.invoke = Mock(side_effect=AssertionError('Unexpected model call'))
        self.addCleanup(self.invoke.assert_not_called)
        self.host = app.Studio(folder.name, self.invoke)
        self.addCleanup(self.host.stop)
        self.items = {row['name']: row for row in self.host.request('graph-list', {})['items']
                      if 'sample' in row}

    def start(self, name, **edits):
        item = self.items[name]
        g = self.host.request('graph-read', dict(pin=item['pin']))['graph']
        self.assertEqual(graph.digest(g), item['pin'])
        self.assertFalse(graph.effects(g))
        values = dict(item['sample']['inputs'], **edits)
        raw = {k: v if type(v) is str else json.dumps(v) for k, v in values.items()}
        key = self.host.request('start', dict(graph=g, rawInputs=raw, grants=[]))['id']
        return self.read(key)

    def read(self, key):
        with self.host.changed:
            self.assertTrue(self.host.changed.wait_for(lambda: not self.host.active, 10))
        run = self.host.request('read', dict(id=key))
        self.assertNotIn('workerWarning', run)
        return run

    def test_library_examples_report_only_checked_expected_values(self):
        for name in ('Clean text', 'Title workshop'):
            sample = self.items[name]['sample']
            self.assertEqual(self.start(name)['states'][sample['result']]['output'], sample['expected'])
        herb = self.start('Title workshop', title=' Herb garden ')
        self.assertEqual(herb['states']['card']['output'], 'HERB GARDEN · Source length 11')
        for missing in ('', '  '):
            failed = self.start('Title workshop', title=missing)
            self.assertEqual(failed['status'], 'failed')
            self.assertEqual(failed['states']['clean/valid']['status'], 'failed')
            self.assertNotIn('output', failed['states']['card'])
        self.assertEqual(self.start('Title workshop', title=' Herb garden ')['status'], 'completed')

    def test_samples(self):
        outputs = {
            'Chain API calls': ('result', 'Sample 142'),
            'Title workshop': ('card', 'EVENING WALK · Source length 12'),
            'Clean text': ('valid', 'A new beginning'),
            'Meeting notes': ('notes', 'Seed swap\n\nDecisions\nUse the library courtyard.\n\nNext steps\n'
                               'Host — reserve the tables by Friday.\nVolunteers — label the trays.'),
            'Handwriting practice': ('sheet', '\n'.join(['Bright stars shine above the hills.'] * 4)),
        }
        for name, (sink, expected) in outputs.items():
            with self.subTest(name=name):
                run = self.start(name)
                self.assertEqual(run['status'], 'completed')
                self.assertEqual(run['states'][sink]['output'], expected)

    def test_book_routing(self):
        name = 'Sort a returned book'
        self.assertEqual(self.start(name)['states']['instruction']['output'],
                         'Place “The Paper Compass” on the hold shelf.')
        for damaged, reserved, choice in [(True, False, 'repair'), (True, True, 'repair'),
                                          (False, True, 'hold'), (False, False, 'shelve')]:
            with self.subTest(damaged=damaged, reserved=reserved):
                run = self.start(name, damaged=damaged, reserved=reserved)
                self.assertEqual(run['status'], 'completed')
                for branch in ('repair', 'hold', 'shelve'):
                    self.assertEqual(run['states'][branch]['status'],
                                     'completed' if branch == choice else 'skipped')
                self.assertEqual(run['states']['instruction']['output'], run['states'][choice]['output'])
        with self.assertRaises(ValueError):
            self.start(name, reserved='yes')

    def test_review_keeps_the_edit(self):
        run = self.start('Review a lost-and-found notice')
        self.assertEqual(run['status'], 'waiting')
        self.assertNotIn('output', run['states']['notice'])
        ref = dict(id=run['id'], node='review', token=run['states']['review']['token'])
        view = self.host.request('decision', ref)
        reply = dict(ref, candidate=view['digest'], draftVersion=view['draftVersion'],
                     raw=dict(wording='  Found a blue umbrella. Ask at the café.  '))
        preview = self.host.request('preview-answers', reply)
        self.host.request('action', dict(reply, command='respond', answerDigest=preview['digest']))
        done = self.read(run['id'])
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['states']['notice']['output'], 'Found a blue umbrella. Ask at the café.')

    def test_replacement_and_recovery(self):
        failed = self.start('Meeting notes', actions='   ')
        self.assertEqual(failed['states']['actionsChecked']['status'], 'failed')
        self.assertNotIn('output', failed['states']['notes'])
        done = self.start('Meeting notes', actions='  Bring {topic}.  ')
        self.assertTrue(done['states']['notes']['output'].endswith('\nBring {topic}.'))
        self.assertEqual(self.read(failed['id'])['states'], failed['states'])

    def test_a_saved_builtin_remains_an_example_only_at_its_exact_pin(self):
        original = next(g for g in examples.library() if g['name'] == 'Title workshop')
        pin = self.host.save_graph(original)
        other = self.host.save_graph(dict(original, name='My title'))
        sources = self.host.bootstrap()['graphSources']
        saved = {row['pin']: row for row in sources if row['origin'] == 'saved'}
        self.assertTrue(saved[pin]['builtin'])
        self.assertEqual(saved[pin]['sample']['inputs']['title'], '  Evening walk  ')
        self.assertNotIn('builtin', saved[other])
        self.assertNotIn('sample', saved[other])
        self.assertFalse(list(self.host.runs.iterdir()))

    def test_names_do_not_select_samples(self):
        changed = examples.library()[0]
        changed['nodes'][0]['label'] = 'Custom title'
        self.host.initial = changed
        self.items['Title workshop']['sample']['inputs']['title'] = 'Replacement'
        rows = self.host.request('graph-list', {})['items']
        self.assertNotIn('sample', rows[0])
        original = next(row for row in rows if row['pin'] == self.items['Title workshop']['pin'])
        self.assertEqual(original['sample']['inputs']['title'], '  Evening walk  ')
        self.assertFalse(list(self.host.runs.iterdir()))
