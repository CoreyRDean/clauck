"""Offline regression for a new run with corrected inputs."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from engine import Engine, FINAL
from types import SimpleNamespace
import app
import inspection
import graph


GRAPH = dict(format=1, name='Check title', version='1.0.0', packages={}, nodes=[
    dict(id='data', label='Data', kind='input', x=0, y=0, out='object', config={}),
    dict(id='read', label='Title', kind='script', x=250, y=0, out='text',
         config=dict(op='field', arg='title')),
    dict(id='gate', label='Decision', kind='human', x=500, y=0, out='text',
         config=dict(prompt='Keep this title?')),
], edges=[
    {'from':'data', 'to':'read', 'type':'object', 'port':'data', 'when':'always'},
    {'from':'read', 'to':'gate', 'type':'text', 'port':'read', 'when':'always'},
])


class EditedOccurrence(unittest.TestCase):
    def test_prefill_retains_recorded_numbers_without_restoring_grants(self):
        with TemporaryDirectory() as folder:
            runtime = Engine(folder, Mock(side_effect=AssertionError("Unexpected model call")))
            original = {'data':{'title':'alpha', 'values':[1.0, -0.0, False, None]}}
            key = runtime.create(GRAPH, original, [])
            runtime.advance(key)
            runtime.action(key, 'cancel')
            studio = SimpleNamespace(engine=runtime, errors={})
            read = lambda **kw: app.Studio._request(studio, 'read', dict(id=key, display=True, **kw))
            view = read()
            self.assertNotIn('replayInputs', view)
            prepared = read(replayInputs=True)
            self.assertEqual(prepared['frame'], view['frame'])
            raw = prepared['replayInputs']
            self.assertEqual(set(raw), {'data'})
            self.assertEqual(graph.encode(inspection.parse_inputs(GRAPH, raw)), graph.encode(original))

    def test_new_inputs_leave_old_run_intact(self):
        with TemporaryDirectory() as folder:
            invoke = Mock(side_effect=AssertionError("Unexpected model call"))
            runtime = Engine(folder, invoke)
            old, new = 'a'*32, 'b'*32
            original = {'data':{}}
            edited = {'data':{'title':'Updated'}}
            self.assertEqual(runtime.create_once(GRAPH, original, [], old), (old, True))
            failed = runtime.advance(old)
            self.assertEqual(failed['status'], 'failed')
            self.assertNotIn('failed', FINAL)
            self.assertEqual(failed['states']['read']['status'], 'failed')
            saved = Path(folder, old+'.json').read_bytes()
            with self.assertRaisesRegex(ValueError, 'occurrence conflicts'):
                runtime.create_once(GRAPH, edited, [], old)
            self.assertEqual(runtime.create_once(GRAPH, edited, [], new), (new, True))
            waiting = runtime.advance(new)
            self.assertEqual(waiting['inputs'], edited)
            self.assertEqual(waiting['status'], 'waiting')
            gate = waiting['states']['gate']
            self.assertEqual(gate['candidate'], 'Updated')
            runtime.action(new, 'approve', 'gate', gate['token'])
            self.assertEqual(runtime.peek(new)['status'], 'completed')
            self.assertEqual(runtime.create_once(GRAPH, edited, [], new), (new, False))
            self.assertEqual(Path(folder, old+'.json').read_bytes(), saved)
            self.assertEqual(runtime.peek(old)['inputs'], original)

            # Retry reuses the failed input. Cancellation ends the run but keeps the step failure.
            runtime.action(old, 'retry', 'read', expected=failed['events'][-1]['seq'])
            again = runtime.advance(old)
            self.assertEqual(again['status'], 'failed')
            self.assertEqual(again['states']['read']['attempts'], 2)
            runtime.action(old, 'cancel')
            self.assertEqual(runtime.peek(old)['states']['read']['status'], 'failed')
            third = runtime.create(GRAPH, edited, [])
            decision = runtime.advance(third)['states']['gate']
            runtime.action(third, 'reject', 'gate', decision['token'])
            for key, expected in [(old,'cancelled'), (new,'completed'), (third,'rejected')]:
                self.assertEqual(runtime.peek(key)['status'], expected)
                self.assertIn(expected, FINAL)
                with self.assertRaisesRegex(ValueError, 'run has ended'):
                    runtime.action(key, 'retry', 'read')
            invoke.assert_not_called()


if __name__ == '__main__':
    unittest.main()
