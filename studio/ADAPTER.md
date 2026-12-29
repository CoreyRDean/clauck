# Studio Codex adapter

Studio can request one structured answer through a local Codex CLI. This module
does not register a job runner or change the scheduler. Importing it starts
nothing. Both public calls start a new CLI process and can contact OpenAI.
Use them only when account access is authorized. An invocation also sends the
prompt and schema to the service. Keep credentials out of both.

## Interface

Import `codex_adapter` with `studio` on the Python import path.

- `status() -> dict` checks the account, allowance and an empty ephemeral
  thread. It never starts a turn. Check `available` and, on failure, `reason`.
  A positive check reserves no capacity.
- `invoke(prompt, schema, cancel=None) -> (output, provenance)` performs its
  own preflight and checks the account and allowance again before dispatch.
  Both return values are dictionaries. Provenance includes the route, plan,
  effort, speed, reserve policy, capabilities, elapsed milliseconds and outcome.
  It excludes account identifiers, credit amounts, prompt and response text.
- Pass a fast, nonblocking callback that returns exactly `False` to continue
  or `True` to cancel. An exception or invalid return stops the call.
- Catch `AdapterError` and record `code` and `attempted`. For example, `busy`,
  `account`, `credit_risk`, `allowance`, `stale` and `isolation` can hold work.
  If `attempted` is true, some or all of the turn request may have reached
  the server. Treat the outcome as unknown even after cancellation, timeout,
  disconnect or invalid output. Preserve independent results. Never replay
  automatically. The caller owns the durable attempt record and reconciliation.

## Eligibility and cost

The executable is pinned to the Apple Silicon Homebrew Cask path for Codex
0.180.0. The adapter checks the reported version and forces ChatGPT login.
Use a personal account. The adapter checks for Plus or Pro, the ordinary Codex limit, GPT-6.3 Astra,
low effort and default speed. It requests no provider or model fallback,
account switch, reset credit, accelerated tier or API key. It cannot verify that you own the account. It requires a stable account ID during a call and checks the reported restriction fields.

Weekly only, or both five-hour and weekly windows must report at most 55% used.
Each reset must be more than 120 seconds away and plausible for that window.
The account and limits check must take less than ten seconds and remain that
fresh through the last write. Missing evidence, a denied ordinary-usage flag,
a conflicting limit or a reported restriction blocks dispatch.

**Before provider selection, the default route holds accounts with spendable credits.** Both credit flags must be false and the reported balance must be
null or zero. The standard route does not persist or return the balance. No atomic
per-turn billing lock was established for this CLI. A fresh snapshot cannot
prove future billing, prevent changes from other clients or verify the
service's cache age. Require an account without paid overage or automatic
top-ups. If a hard zero-charge guarantee is required, keep live use disabled.

### Choose a provider

To use the existing personal Codex login, select **Codex** and send your first
request or choose **Settings → Use personal Codex**. The first account check
sends no prompt. Successful selection stores a private choice with a random salt,
a change detector for the account and balance, and the 45% reserve. Studio stores
this record in `codex-choice.json` in the workspace. It contains no raw account,
balance, prompt or credentials. Opening Studio does not start inference.
A graph, package or proposal cannot set this preference. **Settings → Forget
provider** removes the local preference. It never modifies the account.

With credits, this choice requires a personal Pro account with a weekly allowance
and automatic reload off. Studio cannot check the reload switch. Other clients
could exhaust the allowance and spend credits during a turn. The adapter checks
before sending, at dispatch and after success. It stops on a change of account
or balance. When a sent request fails it attempts a bounded account check and
keeps the uncertain attempt on hold. Never use a new selection to skip a hold.

### Session-only guarded trial

The optional `./Clauck.command --guarded-trial` route requires an explicit
interactive choice in Terminal. In the Mac app, choose **File → Start Guarded Session** and read the separate confirmation. Save first. The app starts a new local session. Use a personal Pro account with auto-reload
off. Do not use it if you need a hard prohibition on automatic credit use.
The client cannot check that setting or lock the shared allowance.
[OpenAI describes the order of use and automatic credits](https://help.openai.com/en/articles/12642688-chatgpt-rate-card-for-plus-pro-and-business).

Type `TRIAL` to keep at least 75% of the weekly allowance in reserve.
The separate `TRIAL45` choice allows use down to 45% remaining. A lower
reserve gives other clients less room. Both choices require the weekly-only
layout, a stable account and an unchanged balance. The Terminal and File menu trial choices apply only
to this session. A graph cannot select or change the reserve. The trial holds both values in memory for the session. An attempted turn can fail before a final check. It serializes calls. It checks
before dispatch and after a response. An error or missing check stops the
session. Closing Studio ends the opt-in. Another client can still consume
shared capacity between checks. Never retry an uncertain attempt without
checking usage and the recorded output first.

### Reconcile an interrupted trial

Guarded sessions in this version share a single local record across windows,
checkouts and `--home` folders for this Mac user. Before sending a turn,
Studio records a random reference, time and pending state under
`~/Library/Application Support/Clauck Studio/guarded-turn.*`. It stores
no account identifier, balance, prompt or output there. A verified response
and a successful postflight settle the marker. Uncertainty survives a crash.
Other clients, older builds and other users or machines do not share the lock.

If a turn might have started, check the run history, service usage and any
result before continuing. If the outcome is unknown or credits changed, stop.
To acknowledge your check, open a fresh guarded session and enter the
reference shown in the separate prompt. The reference applies to that one
attempt. This records your acknowledgment only. It cannot refund a charge,
prove the result or start a retry. An unreadable marker holds the route.
Preserve the record with the workspace. Never delete it to continue.
A person with control over the entire store could replace or erase all its
files. It provides local recovery, without independent identity assurance.

## Data contract

Use a closed JSON object at the root and for each nested object. List every
property exactly once in `required` and set `additionalProperties` to false.
For example, a minimal draft result can use this schema.

```json
{
  "type": "object",
  "properties": {
    "summary": {"type": "string", "minLength": 1},
    "needsReview": {"type": "boolean"}
  },
  "required": ["summary", "needsReview"],
  "additionalProperties": false
}
```

The local subset accepts a single type per node, arrays with one `items`
schema, strings, booleans, integers, numbers and null. It supports title and
description, scalar enum and const, numeric minimum and maximum, string
length and array count bounds. Unsupported keywords, including references
and unions, fail before startup. The service may accept a narrower subset.
Reject duplicate keys when reading schema source before constructing a dict.

The adapter passes `outputSchema` on the turn. It requires one complete final
agent message for the matching thread and turn and a successful completion.
It rejects duplicate keys, nonfinite numbers, trailing prose, extra fields
and wrong types. Boolean values never satisfy integer fields. Treat all
returned values as untrusted data. Validate workflow semantics and obtain
approval separately before applying a builder proposal or executing work.

## Isolation and limits

A private temporary home contains separate work and CLI directories.
The only link to the user profile is the CLI login file at
`~/.codex/auth.json`. The adapter creates a symlink for the CLI and never
parses or copies tokens. Keychain-only and custom home logins are unsupported.
The CLI controls credential handling, including any refresh behavior.
The adapter drops inherited environment variables, discards stderr and
removes the temporary tree on normal cleanup. A host crash can leave files.

The thread requests read-only operation with no approvals, no search,
an empty isolated tool set and explicit instructions. CLI options disable
hooks, shell execution, apps and other tools. The adapter checks the
reported sandbox and isolation before sending input. Unexpected requests,
tool events and reroutes abort the call. These checks depend on a trusted
CLI and host policy. They provide no OS firewall around the CLI itself.

- One call at a time per adapter source file. Concurrent callers receive
  `busy`. Other installations and unrelated CLI clients have separate locks.
- Prompt and encoded schema each have a 64 KiB limit. Schema depth is at
  most 16 below the root. Stdout is limited to 1 MiB per line and 8 MiB total.
- Preflight has 20 seconds. Invocation has 120 seconds including preflight.
  Pipe waits poll at 50 ms intervals. Cleanup kills the local process group
  and allows two seconds to reap the child. Process startup, filesystem calls
  and a blocking callback can delay cancellation. Local termination cannot
  confirm remote cancellation. The adapter sends at most one turn request.
  CLI-internal transport retries are outside its control.

## Offline verification

From the repository root run
`/usr/bin/python3 -B -m unittest discover -s studio -p test_codex_adapter.py`.
The suite replaces the CLI with a Python subprocess and disables the login
link. It exercises the wire protocol, denial paths, strict decoding, blocked
I/O, cancellation and cleanup. Offline tests cannot establish live authentication, tool isolation, billing or remote cancellation.
