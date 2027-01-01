"""Hermetic protocol tests. The graph and adapter are synthetic."""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def compute(node, values):
    op = node["config"]["op"]
    if op == "collect":
        return values
    if op == "join":
        return node["config"]["arg"].join(values.values())
    if op == "fail":
        raise ValueError("synthetic failure")
    return next(iter(values.values()))


with patch.object(sys, "path", [str(Path(__file__).resolve().parent)] + sys.path):
    from graph import input_nodes, require_input, check_aggregate, encode, LIMIT, SCHEMA_LIMIT


stub = SimpleNamespace(input_nodes=input_nodes, require_input=require_input, digest=digest,
                       check_aggregate=check_aggregate, encode=encode, LIMIT=LIMIT, SCHEMA_LIMIT=SCHEMA_LIMIT,
                       validate=lambda g, *, check_fields=False: g, effects=lambda g: [], compute=compute)
module = importlib.util.spec_from_file_location("studio_test_engine", Path(__file__).with_name("engine.py"))
engine = importlib.util.module_from_spec(module)
with patch.dict(sys.modules, graph=stub), patch.object(sys, "path", [str(Path(__file__).resolve().parent)] + sys.path):
    module.loader.exec_module(engine)


def node(name, kind="input", out="text", **config):
    return dict(id=name, kind=kind, label=name, x=0, y=0, out=out, config=config)


def agent(name="draft"):
    return node(name, "agent", "object", prompt="Write " + name, fields=["text"])


def gate(name="gate", **config):
    return node(name, "human", "object", prompt="Accept?", **config)


def graph(nodes, links=(), packages=()):
    types = {n["id"]: n["out"] for n in nodes}
    edges = [{"from": a, "to": b, "type": types[a], "port": a,
              "when": when[0] if when else "always"} for a, b, *when in links]
    return dict(format=1, name="Example", version="1.0.0", nodes=nodes, edges=edges,
                packages={digest(child): child for child in packages})


def wrap(child):
    return graph([node("start"), node("sub", "cycle", "object", pin=digest(child))],
                 [("start", "sub")], [child])


def review_graph():
    return graph([node("in"), agent(), agent("other"),
                  node("audit", "review", "object", criteria=["precise", "clear"], target="draft"),
                  gate("publish"), gate("preview", target="draft")],
                 [("in", "draft"), ("in", "other"), ("draft", "audit"),
                  ("audit", "publish"), ("draft", "preview")])


def verdict(ok=True, quote="sample", feedback="specific comment"):
    return {"pass": ok, "evidence": quote, "feedback": feedback}


class EngineTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.calls = []
        self.engine = engine.Engine(self.root, self.invoke)

    def invoke(self, prompt, schema, cancel):
        self.calls.append((prompt, schema))
        if "pass" in schema["properties"]:
            return verdict(), {"cost": 1}
        return {"text": "sample"}, {"cost": 2}

    def create(self, g=None):
        return self.engine.create(g or review_graph(), {"in": "test"}, ["inference"])

    def test_grants_inputs_and_paths(self):
        for grants in ([], ["command"], ["inference", "unknown"]):
            with self.assertRaises(ValueError):
                self.engine.create(review_graph(), {"in": "hi"}, grants)
        for inputs in ({}, {"in": False}, {"in": "hi", "bad": 1}):
            with self.assertRaises(ValueError):
                self.engine.create(review_graph(), inputs, ["inference"])
        with self.assertRaises(ValueError):
            self.engine.read("../wrong")
        self.assertEqual([], list(self.root.iterdir()))

    def test_isolated_reviews_and_scoped_revision(self):
        rid = self.create()
        run = self.engine.advance(rid)
        states = run["states"]
        self.assertEqual("waiting", run["status"])
        reviews = states["audit"]["reviews"]
        self.assertEqual(["precise", "clear"], [r["criterion"] for r in reviews])
        for r in reviews:
            self.assertEqual(states["draft"]["version"], r["version"])
        prompts = [p for p, s in self.calls if "pass" in s["properties"]]
        self.assertEqual(2, len(prompts))
        self.assertNotIn("specific comment", prompts[1])
        self.assertNotIn("precise", prompts[1])
        self.assertNotIn("clear", prompts[0])
        self.assertNotIn("Write draft", prompts[0])
        self.engine.action(rid, "revise", "preview", states["preview"]["token"], "fix style")
        updated = self.engine.advance(rid)["states"]
        self.assertEqual(states["other"], updated["other"])
        self.assertNotEqual(states["draft"]["version"], updated["draft"]["version"])
        self.assertEqual(updated["draft"]["version"], updated["audit"]["target_version"])
        self.assertIn("fix style", self.calls[4][0])
        for key in ("publish", "preview"):
            with self.assertRaises(ValueError):
                self.engine.action(rid, "approve", key, states[key]["token"])
            self.engine.action(rid, "approve", key, updated[key]["token"])
        self.assertEqual("completed", self.engine.advance(rid)["status"])

    def test_denial_feedback_and_limit(self):
        def deny(prompt, schema, cancel):
            if "precise" in prompt and "pass" in schema["properties"]:
                return verdict(False, feedback="missing title"), {}
            return self.invoke(prompt, schema, cancel)
        self.engine.invoke = deny
        rid = self.create()
        for i in range(engine.MAX_REVISIONS + 1):
            run = self.engine.advance(rid)
            self.assertEqual("failed", run["status"])
            state = run["states"]["audit"]
            self.assertEqual(2, len(state["reviews"]))
            self.assertNotIn("output", state)
            with self.assertRaises(ValueError):
                self.engine.action(rid, "retry", "audit")
            if i == engine.MAX_REVISIONS:
                with self.assertRaises(ValueError):
                    self.engine.action(rid, "revise", "audit", state["token"])
            else:
                self.engine.action(rid, "revise", "audit", state["token"])
        self.assertTrue(any("missing title" in p for p, _ in self.calls))

    def test_invalid_review_retries_do_not_repeat_valid_assessments(self):
        answers = iter([verdict(quote="text"), verdict(quote=" "), verdict("true")])
        def invalid(prompt, schema, cancel):
            if '"criterion":"clear"' in prompt:
                return next(answers), {"cost": 3}
            return self.invoke(prompt, schema, cancel)
        self.engine.invoke = invalid
        rid = self.create()
        for i in range(3):
            state = self.engine.advance(rid)["states"]["audit"]
            self.assertEqual("uncertain", state["status"])
            self.assertEqual(1, len(state["reviews"]))
            self.assertNotIn("output", state)
            if i < 2:
                with self.assertRaises(ValueError):
                    self.engine.action(rid, "retry", "audit")
                self.engine.action(rid, "retry", "audit", state["token"], "Acknowledged invalid response")
        with self.assertRaises(ValueError):
            self.engine.action(rid, "retry", "audit")
        self.assertEqual(1, sum("precise" in p for p, _ in self.calls))
        errors = [e for e in self.engine.read(rid)["events"] if e["event"] == "error"]
        self.assertEqual([3, 3, 3], [e["provenance"]["cost"] for e in errors])

    def test_nested_gate_and_pin(self):
        child = graph([node("in"), agent(), gate(target="draft")],
                      [("in", "draft"), ("draft", "gate")])
        g = wrap(wrap(child))
        rid = self.engine.create(g, {"start": "test"}, ["inference"])
        key = "sub/sub/gate"
        state = self.engine.advance(rid)["states"][key]
        self.engine.action(rid, "revise", key, state["token"], "add detail")
        second = self.engine.advance(rid)["states"][key]
        self.assertIn("add detail", self.calls[-1][0])
        self.engine.action(rid, "approve", key, second["token"])
        run = self.engine.advance(rid)
        self.assertEqual("completed", run["status"])
        self.assertEqual({"text": "sample"}, run["states"]["sub"]["output"])
        child["name"] = "changed"
        with self.assertRaises(ValueError):
            self.engine.create(g, {"start": "test"}, ["inference"])

    def test_conditional_join_and_step(self):
        g = graph([node("join", "script", "object", op="collect", arg=""),
                   node("flag", out="boolean"), node("yes", "script", "boolean", op="identity"),
                   node("no", "script", "boolean", op="identity")],
                  [("flag", "yes", "true"), ("flag", "no", "false"),
                   ("yes", "join"), ("no", "join")])
        rid = self.engine.create(g, {"flag": False}, [])
        first = self.engine.advance(rid, step=True)
        self.assertEqual("paused", first["status"])
        self.assertEqual(first, self.engine.advance(rid))
        self.engine.action(rid, "resume")
        states = self.engine.advance(rid)["states"]
        self.assertEqual({"no": False}, states["join"]["output"])
        self.assertEqual("skipped", states["yes"]["status"])

    def test_parallel_dispatch_and_duplicate_advance(self):
        barrier = threading.Barrier(2, timeout=5)
        def overlap(*args, **kwargs):
            barrier.wait()
            return self.invoke(*args, **kwargs)
        self.engine.invoke = overlap
        rid = self.create(graph([node("in"), agent("one"), agent("two")],
                                [("in", "one"), ("in", "two")]))
        other = engine.Engine(self.root, overlap)
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(e.advance, rid) for e in (self.engine, other)]
            for f in futures:
                self.assertEqual("completed", f.result(timeout=10)["status"])
        self.assertEqual(2, len(self.calls))
        events = other.read(rid)["events"]
        self.assertEqual(list(range(1, len(events)+1)), [e["seq"] for e in events])

    def test_cancel_during_call(self):
        started, release = threading.Event(), threading.Event()
        def slow(prompt, schema, cancel):
            started.set()
            release.wait(5)
            self.calls.append(cancel())
            return {"text": "late"}, {}
        self.engine.invoke = slow
        rid = self.create(graph([node("in"), agent()], [("in", "draft")]))
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.engine.advance, rid)
            self.assertTrue(started.wait(5))
            self.assertEqual("running", self.engine.read(rid)["status"])
            self.engine.action(rid, "cancel")
            release.set()
            run = future.result()
        self.assertEqual([True], self.calls)
        self.assertEqual("cancelled", run["status"])
        self.assertNotIn("output", run["states"]["draft"])

    def test_interrupted_inference_requires_acknowledgement(self):
        rid = self.create(graph([node("in"), agent()], [("in", "draft")]))
        def crash(*args, **kwargs):
            raise SystemExit("interrupted")
        self.engine.invoke = crash
        with self.assertRaises(SystemExit):
            self.engine.advance(rid)
        restarted = engine.Engine(self.root, self.invoke)
        held = restarted.read(rid)
        self.assertEqual("uncertain", held["status"])
        self.assertEqual(held, restarted.advance(rid))
        token = held["states"]["draft"]["token"]
        for tok, note in [("", "I accept"), (token, "")]:
            with self.assertRaises(ValueError):
                restarted.action(rid, "retry", "draft", tok, note)
        self.assertEqual([], self.calls)
        restarted.action(rid, "retry", "draft", token, "I accept possible duplicate cost")
        self.assertEqual("completed", restarted.advance(rid)["status"])
        self.assertEqual(1, len(self.calls))

    def test_atomic_failure_preserves_previous_state(self):
        rid = self.create()
        before = self.engine.read(rid)
        with patch.object(os, "replace", side_effect=OSError("simulated write failure")):
            with self.assertRaises(OSError):
                self.engine.advance(rid)
        self.assertEqual(before, self.engine.read(rid))
        self.assertFalse(self.calls)

    def test_process_exit_mid_review(self):
        g = graph([node("in"), agent(), node("audit", "review", "object",
                   target="draft", criteria=["first", "second"])],
                  [("in", "draft"), ("draft", "audit")])
        rid = self.create(g)
        result = subprocess.run([sys.executable, "-ISB", __file__, "--crash",
                                 str(self.root), rid], env={"TMPDIR": str(self.root.absolute())},
                                timeout=10)
        self.assertEqual(23, result.returncode)
        run = self.engine.advance(rid)
        self.assertEqual("uncertain", run["status"])
        audit = run["states"]["audit"]
        self.assertEqual(1, len(audit["reviews"]))
        self.engine.action(rid, "pause")
        self.engine.action(rid, "resume")
        self.assertEqual("uncertain", self.engine.advance(rid)["status"])
        self.assertFalse(self.calls)
        self.engine.action(rid, "retry", "audit", audit["token"], "accept duplicate cost")
        self.assertEqual("completed", self.engine.advance(rid)["status"])
        self.assertEqual(1, len(self.calls))
        self.assertIn("second", self.calls[0][0])

    def test_modified_candidate_fails_closed(self):
        rid = self.create()
        token = self.engine.advance(rid)["states"]["preview"]["token"]
        path = self.root / (rid + ".json")
        run = json.loads(path.read_text())
        run["states"]["preview"]["candidate"]["text"] = "changed"
        path.write_text(json.dumps(run))
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.engine.action(rid, "approve", "preview", token)

    def test_reject_is_terminal(self):
        rid = self.create()
        state = self.engine.advance(rid)["states"]["preview"]
        self.engine.action(rid, "reject", "preview", state["token"])
        self.assertEqual("rejected", self.engine.advance(rid)["status"])
        with self.assertRaises(ValueError):
            self.engine.action(rid, "resume")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--crash"]:
        def stop_in_second_review(prompt, schema, cancel):
            if "second" in prompt:
                os._exit(23)
            return (verdict() if "pass" in schema["properties"] else {"text": "sample"}), {}
        engine.Engine(sys.argv[2], stop_in_second_review).advance(sys.argv[3])
        sys.exit(1)
    unittest.main()
