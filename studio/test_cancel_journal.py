"""A cancelled run must not retain pending or active step instructions."""
import tempfile
import unittest
from pathlib import Path

import engine
from examples import cycle, node


class CancelJournal(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.calls = []
        self.worker = engine.Engine(self.root, self.model)
        self.operator = engine.Engine(self.root, self.model)
        self.graph = cycle('Draft', [
            node('note', 'Note', 'input', 0),
            node('draft', 'Draft', 'agent', 1, out='object', prompt='Draft', fields=['text']),
            node('next', 'Next', 'agent', 2, out='object', prompt='Check', fields=['text']),
        ], [('note', 'draft'), ('draft', 'next')])
        self.rid = 'b' * 32

    def create(self):
        return self.worker.create_once(self.graph, {'note': 'Blue'}, ['inference'],
                                       self.rid, step=True, call_limit=2)

    def model(self, prompt, schema, cancel):
        self.calls.append(cancel())
        self.at_call = self.operator.peek(self.rid)
        self.stopped = self.operator.action(self.rid, 'cancel')
        self.calls.append(cancel())
        if self.fail_late:
            raise RuntimeError('late private failure')
        return {'text': 'late private answer'}, {'simulated': True}

    def check_restart(self, run):
        restarted = engine.Engine(self.root, self.model)
        self.assertEqual('cancelled', run['status'])
        self.assertEqual((self.rid, False), self.create())
        self.assertEqual(run, restarted.peek(self.rid, activity=True))
        self.assertEqual(run, restarted.advance(self.rid))
        with self.assertRaisesRegex(ValueError, 'ended'):
            restarted.action(self.rid, 'resume', step=True)
        self.assertEqual(run, restarted.read(self.rid))
        self.assertNotIn('nextStep', run)
        self.assertNotIn('singleDispatch', run)

    def test_cancel_before_first_step(self):
        self.create()
        self.assertTrue(self.worker.peek(self.rid)['nextStep'])
        stopped = self.operator.action(self.rid, 'cancel')
        self.assertEqual(0, stopped['callBudget']['used'])
        self.check_restart(stopped)
        self.assertEqual([], self.calls)

    def check_late_response(self, fail):
        self.fail_late = fail
        self.create()
        self.assertEqual('paused', self.worker.advance(self.rid)['status'])
        self.operator.action(self.rid, 'resume', step=True)
        run = self.worker.advance(self.rid)
        self.assertTrue(self.at_call['singleDispatch'])
        self.assertEqual('cancelled', self.stopped['status'])
        self.assertEqual(1, run['callBudget']['used'])
        self.assertEqual(0, run['states']['next']['attempts'])
        self.assertEqual('Blue', run['states']['note']['output'])
        self.assertEqual('cancelled', run['states']['draft']['status'])
        self.assertNotIn('output', run['states']['draft'])
        self.assertNotIn('late private', str(run))
        tail = run['events'][len(self.at_call['events']):]
        expected = ['cancel', 'error'] if fail else ['cancel', 'inference', 'discarded']
        self.assertEqual(expected, [e['event'] for e in tail])
        self.check_restart(run)
        self.assertNotIn('singleDispatch', self.stopped)
        self.assertEqual([False, True], self.calls)

    def test_late_success(self):
        self.check_late_response(False)

    def test_late_failure(self):
        self.check_late_response(True)

    def test_reject_before_queued_step(self):
        gate = cycle('Confirm', [
            node('note', 'Note', 'input', 0),
            node('gate', 'Confirm', 'human', 1, prompt='Confirm the note.'),
        ], [('note', 'gate')])
        rid = self.worker.create(gate, {'note': 'Blue'}, [])
        waiting = self.worker.advance(rid)
        token = waiting['states']['gate']['token']
        self.operator.action(rid, 'pause')
        queued = self.operator.action(rid, 'resume', step=True)
        self.assertTrue(queued['nextStep'])
        rejected = self.operator.action(rid, 'reject', 'gate', token)
        self.assertEqual('rejected', rejected['status'])
        self.assertNotIn('nextStep', rejected)
        self.assertEqual(rejected, self.worker.advance(rid))
        self.assertEqual([], self.calls)
