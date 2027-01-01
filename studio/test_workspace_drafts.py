"""Exercise draft recovery through Studio and its local clients. No sockets or accounts."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app
import bridge
import drafts
import examples
import graph


class WorkspaceDraftTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.source = examples.cycle('Café', [examples.node('data', 'Title', 'input', 0)], [])
        self.window = self.open_window()

    def open_window(self):
        studio = app.Studio(self.home, invoke=Mock(side_effect=AssertionError('Unexpected inference')))
        self.addCleanup(studio.stop)
        return studio

    def post(self, op, data, status=200, session='local'):
        # Feed a complete request to the real handler without a listening server.
        body = graph.encode(data)
        headers = (f'POST /api/{op} HTTP/1.0\r\nHost: 127.0.0.1:1234\r\n'
                   f'Origin: http://127.0.0.1:1234\r\nX-Studio-Session: {session}\r\n'
                   f'X-Clauck: 1\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n')
        connection = Mock()
        connection.makefile.return_value = BytesIO(headers.encode() + body)
        server = SimpleNamespace(studio=self.window, session='local', server_port=1234)
        app.Handler(connection, ('127.0.0.1', 1), server)
        raw = b''.join(call.args[0] for call in connection.sendall.call_args_list)
        head, result = raw.split(b'\r\n\r\n', 1)
        self.assertEqual(int(head.split()[1]), status)
        self.assertIn(b'Cache-Control: no-store', head)
        return graph.loads(result)

    def test_window_cli_and_private_draft_boundary(self):
        request = dict(pin='', version='', graph=dict(self.source, nodes=[]), intent='  藍\r\n🐈 ')
        self.post('draft-save', request, 403, session='wrong')
        self.post('draft-save', dict(request, grants=[]), 400)
        self.assertEqual(self.post('draft-list', {})['items'], [])
        saved = self.post('draft-save', request)
        self.assertEqual(saved['intent'], request['intent'])
        self.assertEqual(saved['graph'], request['graph'])
        self.assertEqual(self.post('draft-load', dict(pin='')), saved)
        self.post('draft-save', request, 400)
        cli = bridge.Session(self.home, actor='cli')
        mcp = bridge.Session(self.home, actor='mcp')
        self.addCleanup(cli.close)
        self.addCleanup(mcp.close)
        self.assertEqual(cli.call('draft-load', dict(pin='')), saved)
        delete = dict(pin='', version=saved['version'])
        with patch.object(bridge, '_confirm', side_effect=ValueError('Declined')) as confirm:
            with self.assertRaisesRegex(ValueError, 'Declined'):
                cli.call('draft-delete', delete)
            confirm.assert_called_once_with('draft-delete', delete)
        exposed = {item['name'] for item in mcp.capabilities()}
        for op, args in [('draft-list', {}), ('draft-load', dict(pin='')),
                         ('draft-save', dict(request, **delete)), ('draft-delete', delete)]:
            self.assertNotIn(op, exposed)
            with self.assertRaises(ValueError):
                mcp.call(op, args)
        self.assertEqual(self.post('draft-load', dict(pin='')), saved)
        removed = self.post('draft-delete', delete)
        self.assertIsNone(removed['graph'])
        self.assertEqual(removed['intent'], '')
        self.assertEqual(cli.call('draft-load', dict(pin='')), removed)
        self.assertFalse(list(self.window.library.iterdir()))

    def test_same_name_revisions_reopen_by_pin_and_delete_independently(self):
        first = self.window.request('save', dict(graph=self.source))['digest']
        edited = dict(self.source, name='Same label')
        draft = self.window.request('draft-save', dict(pin=first, version='', graph=edited, intent='a'))
        successor = dict(self.source, version='1.0.1')
        second = self.window.request('version-save', dict(previous=self.source, graph=successor))['digest']
        other = self.window.request('draft-save', dict(pin=second, version='', graph=edited, intent='b'))
        reopen = self.open_window().request
        items = reopen('draft-list', {})['items']
        self.assertEqual(len(items), 2)
        self.assertEqual({item['name'] for item in items}, {'Same label'})
        self.assertEqual({item['pin'] for item in items}, {first, second})
        for item in items:
            self.assertFalse({'intent', 'graph'} & item.keys())
            self.assertFalse(item['stale'])
        self.assertEqual(reopen('draft-load', dict(pin=first)), draft)
        with self.assertRaises(drafts.Conflict):
            reopen('draft-delete', dict(pin=second, version=draft['version']))
        reopen('draft-delete', dict(pin=first, version=draft['version']))
        self.assertEqual(reopen('draft-load', dict(pin=second)), other)
        self.assertEqual([item['pin'] for item in reopen('draft-list', {})['items']], [second])
        for pin, source in [(first, self.source), (second, successor)]:
            self.assertEqual(reopen('graph-read', dict(pin=pin))['graph'], source)

    def test_missing_branch_can_be_copied_without_overwriting_other_slots(self):
        request = self.window.request
        pin = request('save', dict(graph=self.source))['digest']
        keep = request('draft-save', dict(pin='', version='', graph=self.source, intent='unrelated'))
        edit = dict(self.source, name='Edited')
        slot = request('draft-save', dict(pin=pin, version='', graph=edit, intent='recover'))
        (self.window.library / (pin + '.json')).unlink()
        request('save', dict(graph=dict(self.source, version='2.0.0')))
        reopen = self.open_window().request
        recovered = reopen('draft-load', dict(pin=pin))
        self.assertEqual(recovered, dict(slot, stale=True))
        with self.assertRaises(drafts.Conflict):
            reopen('draft-save', dict(pin=pin, version=slot['version'], graph=edit, intent='late'))
        copy = dict(graph=recovered['graph'], name='CAFE\u0301', version='1.0.0')
        with self.assertRaisesRegex(ValueError, 'already in use'):
            reopen('copy-graph', copy)
        fork = reopen('copy-graph', dict(copy, name='Recovered'))
        self.assertEqual(reopen('graph-read', dict(pin=fork['digest']))['graph'], dict(edit, name='Recovered'))
        self.assertEqual(reopen('draft-load', dict(pin=pin)), recovered)
        reopen('draft-delete', dict(pin=pin, version=slot['version']))
        self.assertEqual(reopen('draft-load', dict(pin='')), keep)
        self.assertFalse((self.window.library / (pin + '.json')).exists())

    def test_two_windows_race_delete_against_save_and_reject_delayed_writes(self):
        request = self.window.request
        other = self.open_window().request
        original = dict(pin='', version='', graph=self.source, intent='first')
        saved = request('draft-save', original)
        delete = dict(pin='', version=saved['version'])
        update = dict(delete, graph=self.source, intent='next')
        barrier = threading.Barrier(2)

        def apply(window, op, args):
            barrier.wait(timeout=5)
            try:
                return window(op, args)
            except drafts.Conflict:
                return None

        with ThreadPoolExecutor(2) as pool:
            changes = [pool.submit(apply, request, 'draft-delete', delete),
                       pool.submit(apply, other, 'draft-save', update)]
            results = [future.result() for future in changes]
        latest = request('draft-load', dict(pin=''))
        self.assertEqual([result for result in results if result], [latest])
        if latest['graph'] is not None:
            latest = request('draft-delete', dict(pin='', version=latest['version']))
        for delayed in (original, update):
            with self.assertRaises(drafts.Conflict):
                other('draft-save', delayed)
        restored = other('draft-save', dict(original, version=latest['version']))
        self.assertNotEqual(restored['version'], saved['version'])
        with self.assertRaises(drafts.Conflict):
            request('draft-delete', delete)
        self.assertEqual(request('draft-load', dict(pin='')), restored)


if __name__ == '__main__':
    unittest.main()
