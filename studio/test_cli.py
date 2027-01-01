"""Exercise CLI entry points without opening a workspace or an adapter."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import cli


class StudioCLI(unittest.TestCase):
    def setUp(self):
        self.bridge = Mock()
        self.mcp = Mock()
        self.mcp.serve.return_value = None
        self.client = self.bridge.Session.return_value
        self.entry = dict(name='future-op', title='Future operation', mode='read',
                          description='Inspect a new resource.', inputSchema={'type': 'object'})
        self.client.capabilities.return_value = [self.entry]
        self.calls = []
        self.answers = {
            'provider': dict(credits=False, configured=True),
            'status': dict(creditsAllowed=False, available=True),
            'build-check': dict(files=2, bytes=100),
            'build-preview': dict(ticket='single-use', material='binding', prompt='request'),
            'build': dict(summary='Prepared a change'),
        }

        def respond(name, arguments):
            self.calls.append((name, arguments))
            answer = self.answers.get(name, arguments)
            if isinstance(answer, Exception):
                raise answer
            return answer

        self.client.call.side_effect = respond
        self.request = dict(graph={'name': 'Notes'}, intent='  Keep 01-a.md\r\n02-b.txt\n')

    def invoke(self, *argv, raw=b'', code=0):
        output, errors = io.StringIO(), io.StringIO()
        if isinstance(raw, dict):
            raw = json.dumps(raw).encode()
        with patch.dict(sys.modules, bridge=self.bridge, mcp=self.mcp), \
                patch('sys.stdin', io.TextIOWrapper(io.BytesIO(raw))), \
                patch('sys.stdout', output), patch('sys.stderr', errors):
            actual = cli.main(list(argv))
        self.assertEqual(actual, code, errors.getvalue())
        if not code:
            self.assertFalse(errors.getvalue())
        return output.getvalue(), errors.getvalue()

    def test_help_and_mcp_do_not_start_cli_session(self):
        self.assertIn('--send-codex', self.invoke()[0])
        self.invoke('mcp', '--home', 'local')
        self.mcp.serve.assert_called_once_with(home=Path('local'))
        self.bridge.Session.assert_not_called()

    def test_discovery_and_use_are_dynamic(self):
        self.assertIn('Future operation', self.invoke('commands')[0])
        self.assertEqual(json.loads(self.invoke('--json', 'commands')[0]), [self.entry])
        self.assertEqual(json.loads(self.invoke('describe', 'future-op')[0]), self.entry)
        self.invoke('describe', 'unknown', code=1)
        self.assertFalse(self.calls)
        data = {'answer': 'élan', 'test': [1, True, None]}
        result, _ = self.invoke('future-op', '--home', 'private', '--json', raw=data)
        self.assertEqual(json.loads(result), data)
        self.assertEqual(len(result.splitlines()), 1)
        self.assertEqual(self.calls, [('future-op', data)])
        self.bridge.Session.assert_called_with(home=Path('private'), actor='cli')
        self.assertEqual(self.client.close.call_count, 5)

    def test_default_arguments_and_file_inputs(self):
        self.invoke('bootstrap')
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / 'notes.json'
            graph.write_text(json.dumps(self.request['graph']))
            data = Path(tmp) / 'request.json'
            data.write_text('{"version":"1.0.0"}')
            self.invoke('future-op', '--graph', str(graph), '-i', str(data))
            self.invoke('future-op', '--graph', str(graph), raw=self.request, code=1)
        self.assertEqual(self.calls, [('bootstrap', {}),
                                     ('future-op', dict(version='1.0.0', graph=self.request['graph']))])

    def test_invalid_requests_never_reach_bridge(self):
        for raw in (b'[]', b'{"a":{"x":1,"x":2}}', b'{"a":NaN}', b'{"a":1e1000}',
                    b'\xff', b'{}{}', b'', b' ' * (cli.LIMIT + 1)):
            out, err = self.invoke('future-op', '--json', '--input', '-', raw=raw, code=1)
            self.assertFalse(out)
            self.assertTrue(json.loads(err)['error'])
        for argv in (('ask', '--send'), ('ask', '--allow-credits'), ('bootstrap', '--send-codex'),
                     ('session', '--input', '-'), ('ask', 'private-text'), ('--private-text',)):
            _, err = self.invoke(*argv, raw=self.request, code=1)
            self.assertNotIn('private-text', err)
        self.assertFalse(self.calls)

    def test_session_persists_after_rejected_request(self):
        self.answers['fail'] = ValueError('No permission')
        requests = [dict(id=1, name='build-preview', arguments=self.request),
                    dict(id=2, name='fail'), dict(id=3, name='build', arguments=[]),
                    dict(name='build', arguments={'ticket': 'single-use'})]
        raw = b''.join(json.dumps(item).encode() + b'\n' for item in requests)
        out, _ = self.invoke('session', raw=raw, code=1)
        rows = [json.loads(line) for line in out.splitlines()]
        self.assertEqual(rows[0], dict(id=1, result=self.answers['build-preview']))
        self.assertEqual(rows[1], dict(id=2, error='No permission'))
        self.assertIn('error', rows[2])
        self.assertEqual(rows[3], dict(result=self.answers['build']))
        self.assertEqual(self.calls[-1], ('build', {'ticket': 'single-use'}))
        self.assertEqual(len(self.calls), 3)
        self.bridge.Session.assert_called_once_with(home=None, actor='cli')
        self.client.close.assert_called_once()

    def test_oversized_frame_cannot_dispatch_its_tail(self):
        with patch.object(cli, 'LIMIT', 48):
            out, _ = self.invoke('session', raw=b' ' * 50 + b'{"name":"build"}\n', code=1)
        self.assertIn('error', json.loads(out))
        self.assertFalse(self.calls)

    def test_ask_preserves_text_and_only_previews_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / 'cycle.json'
            graph.write_text(json.dumps(self.request['graph']))
            out, _ = self.invoke('ask', '--graph', str(graph), raw=self.request['intent'].encode())
        self.assertEqual(json.loads(out), dict(material='binding', prompt='request'))
        request = dict(self.request, share=False, keep=False, mode='codex')
        self.assertEqual(self.calls, [('build-check', request), ('build-preview', request)])

    def test_agent_selection_is_an_explicit_ask_option(self):
        flags = ('ask', '--task-only', 'scout')
        request = dict(self.request, taskOnly='scout', share=False, keep=False, mode='codex')
        view = dict(self.answers['build-preview'], taskOnly='scout')
        with patch.dict(self.answers, {'build-preview':view}):
            out, _ = self.invoke(*flags, raw=self.request)
            self.assertEqual(json.loads(out), dict(prompt='request', material='binding', taskOnly='scout'))
            self.assertEqual(self.calls, [('build-check',request), ('build-preview',request)])
            self.calls.clear()
            self.invoke(*flags, '--send-codex', raw=self.request)
            self.assertEqual([name for name, _ in self.calls],
                             ['build-check','provider','status','build-preview','build'])
            self.assertEqual(self.calls[-1], ('build', dict(request, confirmed=True,
                                                            material='binding', ticket='single-use')))
        self.calls.clear()
        self.invoke(*flags, '--send-codex', raw=self.request, code=1)
        self.assertEqual(self.calls[-1], ('build-preview', request))
        self.calls.clear()
        for cmd in [('ask','--task-only',''), ('validate','--task-only','agent'),
                    (*flags,'--task-only','second'), ('ask','--task-only','../private')]:
            self.invoke(*cmd, raw=self.request, code=1)
        self.invoke('ask', '--send-codex', raw=dict(self.request, taskOnly='scout'), code=1)
        self.assertFalse(self.calls)

    def test_ask_confirms_exact_preview_once(self):
        out, _ = self.invoke('ask', '--send-codex', raw=self.request)
        self.assertEqual(json.loads(out), self.answers['build'])
        self.assertEqual([name for name, _ in self.calls],
                         ['build-check', 'provider', 'status', 'build-preview', 'build'])
        self.assertEqual(self.calls[-1][1], dict(self.calls[-2][1], confirmed=True,
                                               material='binding', ticket='single-use'))

    def test_fail_closed_before_send(self):
        for stage, answer in [
                ('build-check', {'problem': 'Bad filename'}),
                ('provider', {'configured': False}),
                ('provider', {'configured': True, 'credits': True}),
                ('status', {'available': False}),
                ('status', {'available': True, 'creditsAllowed': True}),
                ('status', {'available': True}),
                ('build-preview', {'ticket': 'unbound'})]:
            self.calls.clear()
            with patch.dict(self.answers, {stage: answer}):
                self.invoke('ask', '--send-codex', raw=self.request, code=1)
            self.assertEqual(self.calls[-1][0], stage)
        self.calls.clear()
        for field in ('confirmed', 'keep', 'share', 'ticket'):
            self.invoke('ask', '--send-codex', raw=dict(self.request, **{field: True}), code=1)
        self.assertFalse(self.calls)

    def test_credit_flag_must_match_configured_route(self):
        flags = ('ask', '--send-codex', '--allow-credits')
        self.invoke(*flags, raw=self.request, code=1)
        self.assertEqual(self.calls[-1][0], 'provider')
        self.answers['provider']['credits'] = True
        self.answers['status']['creditsAllowed'] = True
        self.invoke(*flags, raw=self.request)
        self.assertEqual(self.calls[-1][0], 'build')

    def test_send_failure_is_not_retried(self):
        self.answers['build'] = ValueError('Ticket expired')
        _, err = self.invoke('ask', '--send-codex', '--json', raw=self.request, code=1)
        self.assertEqual(json.loads(err), {'error': 'Ticket expired'})
        self.assertEqual(sum(op == 'build' for op, _ in self.calls), 1)
        self.client.close.assert_called_once()


if __name__ == '__main__':
    unittest.main()
