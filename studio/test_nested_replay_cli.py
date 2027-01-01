"""An older queued retry in the second iteration must stay blocked on read and resume."""
import io
import json
import tempfile
from threading import RLock
import unittest
from unittest.mock import Mock, patch

import app
import bridge
import cli
import engine
from examples import cycle, node
import graph
import trial_state
from test_model_replay import Refusal


class NestedReplay(unittest.TestCase):
    def test_second_pass_cli_and_read(self):
        source = node('seed', 'Seed', 'input', 0, out='object')
        leaf = cycle('Leaf', [source, node('Label_x', 'Tag', 'agent', 1, out='object',
                                         prompt='Tag it', fields=['color'])], [('seed','Label_x')])
        inner = cycle('Group', [source, node('Box', 'Group', 'cycle', 1, out='object',
                                             pin=graph.digest(leaf))], [('seed','Box')], [leaf])
        flow = cycle('Repeat', [source, node('Pass-1', 'Two passes', 'repeat', 1, out='object',
                                             pin=graph.digest(inner), limit=2)], [('seed','Pass-1')], [inner])
        key = 'Pass-1:2/Box/Label_x'
        with tempfile.TemporaryDirectory() as root:
            service = engine.Engine(root, Mock(side_effect=[
                ({'color':'green'}, {'simulated':True}),
                Refusal('timeout', True), Refusal('prior_attempt', False)]))
            rid = service.create(flow, {'seed':{'color':'blue'}}, ['inference'], call_limit=4)
            state = service.advance(rid)['states'][key]
            service.action(rid, 'retry', key, state['token'], 'Historical retry')
            run = service.advance(rid)
            self.assertEqual({key}, engine.replay_locks(run))
            self.assertEqual('completed', run['states']['Pass-1:1/Box/Label_x']['status'])
            with service._edit(service._path(rid)) as old:
                engine.Engine._retry(old['states'][key], '', 'Earlier request')
                old['status'] = 'ready'
                engine._event(old, 'retry', key, graph=old['digest'], status='ready',
                              note='Earlier request', actor='local operator', version=None, expiresAt=None)
            service.invoke = Mock(side_effect=AssertionError('Unexpected model call'))
            session = bridge.Session(root, actor='cli')
            host = session.studio = object.__new__(app.Studio)
            host.engine, host.mutex, host.active, host.errors = service, RLock(), {}, {}
            host.stopping = host.selecting = False
            host.wait_for_work, host.schedule = Mock(), Mock()
            host.invoke = service.invoke
            for command in ('continue', 'resume', 'step'):
                if command == 'resume':
                    service.action(rid, 'pause')
                before = service.peek(rid)
                with patch.object(trial_state, 'inspect_pending', side_effect=trial_state.StateError('trial_storage')):
                    view = host.request('read', dict(id=rid, display=True), local_log=True)
                self.assertEqual([key], view['replayBlocked'])
                self.assertTrue(view['blockedReady'])
                self.assertTrue(view['recoveryReview']['candidate'])
                self.assertEqual(3, view['recoveryReview']['attempts'])
                action = dict(id=rid, command=command, expected=before['events'][-1]['seq'])
                frame = json.dumps(dict(name='action', arguments=action)) + '\n'
                with patch.object(cli,'stdin',return_value=io.StringIO(frame)), patch.object(cli,'emit') as emit:
                    self.assertEqual(1, cli.exchange(session))
                    self.assertIn('unknown outcome', emit.call_args.args[0]['error'])
                self.assertEqual(before, service.peek(rid))
            host.schedule.assert_not_called()
            service.invoke.assert_not_called()
