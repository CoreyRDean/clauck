"""Offline Studio transport tests. The simulated bridge never opens a user library."""
import io
import json
import subprocess
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

if __package__:
    from . import mcp
else:
    import mcp


def message(method, key, **params):
    frame = {'jsonrpc': '2.0', 'method': method, 'params': params}
    if key is not None:
        frame['id'] = key
    return json.dumps(frame).encode() + b'\n'


META = {'io.modelcontextprotocol/protocolVersion': '2026-07-28',
        'io.modelcontextprotocol/clientCapabilities': {}}


def request(method, key, **params):
    return message(method, key, _meta=META, **params)


class StudioMCP(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'example'
        self.session = Mock()
        self.session.capabilities.return_value = [
            dict(name=name, title='Example', description='Check example.', mode=mode,
                 inputSchema={'type': 'object', 'properties': {'intent': {'type': 'string'}}})
            for name, mode in [('schedule-list', 'read'), ('apply', 'write'), ('bootstrap', 'read')]]
        self.session.call.return_value = {'done': True}
        self.bridge = Mock()
        self.bridge.Session.return_value = self.session
        fake = patch.dict(sys.modules, {(mcp.__package__ + '.' if mcp.__package__ else '') + 'bridge': self.bridge})
        fake.start()
        self.addCleanup(fake.stop)

    def exchange(self, *frames, **options):
        data = io.BytesIO()
        mcp.serve(home=self.home, source=io.BytesIO(b''.join(frames)), sink=data, **options)
        replies = [json.loads(line) for line in data.getvalue().splitlines()]
        self.assertTrue(all(r['jsonrpc'] == '2.0' for r in replies))
        return replies

    def test_discovery_and_ping_do_not_open_studio(self):
        discover, ping = self.exchange(request('server/discover', 0), request('ping', 'one'))
        self.assertEqual(discover['result']['supportedVersions'], ['2026-07-28'])
        self.assertEqual(discover['result']['capabilities'], {'tools': {}})
        self.assertIn('io.modelcontextprotocol/serverInfo', discover['result']['_meta'])
        self.assertEqual(ping['result'], {'resultType': 'complete'})
        self.bridge.Session.assert_not_called()

    def test_missing_metadata_and_unknown_version_never_dispatch(self):
        data = {'name': 'studio_apply'}
        a, b, c = self.exchange(message('tools/call', 1, **data),
                                message('tools/call', 2, _meta={'io.modelcontextprotocol/protocolVersion': mcp.VERSION}, **data),
                                message('tools/call', 3, _meta={**META, 'io.modelcontextprotocol/protocolVersion': 'future'}, **data))
        self.assertEqual([r['error']['code'] for r in (a, b, c)], [-32602, -32602, -32022])
        self.assertEqual(c['error']['data']['supported'], [mcp.VERSION])
        self.bridge.Session.assert_not_called()

    def test_exact_payload_and_schema_parity(self):
        def apply(name, arguments):
            print('This debug message must never enter the protocol stream.')
            return arguments
        self.session.call.side_effect = apply
        args = {'intent': '  café\n\t00-Start.md  ', 'source': {'version': 1, 'tags': [False, None]}}
        output = io.StringIO()
        with patch.object(sys, 'stdout', output):
            tools, reply = self.exchange(request('tools/list', 1),
                                         request('tools/call', 2, name='studio_apply', arguments=args))
        self.assertEqual(output.getvalue(), '')
        items = tools['result']['tools']
        self.assertEqual([item['name'] for item in items], ['studio_apply', 'studio_bootstrap', 'studio_schedule-list'])
        self.assertEqual(items[0]['inputSchema'], self.session.capabilities.return_value[1]['inputSchema'])
        self.assertFalse(items[0]['annotations']['readOnlyHint'])
        self.assertTrue(items[2]['annotations']['readOnlyHint'])
        self.bridge.Session.assert_called_once_with(home=self.home, actor='mcp')
        self.session.call.assert_called_once_with('apply', args)
        self.assertEqual(reply['result']['structuredContent'], args)
        self.assertEqual(json.loads(reply['result']['content'][0]['text']), args)
        self.session.close.assert_called_once_with()

    def test_legacy_and_studio_coexist(self):
        dispatch = Mock(return_value='saved jobs')
        init, tools, jobs, studio = self.exchange(
            message('initialize', 1, protocolVersion='2024-11-05'),
            message('notifications/initialized', None),
            message('tools/list', 2), message('tools/call', 3, name='list_jobs'),
            message('tools/call', 4, name='studio_schedule-list'),
            extra_tools=[{'name': 'list_jobs', 'inputSchema': {'type': 'object'}}],
            extra_dispatch=dispatch, server_info={'name': 'clauck', 'version': '1'})
        self.assertEqual(init['result']['protocolVersion'], '2024-11-05')
        self.assertEqual(init['result']['serverInfo']['name'], 'clauck')
        self.assertEqual(len(tools['result']['tools']), 4)
        self.assertEqual(jobs['result']['content'][0]['text'], 'saved jobs')
        dispatch.assert_called_once_with('list_jobs', {})
        self.session.call.assert_called_once_with('schedule-list', {})
        self.assertNotIn('structuredContent', studio['result'])

    def test_notifications_malformed_calls_and_unknown_tools_cannot_write(self):
        replies = self.exchange(request('tools/call', None, name='studio_apply'),
                                request('tools/call', 1, name='studio_apply', arguments=[]),
                                request('tools/call', 2, name='studio_fake'),
                                request('tools/call', 3, name='apply'),
                                request('unknown', 4))
        self.assertEqual([r['error']['code'] for r in replies], [-32602, -32602, -32602, -32601])
        self.session.call.assert_not_called()

    def test_denial_is_actionable_and_unexpected_failure_is_private(self):
        self.session.call.side_effect = [ValueError('A person must approve this in Studio.'),
                                         RuntimeError('private data'), ['ok']]
        denial, error, recovered = self.exchange(*(request('tools/call', i, name='studio_apply') for i in range(3)))
        self.assertTrue(denial['result']['isError'])
        self.assertIn('person', denial['result']['content'][0]['text'])
        self.assertEqual(error['error']['code'], -32603)
        self.assertNotIn('private data', str(error))
        self.assertEqual(json.loads(recovered['result']['content'][0]['text']), ['ok'])
        self.assertEqual(self.session.call.call_count, 3)

    def test_bad_frames_recover_without_dispatching_embedded_requests(self):
        call = request('tools/call', 2, name='studio_apply')
        with patch.object(mcp, 'MAX_FRAME', 256):
            replies = self.exchange(b'x' * 512 + call, b'\xff\n', b'[]\n',
                                    call.replace(b'"id": 2', b'"id": 1, "id": 2'),
                                    call.replace(b'"id": 2', b'"id": NaN'), request('ping', 3))
        self.assertEqual([r['error']['code'] for r in replies[:-1]], [-32600, -32700, -32600, -32700, -32700])
        self.assertEqual(replies[-1]['id'], 3)
        self.session.call.assert_not_called()

    def test_large_reply_does_not_replay_call(self):
        self.session.call.return_value = 'x' * 2048
        with patch.object(mcp, 'MAX_REPLY', 512):
            reply, = self.exchange(request('tools/call', 2, name='studio_apply'))
        self.assertEqual(reply['error']['code'], -32603)
        self.assertIn('history', reply['error']['message'])
        self.session.call.assert_called_once()

    def test_cancel_suppresses_late_reply_and_skips_queued_write(self):
        started, release = threading.Event(), threading.Event()
        def slow(name, args):
            started.set()
            release.wait(3)
            return {}
        self.session.call.side_effect = slow
        def frames():
            yield request('tools/call', 1, name='studio_bootstrap')
            self.assertTrue(started.wait(3))
            yield request('tools/call', 2, name='studio_apply')
            for key in (1, 2):
                yield message('notifications/cancelled', None, requestId=key)
            release.set()
            yield request('ping', 3)
            yield b''
        source = Mock()
        source.readline.side_effect = frames()
        output = io.BytesIO()
        mcp.serve(home=self.home, source=source, sink=output)
        self.assertEqual(json.loads(output.getvalue())['id'], 3)
        self.session.call.assert_called_once_with('bootstrap', {})
        self.session.close.assert_called_once_with()

    def test_incomplete_frame_does_not_write(self):
        error, = self.exchange(request('tools/call', 3, name='studio_apply').rstrip())
        self.assertEqual(error['error']['code'], -32700)
        self.session.call.assert_not_called()

    def test_false_string_cannot_enable_legacy_action(self):
        dispatch = Mock()
        tool = {'name': 'job_check', 'inputSchema': {
            'type': 'object', 'properties': {'repair': {'type': 'boolean'}}}}
        error, = self.exchange(request('tools/call', 1, name='job_check', arguments={'repair': 'false'}),
                               extra_tools=[tool], extra_dispatch=dispatch)
        self.assertTrue(error['result']['isError'])
        dispatch.assert_not_called()
        self.bridge.Session.assert_not_called()

    def test_real_stdio_flushes_each_response_before_eof(self):
        import selectors
        worker = """
import mcp
class Session:
    def capabilities(self):
        return [dict(name='bootstrap', title='Read', mode='read', description='Example.',
                     inputSchema={'type':'object'})]
    def call(self, name, args):
        print('Diagnostics stay off the wire.')
        return {'echo': args}
    def close(self):
        print('Closing.')
mcp._session = lambda home: Session()
mcp.serve()
"""
        with subprocess.Popen([sys.executable, '-B', '-c', worker],
                              cwd=Path(__file__).resolve().parent, env={'HOME': str(self.home)},
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, bufsize=0) as process:
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    for i in range(3):
                        args = {'text': '雪\n' + str(i)}
                        process.stdin.write(request('tools/call', i, name='studio_bootstrap', arguments=args))
                        self.assertTrue(selector.select(timeout=5), 'No reply before EOF.')
                        reply = json.loads(process.stdout.readline())
                        self.assertEqual(reply['id'], i)
                        self.assertEqual(reply['result']['structuredContent']['echo'], args)
                self.assertEqual(process.communicate(timeout=5), (b'', b''))
                self.assertEqual(process.returncode, 0)
            finally:
                if process.poll() is None:
                    process.kill()
