"""Local canvas notes with disposable homes and no provider or run."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import comments
import examples
import graph
import privacy


class CommentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.g = examples.cycle('Unstored graph', [
            examples.node('choice', 'Ask locally', 'input', 0, out='boolean'),
            examples.node('next', 'Branch', 'script', 1, out='boolean', op='identity', arg=''),
        ], [('choice', 'next', 'flag', 'true')])
        self.anchor = dict(kind='node', id='choice')
        self.wire = dict(kind='edge', **self.g['edges'][0])
        self.folder = self.home / 'comments'
        self.path = self.folder / (graph.digest(self.g) + '.json')

    def load(self):
        return comments.request(self.home, 'comments-load', dict(graph=self.g))

    def change(self, slot, action, **fields):
        return comments.request(self.home, 'comments-change',
                                dict(graph=self.g, version=slot['version'], action=action, **fields))

    def add(self, slot, text='An open question', anchor=None):
        return self.change(slot, 'add', anchor=anchor or self.anchor, text=text)

    def test_exact_text_thread_lifecycle_and_private_separation(self):
        original = deepcopy(self.g)
        start = self.load()
        self.assertFalse(self.folder.exists())
        self.assertEqual(start['pin'], graph.digest(self.g))
        text = '  Why here?\r\n🌿  <a>e\u0301 '
        a = self.add(start, text)
        b = self.add(a, 'On this wire', self.wire)
        c = self.add(b, 'Second question')
        thread = a['threads'][0]['id']
        d = self.change(c, 'reply', thread=thread, text='Keep this here.')
        self.assertEqual(d, self.load())
        self.assertEqual([item['anchor'] for item in d['threads']], [self.anchor, self.wire, self.anchor])
        messages = d['threads'][0]['messages']
        self.assertEqual([m['text'] for m in messages], [text, 'Keep this here.'])
        self.assertTrue(all(type(m['at']) is int and m['at'] > 0 for m in messages))
        resolved = self.change(d, 'resolve', thread=thread)
        self.assertTrue(resolved['threads'][0]['resolved'])
        for action, fields in [('resolve', {}), ('reply', dict(text='Unwanted'))]:
            with self.assertRaises(ValueError):
                self.change(resolved, action, thread=thread, **fields)
        self.assertEqual(self.load(), resolved)
        reopened = self.change(resolved, 'reopen', thread=thread)
        self.assertFalse(reopened['threads'][0]['resolved'])
        self.assertNotEqual(reopened['version'], d['version'])
        deleted = self.change(reopened, 'delete', thread=thread)
        self.assertEqual(deleted['threads'], d['threads'][1:])
        self.assertEqual(self.load(), deleted)
        self.assertEqual(original, self.g)
        self.assertEqual(list(self.home.iterdir()), [self.folder])
        self.assertEqual(list(self.folder.iterdir()), [self.path])
        for private in (b'Keep this here.', b'Unstored graph', b'Ask locally', b'Why here?'):
            self.assertNotIn(private, self.path.read_bytes())
        for path in (self.folder, self.path):
            self.assertFalse(path.stat().st_mode & 0o077)

    def test_initial_version_is_graph_bound_and_incomplete_canvas_is_supported(self):
        old = self.load()
        self.g['nodes'].append(examples.node('later', '', 'agent', 2, out='object'))
        with self.assertRaises(ValueError):
            graph.validate(self.g)
        empty = self.load()
        self.assertNotEqual(old['version'], empty['version'])
        with self.assertRaises(comments.Conflict):
            self.add(old)
        added = self.add(empty, anchor=dict(kind='node', id='later'))
        self.g['nodes'][2]['x'] += 1
        self.assertEqual(self.load()['threads'], [])
        with self.assertRaises(comments.Conflict):
            self.add(added)
        self.g['nodes'][2]['x'] -= 1
        self.assertEqual(self.load(), added)
        self.g['nodes'].pop()
        self.assertEqual(self.load(), old)

    def test_wires_include_gate_port_type_and_named_output(self):
        self.g['nodes'][0].update(kind='cycle', config={})
        self.g['edges'][0]['outlet'] = 'go'
        named = dict(self.wire, outlet='go')
        slot = self.load()
        for anchor in [self.wire, dict(named, when='false'), dict(named, port='other'),
                       dict(named, type='text'), dict(named, outlet='stop'), dict(named, extra=True),
                       dict(self.anchor, id='missing'), dict(self.anchor, kind='wire')]:
            with self.subTest(anchor=anchor), self.assertRaises(ValueError):
                self.add(slot, anchor=anchor)
        self.assertEqual(self.add(slot, anchor=named), self.load())

    def test_concurrent_windows_delete_and_stale_revival(self):
        initial = self.load()
        barrier = threading.Barrier(2)
        def write(text):
            barrier.wait(timeout=5)
            try:
                return self.add(initial, text)
            except comments.Conflict:
                return None
        with ThreadPoolExecutor(2) as pool:
            winners = [r for r in pool.map(write, ('alpha', 'beta')) if r]
        self.assertEqual(winners, [self.load()])
        current = winners[0]
        deleted = self.change(current, 'delete', thread=current['threads'][0]['id'])
        self.assertEqual(deleted['threads'], [])
        for stale in [initial, current]:
            with self.assertRaises(comments.Conflict):
                self.add(stale)
        self.assertEqual(deleted, self.load())
        self.assertNotIn(current['threads'][0]['id'], self.path.read_text())

    def test_invalid_graphs_and_sensitive_material(self):
        source = self.g
        for change in [dict(format=True), dict(nodes=source['nodes'] * 2),
                       dict(edges=source['edges'] * 2), dict(nodes=[]),
                       dict(packages={'x': 2**60}), dict(extra='bad'), dict(name='x'*graph.LIMIT)]:
            self.g = dict(source, **change)
            with self.assertRaises(ValueError):
                self.load()
        self.g = dict(source, name='password=private')
        with self.assertRaises(privacy.Sensitive):
            self.load()
        self.g = source
        slot = self.load()
        for value in ('', '   ', False, None, 'x'*4001, 'password=private'):
            with self.assertRaises(ValueError):
                self.add(slot, value)
        self.assertFalse(self.path.exists())
        saved = self.add(slot, 'x'*4000)
        before = self.path.read_bytes()
        key = saved['threads'][0]['id']
        with self.assertRaises(privacy.Sensitive):
            self.change(saved, 'reply', thread=key, text='password=private')
        for action, fields in [('delete', dict(thread='missing')), ('delete', dict(thread=key, text='no')),
                               ('reopen', dict(thread=key)), ('publish', {})]:
            with self.assertRaises(ValueError):
                self.change(saved, action, **fields)
        for limit, value in [('_THREADS', 1), ('_MESSAGES', 1), ('_LIMIT', len(before))]:
            with patch.object(comments, limit, value), self.assertRaises(ValueError):
                self.add(saved)
        with patch('retention.atomic', side_effect=OSError), self.assertRaises(OSError):
            self.add(saved)
        self.assertEqual(self.path.read_bytes(), before)

    def test_reject_unsafe_folder_files_and_corrupt_records(self):
        initial = self.load()
        external = self.home / 'other'
        external.mkdir(mode=0o700)
        self.folder.symlink_to(external)
        with self.assertRaises(ValueError):
            self.add(initial)
        self.assertEqual(list(external.iterdir()), [])
        self.folder.unlink()
        saved = self.add(initial)
        for path in (self.folder, self.path):
            mode = path.stat().st_mode
            path.chmod(mode | 0o040)
            with self.assertRaises(ValueError):
                self.load()
            path.chmod(mode)
        copy = external / 'link'
        os.link(self.path, copy)
        with self.assertRaises(ValueError):
            self.add(saved)
        self.path.unlink()
        self.path.symlink_to(copy)
        with self.assertRaises((ValueError, OSError)):
            self.add(saved)
        self.assertTrue(self.path.is_symlink())
        self.path.unlink()
        copy.rename(self.path)
        self.assertEqual(saved, self.load())
        forged = graph.loads(self.path.read_bytes())
        forged['threads'][0]['messages'][0]['text'] = 'forged text'
        self.path.write_bytes(graph.encode(forged))
        with self.assertRaises(ValueError):
            self.load()
        forged['threads'][0]['anchor']['id'] = 'gone'
        forged.pop('version')
        forged['version'] = graph.digest(forged)
        self.path.write_bytes(graph.encode(forged))
        with self.assertRaises(ValueError):
            self.load()
