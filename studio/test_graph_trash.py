"""The only deletion targets here are synthetic snapshots in private temporary workspaces."""
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import drafts
import examples
import graph
import graph_trash
import retention
from examples import cycle, node


def simple(name='Research', version='1.0.0', label='Topic'):
    return dict(cycle(name, [node('idea', label, 'input', 0)], []), version=version)


def parent(child, name='Project'):
    return cycle(name, [node('raw', 'Question', 'input', 0),
                        node('ask', 'Read', 'cycle', 1, pin=graph.digest(child))],
                 [('raw', 'ask')], [child])


class Trash(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.start()
        self.a, self.b, self.c = [self.studio.save_graph(g) for g in (
            simple(), simple(version='1.1.0'), simple('Research copy'))]

    def start(self):
        self.studio = app.Studio(self.home, Mock(side_effect=AssertionError('No model calls')))
        self.addCleanup(self.studio.stop)

    def request(self, op, **data):
        return self.studio.request(op, data, local_log=True)

    def saved(self):
        warnings = []
        result = {graph.digest(g) for g in self.studio.saved_graphs(warnings)}
        self.assertEqual(warnings, [])
        return result

    def preview(self, *pins):
        return self.request('graph-delete-preview', selected=pins[0], pins=list(pins))

    def target(self, *pins, all_listed=False):
        return dict(selected=pins[0], pins=list(pins), ticket=self.preview(*pins)['ticket'],
                    allListed=all_listed, confirmed=True)

    def remove(self, *pins, all_listed=False):
        return self.request('graph-delete', **self.target(*pins, all_listed=all_listed))

    def restore(self, item, pins=None):
        if pins is None:
            pins = sorted(row['pin'] for row in item['items'])
        return self.request('graph-restore', id=item['id'], revision=item['revision'], pins=pins, confirmed=True)

    def file(self, pin):
        return self.studio.library / (pin+'.json')

    def trash(self):
        return self.request('graph-deleted')['groups']

    def test_one_snapshot_same_bytes_after_restart_preserves_every_other_record(self):
        rid = self.studio.engine.create(simple(), {'idea': 'Local sample'}, [])
        self.studio.engine.advance(rid)
        journal = self.studio.engine._path(rid)
        proposal = self.studio.proposals / ('f'*64+'.json')
        unrelated = self.studio.library / 'notes.txt'
        for path in (proposal, unrelated):
            path.write_bytes(b'unchanged')
        protected = {p:p.read_bytes() for p in (journal, proposal, unrelated, self.file(self.c), self.file(self.b))}
        raw = self.file(self.a).read_bytes() + b'\n'
        self.file(self.a).write_bytes(raw)
        stamp = self.file(self.a).stat().st_mtime_ns
        group = self.remove(self.a, self.b)
        self.assertEqual([r['pin'] for r in group['items']], [self.a])
        self.assertFalse(self.file(self.a).exists())
        self.assertEqual(self.saved(), {self.b, self.c})
        self.studio.stop()
        self.start()
        self.assertEqual(self.saved(), {self.b, self.c})
        self.assertEqual(self.trash(), [group])
        self.restore(group)
        self.assertEqual(self.file(self.a).read_bytes(), raw)
        self.assertEqual(self.file(self.a).stat().st_mtime_ns, stamp)
        self.assertEqual(self.saved(), {self.a, self.b, self.c})
        self.assertEqual(self.trash(), [])
        self.assertEqual({p:p.read_bytes() for p in protected}, protected)

    def test_only_listed_pins_with_same_name_and_version_when_group_explicit(self):
        third = self.studio.save_graph(simple(label='Other'))
        change = self.target(self.a, third, all_listed=True)
        group = self.request('graph-delete', **change)
        self.assertEqual(self.saved(), {self.b, self.c})
        self.assertRaises(ValueError, self.request, 'graph-delete', **change)
        self.restore(group)
        self.assertRaises(ValueError, self.restore, group)
        self.assertRaises(ValueError, self.request, 'graph-delete', **change)
        self.assertEqual(self.saved(), {self.a, third, self.b, self.c})

    def test_cancel_and_stale_or_incomplete_reviews_do_nothing(self):
        review = self.target(self.b, self.a, all_listed=True)
        self.assertFalse(self.trash())
        for change in (dict(pins=[self.a]), dict(pins=[self.a, self.b]), dict(selected=self.a),
                       dict(ticket='bad'), dict(allListed=1), dict(confirmed=False), dict(allListed='all')):
            self.assertRaises(ValueError, self.request, 'graph-delete', **dict(review, **change))
        self.assertRaises(ValueError, self.studio.request, 'graph-delete', review)
        for pins in [('',), ('../outside',), (self.a[:12],), (self.a, self.a), (self.a, self.c)]:
            self.assertRaises(ValueError, self.preview, *pins)
        new = self.studio.save_graph(simple(label='Another copy'))
        self.assertRaises(ValueError, self.request, 'graph-delete', **review)
        self.assertEqual(self.saved(), {self.a, self.b, new, self.c})
        self.assertEqual(self.trash(), [])

    def test_same_pin_replaced_during_review(self):
        review = self.target(self.a)
        retention.atomic(self.file(self.a), self.file(self.a).read_bytes())
        self.assertRaises(ValueError, self.request, 'graph-delete', **review)
        self.assertTrue(self.file(self.a).exists())

    def test_example_and_external_source_survive_local_copy(self):
        example = examples.library()[0]
        pin = graph.digest(example)
        external = simple('External file')
        self.studio.initial = external
        self.assertRaises(ValueError, self.preview, graph.digest(external))
        self.assertRaises(ValueError, self.preview, pin)
        self.assertEqual(self.studio.save_graph(example), pin)
        self.remove(pin)
        view = self.studio.bootstrap()
        self.assertEqual([row['origin'] for row in view['graphSources'] if row['pin'] == pin], ['example'])
        self.assertEqual(self.studio.initial, external)

    def test_failed_move_in_either_direction_keeps_the_whole_group(self):
        rename = os.rename
        for restore in (False, True):
            target = self.remove(self.a, self.b, all_listed=True) if restore else self.target(
                self.a, self.b, all_listed=True)
            calls = []

            def fail_second(source, destination):
                calls.append(source)
                if len(calls) == 2:
                    raise OSError('Synthetic refusal')
                rename(source, destination)

            with patch.object(graph_trash.os, 'rename', side_effect=fail_second):
                if restore:
                    self.assertRaisesRegex(ValueError, 'verify the move', self.restore, target)
                else:
                    self.assertRaisesRegex(ValueError, 'verify the move', self.request, 'graph-delete', **target)
            self.assertEqual(len(calls), 3)
            self.assertEqual(self.saved(), {self.c} if restore else {self.a, self.b, self.c})
            if restore:
                group, = self.trash()
                self.assertEqual(set(self.restore(group)['restored']), {self.a, self.b})
            self.assertEqual(self.trash(), [])

    def test_repeated_move_failure_leaves_recoverable_subset_without_false_success(self):
        move = self.target(self.a, self.b, all_listed=True)
        original = os.rename

        def refuse(a, b):
            if a == self.file(self.a):
                return original(a, b)
            raise OSError('Second move and rollback refused')

        with patch.object(graph_trash.os, 'rename', side_effect=refuse):
            self.assertRaisesRegex(ValueError, 'Deleted graphs', self.request, 'graph-delete', **move)
        group, = self.trash()
        self.assertEqual(self.saved(), {self.b, self.c})
        self.assertEqual(self.restore(group)['restored'], [self.a])

    def test_restore_never_overwrites_a_new_save(self):
        group = self.remove(self.a, self.b, all_listed=True)
        self.assertRaises(ValueError, self.restore, dict(group, revision='bad'))
        self.studio.save_graph(simple())
        original = self.file(self.a).stat().st_ino
        self.assertRaisesRegex(ValueError, 'overwrite', self.restore, group)
        self.assertEqual(self.file(self.a).stat().st_ino, original)
        self.assertFalse(self.file(self.b).exists())
        self.assertEqual(self.trash(), [group])
        self.assertRaises(ValueError, self.restore, group, [self.c])
        self.assertEqual(self.restore(group, [self.b]), dict(restored=[self.b]))
        self.assertEqual(self.saved(), {self.a, self.b, self.c})
        self.assertEqual(self.file(self.a).stat().st_ino, original)
        self.assertEqual([i['pin'] for i in self.trash()[0]['items']], [self.a])

    def test_pinned_nested_dependency_and_new_builder_draft(self):
        before = self.target(self.a)
        g = parent(parent(simple()), 'Main')
        self.studio.save_graph(g)
        self.assertRaises(ValueError, self.request, 'graph-delete', **before)
        self.assertIn('Main', self.preview(self.a)['items'][0]['reason'])
        self.assertRaisesRegex(ValueError, 'pins', self.remove, self.a, self.b, all_listed=True)
        self.assertTrue(self.file(self.b).exists())
        review = self.target(self.b)
        drafts.Drafts(self.home).save(self.b, '', simple(version='1.1.0'), 'Unfinished')
        self.assertRaises(ValueError, self.request, 'graph-delete', **review)
        self.assertRaisesRegex(ValueError, 'Builder draft', self.remove, self.b)

    def test_version_links_and_cogs(self):
        self.studio.versions.record(simple(), simple(version='1.1.0'), self.studio.save_graph)
        for pin in (self.a, self.b):
            self.assertRaisesRegex(ValueError, 'linked version', self.remove, pin)
        folder = self.home / 'cogs'
        folder.mkdir(mode=0o700)
        retention.atomic(folder / (self.c+'.json'), b'{}')
        self.assertRaisesRegex(ValueError, 'saved Cog', self.remove, self.c)

    def test_reject_symlink_hardlink_or_changed_archive_bytes(self):
        link = self.home / 'other'
        os.link(self.file(self.b), link)
        self.assertRaises(ValueError, self.remove, self.b)
        link.unlink()
        group = self.remove(self.a)
        archive = self.home / 'deleted-graphs' / group['id'] / (self.a+'.json')
        archive.write_bytes(self.file(self.b).read_bytes())
        self.assertRaises(ValueError, self.restore, group)
        self.assertFalse(self.file(self.a).exists())
        archive.unlink()
        archive.symlink_to(self.file(self.b))
        self.assertRaises(ValueError, self.restore, group)
        self.assertTrue(self.request('graph-deleted')['warnings'])

    def test_relaunch_snapshot_is_not_an_opened_file_after_removal(self):
        self.studio.stop()
        self.studio = app.Studio(self.home, initial=simple(), snapshot_pin=self.a)
        self.addCleanup(self.studio.stop)
        self.assertEqual(self.studio.bootstrap()['savedPins'][0], self.a)
        group = self.remove(self.a)
        self.assertNotIn(self.a, [row['pin'] for row in self.studio.bootstrap()['graphSources']])
        self.restore(group)
        self.assertEqual(self.studio.bootstrap()['savedPins'][0], self.a)

    def test_failed_first_move_can_retry_without_replacing_other_files(self):
        for fault in ('graph_trash.os.rename', 'graph_trash._sync'):
            data = self.target(self.a)
            with patch(fault, side_effect=OSError('No move')):
                self.assertRaises(ValueError, self.request, 'graph-delete', **data)
            self.assertEqual(self.trash(), [])
            self.assertEqual(self.saved(), {self.a, self.b, self.c})
            group = self.request('graph-delete', **data)
            self.restore(group)
            self.assertEqual(self.saved(), {self.a, self.b, self.c})

    def test_damaged_archive_keeps_other_snapshots_available_one_by_one(self):
        third = self.studio.save_graph(simple(label='Extra'))
        group = self.remove(self.a, self.b, third, all_listed=True)
        broken = self.home / 'deleted-graphs' / group['id'] / (self.a+'.json')
        broken.write_bytes(b'???')
        self.assertRaises(ValueError, self.restore, group, [self.b])
        listing = self.request('graph-deleted')
        self.assertTrue(listing['warnings'])
        entry, = listing['groups']
        self.assertTrue(entry['incomplete'])
        self.assertEqual({row['pin'] for row in entry['items']}, {self.b, third})
        self.assertRaises(ValueError, self.restore, entry)
        self.restore(entry, [third])
        self.restore(self.trash()[0], [self.b])
        self.assertEqual(broken.read_bytes(), b'???')
        self.assertEqual(self.saved(), {self.b, self.c, third})
        self.assertTrue(self.request('graph-deleted')['warnings'])
        self.assertFalse(self.trash())

    def test_retry_rejects_substitution_of_empty_archive(self):
        data = self.target(self.b)
        with patch('graph_trash.os.rename', side_effect=OSError('No move')):
            self.assertRaises(ValueError, self.request, 'graph-delete', **data)
        folder, = list((self.home / 'deleted-graphs').iterdir())
        extra = folder/'unknown.txt'
        extra.write_text('Keep me')
        self.assertRaises(ValueError, self.request, 'graph-delete', **data)
        self.assertTrue(self.file(self.b).exists())
        self.assertEqual(extra.read_text(), 'Keep me')
