"""CLI retry must preserve an unresolved attempt after a later admission failure."""
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import bridge
import cli
import engine
from examples import cycle, node


class SyntheticError(Exception):
    def __init__(self, code, attempted):
        super().__init__(code)
        self.code = code
        self.attempted = attempted


class CompoundRetry(unittest.TestCase):
    def exercise(self, reason, uncertain):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            failures = [SyntheticError(reason, False)]
            if uncertain:
                failures.insert(0, SyntheticError('service_error', True))
            fake = Mock(side_effect=failures)
            service = engine.Engine(root / 'runs', fake)
            graph = cycle('Colors', [
                node('text', 'Text', 'input', 0),
                node('label', 'Label', 'agent', 1, out='object', prompt='Label', fields=['name'])
            ], [('text', 'label')])
            key = service.create(graph, {'text': 'Blue'}, ['inference'], call_limit=3)
            if uncertain:
                state = service.advance(key)['states']['label']
                self.assertEqual(state['status'], 'uncertain')
                service.action(key, 'retry', 'label', state['token'], 'Historical retry')
            before = service.advance(key)
            state = before['states']['label']
            self.assertEqual((state['status'], state['error']), ('failed', reason))
            self.assertEqual(before['callBudget']['used'], len(failures))
            self.assertEqual(fake.call_count, len(failures))
            service.invoke = Mock(side_effect=AssertionError('Unexpected dispatch'))
            schedule = Mock()

            def request(name, data):
                self.assertEqual(name, 'action')
                args = dict(data)
                run_id = args.pop('id')
                service.action(run_id, **args)
                schedule(run_id)
                return {'id': run_id}

            session = bridge.Session(root, actor='cli')
            host = SimpleNamespace(engine=service, request=Mock(side_effect=request), wait_for_work=Mock())
            session.studio = host
            retry = dict(id=key, command='retry', node='label', note='Reviewed the history',
                         expected=before['events'][-1]['seq'])
            frame = json.dumps(dict(id=7, name='action', arguments=retry)) + '\n'
            with patch.object(cli, 'stdin', return_value=io.StringIO(frame)), \
                 patch.object(cli, 'emit') as emit, \
                 patch.object(bridge, '_confirm', side_effect=AssertionError('Unexpected prompt')):
                code = cli.exchange(session)
            host.request.assert_called_once_with('action', retry)
            emit.assert_called_once()
            reply = emit.call_args.args[0]
            self.assertEqual(reply['id'], 7)
            service.invoke.assert_not_called()
            if uncertain:
                self.assertEqual(code, 1, reply)
                self.assertTrue(reply.get('error'))
                self.assertNotIn('result', reply)
                schedule.assert_not_called()
                host.wait_for_work.assert_not_called()
                self.assertEqual(service.peek(key), before)
            else:
                self.assertEqual(code, 0, reply)
                self.assertEqual(reply['result'], {'id': key})
                schedule.assert_called_once_with(key)
                self.assertEqual(service.peek(key)['states']['label']['status'], 'ready')

    def test_cli_preserves_prior_uncertainty(self):
        for reason in ('trial_stopped', 'prior_attempt'):
            for uncertain in (False, True):
                with self.subTest(reason=reason, uncertain=uncertain):
                    self.exercise(reason, uncertain)
