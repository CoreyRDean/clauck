"""Cancel while a reference reply waits for the pipe to accept bytes."""
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import codex_adapter as adapter
from ref_tools import Reader


class CancelSend(unittest.TestCase):
    def setUp(self):
        self.cancelled = False
        reader = Reader({"S1/note.txt": b"synthetic excerpt"})
        self.server = adapter._Server(float("inf"), lambda: self.cancelled, reader=reader)
        self.pipe = io.BytesIO()
        self.server.proc = SimpleNamespace(stdin=self.pipe)
        request = dict(tool="read_source", arguments={"id": "S1/note.txt"})
        self.server.references.item("item/started", dict(id="call", status="inProgress", **request))
        self.reply = self.server.references.respond(dict(id=3, params=dict(callId="call", **request)))

    def cancel_on_ready(self, inputs, outputs, errors, timeout):
        self.cancelled = True
        return [], outputs, []

    def test_cancel_during_wait_withholds_reference_reply(self):
        with patch.object(adapter.select, "select", self.cancel_on_ready):
            with self.assertRaisesRegex(adapter.AdapterError, "cancelled"):
                self.server.send(self.reply)
        self.assertEqual(self.pipe.getvalue(), b"")

    def test_cancel_before_first_turn_write(self):
        self.server.checked = adapter.time.monotonic()
        with patch.object(adapter.select, "select", self.cancel_on_ready):
            with self.assertRaisesRegex(adapter.AdapterError, "cancelled"):
                self.server.send({"method": "turn/start"})
        self.assertFalse(self.server.attempted)
        self.assertEqual(self.pipe.getvalue(), b"")

    def test_new_attempt_can_send(self):
        with patch.object(adapter.select, "select", return_value=([], [self.pipe], [])):
            self.server.send(self.reply)
        self.assertEqual(json.loads(self.pipe.getvalue()), self.reply)
        self.assertIn(b"synthetic excerpt", self.pipe.getvalue())

    def test_timeout_during_wait(self):
        self.server.deadline = 10
        with patch.object(adapter.time, "monotonic", side_effect=[9, 10]), \
                patch.object(adapter.select, "select", return_value=([], [self.pipe], [])):
            with self.assertRaisesRegex(adapter.AdapterError, "timeout"):
                self.server.send(self.reply)
        self.assertEqual(self.pipe.getvalue(), b"")

    def test_cancel_during_second_wait_stops_partial_response(self):
        class ShortWriter(io.BytesIO):
            def write(self, data):
                return super().write(data[:2])

        pipe = self.server.proc.stdin = ShortWriter()

        def ready(inputs, outputs, errors, timeout):
            if pipe.tell():
                self.cancelled = True
            return [], outputs, []

        with patch.object(adapter.select, "select", ready):
            with self.assertRaisesRegex(adapter.AdapterError, "cancelled"):
                self.server.send(self.reply)
        self.assertEqual(len(pipe.getvalue()), 2)
