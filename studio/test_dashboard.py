"""Dashboard shortcuts only. All files and identities are synthetic."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier
from types import SimpleNamespace
import unittest

import dashboard
import examples
import graph
import package_store
import retention


class DashboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.library = self.home / 'cycles'
        self.library.mkdir(mode=0o700)
        self.file = self.home / 'dashboard.json'
        self.initial = dashboard.read(self.home)
        self.assertFalse(self.file.exists())
        self.assertEqual(self.initial['pins'], [])
        self.a, self.b = [self.save(examples.cycle('Same title', [
            examples.node('raw', 'Text', 'input', 0),
            examples.node('clean', 'Clean', 'script', 1, op=op, arg=''),
        ], [('raw', 'clean')])) for op in ('trim', 'upper')]

    def path(self, pin):
        return self.library / (pin + '.json')

    def save(self, source):
        pin = graph.digest(source)
        retention.atomic(self.path(pin), graph.encode(source))
        return pin

    def change(self, action, pin, state=None):
        state = state or dashboard.read(self.home)
        return dashboard.change(self.home, dict(action=action, pin=pin, revision=state['revision']))

    def test_same_name_and_version_survive_restart_and_keep_order(self):
        first = self.change('pin', self.a)
        both = self.change('pin', self.b)
        self.assertEqual(both['pins'], [self.a, self.b])
        moved = self.change('up', self.b)
        self.assertEqual(moved['pins'], [self.b, self.a])
        out = subprocess.check_output([
            sys.executable, '-ISB', '-c',
            'import sys; sys.path.insert(0, sys.argv[1]); import dashboard,graph; '
            'sys.stdout.buffer.write(graph.encode(dashboard.read(sys.argv[2])))',
            str(Path(__file__).resolve().parent), str(self.home)],
            cwd=self.home, env={'HOME': str(self.home), 'TMPDIR': str(self.home)})
        self.assertEqual(graph.loads(out), moved)
        self.assertNotIn(b'Same title', self.file.read_bytes())
        self.assertFalse(self.file.stat().st_mode & 0o077)
        self.assertEqual(dashboard.require(self.home, self.a, moved['revision'])['nodes'][1]['config']['op'], 'trim')
        back = self.change('down', self.b)
        self.assertEqual(back['pins'], both['pins'])
        self.assertNotEqual(back['revision'], both['revision'])
        for prior in (first, both, moved):
            with self.assertRaisesRegex(ValueError, 'changed'):
                dashboard.require(self.home, self.a, prior['revision'])

    def test_two_windows_cannot_overwrite_the_same_revision(self):
        gate = Barrier(2)
        def add(pin):
            gate.wait(timeout=5)
            try:
                return self.change('pin', pin, self.initial)
            except ValueError as error:
                self.assertIn('changed', str(error))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(add, (self.a, self.b)))
        self.assertEqual(results.count(None), 1)
        self.assertIn(dashboard.read(self.home), results)

    def test_no_unselected_duplicate_invalid_or_stale_actions(self):
        state = self.change('pin', self.a)
        for action, pin in [('pin', self.a), ('up', self.a), ('down', self.a),
                            ('remove', self.b), ('start', self.a), ('pin', '../unsafe'),
                            ('pin', None), ('pin', self.b.upper()), ('pin', 'f'*64)]:
            with self.subTest(action=action, pin=pin), self.assertRaises(ValueError):
                self.change(action, pin)
        with self.assertRaises(ValueError):
            dashboard.require(self.home, self.b, state['revision'])
        with self.assertRaises(ValueError):
            dashboard.change(self.home, dict(action='pin', pin=self.b, grants=[], revision=state['revision']))
        self.assertEqual(state, dashboard.read(self.home))

    def test_deleted_saved_example_never_falls_back_and_can_be_removed(self):
        source = examples.library()[0]
        pin = self.save(source)
        self.change('pin', self.a)
        state = self.change('pin', pin)
        self.path(pin).unlink()
        self.assertEqual(dashboard.read(self.home), state)
        with self.assertRaises(ValueError):
            dashboard.require(self.home, pin, state['revision'])
        before = {p:p.read_bytes() for p in self.library.iterdir()}
        self.assertEqual(self.change('remove', pin)['pins'], [self.a])
        with self.assertRaises(ValueError):
            self.change('pin', pin)
        self.assertEqual(before, {p:p.read_bytes() for p in self.library.iterdir()})

    def test_unsafe_preferences_are_never_replaced(self):
        state = self.change('pin', self.a)
        old = self.home / 'elsewhere'
        self.file.rename(old)
        for link in ('symbolic', 'hard'):
            if link == 'symbolic':
                self.file.symlink_to(old)
            else:
                os.link(old, self.file)
            with self.assertRaises(ValueError):
                self.change('pin', self.b, state)
            self.assertTrue(self.file.samefile(old))
            self.file.unlink()
        record = graph.loads(old.read_bytes())
        duplicate = dict(format=1, pins=[self.a, self.a], nonce=record['nonce'])
        for raw in (b'{', graph.encode(dict(record, pins=[])),
                    graph.encode(dict(duplicate, revision=graph.digest(duplicate)))):
            retention.atomic(self.file, raw)
            with self.assertRaises(ValueError):
                dashboard.read(self.home)
            with self.assertRaises(ValueError):
                self.change('remove', self.a, state)
            self.assertEqual(self.file.read_bytes(), raw)

    def test_changed_or_linked_snapshot_cannot_be_reviewed(self):
        state = self.change('pin', self.a)
        path = self.path(self.a)
        old = self.home / 'outside.json'
        path.rename(old)
        path.symlink_to(old)
        with self.assertRaises(ValueError):
            dashboard.require(self.home, self.a, state['revision'])
        path.unlink()
        os.link(old, path)
        with self.assertRaises(ValueError):
            dashboard.require(self.home, self.a, state['revision'])
        retention.atomic(path, self.path(self.b).read_bytes())
        with self.assertRaises(ValueError):
            dashboard.require(self.home, self.a, state['revision'])
        self.assertEqual(self.change('remove', self.a)['pins'], [])

    def test_cog_marker_added_after_pin_and_unsafe_shelf(self):
        state = self.change('pin', self.a)
        shelf = self.home / 'cogs'
        shelf.mkdir(mode=0o700)
        marker = shelf / (self.a + '.json')
        retention.atomic(marker, graph.encode(dict(pin=self.a, favorite=True, layout={})))
        with self.assertRaises(ValueError):
            dashboard.require(self.home, self.a, state['revision'])
        self.change('remove', self.a)
        with self.assertRaises(ValueError):
            self.change('pin', self.a)
        marker.unlink()
        marker.symlink_to(self.home / 'missing')
        with self.assertRaises(ValueError):
            self.change('pin', self.a)
        moved = self.home / 'other'
        shelf.rename(moved)
        shelf.symlink_to(moved)
        with self.assertRaises(ValueError):
            self.change('pin', self.b)

    def test_packaged_cog_and_unknown_origin(self):
        row = next(r for r in package_store._index() if r['identity']['name'] == 'clean-label')
        _, doc, native = package_store._sample(row)
        pin = self.save(native)
        receipt = package_store._storage(SimpleNamespace(home=self.home), row)
        receipt.parent.mkdir(mode=0o700)
        retention.atomic(receipt, graph.encode(dict(receipt=package_store._receipt(row, native), package=doc)))
        with self.assertRaisesRegex(ValueError, 'Cog'):
            self.change('pin', pin)
        self.change('pin', self.a)
        retention.atomic(receipt, b'{}')
        with self.assertRaisesRegex(ValueError, 'package sources'):
            self.change('pin', pin)
        self.assertEqual(self.change('remove', self.a)['pins'], [])
        multi = self.save(examples.library()[0])
        self.assertEqual(self.change('pin', multi)['pins'], [multi])

    def test_relocated_library_does_not_resolve_or_overwrite(self):
        state = self.change('pin', self.a)
        moved = self.home / 'moved'
        self.library.rename(moved)
        self.library.symlink_to(moved)
        with self.assertRaises(ValueError):
            dashboard.require(self.home, self.a, state['revision'])
        with self.assertRaises(ValueError):
            self.change('pin', self.b)
        self.assertEqual(dashboard.read(self.home), state)


if __name__ == '__main__':
    unittest.main()
