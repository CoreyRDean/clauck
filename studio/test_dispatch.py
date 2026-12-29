"""Regression tests for uncertainty and interrupted single-step dispatch."""
import tempfile
import threading
import unittest
from unittest.mock import patch

import engine
import examples


def workflow():
    n = examples.node

    def agent(key, index):
        return n(key, key.title(), 'agent', index, out='object',
                 prompt=key.title(), fields=['answer'])

    return examples.cycle('Parallel drafts', [
        n('text', 'Input', 'input', 0),
        agent('left', 1), agent('right', 2), agent('next', 3),
    ], [('text', 'left', 'raw'), ('text', 'right', 'raw'),
        ('right', 'next', 'raw')])


class DispatchSafety(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []
        self.lock = threading.Lock()
        self.engine = engine.Engine(folder.name, self.model)

    def model(self, prompt, schema, cancel):
        key = prompt.splitlines()[0].lower()
        with self.lock:
            self.calls.append(key)
        return {'answer': 'Blue'}, {'simulated': True}

    def test_uncertain_result_blocks_new_dispatch_while_peer_drains(self):
        together = threading.Barrier(2, timeout=10)
        committed = threading.Event()
        checkpoint = engine._checkpoint

        def observe(path, run, **kwargs):
            checkpoint(path, run, **kwargs)
            if run['states']['left']['status'] == 'uncertain':
                committed.set()

        def invoke(prompt, schema, cancel):
            result = self.model(prompt, schema, cancel)
            key = prompt.splitlines()[0].lower()
            if key in ('left', 'right'):
                together.wait()
            if key == 'left':
                raise TimeoutError('Unknown inference outcome')
            if key == 'right' and not committed.wait(10):
                raise AssertionError('Uncertain result was not committed')
            return result

        self.engine.invoke = invoke
        rid = self.engine.create(workflow(), {'text': 'Blue'}, ['inference'])
        with patch.object(engine, '_checkpoint', observe):
            self.engine.advance(rid)
        run = self.engine.peek(rid)
        self.assertTrue(committed.is_set())
        self.assertEqual(run['states']['left']['status'], 'uncertain')
        self.assertEqual(run['states']['right']['status'], 'completed')
        self.assertCountEqual(self.calls, ['left', 'right'])
        self.assertEqual(run['states']['next']['attempts'], 0)
        self.assertEqual(run['status'], 'uncertain')
        self.engine.advance(rid)
        self.assertCountEqual(self.calls, ['left', 'right'])

    def test_delayed_full_advance_cannot_override_step(self):
        rid = self.engine.create(workflow(), {'text':'Blue'}, ['inference'])
        before = self.engine.peek(rid)['events'][-1]['seq']
        self.engine.action(rid, 'pause')
        r = self.engine.action(rid, 'resume', step=True)
        self.engine.advance(rid, expected=before)
        self.assertEqual(self.engine.peek(rid), r)
        # An observer cannot lose the durable requested mode even if the
        # caller starts again with the default after a process restart.
        held = engine.Engine(self.engine.root,self.model).advance(rid)
        self.assertEqual(held['status'], 'paused')
        self.assertEqual(held['states']['text']['status'], 'completed')
        self.assertFalse(self.calls)

    def test_failed_retry_requires_observed_attempt_and_no_stale_token(self):
        n = examples.node
        g = examples.cycle('Check text', [n('text','Text','input',0),
            n('check','Check','check',1,op='equals',arg='Red')], [('text','check')])
        rid = self.engine.create(g,{'text':'Blue'},[])
        old = self.engine.advance(rid)['events'][-1]['seq']
        self.engine.action(rid,'retry','check',expected=old)
        failed = self.engine.advance(rid)
        seq = failed['events'][-1]['seq']
        for attempt,token in ((old,''),(None,''),(seq,'oldtoken')):
            with self.assertRaisesRegex(ValueError, 'attempt changed'):
                self.engine.action(rid,'retry','check',token,expected=attempt)
            self.assertEqual(self.engine.peek(rid),failed)
        self.engine.action(rid,'retry','check',expected=seq)

    def test_interruption_after_first_step_commit_preserves_pause(self):
        rid, created = self.engine.create_once(
            workflow(), {'text': 'Blue'}, ['inference'], 'a' * 32, step=True)
        self.assertTrue(created)
        checkpoint = engine._checkpoint
        interrupted = False

        def interrupt(path, run, **kwargs):
            nonlocal interrupted
            checkpoint(path, run, **kwargs)
            if not interrupted and run['states']['text']['status'] == 'completed':
                interrupted = True
                raise SystemExit('Interrupted after durable first completion')

        with patch.object(engine, '_checkpoint', interrupt):
            with self.assertRaises(SystemExit):
                self.engine.advance(rid, step=True)
        self.assertTrue(interrupted)
        restarted = engine.Engine(self.engine.root, self.model)
        view = restarted.peek(rid,activity=True)
        restarted.recover(rid,view['needsRecovery'])
        recovered = restarted.peek(rid)
        self.assertEqual(recovered['states']['text']['status'], 'completed')
        restarted.advance(rid)
        run = restarted.peek(rid)
        self.assertEqual(self.calls, [])
        self.assertEqual(recovered['status'], 'paused')
        self.assertEqual(run['status'], 'paused')
        self.assertEqual([e['node'] for e in run['events']
                          if e['event'] == 'started'], ['text'])


if __name__ == '__main__':
    unittest.main()
