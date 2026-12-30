"""Abrupt death during real fsync/replace calls in private synthetic ledgers."""
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

import graph
import retention
import trial_state as state


PENDING = dict(version=1, id='a' * 32, at=1700000000, status='pending')
UNKNOWN = dict(PENDING, version=2, status='quarantined_unknown',
               sourceDigest=graph.digest(PENDING),
               decisionDigest=graph.digest(['synthetic decision', graph.digest(PENDING)]))
CUTS = ('file-sync', 'pre-replace', 'post-replace', 'directory-sync')
EXIT = 79


def _child():
    # Each child has a different private cwd. Never resolve a user's receipt path.
    state.STORE = Path.cwd()
    if state.STORE != Path(os.environ['HOME']) or state.STORE != Path(os.environ['TMPDIR']):
        raise RuntimeError('Expected isolated storage')
    lock = state.STORE / 'guarded-turn.lock'
    path, head = lock.with_suffix('.json'), lock.with_suffix('.head')
    lock.touch(mode=0o600, exist_ok=False)
    retention.commit(lock, state.BINDING, graph.digest(PENDING),
                     lambda: retention.atomic(path, graph.encode(PENDING)), new=True)
    stage, boundary = int(sys.argv[3]), sys.argv[4]
    destination = (head, path, head)
    replace, sync = os.replace, os.fsync
    index = 0

    def stop(name):
        if index == stage and boundary == name:
            os._exit(EXIT)  # No context manager or atexit cleanup.

    def at_replace(source, target):
        if target != destination[index]:
            raise RuntimeError('Unexpected commit order')
        stop('pre-replace')
        replace(source, target)
        stop('post-replace')

    def at_sync(fd):
        nonlocal index
        sync(fd)
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            stop('directory-sync')
            index += 1
        else:
            stop('file-sync')

    with state.locked() as ledger:
        if ledger.pending() != PENDING:
            raise RuntimeError('Expected a synthetic pending turn')
        os.replace, os.fsync = at_replace, at_sync
        retention.commit(lock, state.BINDING, graph.digest(UNKNOWN),
                         lambda: retention.atomic(path, graph.encode(UNKNOWN)))
    raise RuntimeError('Crash boundary was not reached')


# A clean interpreter starts even for the first run. All provider access is a test failure.
BOOT = """
import os, sys
def forbid(event, args):
    if event in ('socket.connect', 'subprocess.Popen', 'os.system') or (
            event == 'import' and args[0] in ('provider', 'codex_adapter', 'provider_review')):
        os._exit(90)
sys.addaudithook(forbid)
sys.path.insert(0, sys.argv[1])
import runpy
runpy.run_path(sys.argv[2])['_child']()
"""


class QuarantineExit(unittest.TestCase):
    def test_every_atomic_replacement_after_process_death(self):
        for index in range(3):
            for boundary in CUTS:
                with self.subTest(stage=index, boundary=boundary), tempfile.TemporaryDirectory() as temp:
                    root = Path(temp).resolve()
                    command = [sys.executable, '-I', '-S', '-B', '-c', BOOT,
                               str(Path(state.__file__).resolve().parent), str(Path(__file__).resolve()),
                               str(index), boundary]
                    child = subprocess.run(command, cwd=root, timeout=15,
                                           env=dict(HOME=str(root), TMPDIR=str(root),
                                                    CFFIXED_USER_HOME=str(root), PATH='/usr/bin:/bin'),
                                           stdin=subprocess.DEVNULL, capture_output=True)
                    self.assertEqual(child.returncode, EXIT, child.stderr)
                    published = index + int(boundary in ('post-replace', 'directory-sync'))
                    self._restart(root, published)

    def _restart(self, root, published):
        from unittest.mock import patch

        def snapshot():
            return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                    for p in root.iterdir()}

        before = snapshot()
        expected = PENDING if published < 2 else UNKNOWN
        self.assertEqual(before['guarded-turn.json'][0], graph.encode(expected))
        self.assertEqual(len(before['guarded-turn.head'][0]), 128 if published in (1, 2) else 96)
        # Reopen after the operating system has released the dead writer's file lock.
        with patch.object(state, 'STORE', root):
            for _ in range(2):
                if published in (1, 2):
                    for read in (state.inspect_pending, state.automatic_inference_blocked):
                        with self.assertRaisesRegex(state.StateError, '^trial_storage$'):
                            read()
                    with self.assertRaisesRegex(state.StateError, '^trial_storage$'):
                        with state.locked():
                            self.fail('Writer accepted an unsettled transition')
                else:
                    self.assertEqual(state.inspect_pending(), expected)
                    self.assertTrue(state.automatic_inference_blocked())
                    with state.locked() as ledger:
                        self.assertEqual(ledger.pending(), expected)
                        with self.assertRaisesRegex(state.StateError, '^prior_attempt$'):
                            ledger.begin()
                        if published == 3:
                            with self.assertRaises(state.StateError):
                                ledger.finish()
                            with self.assertRaises(state.StateError):
                                ledger.acknowledge(UNKNOWN)
                self.assertEqual(snapshot(), before)
