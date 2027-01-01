"""Check local read-only activity access with in-memory HTTP requests."""
from io import BytesIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import activity_meta
import activity_store
import app
import graph


class WindowRequests(unittest.TestCase):
    def send(self, body, size, error=None):
        conn, studio = Mock(), Mock()
        self.conn, self.studio = conn, studio
        server = SimpleNamespace(studio=studio, session='synthetic', server_port=1234)
        studio.request.return_value = {'ack': True}
        headers = ('POST /api/validate HTTP/1.0\r\nHost: 127.0.0.1:1234\r\n'
                   'X-Studio-Session: synthetic\r\nOrigin: http://127.0.0.1:1234\r\n'
                   'X-Clauck: 1\r\nContent-Type: application/json\r\n'
                   f'Content-Length: {size}\r\n\r\n')
        conn.makefile.return_value = BytesIO(headers.encode() + body)
        if error:
            conn.sendall.side_effect = error
        app.Handler(conn, ('127.0.0.1', 1), server)

    def test_closed_window_before_complete_message_does_not_dispatch(self):
        self.send(b'{}', 3)
        self.studio.request.assert_not_called()
        self.assertIn(b'400', self.conn.sendall.call_args_list[0].args[0])
        self.send(b'', 2, BrokenPipeError())
        self.studio.request.assert_not_called()

    def test_closed_window_after_message_does_not_repeat_dispatch(self):
        for error in ([None, BrokenPipeError()], ConnectionResetError(), ConnectionAbortedError()):
            self.send(b'{}', 2, error)
            self.studio.request.assert_called_once_with('validate', {})

    def test_distinct_write_error_is_visible(self):
        with self.assertRaisesRegex(OSError, 'other write failure'):
            self.send(b'{}', 2, OSError('other write failure'))
        self.studio.request.assert_called_once_with('validate', {})


class ActivityGet(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def get(self, status=200, session='synthetic', site='same-origin'):
        headers = ('GET /api/activity HTTP/1.0\r\nHost: 127.0.0.1:1234\r\n'
                   f'X-Studio-Session: {session}\r\nSec-Fetch-Site: {site}\r\n\r\n')
        connection = Mock()
        connection.makefile.return_value = BytesIO(headers.encode())
        studio = object.__new__(app.Studio)
        studio.home = self.root
        server = SimpleNamespace(studio=studio, session='synthetic', server_port=1234)
        app.Handler(connection, ('127.0.0.1', 1), server)
        raw = b''.join(call.args[0] for call in connection.sendall.call_args_list)
        head, body = raw.split(b'\r\n\r\n', 1)
        self.assertEqual(int(head.split()[1]), status)
        self.assertIn(b'Cache-Control: no-store', head)
        return graph.loads(body)

    def test_rejected_requests_never_read_activity(self):
        with patch.object(activity_store, 'read_history', side_effect=AssertionError('Unexpected read')):
            self.get(403, session='wrong')
            self.get(403, site='cross-site')

    def test_history_reads_do_not_create_or_append_records(self):
        self.assertEqual(self.get()['events'], [])
        self.assertEqual(list(self.root.iterdir()), [])
        done = activity_meta.build('graph-list', 'succeeded', '1' * 32, '2' * 32)
        self.assertTrue(activity_store.append(self.root, done))
        with patch.object(activity_store, 'append', side_effect=AssertionError('Unexpected append')):
            self.assertEqual(self.get()['events'], [done])
            self.assertEqual(self.get()['events'], [done])
        self.assertEqual(activity_store.recent(self.root), [done])
