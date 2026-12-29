"""A queued retry from an earlier client must fail before work is submitted."""
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import app
import engine
from examples import cycle, node


class Refused(Exception):
    def __init__(self, code, attempted):
        self.code = code
        self.attempted = attempted


class ContinueReplay(unittest.TestCase):
    def test_continue_distinguishes_unresolved_and_fresh_refusals(self):
        graph = cycle('Tag a seed', [
            node('seed', 'Seed', 'input', 0),
            node('tag', 'Tag', 'agent', 1, out='object', prompt='Tag it.', fields=['color'])
        ], [('seed', 'tag')])
        for prior in (True, False):
            with self.subTest(prior=prior), tempfile.TemporaryDirectory() as root:
                errors = [Refused('trial_stopped', False)]
                if prior:
                    errors.insert(0, Refused('timeout', True))
                service = engine.Engine(root, Mock(side_effect=errors))
                key = service.create(graph, {'seed': 'Mint'}, ['inference'], call_limit=3)
                if prior:
                    state = service.advance(key)['states']['tag']
                    service.action(key, 'retry', 'tag', state['token'], 'Reviewed the attempt')
                self.assertEqual(service.advance(key)['states']['tag']['error'], 'trial_stopped')
                # A historical client already cleared the error and queued work.
                with service._edit(service._path(key)) as run:
                    engine.Engine._retry(run['states']['tag'], '', 'Earlier client')
                    run['status'] = 'ready'
                    engine._event(run, 'retry', 'tag', status='ready', graph=run['digest'],
                                  actor='local operator', note='Earlier client', version=None, expiresAt=None)
                host = SimpleNamespace(engine=service, active={}, schedule=Mock())
                service.invoke = Mock(side_effect=AssertionError('Unexpected dispatch'))
                before = service.peek(key)
                seq = before['events'][-1]['seq']
                data = dict(id=key, command='continue', expected=seq)
                if prior:
                    with self.assertRaisesRegex(ValueError, 'unknown outcome'):
                        app.Studio._request(host, 'action', data)
                    host.schedule.assert_not_called()
                else:
                    self.assertEqual(app.Studio._request(host, 'action', data), dict(id=key))
                    host.schedule.assert_called_once_with(key, False, seq)
                service.invoke.assert_not_called()
                self.assertEqual(service.peek(key), before)
