"""Read-only status checks on synthetic local guard records."""
from contextlib import ExitStack
import fcntl
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import graph
import retention
import trial_state as guard


class GuardInspection(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())) / 'guard'
        self.stack.enter_context(patch.object(guard, 'STORE', root))
        self.lock = root / 'guarded-turn.lock'
        self.head = self.lock.with_suffix('.head')
        self.marker = self.lock.with_suffix('.json')

    def inspect(self):
        original = os.open

        def readonly(path, flags, *args, **kwargs):
            self.assertFalse(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
            self.assertTrue(flags & os.O_NOFOLLOW and flags & os.O_NONBLOCK)
            return original(path, flags, *args, **kwargs)

        with ExitStack() as stack:
            stack.enter_context(patch.object(os, 'open', readonly))
            for obj, name in ((os, 'mkdir'), (os, 'replace'), (os, 'unlink'), (retention, 'atomic')):
                stack.enter_context(patch.object(obj, name, side_effect=AssertionError(name)))
            return guard.inspect_pending()

    def unavailable(self, reason='trial_storage'):
        with self.assertRaisesRegex(guard.StateError, '^' + reason + '$'):
            self.inspect()

    @unittest.skipUnless(hasattr(os, 'O_EXLOCK'), 'Requires exclusive open support')
    def test_first_writer_excludes_other_process_before_initializing(self):
        import subprocess
        import sys
        original = os.open
        child = """
from pathlib import Path
import sys
sys.path[:0] = sys.argv[1:3]
import trial_state as state
state.STORE = Path(sys.argv[3])
for context in (state.inspect_locked, state.locked):
    try:
        with context():
            print('unexpected admission')
    except state.StateError as exc:
        print(str(exc))
"""
        observed = []

        def pause_creator(path, flags, *args, **kwargs):
            fd = original(path, flags, *args, **kwargs)
            if path == self.lock and flags & os.O_EXCL:
                # The creator has not reached its explicit flock yet.
                try:
                    result = subprocess.check_output(
                        [sys.executable, '-IB', '-c', child, str(Path(guard.__file__).parent),
                         str(Path(graph.__file__).parent), str(guard.STORE)], env={'HOME': str(guard.STORE.parent)},
                        stdin=subprocess.DEVNULL, timeout=10, text=True)
                    observed.extend(result.splitlines())
                except BaseException:
                    os.close(fd)
                    raise
            return fd

        with patch.object(os, 'open', pause_creator), guard.locked() as ledger:
            self.assertEqual(ledger.record['status'], 'ready')
        self.assertEqual(observed, ['busy', 'busy'])
        self.assertIsNone(self.inspect())

    def test_absent_and_each_incomplete_set(self):
        self.assertIsNone(self.inspect())
        self.assertFalse(guard.STORE.exists())
        with guard.locked():
            pass
        files = {p: p.read_bytes() for p in (self.lock, self.head, self.marker)}
        for mask in range(7):
            with self.subTest(mask=mask):
                for bit, (path, data) in enumerate(files.items()):
                    if mask & (1 << bit):
                        path.write_bytes(data)
                        path.chmod(0o600)
                    else:
                        path.unlink(missing_ok=True)
                if mask:
                    self.unavailable()
                else:
                    self.assertIsNone(self.inspect())

    def test_shared_read_exclusive_busy_and_settled_receipts(self):
        with guard.locked() as ledger:
            self.unavailable('busy')
            ledger.begin()
            receipt = ledger.pending()
        with self.lock.open('rb') as stream:
            fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
            self.assertEqual(receipt, self.inspect())
        with guard.locked() as ledger:
            ledger.acknowledge(receipt)
        self.assertIsNone(self.inspect())
        with guard.locked() as ledger:
            ledger.begin()
            ledger.finish()
        self.assertIsNone(self.inspect())

    def test_tamper_and_stale(self):
        with guard.locked() as ledger:
            stale = self.marker.read_bytes()
            ledger.begin()
        for path in (self.lock, self.head, self.marker):
            data = path.read_bytes()
            path.write_bytes(data[:-1])
            self.unavailable()
            path.write_bytes(data)
        self.marker.write_bytes(stale)
        self.unavailable()

    def test_interrupted_commit_cannot_clear_or_repair_either_snapshot(self):
        with guard.locked() as ledger:
            prior = ledger.record
            ledger.begin()
            pending = ledger.pending()
        retention._write(self.lock, guard.BINDING, bytes.fromhex(graph.digest(prior)),
                         bytes.fromhex(graph.digest(pending)))
        interrupted = self.head.read_bytes()
        for entry in (prior, pending):
            self.marker.write_bytes(graph.encode(entry))
            self.unavailable()
            self.assertEqual(interrupted, self.head.read_bytes())
            with self.assertRaisesRegex(guard.StateError, '^trial_storage$'):
                with guard.locked():
                    self.fail('Unexpected guard reconciliation')
            self.assertEqual(interrupted, self.head.read_bytes())
            self.assertEqual(graph.encode(entry), self.marker.read_bytes())

    def test_permissions_and_links(self):
        with guard.locked():
            pass
        for path in (guard.STORE, self.lock, self.head, self.marker):
            mode = path.stat().st_mode & 0o777
            path.chmod(mode | 0o040)
            self.unavailable()
            path.chmod(mode)
            if path != guard.STORE:
                other = path.with_suffix('.copy')
                os.link(path, other)
                self.unavailable()
                path.unlink()
                path.symlink_to(other)
                self.unavailable()
                path.unlink()
                other.rename(path)
        self.assertIsNone(self.inspect())
