"""Offline contract tests. The only subprocess is isolated system Python."""

import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import codex_adapter as adapter
import codex_path


SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["steps", "ok"],
    "properties": {
        "ok": {"type": "boolean"},
        "steps": {"type": "array", "minItems": 1, "maxItems": 3,
                  "items": {"type": "integer", "minimum": 0, "maximum": 4}},
    },
}
PROMPT = "fictional input"
ANSWER = {"ok": True, "steps": [0, 4]}

# Abort on any unexpected request. A forbidden dispatch produces a different
# error from a local hold, even if the provider would have rejected the turn.
_CHILD = r'''
import json, os, sys, time

def send(**data):
    print(json.dumps(data), flush=True)

def notify(method, **params):
    send(method=method, params=params)

def request(method):
    global serial
    msg = json.loads(sys.stdin.readline())
    assert msg["method"] == method
    if method != "initialized":
        serial += 1
        assert msg["id"] == serial
    return msg["params"]

def reply(**result):
    send(id=serial, result=result)

serial = 0
assert "OPENAI_API_KEY" not in os.environ
assert "HTTP_PROXY" not in os.environ
assert "CODEX_API_KEY" not in os.environ
assert os.getcwd() != os.environ["CODEX_HOME"]
assert os.listdir(os.getcwd()) == []
assert request("initialize")["capabilities"]["experimentalApi"] is True
if mode == "silent":
    time.sleep(10)
if mode == "server_request":
    send(id=1, method="item/commandExecution/requestApproval", params={})
if mode == "duplicate":
    print('{"id":1,"id":1,"result":{}}', flush=True)
if mode == "oversize":
    print("x" * 1100000, flush=True)
if mode == "rpc":
    send(id=1, error={"message":"synthetic-sensitive-value"})
reply(userAgent="clauck_studio/" + ("0.179.0" if mode == "version" else "0.180.0"))
request("initialized")
plan = {"team":"team", "plus":"plus"}.get(mode, "pro")
for i in range(2):
    assert request("account/read") == {"refreshToken":False}
    reply(account=dict(type="apiKey" if mode=="api" else "chatgpt",
                       email="synthetic-sensitive-value", planType=plan))
    request("account/rateLimits/read")
    def window(minutes):
        return dict(usedPercent=55, resetsAt=int(time.time())+600,
                    windowDurationMins=minutes)
    rate = dict(planType=plan, limitId="codex", primary=window(300),
                spendControlReached=None, normalModelSlug=None, individualLimit=None,
                secondary=window(10080), rateLimitReachedType=None,
                credits=dict(hasCredits=False, unlimited=False, balance=None))
    if mode in ("weekly", "weekly_paid"):
        rate.update(primary=window(10080), secondary=None)
        if mode == "weekly_paid":
            rate.update(credits=dict(hasCredits=True, unlimited=False, balance="1.5"))
    if mode.startswith("trial_"):
        rate.update(primary=dict(window(10080), usedPercent=24), secondary=None,
                    credits=dict(hasCredits=True, unlimited=False, balance="1.5"))
    if mode.startswith("opt_"):
        rate.update(credits=dict(hasCredits=True, unlimited=False, balance="1.50"))
        rate["secondary"]["usedPercent"]=99 if mode=="opt_last" else 100
        if mode!="opt_last": rate["rateLimitReachedType"]="rate_limit_reached"
        if mode=="opt_spend": rate["spendControlReached"]=True
        if mode=="opt_unconfirmed": rate["secondary"]["usedPercent"]=98
        if mode=="opt_noflag": rate["rateLimitReachedType"]=None
    if mode == "zero_event": rate["credits"]["balance"]="0"
    if mode == "absent_policy": del rate["spendControlReached"]
    if mode == "limit": rate["limitId"] = "other"
    if mode == "plan": rate["planType"] = "plus"
    if mode == "paid": rate["credits"]["hasCredits"] = True
    if mode == "balance": rate["credits"]["balance"] = "1"
    if mode == "unlimited": rate["credits"]["unlimited"] = True
    if mode == "missing": rate["secondary"] = None
    if mode == "reached": rate["rateLimitReachedType"] = "rate_limit_reached"
    if mode == "spend": rate["spendControlReached"] = True
    if mode == "flag": rate["spendControlReached"] = 0
    if mode == "special": rate["normalModelSlug"] = "different"
    if mode == "unknown": rate["primary"]["usedPercent"] = False
    if mode == "expired": rate["secondary"]["resetsAt"] = 100
    if mode == "negative": rate["secondary"]["usedPercent"] = -1
    if mode == "duration": rate["primary"]["windowDurationMins"] = 15
    if mode == "audit_windows":
        rate["secondary"]["usedPercent"] = 73 if i else 61
    if mode == "reserve" or (mode == "changed" and i):
        rate["secondary"]["usedPercent"] = 100
    mapped = dict(rate)
    if mode == "inconsistent": mapped["limitId"] = "other"
    reply(rateLimits=rate, rateLimitsByLimitId={"codex":mapped},
          accountId=None if mode=="no_id" else "changed" if mode=="drift" and i else "demo",
          ordinaryUsageAllowed={"denied":False,"numeric":1,"opt_used":False,"opt_unknown":None,"opt_unconfirmed":False,"opt_noflag":False}.get(mode, True))
    if i == 0:
        p = request("thread/start")
        assert p["ephemeral"] and p["isolatedDynamicTools"] and not p["dynamicTools"]
        assert not p["allowProviderModelFallback"] and not p["useSearchMcp"]
        assert p["sandbox"] == "read-only" and p["approvalPolicy"] == "never"
        assert p["environments"] == [] and p["serviceTier"] is None
        assert p["cwd"] == os.getcwd()
        notify("thread/started", thread={"id":"t"})
        reply(thread=dict(id="t", ephemeral=mode!="persistent"),
              modelProvider="custom" if mode=="provider" else "openai",
              model="different" if mode=="model" else p["model"],
              serviceTier="fast" if mode=="fast" else None, cwd=p["cwd"],
              approvalPolicy="never", isolatedDynamicTools=mode!="tools",
              sandbox=dict(type="readOnly", networkAccess=mode=="network"))

if mode == "blocked":
    time.sleep(10)
p = request("turn/start")
assert p["threadId"] == "t" and p["outputSchema"] == schema
assert p["input"] == [{"type":"text","text":prompt}] and p["effort"]=="low"
if mode == "disconnect": sys.exit(0)
notify("turn/started", threadId="t", turn={"id":"u"})
notify("skills/changed")
reply(turn={"id":"u", "status":"inProgress"})
if mode == "hang": time.sleep(10)
if mode == "trial_disconnect": sys.exit(0)
if mode == "reroute": notify("model/rerouted")
if mode in ("service", "limited"):
    notify("error", threadId="t", turnId="u", willRetry=True, error=dict(
      message="synthetic-sensitive-value", codexErrorInfo="usageLimitExceeded" if mode=="limited" else "other"))
if mode == "approval": send(method="item/tool/call", id=15, params={})
if mode == "tool": notify("item/started", threadId="t", turnId="u",
                          item={"type":"commandExecution"})
if mode in ("zero_event", "plus", "trial_clean","opt_used"):
    notify("account/rateLimits/updated", rateLimits=rate)
if mode == "update":
    rate["primary"]["usedPercent"] = 100
    notify("account/rateLimits/updated", rateLimits=rate)
def answer(text, phase):
    notify("item/completed", threadId="x" if mode=="foreign" else "t",
           turnId="u", item=dict(type="agentMessage", phase=phase, text=text))
answer("ignore this", "commentary")
if mode != "empty": answer(raw, "final_answer")
if mode == "multiple": answer(raw, "final_answer")
notify("turn/completed", threadId="t",
       turn=dict(id="u",status="failed" if mode=="failed" else "completed"))
if True:
    assert request("account/read") == {"refreshToken":False}
    reply(account=dict(type="apiKey" if mode=="api" else "chatgpt",
                       email="synthetic-sensitive-value", planType=plan))
    request("account/rateLimits/read")
    def window(minutes):
        return dict(usedPercent=55, resetsAt=int(time.time())+600,
                    windowDurationMins=minutes)
    rate = dict(planType=plan, limitId="codex", primary=window(300),
                spendControlReached=None, normalModelSlug=None, individualLimit=None,
                secondary=window(10080), rateLimitReachedType=None,
                credits=dict(hasCredits=False, unlimited=False, balance=None))
    if mode in ("weekly", "weekly_paid"):
        rate.update(primary=window(10080), secondary=None)
        if mode == "weekly_paid":
            rate.update(credits=dict(hasCredits=True, unlimited=False, balance="1.5"))
    if mode.startswith("trial_"):
        rate.update(primary=dict(window(10080), usedPercent=24), secondary=None,
                    credits=dict(hasCredits=True, unlimited=False, balance="1.5"))
    if mode.startswith("opt_"):
        rate.update(credits=dict(hasCredits=True, unlimited=False, balance="1.50"))
        rate["secondary"]["usedPercent"]=99 if mode=="opt_last" else 100
        if mode!="opt_last": rate["rateLimitReachedType"]="rate_limit_reached"
        if mode=="opt_spend": rate["spendControlReached"]=True
        if mode=="opt_unconfirmed": rate["secondary"]["usedPercent"]=98
        if mode=="opt_noflag": rate["rateLimitReachedType"]=None
    if mode == "zero_event": rate["credits"]["balance"]="0"
    if mode == "absent_policy": del rate["spendControlReached"]
    if mode == "limit": rate["limitId"] = "other"
    if mode == "plan": rate["planType"] = "plus"
    if mode == "paid": rate["credits"]["hasCredits"] = True
    if mode == "balance": rate["credits"]["balance"] = "1"
    if mode == "unlimited": rate["credits"]["unlimited"] = True
    if mode == "missing": rate["secondary"] = None
    if mode == "reached": rate["rateLimitReachedType"] = "rate_limit_reached"
    if mode == "spend": rate["spendControlReached"] = True
    if mode == "flag": rate["spendControlReached"] = 0
    if mode == "special": rate["normalModelSlug"] = "different"
    if mode == "unknown": rate["primary"]["usedPercent"] = False
    if mode == "expired": rate["secondary"]["resetsAt"] = 100
    if mode == "negative": rate["secondary"]["usedPercent"] = -1
    if mode == "duration": rate["primary"]["windowDurationMins"] = 15
    if mode == "reserve" or (mode == "changed" and i):
        rate["secondary"]["usedPercent"] = 100
    if mode == "audit_windows": rate["secondary"]["usedPercent"] = 75
    if mode == "trial_boundary": rate["primary"]["usedPercent"] = 56
    if mode == "trial_spent": rate["credits"]["balance"]="1.4"
    if mode == "opt_used": rate["credits"]["balance"]="1.25"
    if mode == "opt_last": rate["secondary"]["usedPercent"]=100
    mapped = dict(rate)
    if mode == "inconsistent": mapped["limitId"] = "other"
    reply(rateLimits=rate, rateLimitsByLimitId={"codex":mapped},
          accountId=None if mode=="no_id" else "changed" if mode=="drift" and i else "demo",
          ordinaryUsageAllowed={"denied":False,"numeric":1,"opt_used":False,"opt_unknown":None,"opt_unconfirmed":False,"opt_noflag":False}.get(mode, True))
time.sleep(10)
'''


class Offline(unittest.TestCase):
    def setUp(self):
        self.mode = "ok"
        self.raw = json.dumps(ANSWER)
        self.prompt = PROMPT
        self.roots = []
        self.children = []
        directory = tempfile.TemporaryDirectory
        custody = directory()
        self.addCleanup(custody.cleanup)
        location = patch.object(adapter.trial_state, 'STORE', Path(custody.name)/'guard')
        location.start()
        self.addCleanup(location.stop)
        popen = self.real_popen = adapter.subprocess.Popen

        def local_directory(**kwargs):
            temp = directory(dir=os.getcwd())
            self.roots.append(temp.name)
            return temp

        def spawn(args, **kwargs):
            self.assertEqual(args[0], sys.executable)
            self.assertTrue(kwargs["start_new_session"])
            self.assertEqual(kwargs["stderr"], adapter.subprocess.DEVNULL)
            child = popen(args, **kwargs)
            self.children.append(child)
            return child

        def command():
            fixture = repr((self.mode, self.raw, self.prompt, SCHEMA))
            return [sys.executable, "-IB", "-c",
                    "mode, raw, prompt, schema = " + fixture + "\n" + _CHILD]

        self.original = adapter._command
        for mock in (patch.object(adapter, "__file__", __file__), patch.object(adapter, "_command", command),
                     patch.object(adapter, "_link_login", lambda home: None),
                     patch.object(adapter.tempfile, "TemporaryDirectory", local_directory),
                     patch.object(adapter.subprocess, "Popen", spawn)):
            mock.start()
            self.addCleanup(mock.stop)

    def tearDown(self):
        for child in self.children:
            self.assertIsNotNone(child.returncode)
            self.assertTrue(child.stdout.closed and child.stdin.closed)
        for root in self.roots:
            self.assertFalse(Path(root).exists())

    def held(self, mode, code, attempted=False, cancel=None):
        self.mode = mode
        with self.assertRaises(adapter.AdapterError) as caught:
            adapter.invoke(self.prompt, SCHEMA, cancel)
        self.assertEqual(caught.exception.code, code)
        self.assertIs(caught.exception.attempted, attempted)

    def test_discovery_holds_before_launch(self):
        for reason in ('cli_architecture', 'cli_untrusted', 'unavailable'):
            with patch.object(adapter, '_command', self.original), \
                    patch.object(codex_path, 'discover', side_effect=codex_path.Held(reason)), \
                    patch.object(adapter.subprocess, 'Popen') as spawn:
                result = adapter.status()
                spawn.assert_not_called()
                self.assertFalse(result['available'])
                self.assertEqual(result['reason'], reason)

    def test_command(self):
        binary = "/usr/local/Caskroom/codex/0.180.0/bin/codex"
        with patch("codex_path.discover", return_value=binary):
            args = self.original()
        self.assertEqual(binary, args[0])
        self.assertEqual(args[1:5], ["app-server", "--stdio", "--forced-login-method", "chatgpt"])
        for key in ("hooks", "shell_tool", "unified_exec", "apps", "code_mode"):
            self.assertEqual(args[args.index(key)-1], "--disable")
        self.assertIn("mcp_servers={}", args)
        self.assertNotIn(PROMPT, args)

    def test_success_and_no_reuse(self):
        with patch.dict(os.environ, OPENAI_API_KEY="fake", CODEX_API_KEY="fake", HTTP_PROXY="fake"):
            for mode in ("plus", "pro"):
                self.mode = mode
                meta = adapter.status()
                self.assertTrue(meta["available"], meta)
                self.assertEqual(meta["plan"], mode)
                output, receipt = adapter.invoke(PROMPT, SCHEMA)
                self.assertEqual(output, ANSWER)
                self.assertEqual(receipt["outcome"], "completed")
                self.assertEqual(receipt["speed"], "default")
                for field in ("synthetic-sensitive-value", "balance", PROMPT, "email"):
                    self.assertNotIn(field, json.dumps([meta, receipt]))
        self.assertEqual(len(set(self.roots)), 4)

    def test_included_allowance_audit_uses_last_preflight_and_postflight(self):
        self.mode = "audit_windows"
        self.assertNotIn("allowanceAudit", adapter.status())
        output, receipt = adapter.invoke(PROMPT, SCHEMA)
        self.assertEqual(output, ANSWER)
        self.assertEqual(receipt["allowanceAudit"], {
            "version": 1,
            "pre": {"ordinaryUsageAllowed": True, "usedPercent": 73},
            "post": {"ordinaryUsageAllowed": True, "usedPercent": 75},
        })
        self.assertEqual(receipt["allowanceUsedPercent"], 75)
        self.assertIsNot(receipt["allowanceAudit"]["pre"], receipt["allowanceAudit"]["post"])

    def test_json_integer_forms(self):
        for value in (1,1.0,1e0):
            self.assertTrue(adapter._matches(value,{'type':'integer'}))
        for value in (True,1.5):
            self.assertFalse(adapter._matches(value,{'type':'integer'}))

    def test_weekly(self):
        self.mode = "weekly"
        self.assertEqual(adapter.invoke(PROMPT, SCHEMA)[0], ANSWER)
        self.held("weekly_paid", "credit_risk")

    def test_trial_metadata_dispatch_and_irrevocable_drift(self):
        self.mode = "trial_clean"
        trial = adapter.GuardedTrial()
        before = trial.status()
        self.assertTrue(before["available"])
        self.assertEqual(before["reservePercent"], 75)
        output, receipt = trial(PROMPT, SCHEMA)
        self.assertEqual(output, ANSWER)
        self.assertTrue(receipt["guardedTrial"] and receipt["includedCheck"])
        self.assertEqual(receipt["reservePercent"], 75)
        self.mode = "trial_spent"
        with self.assertRaises(adapter.AdapterError) as problem:
            trial(PROMPT, SCHEMA)
        self.assertTrue(problem.exception.attempted)
        self.assertEqual(problem.exception.code, "balance_changed")
        self.assertEqual(trial.status()["reason"], "trial_stopped")
        self.assertEqual(trial.status()["reservePercent"], 75)
        with adapter.trial_state.locked() as journal:
            journal.acknowledge(journal.pending())
        self.mode = "no_id"
        first = adapter.GuardedTrial().status()
        self.assertEqual(first["reason"], "account")
        self.assertTrue(first["guardedTrial"])
        self.assertEqual(first["reservePercent"], 75)

    def test_selected_route_probes_before_and_after_send(self):
        import provider
        for mode in ('weekly_paid', 'weekly', 'plus', 'zero_event', 'trial_clean'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder:
                self.mode = mode
                chosen = provider.remember(folder)
                self.assertEqual(chosen.reserve, 0)
                reopened = provider.Selected(folder, provider.read(folder))
                self.assertEqual(reopened(PROMPT, SCHEMA)[0], ANSWER)
                self.assertFalse(reopened.stopped)
                if mode == 'trial_clean':
                    self.mode = 'trial_spent'
                    with self.assertRaisesRegex(adapter.AdapterError, 'balance_changed') as problem:
                        reopened(PROMPT, SCHEMA)
                    self.assertTrue(problem.exception.attempted)
                    with adapter.trial_state.locked() as ledger:
                        self.assertIsNotNone(ledger.pending())

    def test_last_percent_and_adjustable_reserve_on_second_window(self):
        import provider
        self.mode = "opt_last"
        with tempfile.TemporaryDirectory() as folder:
            for reserve in (0, 1, 2, 20, 99):
                route = provider.remember(folder, reserve=reserve, previous=provider.read(folder))
                if reserve > 1:
                    with self.assertRaisesRegex(adapter.AdapterError, "reserve") as problem:
                        route(PROMPT, SCHEMA)
                    self.assertFalse(problem.exception.attempted)
                else:
                    output, receipt = route(PROMPT, SCHEMA)
                    self.assertEqual(output, ANSWER)
                    self.assertTrue(receipt["includedCheck"])
                    self.assertFalse(receipt["creditsAllowed"])
                    self.assertEqual(receipt["reservePercent"], reserve)
                    self.assertEqual(receipt["allowanceUsedPercent"], 100)
                    self.assertEqual(receipt["allowanceAudit"], {
                        "version": 1,
                        "pre": {"ordinaryUsageAllowed": True, "usedPercent": 99},
                        "post": {"ordinaryUsageAllowed": True, "usedPercent": 100},
                    })

    def test_only_explicit_credit_choice_handles_exhaustion_on_identical_route(self):
        import provider
        self.mode = "opt_used"
        with tempfile.TemporaryDirectory() as folder:
            route = provider.remember(folder)
            with self.assertRaisesRegex(adapter.AdapterError, "allowance") as problem:
                route(PROMPT, SCHEMA)
            self.assertFalse(problem.exception.attempted)
            approved = provider.remember(folder, credits=True, previous=route.choice)
            output, receipt = approved(PROMPT, SCHEMA)
            self.assertEqual(output, ANSWER)
            self.assertTrue(receipt["creditsAllowed"])
            self.assertFalse(receipt["includedCheck"])
            self.assertNotIn("allowanceAudit", receipt)
            self.assertNotIn("1.25", json.dumps(receipt))
            for mode in ("opt_unknown", "opt_spend", "reserve", "denied", "reached", "opt_noflag", "opt_unconfirmed"):
                self.mode = mode
                with self.assertRaisesRegex(adapter.AdapterError, "allowance") as problem:
                    approved(PROMPT, SCHEMA)
                self.assertFalse(problem.exception.attempted)

    def test_unsent_guarded_cancellation_keeps_the_selection_usable(self):
        self.mode = 'trial_clean'
        trial = adapter.GuardedTrial(reserve=45)
        started = []
        original = adapter.trial_state.Ledger.begin
        def begin(journal):
            original(journal)
            started.append(True)
        with patch.object(adapter.trial_state.Ledger, 'begin', begin):
            with self.assertRaisesRegex(adapter.AdapterError, 'cancelled') as caught:
                trial(PROMPT, SCHEMA, cancel=lambda:bool(started))
        self.assertFalse(caught.exception.attempted)
        self.assertTrue(trial.status()['available'])
        with adapter.trial_state.locked() as journal:
            self.assertIsNone(journal.pending())

    def test_explicit_reserve_checked_again_at_dispatch_and_after_reply(self):
        for option in (44, True, 45.0, "45", 0, 76):
            with self.assertRaises(adapter.AdapterError):
                adapter.GuardedTrial(reserve=option)
        self.mode = "weekly_paid"
        self.assertFalse(adapter.GuardedTrial().status()["available"])
        trial = adapter.GuardedTrial(reserve=45)
        self.assertEqual(trial.status()["reservePercent"], 45)
        self.assertEqual(trial(PROMPT, SCHEMA)[1]["reservePercent"], 45)
        self.mode = "trial_boundary"
        with self.assertRaises(adapter.AdapterError) as problem:
            trial(PROMPT, SCHEMA)
        self.assertTrue(problem.exception.attempted)
        self.assertEqual(problem.exception.code, "credit_risk")
        self.assertEqual(trial.status()["reason"], "trial_stopped")
        self.assertEqual(trial.status()["reservePercent"], 45)
        with adapter.trial_state.locked() as journal:
            journal.acknowledge(journal.pending())
        self.mode = "trial_spent"
        with self.assertRaisesRegex(adapter.AdapterError, "balance_changed"):
            adapter.GuardedTrial(reserve=45)(PROMPT, SCHEMA)

    def test_guarded_disconnect_requires_exact_reconciliation_across_sessions(self):
        storage = adapter.trial_state
        self.mode = "trial_disconnect"
        for reserve in (75, 45):
            with self.assertRaises(adapter.AdapterError) as problem:
                adapter.GuardedTrial(reserve=reserve)(PROMPT, SCHEMA)
            self.assertTrue(problem.exception.attempted)
            self.assertEqual(problem.exception.code, "disconnected")
            count = len(self.children)
            with storage.locked() as journal:
                exact = journal.pending()
                self.assertEqual(set(exact), {"id","at","status","version"})
                with self.assertRaisesRegex(storage.StateError, "prior_attempt"):
                    journal.acknowledge(dict(exact,at=0))
                self.assertEqual(adapter.GuardedTrial().status()["reason"], "busy")
            self.assertEqual(adapter.GuardedTrial().status()["reason"], "prior_attempt")
            with self.assertRaisesRegex(adapter.AdapterError, "prior_attempt") as stale:
                adapter.GuardedTrial(reserve=45)(PROMPT, SCHEMA)
            self.assertFalse(stale.exception.attempted)
            self.assertEqual(len(self.children), count)
            with storage.locked() as journal:
                journal.acknowledge(exact)
                with self.assertRaises(storage.StateError):
                    journal.acknowledge(exact)
        self.mode = "trial_clean"
        self.assertEqual(adapter.GuardedTrial()(PROMPT, SCHEMA)[0],ANSWER)
        with storage.locked() as journal:
            self.assertIsNone(journal.pending())
            self.assertEqual(journal.record["status"], "checked")

    def test_trial_preflight_failure_never_opens_an_attempt(self):
        self.mode = 'trial_clean'
        with patch.object(adapter, '_FRESH', 0):
            self.assertEqual(adapter.GuardedTrial().status()['reason'], 'stale')
        with adapter.trial_state.locked() as journal:
            self.assertIsNone(journal.pending())
            self.assertEqual(journal.record['status'], 'ready')
        with self.assertRaisesRegex(ValueError, 'unrelated caller'):
            with adapter.trial_state.locked():
                raise ValueError('unrelated caller')

    def test_guarded_process_death_retains_hold_and_lost_marker_stops(self):
        # End the writer after the intent is durable and omit normal unwinding.
        import subprocess
        storage = adapter.trial_state
        code = ("import sys,os; from pathlib import Path; sys.path.insert(0,sys.argv[1]); "
                "import trial_state as t; t.STORE=Path(sys.argv[2]); "
                "lock=t.locked(); journal=lock.__enter__(); journal.begin(); os._exit(23)")
        child = self.real_popen([sys.executable, '-IB', '-c', code, str(Path(__file__).resolve().parent),
                                str(storage.STORE)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL)
        self.assertEqual(child.wait(timeout=8),23)
        self.assertEqual(adapter.GuardedTrial().status()["reason"],"prior_attempt")
        marker = storage.STORE/'guarded-turn.json'
        prior = marker.read_bytes()
        marker.unlink()
        self.assertEqual(adapter.GuardedTrial().status()["reason"],"trial_storage")
        marker.write_bytes(prior)
        marker.chmod(0o600)
        with storage.locked() as journal:
            journal.acknowledge(journal.pending())
        marker.write_bytes(prior)
        self.assertEqual(adapter.GuardedTrial().status()["reason"],"trial_storage")
        marker.unlink()
        marker.symlink_to(storage.STORE/'guarded-turn.lock')
        self.assertEqual(adapter.GuardedTrial().status()["reason"],"trial_storage")
        self.assertFalse(self.children)

    def test_no_credit_path(self):
        for mode in ("paid", "balance", "unlimited"):
            with self.subTest(mode=mode):
                self.held(mode, "credit_risk")

    def test_allowance(self):
        for mode in ("limit", "plan", "reached", "unknown", "negative", "numeric",
                     "denied", "expired", "duration", "reserve", "changed",
                     "inconsistent", "spend", "flag", "special"):
            with self.subTest(mode=mode):
                self.held(mode, "allowance")
        self.held("missing", "protocol")
        self.held("api", "account")
        self.held("team", "account")
        self.held("drift", "account")
        self.held("no_id", "account")
        self.held("absent_policy", "allowance")
        with patch.object(adapter, "_FRESH", 0):
            self.held("ok", "stale")

    def test_isolation(self):
        for mode in ("fast", "tools", "network", "persistent", "provider", "model"):
            with self.subTest(mode=mode):
                self.held(mode, "isolation")

    def test_protocol_fails_closed(self):
        for mode, code in (("version", "version"), ("duplicate", "invalid_json"),
                           ("server_request", "rpc"), ("oversize", "size")):
            self.held(mode, code)
        self.mode = "rpc"
        meta = adapter.status()
        self.assertFalse(meta["available"])
        self.assertNotIn("synthetic-sensitive-value", json.dumps(meta))
        for mode, code in (("disconnect", "disconnected"), ("reroute", "unexpected_event"),
                           ("approval", "protocol"), ("tool", "tool"), ("foreign", "protocol"),
                           ("empty", "incomplete"), ("multiple", "ambiguous"),
                           ("service","service_error"), ("limited","allowance"),
                           ("failed", "incomplete"), ("update", "allowance")):
            with self.subTest(mode=mode):
                self.held(mode, code, True)

    def test_invalid_json_and_contract(self):
        for raw in ('{"ok":true,"ok":false}', 'NaN', '1e999', '{}{}', 'no', '```{}'):
            self.raw = raw
            self.held("ok", "invalid_json", True)
        for output in ([], {}, dict(ANSWER, extra=1), dict(ANSWER, ok=1),
                       *(dict(ANSWER, steps=s) for s in ([True], [-1], [5], [], [1]*4))):
            self.raw = json.dumps(output)
            self.held("ok", "invalid_output", True)

    def test_invalid_schema_never_starts(self):
        for schema in ({}, dict(SCHEMA, required=[]), dict(SCHEMA, additionalProperties=True),
                       dict(SCHEMA, anyOf=[]), dict(SCHEMA, required=["ok", "ok"]),
                       {"type":"string"}, dict(SCHEMA, properties={"ok":{}, "steps":{}})):
            with self.assertRaises(adapter.AdapterError):
                adapter.invoke(PROMPT, schema)
        self.assertFalse(self.children)

    def test_nested_contract(self):
        node = {"type": "object", "properties": {
            "label": {"type": "string", "minLength": 2, "maxLength": 3,
                      "enum": ["a", "ab", "long"]},
            "result": SCHEMA, "version": {"type": "integer", "const": 1}},
            "required": ["label", "result", "version"], "additionalProperties": False}
        adapter._schema(node)
        data = dict(label="ab", version=1, result=ANSWER)
        self.assertTrue(adapter._matches(data, node))
        for bad in (dict(label="a"), dict(label="long"), dict(label="xyz"),
                    dict(result=dict(ANSWER, unexpected=True)), dict(version=True),
                    dict(version=2)):
            self.assertFalse(adapter._matches(dict(data, **bad), node))

    def test_busy_and_immediate_cancel(self):
        with adapter._LOCK:
            self.held("ok", "busy")
            self.assertEqual(adapter.status()["reason"], "busy")
        self.held("ok", "cancelled", cancel=lambda: True)
        self.held("ok", "cancelled", cancel=lambda: 0)
        def broken():
            raise RuntimeError("synthetic-sensitive-value")
        self.held("ok", "cancelled", cancel=broken)
        self.assertFalse(self.children)

    def test_timeout_and_cancel_cleanup(self):
        with patch.object(adapter, "_PROBE_TIMEOUT", 0.2):
            self.held("silent", "timeout")
        with patch.object(adapter, "_TIMEOUT", 1):
            self.held("hang", "timeout", True)
        start = time.monotonic()
        self.held("hang", "cancelled", True, lambda: time.monotonic() - start > 1)
        self.assertLess(time.monotonic() - start, 3)
        self.prompt = "x" * 65536
        with patch.object(adapter, "_TIMEOUT", 1):
            self.held("blocked", "timeout", True)


if __name__ == "__main__":
    unittest.main()
