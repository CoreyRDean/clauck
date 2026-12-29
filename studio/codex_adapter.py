"""One bounded Studio request per isolated Codex app-server process."""

import fcntl
import hashlib
import json
import structured
import trial_state
import graph
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager

_VERSION = "0.180.0"
_CLI = "/opt/homebrew/Caskroom/codex/" + _VERSION + "/bin/codex"
_MODEL = "gpt-6.3-astra"
_EFFORT = "low"
_TIMEOUT = 120
_PROBE_TIMEOUT = 20
_FRESH = 10
_LOCK = threading.Lock()
_ROUTE = dict(adapter="codex", version=_VERSION, model=_MODEL, effort=_EFFORT,
              speed="default", auth="chatgpt", reservePercent=0,
              provider="openai", tools=False, ephemeral=True, structured=True)


def description():
    """Fixed local route metadata. Reading it never starts a session."""
    return {k: _ROUTE[k] for k in ('adapter','version','model','effort','speed','tools')}


class AdapterError(RuntimeError):
    """Only fixed public codes cross this boundary."""

    def __init__(self, code, attempted=False):
        super().__init__(code)
        self.code = code
        self.attempted = attempted


def _require(test, code="protocol"):
    if not test:
        raise AdapterError(code)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "invalid_json")
        result[key] = value
    return result


def _encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def _decode(text):
    try:
        data = json.loads(text, object_pairs_hook=_unique)
        _encode(data)  # Reject overflow, non-finite numbers and lone surrogates.
        return data
    except (ValueError, RecursionError):
        raise AdapterError("invalid_json") from None


def _schema(node):
    try:
        structured.validate(node)
    except ValueError:
        raise AdapterError("invalid_schema") from None


_matches = structured.matches


def _allowance(snapshot, plan, personal_trial=None, reserve=75, *, session=None, ordinary=True,
               after_start=False):
    """An allowance check never buys credits, redeems resets or changes the route."""
    def check(ok):
        _require(ok, "allowance")

    check(snapshot["limitId"] == "codex" and snapshot["planType"] == plan and plan in ("plus", "pro"))
    check({"spendControlReached", "normalModelSlug", "individualLimit"} <= snapshot.keys())
    spend = snapshot["spendControlReached"]
    check((spend is None or spend is False) and
          snapshot.get("normalModelSlug") in (None, _MODEL) and
          snapshot.get("individualLimit") is None)
    reached = snapshot["rateLimitReachedType"]
    check(type(ordinary) is bool and reached in (None, "rate_limit_reached"))
    credits = snapshot["credits"]
    balance, has = credits["balance"], credits["hasCredits"]
    _require(credits["unlimited"] is False and type(has) is bool, "credit_risk")
    if has:
        _require(type(balance) is str and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", balance)
                 and not re.fullmatch(r"0+(?:\.0+)?", balance), "credit_risk")
    else:
        _require(balance is None or type(balance) is str and
                 re.fullmatch(r"0(?:\.0+)?", balance), "credit_risk")

    weekly = snapshot["primary"]["windowDurationMins"] == 10080 and snapshot["secondary"] is None
    now = time.time()
    windows = [("primary", 10080)] if weekly else [("primary", 300), ("secondary", 10080)]
    usage = []
    for key, minutes in windows:
        window = snapshot[key]
        used, reset = window["usedPercent"], window["resetsAt"]
        check(type(used) is int and 0 <= used <= 100)
        check(type(window["windowDurationMins"]) is int and window["windowDurationMins"] == minutes)
        check(type(reset) is int and now + _TIMEOUT < reset <= now + minutes * 60 + 60)
        usage.append(used)
    used = max(usage)

    if session is not None and session.workspace:
        # Saving a preference is a prompt-free account check. Users can set
        # tomorrow's reserve even if today's included usage has run out.
        if session.configuring:
            return
        if not session.credits:
            _require(balance == session.balance, "balance_changed")
            # The last included turn may have just crossed the selected stop
            # point. Keep a verified result. Admission always checks anew.
            if after_start and ordinary and reached is None:
                return
        # The service's ordinary flag concerns included usage only. A paid
        # continuation needs the operator's opt-in, positive credits, and both
        # explicit exhaustion signals. Never infer permission from a reset time.
        if session.credits and has and used == 100 and reached == "rate_limit_reached":
            return
        check(ordinary and reached is None and used < 100)
        _require(used <= 100 - reserve, "reserve")
        return

    check(ordinary and reached is None)
    if personal_trial is not None:
        _require(weekly and plan == "pro" and has and balance == personal_trial
                 and type(reserve) is int and reserve in (45, 75)
                 and used <= 100 - reserve, "credit_risk")
    else:
        _require(not has, "credit_risk")
        check(used < 100)


def _probe(server):
    start = time.monotonic()
    account = server.rpc("account/read", {"refreshToken": False})["account"]
    _require(account and account["type"] == "chatgpt" and
             account["planType"] in ("pro", "plus"), "account")
    plan = account["planType"]
    _require(server.plan in (None, plan), "account")
    server.plan = plan
    limits = server.rpc("account/rateLimits/read", {})
    ordinary = limits["ordinaryUsageAllowed"]
    trial = server.personal_trial
    if trial is not None:
        _require(isinstance(trial, GuardedTrial), "credit_risk")
        balance = trial.bind(limits)
        trial.policy_balance = balance
    else:
        balance = None
    reserve = trial.reserve if trial is not None else 0
    checks = dict(session=trial, ordinary=ordinary, after_start=server.attempted)
    _allowance(limits["rateLimits"], plan, balance, reserve, **checks)
    by_id = limits.get("rateLimitsByLimitId")
    if by_id is not None:
        _allowance(by_id["codex"], plan, balance, reserve, **checks)
        if trial and trial.workspace:
            _require(by_id["codex"]["credits"] == limits["rateLimits"]["credits"], "credit_risk")
    _require(time.monotonic() - start < _FRESH, "stale")
    account_id = limits.get("accountId")
    _require(type(account_id) is str and bool(account_id.strip()), "account")
    if hasattr(server, "account_id"):
        _require(server.account_id == account_id, "account")
    server.account_id = account_id
    balance = limits["rateLimits"]["credits"]["balance"]
    if hasattr(server, "balance") and not (trial and trial.credits):
        _require(balance == server.balance, "balance_changed")
    server.balance = balance
    server.used = max(window["usedPercent"] for snapshot in
                      ([limits["rateLimits"], by_id["codex"]] if by_id is not None else [limits["rateLimits"]])
                      for window in (snapshot["primary"], snapshot["secondary"]) if window is not None)
    return plan, start


def _link_login(home):
    # Only the CLI handles login data. Never inherit the caller's CODEX_HOME.
    (home / "auth.json").symlink_to(Path.home() / ".codex" / "auth.json")


def _command():
    args = [_CLI, "app-server", "--stdio", "--forced-login-method", "chatgpt"]
    for option in ("model_provider=openai", "sandbox_mode=read-only",
                   "approval_policy=never", "web_search=disabled", "mcp_servers={}",
                   "history.persistence=none", "analytics.enabled=false",
                   "project_doc_max_bytes=0", "check_for_update_on_startup=false"):
        args.extend(("-c", option))
    for feature in ("hooks", "apps", "shell_tool", "unified_exec", "shell_snapshot",
                    "code_mode", "multi_agent", "memories", "image_generation",
                    "standalone_web_search", "fast_mode", "ultrafast_mode"):
        args.extend(("--disable", feature))
    return args


@contextmanager
def _process():
    with tempfile.TemporaryDirectory(prefix="studio-", dir="/private/tmp") as root:
        home, work = Path(root, "cli"), Path(root, "work")
        home.mkdir(mode=0o700)
        work.mkdir(mode=0o700)
        _link_login(home)
        env = dict(HOME=root, CODEX_HOME=str(home), TMPDIR=root, PATH="/usr/bin:/bin",
                   GIT_CEILING_DIRECTORIES=root)
        proc = subprocess.Popen(_command(), cwd=work, env=env, start_new_session=True,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, bufsize=0)
        try:
            os.set_blocking(proc.stdin.fileno(), False)
            os.set_blocking(proc.stdout.fileno(), False)
            yield proc, str(work)
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except PermissionError:
                # Darwin can return EPERM when only a zombie remains.
                if proc.poll() is None:
                    proc.kill()
            finally:
                proc.stdin.close()
                proc.stdout.close()
                proc.wait(timeout=2)


class _Server:
    personal_trial = None
    trial_log = None
    def __init__(self, deadline, cancel):
        self.deadline = deadline
        self.cancel = cancel
        self.attempted = False
        self.serial = 0
        self.buffer = bytearray()
        self.remaining = 8 * 1024 * 1024
        self.events = []
        self.plan = None

    def check(self):
        if self.cancel is not None:
            try:
                proceed = self.cancel() is False
            except Exception:
                proceed = False
            _require(proceed, "cancelled")
        _require(time.monotonic() < self.deadline, "timeout")

    def send(self, message):
        data = memoryview(_encode(message) + b"\n")
        while data:
            self.check()
            if select.select([], [self.proc.stdin], [], 0.05)[1]:
                if message["method"] == "turn/start":
                    _require(time.monotonic() - self.checked < _FRESH, "stale")
                    if not self.attempted and self.trial_log is not None:
                        self.trial_log.begin()
                        try:
                            self.check()
                            _require(time.monotonic() - self.checked < _FRESH, "stale")
                        except AdapterError:
                            # No call to write() has been made for this turn. A
                            # crash or any uncertainty after here keeps the hold.
                            self.trial_log.cancel_unsent()
                            raise
                    self.attempted = True
                count = self.proc.stdin.write(data)
                if count:
                    data = data[count:]

    def read(self):
        while True:
            self.check()
            end = self.buffer.find(b"\n")
            _require((len(self.buffer) if end < 0 else end) <= 1024 * 1024, "size")
            if end >= 0:
                line = self.buffer[:end]
                del self.buffer[:end + 1]
                frame = _decode(line.decode("utf-8"))
                _require(type(frame) is dict)
                return frame
            if select.select([self.proc.stdout], [], [], 0.05)[0]:
                chunk = self.proc.stdout.read(65536)
                _require(chunk, "disconnected")
                self.remaining -= len(chunk)
                _require(self.remaining >= 0, "size")
                self.buffer.extend(chunk)

    def rpc(self, method, params):
        self.serial += 1
        self.send(dict(id=self.serial, method=method, params=params))
        while True:
            frame = self.read()
            if "id" in frame:
                _require("method" not in frame and type(frame["id"]) is int
                         and frame["id"] == self.serial and "error" not in frame
                         and type(frame.get("result")) is dict, "rpc")
                return frame["result"]
            if self.event(frame):
                _require(method == "turn/start" and len(self.events) < 128)
                self.events.append(frame)

    def event(self, frame):
        _require("id" not in frame and "error" not in frame)
        method = frame["method"]
        if method == "account/rateLimits/updated":
            _require(self.plan is not None, "account")
            trial = self.personal_trial
            _allowance(frame["params"]["rateLimits"], self.plan, trial.policy_balance if trial else None,
                       trial.reserve if trial else 0, session=trial, after_start=self.attempted)
        elif method == "error":
            # Do not wait for a provider retry or record free-form service details.
            info = frame.get("params", {}).get("error", {}).get("codexErrorInfo")
            if info in ("sessionBudgetExceeded", "usageLimitExceeded", "rateLimitExceeded",
                        "apiKeySpendLimitExceeded", "projectSpendLimitExceeded",
                        "organizationSpendLimitExceeded", "gatewaySpendLimitExceeded"):
                raise AdapterError("allowance")
            if info == "unauthorized":
                raise AdapterError("account")
            if info == "contextWindowExceeded":
                raise AdapterError("size")
            raise AdapterError("service_error")
        elif method == "skills/changed":
            # Catalog invalidation carries no instructions or tool access.
            _require(frame.get("params") == {}, "unexpected_event")
        elif method == "thread/settings/updated":
            settings = frame["params"]["threadSettings"]
            policy = settings["sandboxPolicy"]
            _require(frame["params"]["threadId"] == self.thread
                     and settings["model"] == _MODEL and settings["modelProvider"] == "openai"
                     and settings["serviceTier"] in (None, "default")
                     and settings["approvalPolicy"] == "never" and not settings["environments"]
                     and policy["type"] == "readOnly" and policy["networkAccess"] is False, "isolation")
        elif method == "remoteControl/status/changed":
            _require(frame["params"]["status"] == "disabled", "isolation")
        elif method == "account/updated":
            _require(not self.plan, "account")
        elif method in ("item/started", "item/completed", "turn/started", "turn/completed"):
            return True
        elif method not in ("turn/moderationMetadata", "thread/started", "thread/status/changed",
                            "thread/tokenUsage/updated", "item/agentMessage/delta",
                            "item/reasoning/summaryTextDelta", "item/reasoning/textDelta",
                            "item/reasoning/summaryPartAdded"):
            raise AdapterError("unexpected_event")
        return False

    def start(self, proc, cwd, *, account_only=False):
        self.proc = proc
        info = self.rpc("initialize", {
            "clientInfo": {"name": "clauck_studio", "version": "1"},
            "capabilities": {"experimentalApi": True}})
        _require(re.search("/" + re.escape(_VERSION) + r"(?:\s|$)", info["userAgent"]), "version")
        self.send({"method": "initialized", "params": {}})
        self.plan, self.checked = _probe(self)
        if account_only:
            return
        result = self.rpc("thread/start", {
            "cwd": cwd, "ephemeral": True, "approvalPolicy": "never",
            "sandbox": "read-only", "modelProvider": "openai", "model": _MODEL,
            "serviceTier": None, "allowProviderModelFallback": False,
            "useSearchMcp": False, "isolatedDynamicTools": True, "dynamicTools": [],
            "baseInstructions": "Return only JSON matching the supplied schema.",
            "developerInstructions": "Use only supplied text. Do not use tools.",
            "environments": [],
        })
        thread = result["thread"]
        sandbox = result["sandbox"]
        _require(result["modelProvider"] == "openai" and result["model"] == _MODEL
                 and result["serviceTier"] in (None, "default")
                 and result["approvalPolicy"] == "never" and result["cwd"] == cwd
                 and result["isolatedDynamicTools"] is True
                 and sandbox["type"] == "readOnly" and sandbox["networkAccess"] is False
                 and thread["ephemeral"] is True and not result.get("instructionSources"),
                 "isolation")
        self.thread = thread["id"]
        _require(type(self.thread) is str and self.thread)
        self.check()

    def invoke(self, prompt, schema):
        self.plan, self.checked = _probe(self)
        result = self.rpc("turn/start", {
            "threadId": self.thread, "input": [{"type": "text", "text": prompt}],
            "effort": _EFFORT, "outputSchema": schema})
        turn = result["turn"]["id"]
        self.turn_id = turn
        _require(type(turn) is str and turn and
                 result["turn"]["status"] in ("inProgress", "completed"), "incomplete")
        answer = None
        while True:
            if self.events:
                frame = self.events.pop(0)
            else:
                frame = self.read()
                if not self.event(frame):
                    continue
            method, params = frame["method"], frame["params"]
            _require(params["threadId"] == self.thread)
            if method.startswith("turn/"):
                record = params["turn"]
                _require(record["id"] == turn)
                if method == "turn/completed":
                    _require(record["status"] == "completed" and record.get("error") is None
                             and answer is not None, "incomplete")
                    output = _decode(answer)
                    _require(_matches(output, schema), "invalid_output")
                    self.check()
                    return output
                continue
            _require(params["turnId"] == turn)
            item = params["item"]
            _require(item["type"] in ("userMessage", "reasoning", "agentMessage"), "tool")
            if method == "item/completed" and item["type"] == "agentMessage":
                if item.get("phase") == "commentary":
                    continue
                _require(answer is None and item.get("phase") in (None, "final_answer")
                         and type(item["text"]) is str, "ambiguous")
                answer = item["text"]


@contextmanager
def _admit(trial):
    if trial is None:
        yield None
    else:
        with trial_state.locked() as journal:
            journal.require_clear()
            yield journal


def _run(prompt=None, schema=None, cancel=None, personal_trial=None):
    _require(personal_trial is None or isinstance(personal_trial, GuardedTrial), "credit_risk")
    started = time.monotonic()
    server = _Server(started + _PROBE_TIMEOUT, cancel)
    server.personal_trial = personal_trial
    _require(_LOCK.acquire(False), "busy")
    try:
        server.check()
        with open(__file__, "rb") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise AdapterError("busy")
            with _admit(personal_trial) as journal, _process() as (proc, cwd):
                server.trial_log = journal
                configuring = bool(personal_trial and personal_trial.configuring)
                _require(not configuring or prompt is None, "credit_risk")
                server.start(proc, cwd, account_only=configuring)
                metadata = dict(_ROUTE, plan=server.plan, available=True, allowanceUsedPercent=server.used)
                if personal_trial is not None:
                    metadata.update(reservePercent=personal_trial.reserve, guardedTrial=not personal_trial.workspace,
                                    creditsAllowed=personal_trial.credits)
                if prompt is None:
                    _require(time.monotonic() - server.checked < _FRESH, "stale")
                    return metadata
                server.deadline = started + _TIMEOUT
                try:
                    output = server.invoke(prompt, schema)
                except Exception:
                    # Try a fresh read-only account check on a failed guarded
                    # turn. Never re-send the request or settle a missing reply.
                    if server.attempted and personal_trial is not None:
                        try:
                            audit = _Server(time.monotonic() + min(5, _PROBE_TIMEOUT), None)
                            audit.personal_trial = personal_trial
                            with _process() as (check, folder):
                                audit.start(check, folder, account_only=True)
                        except Exception:
                            pass  # The pending record and original failure remain.
                    raise
                _probe(server)
                metadata.update(allowanceUsedPercent=server.used, includedCheck=not metadata.get("creditsAllowed", False),
                                callDigest=hashlib.sha256(_encode([server.thread, server.turn_id])).hexdigest(),
                                outputDigest=graph.digest(output),
                                elapsedMs=int((time.monotonic() - started) * 1000),
                                attempted=True, outcome="completed")
                if journal is not None:
                    journal.finish()
                return output, metadata
    except trial_state.StateError as exc:
        code = str(exc)
    except AdapterError as exc:
        code = exc.code
    except Exception:
        code = "unavailable" if not server.serial else "protocol"
    finally:
        _LOCK.release()
    raise AdapterError(code, server.attempted)


def status() -> dict:
    """Fresh preflight only. No turn is submitted."""
    try:
        return _run()
    except AdapterError as exc:
        return dict(_ROUTE, available=False, reason=exc.code)


def invoke(prompt: str, schema: dict, cancel=None):
    """Standard route. Refuse accounts with spendable credits."""
    return _invoke(prompt, schema, cancel, None)


def _invoke(prompt, schema, cancel, personal_trial):
    """Return validated data and safe provenance, or raise AdapterError."""
    _require(type(prompt) is str and prompt.strip() and len(prompt) <= 65536, "prompt")
    _require(cancel is None or callable(cancel), "cancel")
    try:
        _schema(schema)
        raw = _encode(schema)
        _require(len(raw) <= 65536 and len(prompt.encode()) <= 65536, "size")
        frozen = _decode(raw.decode())
    except (TypeError, ValueError, RecursionError):
        raise AdapterError("invalid_input") from None
    return _run(prompt, frozen, cancel, personal_trial)

class GuardedTrial:
    """Explicit per-session opt-in. Stop on uncertain account or credit state."""
    workspace = False
    configuring = False
    credits = False

    def __init__(self, *, reserve=75):
        _require(type(reserve) is int and reserve in (45, 75), "credit_risk")
        self._initialize(reserve)

    def _initialize(self, reserve):
        self._reserve = reserve
        self.account = None
        self.balance = None
        self.policy_balance = None
        self.stopped = False
        self.lock = threading.Lock()

    @property
    def reserve(self):
        return self._reserve

    def bind(self, limits):
        account = limits.get("accountId")
        balance = limits["rateLimits"]["credits"]["balance"]
        _require(type(account) is str and account and type(balance) is str, "account")
        _require(not self.stopped, "trial_stopped")
        if self.account is None:
            self.account, self.balance = account, balance
        _require(account == self.account and balance == self.balance, "balance_changed")
        return balance

    def status(self):
        unavailable = dict(_ROUTE, reservePercent=self.reserve, guardedTrial=not self.workspace,
                           creditsAllowed=self.credits, available=False)
        with self.lock:
            if self.stopped:
                return dict(unavailable, reason="trial_stopped")
            try:
                return _run(personal_trial=self)
            except AdapterError as exc:
                self.stopped = exc.attempted or exc.code not in ("busy", "stale", "allowance", "reserve", "credit_risk")
                return dict(unavailable, reason=exc.code)

    def __call__(self, prompt, schema, cancel=None):
        with self.lock:
            _require(not self.stopped, "trial_stopped")
            try:
                return _invoke(prompt, schema, cancel, self)
            except AdapterError as exc:
                self.stopped = exc.attempted or exc.code not in (
                    "busy", "stale", "allowance", "reserve", "credit_risk", "size", "prompt", "schema", "cancelled")
                raise
            except Exception:
                # If the post-check is missing, permit no further dispatch.
                self.stopped = True
                raise
