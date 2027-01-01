"""Offline app-server frames. No login or provider access."""
import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch

import codex_adapter as adapter
import provider
import ref_tools
import test_codex_adapter as fixture


class Reader:
    tools = [dict(type="function", name=name, description="Test", inputSchema={"type": "object"})
             for name in ("list_sources", "search_sources", "read_source")]

    def __init__(self, payload='{"text":"synthetic evidence"}'):
        self.calls = []
        self.payload = payload

    def call(self, name, arguments):
        self.calls.append((name, arguments))
        if self.payload is None:
            raise ValueError("synthetic evidence")
        return self.payload


# Reuse the existing isolated Python child for the handshake and all account probes.
_CALL = '''
for i in range(13 if mode == "limit_calls" else 2):
    args = {"query":"synthetic query"}
    if mode == "exact":
        args = dict(id="S1/notes", start=2 if not i else 6, limit=4)
    key = "id" + str(i)
    item = dict(id=key, type="dynamicToolCall", status="inProgress",
                arguments=args, tool="search_sources")
    params = dict(threadId="t", turnId="u", callId=key,
                  tool="search_sources", arguments=args)
    if mode == "exact":
        params.update(tool="read_source")
        item.update(tool="read_source")
    if mode=="foreign_turn": params.update(turnId="other")
    if mode=="foreign_thread": params.update(threadId="other")
    if mode=="namespace": params.update(namespace="shell")
    if mode=="unknown_tool": params.update(tool="shell")
    if mode=="replay" and i: params.update(callId="id0")
    if mode=="shell": item.update(type="commandExecution")
    if mode=="mcp": item.update(type="mcpToolCall")
    if mode=="after_answer":
        notify("item/completed",threadId="t",turnId="u",
               item=dict(type="agentMessage",phase="final_answer",text=raw))
    if mode=="bad_event": item.update(arguments={"query":"other"})
    if mode != "orphan" and (mode != "replay" or not i):
        notify("item/started", threadId="t", turnId="u", item=item)
    rpc_id = 22 if mode=="duplicate_rpc" else 22+i
    send(id=rpc_id, method="item/tool/call", params=params)
    reply_frame = json.loads(sys.stdin.readline())
    assert reply_frame["id"] == rpc_id
    result = reply_frame["result"]
    assert result["success"] is (mode!="reader_error")
    expected = {"error":"Invalid request"} if mode=="reader_error" else {"text":"synthetic evidence"}
    if mode == "exact":
        expected = dict(id="S1/notes", start=6 if i else 2, end=7 if i else 6,
                        text="!" if i else "🌱", total=7)
    text = json.dumps(expected, ensure_ascii=False, separators=(",",":"))
    assert result["contentItems"] == [dict(type="inputText", text=text)]
    if mode not in ("orphan","missing_event"):
        item.update(status="completed" if result["success"] else "failed",success=result["success"])
        notify("item/completed", threadId="t", turnId="u", item=item)
'''


class ReferenceAdapter(unittest.TestCase):
    def setUp(self):
        self.offline = fixture.Offline()
        self.addCleanup(self.offline.doCleanups)
        self.offline.setUp()
        self.addCleanup(self.offline.tearDown)
        self.reader = Reader()

    def run_call(self, mode="ok", route=adapter.invoke, cancel=None):
        self.offline.mode = mode
        child = fixture._CHILD.replace('not p["dynamicTools"]',
            'p["dynamicTools"] == ' + repr(self.reader.tools))
        child = child.replace('if mode == "hang":', _CALL + '\nif mode == "hang":')
        with patch.object(fixture, "_CHILD", child):
            return route(fixture.PROMPT, fixture.SCHEMA, cancel, reader=self.reader)

    def held(self, mode, code, calls=0, attempted=True, cancel=None):
        with self.assertRaises(adapter.AdapterError) as error:
            self.run_call(mode, cancel=cancel)
        self.assertEqual(str(error.exception), code)
        self.assertIs(error.exception.attempted, attempted)
        self.assertEqual(len(self.reader.calls), calls)

    def test_isolated_turn_and_default(self):
        with tempfile.TemporaryDirectory() as root:
            for route, mode in ((adapter.invoke, "ok"), (provider.Selected(root, None), "ok"),
                                (adapter.GuardedTrial(), "trial_clean")):
                self.reader = Reader()
                output, meta = self.run_call(mode, route)
                self.assertEqual(output, fixture.ANSWER)
                self.assertIs(meta["tools"], True)
                self.assertNotIn("synthetic", json.dumps(meta))
                self.assertEqual(self.reader.calls, [("search_sources", {"query":"synthetic query"})]*2)
            self.offline.mode = "ok"
            self.assertIs(adapter.invoke(fixture.PROMPT, fixture.SCHEMA)[1]["tools"], False)

    def test_reject_foreign_or_out_of_order_calls(self):
        for mode, count in (("foreign_turn", 0), ("foreign_thread", 0), ("unknown_tool", 0),
                            ("namespace", 0), ("bad_event", 0), ("duplicate_rpc", 1),
                            ("replay", 1), ("missing_event", 2), ("shell", 0), ("mcp", 0),
                            ("after_answer", 0)):
            with self.subTest(mode=mode):
                self.reader = Reader()
                self.held(mode, "tool", count)

    def test_call_without_either_notification(self):
        self.held("orphan", "tool")

    def test_exact_read(self):
        self.reader = ref_tools.Reader({"S1/notes": "é🌱!".encode()})
        self.assertEqual(self.run_call("exact")[0], fixture.ANSWER)
        expected = dict(id="S1/notes", start=2, end=6,
                        sha256=hashlib.sha256("🌱".encode()).hexdigest())
        tail = dict(id="S1/notes", start=6, end=7, sha256=hashlib.sha256(b"!").hexdigest())
        self.assertEqual([r["results"] for r in self.reader.evidence], [[expected], [tail]])

    def test_bounds_and_cancellation(self):
        self.held("limit_calls", "reference_limit", 12)
        self.reader = Reader(None)
        self.held("ok", "reference_limit", 1)
        self.reader = Reader(json.dumps({"text":"x"*32769}))
        self.held("ok", "reference_limit", 1)
        self.reader = Reader()
        self.held("ok", "cancelled", 1, cancel=lambda: bool(self.reader.calls))

    def test_safe_reader_error(self):
        self.reader = Reader('{"error":"Invalid request"}')
        self.assertEqual(self.run_call("reader_error")[0], fixture.ANSWER)

    def test_existing_account_and_isolation_checks(self):
        self.held("drift", "account", attempted=False)
        self.held("network", "isolation", attempted=False)
        self.held("changed", "allowance", attempted=False)
        self.reader.tools = [dict(Reader.tools[0], name="shell")]
        self.held("ok", "tool", attempted=False)
