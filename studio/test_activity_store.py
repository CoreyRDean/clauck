import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import activity_meta
import activity_store as store
import graph


def event(index):
    return activity_meta.build('graph-list', 'started', 'f' * 32, '%032x' % index,
                               timestamp='2026-01-01T00:00:00Z')


class ActivityStoreTests(unittest.TestCase):
    def setUp(self):
        home = TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        self.folder = self.root / 'activity'
        self.current = self.folder / 'current.jsonl'
        self.previous = self.folder / 'previous.jsonl'

    def test_read_and_invalid_write_create_nothing(self):
        self.assertEqual(store.recent(self.root), [])
        self.assertFalse(store.append(self.root, dict(event(1), body='private')))
        self.assertFalse(self.folder.exists())
        for limit in (-1, True, 1.0, '3'):
            with self.assertRaises(ValueError):
                store.recent(self.root, limit)

    def test_private_and_bounded(self):
        self.assertTrue(store.append(self.root, event(0)))
        self.assertEqual(self.folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.current.stat().st_mode & 0o777, 0o600)
        with self.current.open('ab') as stream:
            for index in range(1, 503):
                stream.write(graph.encode(event(index)) + b'\n')
        for limit in (0, 1, 500, 5000):
            self.assertEqual(store.recent(self.root, limit),
                             [event(502 - i) for i in range(min(limit, 500))])
        self.assertEqual(len(store.recent(self.root)), 100)

    def test_partial_write_and_bad_records(self):
        store.append(self.root, event(1))
        with self.current.open('ab') as stream:
            stream.write(b'\xff\n' + b'[' * 1000 + b'\n')
            stream.write(graph.encode(dict(event(2), body='private')) + b'\n')
        write = os.write
        with patch.object(os, 'write', lambda fd, data: write(fd, data[:-1])):
            with self.assertRaises(OSError):
                store.append(self.root, event(3))
        self.assertEqual(store.read_history(self.root), ([event(1)], True))
        store.append(self.root, event(4))
        self.assertEqual(store.read_history(self.root), ([event(4), event(1)], True))
        self.assertEqual(store.read_history(self.root, 1), ([event(4)], False))

    def test_rotation_and_missing_current(self):
        size = len(graph.encode(event(0))) + 1
        with patch.object(store, '_SEGMENT', 2 * size):
            for i in range(5):
                store.append(self.root, event(i))
            self.assertEqual(store.recent(self.root), [event(4), event(3), event(2)])
            self.current.replace(self.previous)
            self.assertEqual(store.recent(self.root), [event(4)])
            store.append(self.root, event(5))
            self.assertEqual(store.recent(self.root), [event(5), event(4)])

    def test_unsafe_storage(self):
        def rejects():
            with self.assertRaises(OSError):
                store.append(self.root, event(1))
            with self.assertRaises(OSError):
                store.recent(self.root)

        self.folder.symlink_to(self.root)
        rejects()
        self.folder.unlink()
        store.append(self.root, event(0))
        target = self.root / 'untouched'
        self.current.rename(target)
        original = target.read_bytes()
        self.current.symlink_to(target)
        rejects()
        self.current.unlink()
        os.link(target, self.current)
        rejects()
        self.current.unlink()
        self.assertEqual(target.read_bytes(), original)
        os.mkfifo(self.current, 0o600)
        rejects()
        self.current.unlink()
        self.current.touch(mode=0o644)
        self.current.chmod(0o644)
        rejects()
        self.current.chmod(0o600)
        self.current.write_bytes(b'x' * (store._SEGMENT + 1))
        rejects()

    def test_concurrent_writers(self):
        script = ('import sys, activity_store, test_activity_store as test\n'
                  'for i in range(12):\n'
                  '    assert activity_store.append(sys.argv[1], test.event(int(sys.argv[2])+i))')
        writers = [subprocess.Popen([sys.executable, '-B', '-c', script, str(self.root), str(i * 12)],
                                    cwd=Path(__file__).resolve().parent) for i in range(4)]
        self.assertEqual([p.wait(timeout=15) for p in writers], [0] * 4)
        self.assertCountEqual(store.recent(self.root), [event(i) for i in range(48)])
