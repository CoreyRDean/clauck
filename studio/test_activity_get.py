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
