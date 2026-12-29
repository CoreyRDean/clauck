"""Historical guard failures use temporary engine journals only."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import engine
import graph
from examples import cycle, node


class Refusal(Exception):
    def __init__(self, code, attempted):
        super().__init__(code)
        self.code = code
        self.attempted = attempted


class Replay(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.trap = Mock(side_effect=AssertionError('Unexpected model dispatch'))
        self.service = engine.Engine(Path(root.name), self.trap)

    def history(self, limit, *, interrupted=False, nested=False):
        service = self.service
        model = cycle('Names', [
            node('text', 'Text', 'input', 0),
            node('label', 'Label', 'agent', 1, out='object', prompt='Label', fields=['name'])
        ], [('text', 'label')])
        key = 'label'
        if nested:
            model = cycle('Garden', [node('text', 'Text', 'input', 0),
                node('plants', 'Plants', 'cycle', 1, out='object', pin=graph.digest(model))],
                [('text', 'plants')], [model])
            key = 'plants/label'
        run_id = service.create(model, {'text': 'Tree'}, ['inference'], call_limit=limit)
        service.invoke = Mock(side_effect=SystemExit() if interrupted else Refusal('timeout', True))
        if interrupted:
            with self.assertRaises(SystemExit):
                service.advance(run_id)
            first = service.read(run_id)
        else:
            first = service.advance(run_id)
        self.assertEqual('uncertain', first['states'][key]['status'])
        service.action(run_id, 'retry', key, first['states'][key]['token'], 'Historical retry')
        service.invoke = Mock(side_effect=Refusal('prior_attempt', False))
        second = service.advance(run_id)
        self.assertEqual('failed', second['states'][key]['status'])
        self.assertEqual({key}, engine.replay_locks(second))
        service.invoke = self.trap
        return run_id, key

    def queued(self, run_id, key, paused):
        # Reproduce an older writer's queued checkpoint using only synthetic data.
        if paused:
            self.service.action(run_id, 'pause')
        with self.service._edit(self.service._path(run_id)) as run:
            engine.Engine._retry(run['states'][key], '', 'Historical retry')
            if not paused:
                run['status'] = 'ready'
            engine._event(run, 'retry', key, actor='local operator', note='Historical retry',
                          graph=run['digest'], status=run['status'], version=None, expiresAt=None)
        return self.service.peek(run_id)

    def test_ready_or_paused_queued_retry_is_held_before_reservation(self):
        for limit, paused in ((None, False), (3, False), (3, True)):
            with self.subTest(limit=limit, paused=paused):
                run_id, key = self.history(limit, interrupted=limit is None, nested=True)
                before = self.queued(run_id, key, paused)
                self.assertEqual('ready', before['states'][key]['status'])
                self.assertNotIn('error', before['states'][key])
                with self.assertRaisesRegex(ValueError, 'unknown outcome'):
                    if paused:
                        self.service.action(run_id, 'resume', step=True, expected=before['events'][-1]['seq'])
                    else:
                        self.service.advance(run_id)
                self.assertEqual(before, self.service.peek(run_id))
                self.trap.assert_not_called()
                self.assertEqual('cancelled', self.service.action(run_id, 'cancel')['status'])

    def test_historical_limit_extension_cannot_release_queued_replay(self):
        run_id, key = self.history(2)
        self.queued(run_id, key, False)
        token = 'a' * 32
        with self.service._edit(self.service._path(run_id)) as run:
            run.update(status='limited', callHold=dict(node=key, token=token))
            engine._event(run, 'limited', key, maximum=2, hold=graph.digest(token))
        before = self.service.peek(run_id)
        with self.assertRaisesRegex(ValueError, 'unknown outcome'):
            self.service.action(run_id, 'extend', token=token, add=1)
        self.assertEqual(before, self.service.peek(run_id))
        self.trap.assert_not_called()

    def test_lock_does_not_hide_an_unrelated_local_retry(self):
        workflow = cycle('Check', [node('text', 'Text', 'input', 0),
            node('check', 'Check', 'check', 1, op='equals', arg='Oak'),
            node('label', 'Label', 'agent', 1, out='object', prompt='Label', fields=['name'])],
            [('text', 'check'), ('text', 'label')])
        service = self.service
        run_id = service.create(workflow, {'text':'Pine'}, ['inference'], call_limit=3)
        service.invoke = Mock(side_effect=[Refusal('timeout', True), Refusal('trial_stopped', False)])
        first = service.advance(run_id)
        service.action(run_id, 'retry', 'label', first['states']['label']['token'], 'Historical retry')
        before = service.advance(run_id)
        self.assertEqual({'label'}, engine.replay_locks(before))
        service.invoke = self.trap
        service.action(run_id, 'retry', 'check', expected=before['events'][-1]['seq'])
        after = service.advance(run_id)
        self.assertEqual(2, after['states']['check']['attempts'])
        self.assertEqual(before['callBudget'], after['callBudget'])
        self.trap.assert_not_called()

    def test_scope_and_accepted_outputs(self):
        first = dict(event='error', node='a/label', status='uncertain')
        refused = dict(event='error', node='a/label', status='failed', error='trial_stopped')
        other = dict(refused, node='b/label')
        self.assertFalse(engine.replay_locks(dict(events=[first, other])))
        self.assertFalse(engine.replay_locks(dict(events=[dict(first, event='retry'), refused])))
        self.assertFalse(engine.replay_locks(dict(events=[refused, first])))
        for kind in ('assessed', 'waiting', 'completed'):
            result = dict(event=kind, node='a/label')
            self.assertFalse(engine.replay_locks(dict(events=[first, result, refused])))
            self.assertFalse(engine.replay_locks(dict(events=[first, refused, result])))
