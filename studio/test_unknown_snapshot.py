"""Exercise private synthetic journals only. No live service or user guard."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import engine
import graph
import retention
from test_recovery_evidence import frozen
from unknown_snapshot import checked


class UnknownSnapshot(unittest.TestCase):
    def fixture(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.runtime = engine.Engine(self.root, None)
        self.run, _ = frozen()
        self.key = self.run['id']
        self.path = self.runtime._path(self.key)
        self.lock = self.path.with_suffix('.lock')
        self.head = self.path.with_suffix('.head')
        with engine._lock(self.lock):
            engine._checkpoint(self.path, self.run, new=True)

    def files(self):
        return {p.name: (p.lstat().st_ino, p.lstat().st_mtime_ns, p.read_bytes())
                for p in self.root.iterdir()}

    def refuse(self):
        before = self.files()
        with self.assertRaises(ValueError):
            with checked(self.runtime, self.key):
                self.fail('Invalid journal admitted')
        self.assertEqual(self.files(), before)

    def test_shared_until_exit_without_repair(self):
        self.fixture()
        before = self.files()
        expected = hashlib.sha256(self.head.read_bytes()).hexdigest()
        original = os.open

        def readonly(path, flags, *args, **kwargs):
            self.assertFalse(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            return original(path, flags, *args, **kwargs)

        with patch.object(os, 'open', readonly):
            with checked(self.runtime, self.key) as pair:
                self.assertEqual(pair, (self.run, expected))
                with checked(self.runtime, self.key) as again:
                    self.assertEqual(again, pair)
        with checked(self.runtime, self.key):
            with engine._lock(self.lock, wait=False) as acquired:
                self.assertFalse(acquired)
        with engine._lock(self.lock, wait=False) as acquired:
            self.assertTrue(acquired)
            self.refuse()
        self.assertEqual(self.files(), before)

    def test_callback_failure_is_not_a_snapshot_error(self):
        self.fixture()
        with self.assertRaisesRegex(OSError, 'caller'):
            with checked(self.runtime, self.key):
                raise OSError('caller')
        with engine._lock(self.lock, wait=False) as acquired:
            self.assertTrue(acquired)

    def test_missing_symlink_hardlink_or_public(self):
        for suffix in ('.lock', '.json', '.head'):
            for fault in ('missing', 'symlink', 'hardlink', 'public'):
                with self.subTest(suffix=suffix, fault=fault):
                    self.fixture()
                    path = self.path.with_suffix(suffix)
                    other = self.root / 'other'
                    if fault == 'missing':
                        path.unlink()
                    elif fault == 'symlink':
                        path.rename(other)
                        path.symlink_to(other)
                    elif fault == 'hardlink':
                        os.link(path, other)
                    else:
                        path.chmod(0o644)
                    self.refuse()
        self.fixture()
        self.root.chmod(0o755)
        self.refuse()

    def test_pending_on_either_side_or_stale(self):
        self.fixture()
        digest = graph.digest(self.run)
        for current, pending in [(digest, '0'*64), ('0'*64, digest), ('0'*64, None)]:
            retention._write(self.lock, engine._binding(self.run), bytes.fromhex(current),
                             bytes.fromhex(pending) if pending else b'')
            self.refuse()
        self.fixture()
        self.path.write_bytes(self.path.read_bytes().replace(b'leaf', b'root'))
        self.refuse()

    def test_byte_identical_replacement_during_verification_and_use(self):
        for suffix in ('.lock', '.json', '.head'):
            with self.subTest(suffix=suffix):
                self.fixture()
                path = self.path.with_suffix(suffix)
                real = retention._head

                def swap(*args):
                    record = real(*args)
                    retention.atomic(path, path.read_bytes())
                    return record

                with patch.object(retention, '_head', swap), self.assertRaises(ValueError):
                    with checked(self.runtime, self.key):
                        self.fail('Replacement was accepted')
                with self.assertRaises(ValueError):
                    with checked(self.runtime, self.key):
                        retention.atomic(path, path.read_bytes())


if __name__ == '__main__':
    unittest.main()
