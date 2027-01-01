"""In-memory JSON-RPC regression for three required text fields."""
import io
import json
import time
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

import codex_adapter as adapter
import engine


FIELDS = ["bullet1", "bullet2", "bullet3"]
SCHEMA = dict(type="object", required=FIELDS, additionalProperties=False,
              properties={name: {"type": "string"} for name in FIELDS})
ANSWER = dict(zip(FIELDS, ["One", "Two", "Three"]))


def request(explicit=False):
    config = dict(prompt="Write three points.", fields=FIELDS)
    if explicit:
        config["contract"] = dict(version=1, schema=SCHEMA)
    return engine._request(dict(kind="agent", config=config), {}, {})


class BriefProtocol(unittest.TestCase):
    def exchange(self, *, explicit=False, thread_error=None, turn_error=None, answer=ANSWER):
        frames = [dict(id=1, result=dict(userAgent="synthetic/" + adapter._VERSION))]
        frames.append(thread_error or dict(id=2, result=dict(
            thread=dict(id="t", ephemeral=True), modelProvider="openai", model=adapter._MODEL,
            serviceTier=None, approvalPolicy="never", cwd="/fixture", isolatedDynamicTools=True,
            sandbox=dict(type="readOnly", networkAccess=False))))
        if not thread_error:
            frames.append(dict(id=3, result=dict(turn=dict(id="u", status="inProgress"))))
            if turn_error:
                frames.append(turn_error)
            else:
                frames.extend([
                    dict(method="item/completed", params=dict(threadId="t", turnId="u",
                         item=dict(type="agentMessage", text=json.dumps(answer)))),
                    dict(method="turn/completed", params=dict(threadId="t",
                         turn=dict(id="u", status="completed", error=None)))])
        proc = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(
            b"".join(json.dumps(frame).encode() + b"\n" for frame in frames)))

        def probe(server):
            server.used = 0
            setattr(server, "post_allowance" if server.attempted else "pre_allowance",
                    dict(ordinaryUsageAllowed=True, usedPercent=0))
            return "fixture", time.monotonic()

        audit = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(
            json.dumps(frames[0]).encode() + b"\n"))
        processes = iter([proc, audit])
        journal = Mock()
        trial = adapter.GuardedTrial()
        args = request(explicit)
        with patch.object(adapter, "_probe", probe), \
                patch.object(adapter, "_process", lambda: nullcontext((next(processes), "/fixture"))), \
                patch.object(adapter, "_admit", lambda trial, prompt, schema, reader: nullcontext(journal)), \
                patch.object(adapter, "__file__", __file__), \
                patch.object(adapter.select, "select", lambda r, w, e, timeout: (r, w, e)):
            try:
                result, _ = trial(*args)
            except adapter.AdapterError as exc:
                result = (exc.code, exc.attempted)
                sent = proc.stdin.getvalue()
                audit_sent = audit.stdin.getvalue()
                self.assertEqual([json.loads(line)["method"] for line in audit_sent.splitlines()],
                                 ["initialize", "initialized"] if exc.attempted else [])
                with self.assertRaises(adapter.AdapterError) as stopped:
                    trial(*args)
                self.assertEqual((stopped.exception.code, stopped.exception.attempted),
                                 ("trial_stopped", False))
                self.assertEqual(proc.stdin.getvalue(), sent)
                self.assertEqual(audit.stdin.getvalue(), audit_sent)
                journal.finish.assert_not_called()
        messages = [json.loads(line) for line in proc.stdin.getvalue().splitlines()]
        methods = [message["method"] for message in messages]
        self.assertEqual(methods, ["initialize", "initialized", "thread/start"] +
                         ([] if thread_error else ["turn/start"]))
        self.assertNotIn("outputSchema", messages[2]["params"])
        self.assertEqual(journal.begin.call_count, int(not thread_error))
        if not thread_error:
            self.assertEqual(messages[3]["params"]["outputSchema"], SCHEMA)
        return result

    def test_default_text_and_explicit_contract_use_same_closed_object(self):
        for explicit in (False, True):
            with self.subTest(explicit=explicit):
                self.assertEqual(self.exchange(explicit=explicit), ANSWER)
        for invalid in (["One", "Two", "Three"], {"bullet1": "One"},
                        dict(ANSWER, bullet2=2), dict(ANSWER, extra="Four")):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.exchange(answer=invalid), ("invalid_output", True))

    def test_error_notification_alone_does_not_locate_failure(self):
        event = dict(method="error", params=dict(error=dict(message="private fixture")))
        self.assertEqual(self.exchange(thread_error=event), ("service_error", False))
        self.assertEqual(self.exchange(turn_error=event), ("service_error", True))

    def test_thread_start_rpc_failure_precedes_schema(self):
        for code, expected in ((-32602, "service_request"), (-32603, "service_internal"),
                               (-32000, "rpc")):
            with self.subTest(code=code):
                frame = dict(id=2, error=dict(code=code, message="private fixture"))
                self.assertEqual(self.exchange(thread_error=frame), (expected, False))


if __name__ == "__main__":
    unittest.main()
