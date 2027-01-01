"""Exercise the MCP wire, Studio authorization and the persisted activity view together."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import activity_store
import bridge
import examples
import graph
import mcp


class BrokenPipe(io.BytesIO):
    attempted = False

    def write(self, payload):
        self.attempted = True
        raise BrokenPipeError('PrivatePipeMarker')


class MCPActivityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'studio'
        self.cycle = examples.cycle('PrivateTitleMarker', [
            examples.node('source', 'Source', 'input', 0),
            examples.node('clean', 'Clean', 'script', 1, op='trim', arg='')
        ], [('source', 'clean')])
        guard = patch.object(bridge.app.Studio, 'infer', side_effect=AssertionError('Unexpected inference'))
        infer = guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(infer.assert_not_called)

    def exchange(self, *calls, sink=None):
        meta = {mcp.META + 'protocolVersion': mcp.VERSION, mcp.META + 'clientCapabilities': {}}
        source = io.BytesIO()
        if sink is None:
            sink = io.BytesIO()
        ids = []
        for index, (operation, arguments) in enumerate(calls):
            ids.append('PrivateWireMarker' + str(index))
            params = dict(_meta=meta, name='studio_' + operation, arguments=arguments)
            frame = dict(jsonrpc='2.0', id=ids[-1], method='tools/call', params=params)
            source.write(json.dumps(frame).encode() + b'\n')
        source.seek(0)
        mcp.serve(home=self.root, source=source, sink=sink)
        replies = [json.loads(line) for line in sink.getvalue().splitlines()]
        if isinstance(sink, BrokenPipe):
            self.assertTrue(sink.attempted)
            ids = []
        self.assertEqual([reply['id'] for reply in replies], ids)
        return replies

    def success(self, reply):
        self.assertFalse(reply['result']['isError'], reply)
        return reply['result']['structuredContent']

    def history(self):
        events = activity_store.recent(self.root)
        self.assertTrue(events)
        self.assertTrue(all(event['actor'] == 'mcp' for event in events))
        files = [path for path in (self.root / 'activity').rglob('*') if path.is_file()]
        self.assertTrue(files)
        for path in files:
            self.assertNotIn(b'Marker', path.read_bytes())
        self.assertNotIn('Marker', json.dumps(events))
        return list(reversed(events))

    def test_pending_request_is_visible_before_dispatch_returns(self):
        pending = []
        request = bridge.app.Studio.request

        def observe(studio, operation, data):
            pending.extend(activity_store.recent(studio.home))
            return request(studio, operation, data)

        with patch.object(bridge.app.Studio, 'request', observe):
            reply, = self.exchange(('save', dict(graph=self.cycle)))
        pin = self.success(reply)['digest']
        started, finished = self.history()
        self.assertEqual(pending, [started])
        self.assertEqual([event['status'] for event in (started, finished)], ['started', 'succeeded'])
        for event in (started, finished):
            self.assertEqual(event['operation'], 'save')
            self.assertEqual(event['pin'], pin)
            self.assertEqual(event['session_id'], started['session_id'])
            self.assertEqual(event['request_id'], started['request_id'])

    def test_saved_pins_survive_revisions_and_reused_wire_ids(self):
        revised = dict(self.cycle, name='RevisedTitleMarker')
        first, second = map(graph.digest, (self.cycle, revised))
        self.assertNotEqual(first, second)
        saved, = self.exchange(('save', dict(graph=self.cycle)))
        updated, original = self.exchange(('save', dict(graph=revised)), ('graph-read', dict(pin=first)))
        self.assertEqual(self.success(saved)['digest'], first)
        self.assertEqual(self.success(updated)['digest'], second)
        self.assertEqual(self.success(original)['graph'], self.cycle)
        done = [event for event in self.history() if event['status'] == 'succeeded']
        self.assertEqual([(e['operation'], e['pin']) for e in done],
                         [('save', first), ('save', second), ('graph-read', first)])
        self.assertNotEqual(done[0]['session_id'], done[1]['session_id'])
        self.assertEqual(done[1]['session_id'], done[2]['session_id'])
        self.assertEqual(len({e['request_id'] for e in done}), 3)

    def test_lost_reply_preserves_one_run_and_two_request_receipts(self):
        key = 'c' * 32
        start = dict(graph=self.cycle, grants=[], occurrence=key, inputs={'source': 'PrivateInputMarker'})
        self.exchange(('start', start), sink=BrokenPipe())
        retry, inbox = self.exchange(('start', start), ('inbox', {}))
        self.assertEqual(self.success(retry), dict(id=key, created=False))
        self.assertEqual([item['id'] for item in self.success(inbox)['runs']], [key])
        first, replay = [e for e in self.history() if e['operation'] == 'start' and e['status'] == 'succeeded']
        self.assertEqual((first['run_id'], replay['run_id']), (key, key))
        self.assertNotEqual(first['request_id'], replay['request_id'])

    def test_preflight_rejections_leave_no_workspace(self):
        hidden, malformed, human = self.exchange(
            ('report', {}), ('save', dict(graph=self.cycle, actor='cli')),
            ('action', dict(id='a' * 32, command='approve', note='OperatorMarker')))
        self.assertEqual(hidden['error']['code'], -32602)
        self.assertTrue(malformed['result']['isError'])
        self.assertTrue(human['result']['isError'])
        self.assertFalse(self.root.exists())

    def test_human_actions_in_open_session_record_denials_without_dispatch(self):
        key = 'e' * 32
        commands = ('approve', 'respond', 'reject', 'revise', 'refresh', 'extend')
        attempts = [('action', dict(id=key, command=command, node='gate',
                                    note='PrivateMarker', token='TokenMarker'))
                    for command in commands]
        request = bridge.app.Studio.request
        calls = []

        def observe(studio, operation, data):
            calls.append(operation)
            return request(studio, operation, data)

        with patch.object(bridge.app.Studio, 'request', observe):
            before, *errors, after = self.exchange(('inbox', {}), *attempts, ('inbox', {}))
        self.assertEqual(calls, ['inbox', 'inbox'])
        self.assertEqual(self.success(before), self.success(after))
        for error in errors:
            self.assertTrue(error['result']['isError'])
            self.assertIn('Human decisions', error['result']['content'][0]['text'])
        events = self.history()
        denials = [event for event in events if event['operation'] == 'action']
        self.assertEqual([(e['command'], e['status'], e['run_id']) for e in denials],
                         [(command, 'denied', key) for command in commands])
        self.assertEqual(len({event['session_id'] for event in events}), 1)
        self.assertEqual(len({event['request_id'] for event in events}), len(commands) + 2)

    def test_denial_survives_unavailable_history_and_closed_session(self):
        session = bridge.Session(self.root, actor='mcp')
        self.addCleanup(session.close)
        session.call('inbox', {})
        action = dict(id='a' * 32, command='approve')
        with patch.object(activity_store, 'append', side_effect=OSError('PrivateMarker')) as append, \
                patch.object(session.studio, 'request') as request:
            with self.assertRaisesRegex(ValueError, 'Human decisions'):
                session.call('action', action)
            session.close()
            with self.assertRaisesRegex(ValueError, 'session closed'):
                session.call('action', action)
            append.assert_called_once()
            request.assert_not_called()

    def test_stale_checkpoint_is_denied_without_changing_run(self):
        key = 'b' * 32
        start = dict(graph=self.cycle, grants=[], occurrence=key, inputs={'source': 'PrivateInputMarker'})
        reply, = self.exchange(('start', start))
        self.assertEqual(self.success(reply), dict(id=key, created=True))
        before, rejected, after = self.exchange(
            ('read', dict(id=key)),
            ('action', dict(id=key, command='continue', expected=99999, note='PrivateNoteMarker')),
            ('read', dict(id=key)))
        self.assertTrue(rejected['result']['isError'])
        self.assertIn('checkpoint', rejected['result']['content'][0]['text'].lower())
        self.assertEqual(self.success(before), self.success(after))
        events = self.history()
        denied, = [event for event in events if event['operation'] == 'action']
        self.assertEqual((denied['status'], denied['command'], denied['run_id']), ('denied', 'continue', key))
        accepted, = [e for e in events if e['operation'] == 'start' and e['status'] == 'succeeded']
        self.assertEqual((accepted['run_id'], accepted['pin']), (key, graph.digest(self.cycle)))

    def test_failures_have_one_terminal_event_and_session_recovers(self):
        request = bridge.app.Studio.request

        def fail_save(studio, operation, data):
            if operation == 'save':
                raise RuntimeError('PrivateErrorMarker')
            return request(studio, operation, data)

        with patch.object(bridge.app.Studio, 'request', fail_save):
            missing, error, recovered = self.exchange(
                ('graph-read', dict(pin='f' * 64)), ('save', dict(graph=self.cycle)),
                ('graph-list', {}))
        self.assertTrue(missing['result']['isError'])
        self.assertEqual(error['error']['code'], -32603)
        self.assertNotIn('PrivateErrorMarker', json.dumps(error))
        self.assertFalse(any(item['origin'] == 'saved' for item in self.success(recovered)['items']))
        events = self.history()
        self.assertEqual(len(events), 6)
        self.assertEqual(len({event['session_id'] for event in events}), 1)
        self.assertEqual(len({event['request_id'] for event in events}), 3)
        for index, (op, outcome) in enumerate([('graph-read', 'failed'), ('save', 'failed'),
                                                ('graph-list', 'succeeded')]):
            start, end = events[index * 2:index * 2 + 2]
            self.assertEqual(start['request_id'], end['request_id'])
            self.assertEqual((start['operation'], start['status']), (op, 'started'))
            self.assertEqual((end['operation'], end['status']), (op, outcome))


if __name__ == '__main__':
    unittest.main()
