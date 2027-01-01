"""Interrupt real checkpoint replacements in a disposable worker only."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import engine
import examples
import packet


WORKER = """
import json, os, sys
from pathlib import Path
sys.path[:0] = sys.argv[1:3]
import engine

root, rid, transition, side = sys.argv[3:]
def simulate(*args, **kwargs):
    Path(root, 'invoked').touch(exist_ok=False)
    return {'label': 'Blue'}, {'synthetic': True}

replace = os.replace
def interrupt(src, dst):
    if Path(dst).suffix == '.json':
        event = json.loads(Path(src).read_bytes())['events'][-1]
        if event['node'] == 'label' and event['event'] == transition:
            if side == 'after':
                replace(src, dst)
            os._exit(73)
    return replace(src, dst)

os.replace = interrupt
engine.Engine(root, simulate).advance(rid)
"""


class JournalExit(unittest.TestCase):
    def test_dispatch_and_result_replacement(self):
        for event, side, expected in (
            ('started', 'before', 'ready'),
            ('started', 'after', 'uncertain'),
            ('completed', 'before', 'uncertain'),
            ('completed', 'after', 'completed'),
        ):
            with self.subTest(event=event, side=side), tempfile.TemporaryDirectory() as tmp:
                self.check_exit(Path(tmp).resolve(), event, side, expected)

    def check_exit(self, root, event, side, expected):
        graph = examples.cycle('A label', [
            examples.node('note', 'Note', 'input', 0),
            examples.node('label', 'Label', 'agent', 1, out='object',
                          fields=['label'], prompt='Label the note')
        ], [('note', 'label')])
        calls = []

        def simulate(*args, **kwargs):
            calls.append(1)
            return {'label': 'Blue'}, {'synthetic': True}

        rid = engine.Engine(root, simulate).create(graph, {'note': 'Blue'}, ['inference'], call_limit=1)
        child = subprocess.run([sys.executable, '-ISB', '-c', WORKER,
                                str(Path(engine.__file__).resolve().parent),
                                str(Path(examples.__file__).resolve().parent), str(root), rid, event, side],
                               env={'HOME': str(root), 'TMPDIR': str(root)}, cwd=root, timeout=15)
        self.assertEqual(child.returncode, 73)
        self.assertEqual((root / 'invoked').exists(), event == 'completed')
        service = engine.Engine(root, simulate)
        head = root / (rid + '.head')
        pending = head.read_bytes()
        view = service.peek(rid, activity=True)
        self.assertEqual(head.read_bytes(), pending)
        service.recover(rid, view['needsRecovery'])
        with self.assertRaises(ValueError):
            service.recover(rid, view['needsRecovery'])
        run = service.peek(rid)
        self.assertEqual(run['callBudget']['used'], int(expected != 'ready'))
        self.assertEqual(run['status'], expected)
        self.assertEqual(calls, [])
        if expected == 'uncertain':
            self.assertEqual(service.advance(rid), run)
            token = run['states']['label']['token']
            with self.assertRaises(ValueError):
                service.action(rid, 'retry', 'label', token)
            service.action(rid, 'retry', 'label', token, 'I accept possible duplicate cost')
            held = service.advance(rid)
            self.assertEqual(held['status'], 'limited')
            self.assertEqual(calls, [])
            service.action(rid, 'extend', token=held['callHold']['token'], add=1)
        final = service.advance(rid)
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['states']['label']['output'], {'label': 'Blue'})
        self.assertEqual(calls, [] if expected == 'completed' else [1])
        raw = packet.evidence(final)
        packet.verify(raw, packet.sha(raw))


if __name__ == '__main__':
    unittest.main()
