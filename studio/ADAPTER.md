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

### Choose a provider

Select **Codex** and send a request or choose **Clauck Studio → Settings** (⌘,).
The first account check sends no prompt. Studio remembers the choice in this
private workspace. Opening a graph never starts inference.

**Use included allowance** is the default. Set **Keep available** from 0 to 99%.
Zero means that a new turn can start up to the last reported percentage point
of included usage. For a 20% reserve, a turn can start with 20% remaining but
cannot start with 19%. Studio checks the most constrained supported window.
Existing selections keep their saved value until you edit it.

**Allow Codex credits** lets Codex continue on the same account after the
included limit. It applies to the builder and to new runs whose grant includes
credit use. It never adds authority to an older run. Credit use has no reserve.
Studio records the permission in the run and in model receipts. A receipt
cannot tell you how many credits the provider debited.

Studio never buys credits or changes automatic reload. If reload is on,
your account can charge you. See [OpenAI's credit rules](https://help.openai.com/en/articles/12642688-chatgpt-rate-card-for-plus-pro-and-business).
Even with included usage selected, a turn in progress or other clients can
exhaust the allowance and spend credits. The CLI has no per-turn billing
lock. If you need a guarantee of zero charges, keep live use off.

### Change a reserve during a hold

If you already saved an included-only account, you can edit **Keep available**
and choose **Save settings**. Zero means no reserve. This local edit makes no
account request. It changes the threshold for future turns on this account,
including later steps of resumed or scheduled work. It leaves credits off and
preserves the previous result, marker, attempt count and account reference.

The private file `codex-reserve.json` ties the preference to the exact
`codex-choice.json` record. An older app that does not read this file shows
the earlier threshold. A new account selection does not inherit it. Reopen
Settings if another window changed the value.

**Compare account now** is a separate action. When the saved reference
predates the pending turn, Studio can compare the current account and balance
against it. The reference is a salted fingerprint of the saved account and
balance. It is not a balance statement for the time of the turn. A match
cannot show whether the earlier turn ran, completed or spent credits.
Leave the hold in place if the result or the charge remains uncertain.

A due model schedule that sees a pending marker pauses before reserving
the occurrence. After a separate review, **Resume** skips missed triggers
and starts a new baseline. A schedule that did not see the hold can still
have a missed trigger. Check automatic schedules before any recovery.

### What Studio verifies

The account must report a weekly window or both a five-hour and a weekly
window. Each reset must be more than 120 seconds away and plausible for
that window. Checks must take less than ten seconds and remain that fresh
through dispatch. Missing permission, ambiguous balances and spending holds
block work. An explicit credit choice requires a positive available balance
to continue past a reported usage limit. The unconfigured route supports
preflight only in Studio. Select Codex in Settings before a model request
from the command line. A preview or a check does not save an account.
After you forget a provider, select it again before you resume model work.

The workspace file `codex-choice.json` stores the selection and a salted
change detector. It contains no raw account ID, balance, prompts or credentials.
A graph, package or proposal cannot edit the setting. **Forget provider**
removes it locally. When included usage is selected, a balance change holds
dispatch. Studio checks the account before sending, at dispatch and after
success. A failed turn triggers a bounded follow-up check. Reconcile any
uncertain attempt before retrying.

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
Open the original workspace and choose **Review hold**. A fresh trial cannot
clear an earlier marker. Compare accounts separately where available.
Record a review only after independently verifying the exact result and
its use of allowance or credits. An unreadable marker holds the route.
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

### Builder scope

The Builder can target the root or one nested Cycle per request. A nested request includes the instance path and the selected definition with its direct package summaries. The host keeps enclosing graphs and child bodies local. A saved Cycle selected for reuse contributes its name, version, digest, port types and required permissions. The host reads the complete snapshot by digest when it restores the pin.

Workflow requests exclude existing prompts, rules and forms by default. Sharing settings covers up to 1,024 bytes per step. Sharing larger settings requires a separate choice. The default preview limit is 64 KiB. The window can request a full preview up to the adapter limit of 2,000,000 bytes. Studio displays the size before sending a long prompt. It never clips settings to fit.

For [one Agent](GUIDE.md#edit-one-agent), `taskOnly` names an Agent ID in the supplied graph. This option uses Codex mode. Studio sends the request, selected label and full instructions, input port names, types and conditions, output field names, access mode, built-in tools and resource counts. It excludes the graph body, input values, other tasks, skill IDs and connected tool names. A user can still include sensitive data in the request or the selected fields. Inspect the exact preview. The model can replace the instructions or ask a question. Each send covers one turn. Path edits, reuse, shared settings and automatic repairs are separate operations.

The CLI can use `taskOnly` in `build-check`, `build-preview` and `build` under the existing confirmation rules. MCP can preview and compare. A preview does not permit MCP to send a Codex turn.

The preview binds the source, scope, exact prompt, schema and sharing choices. Studio verifies the returned graph and rebuilds the selected path locally. A fork or reuse must preserve existing approval and review steps and their connections. A private receipt includes the selected snapshot for offline verification. A proposal grants no run permissions and creates no library update.

## Isolation and limits

A private temporary home contains separate work and CLI directories.
The only link to the user profile is the CLI login file at
`~/.codex/auth.json`. The adapter creates a symlink for the CLI and never
parses or copies tokens. Keychain-only and custom home logins are unsupported.
The CLI controls credential handling, including any refresh behavior.
The adapter drops inherited environment variables, discards stderr and
removes the temporary tree on normal cleanup. A host crash can leave files.

The thread requests read-only operation with built-in search and approvals off.
Studio registers an isolated set of tools. A manual run can include a private
working folder, approved read-only originals and public search through Exa.
The window binds access to the run and graph. Each attempt records its tool
budget. Working file and web events record operation names, results, byte
counts and digests. The local history includes successful Agent-chosen queries. It omits
rejected terms, file contents and digests.
Studio sends Exa only the requested search terms and protocol metadata.
The search uses a separate HTTPS connection to mcp.exa.ai with no login.
Returned text is untrusted. No search result counts as a source read. CLI options disable
hooks, shell execution, apps and other tools. The adapter checks the
reported sandbox and isolation before sending input. Unexpected requests,
tool events and reroutes abort the call. These checks depend on a trusted
CLI and host policy. They provide no OS firewall around the CLI itself.

A manual Agent can use a separate Studio connection to a server registered in Codex. Studio checks the account and managed policy before launch. A nonempty or unreadable managed policy stops the connection. The model sees only the selected tool schemas under names bound to the Agent. Each call needs a separate decision in the window. The server has no authority to add more tools. The operator must also release the result before the model can see it. Tool and result receipts record digests. The model can include released data in its output. Keep private evidence local.

The local process uses the operator's normal file and network permissions. A temporary working directory and small environment do not isolate it from other files. A public connection uses one TLS connection to the reviewed host. It does not send account credentials, follow redirects or retry a lost reply. Both transports check the tool inventory again before dispatch. A reservation without a verified report means the outcome is unknown. Check the service before repeating any action.

- One call at a time per adapter source file. Concurrent callers receive
  `busy`. Other installations and unrelated CLI clients have separate locks.
- Prompt and encoded schema each have a 64 KiB limit. Schema depth is at
  most 16 below the root. Stdout is limited to 1 MiB per line and 8 MiB total.
- Startup has 20 seconds. A complete turn sent from the window for a
  Builder proposal or repair, or a monitored manual workflow step, can
  wait for a reply without an elapsed-time cutoff. After two minutes
  Studio offers wait, abort and retry. Stopping suppresses further fixes.
  A new submission requires review. The final account check has its own
  20 seconds and must still satisfy the original reset margin. Pipe writes
  and tool transport retain their deadlines. On monitored calls the time
  spent waiting for a person to review a tool or its result does not use
  the transport budget. Unmonitored calls retain a 120-second deadline.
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

## A fresh start after an unknown result

An operator can authorize a **separate** decision for an eligible unknown result with a later local refusal. The decision preserves the original run, its head and the separate pending receipt. It cannot identify which run created an unbound receipt or establish a historical cost. The existing verified-result acknowledgment is unavailable after this decision.

The approved test is one new, fixed Three herbs graph with one attempt, no tools and no application retry. Studio checks both Codex account views before dispatch and checks again after the reply. The operator must confirm the personal account and keep auto-reload off, with no credit or account changes. The app server provides no atomic per-request spending lock. These observations are not a billing statement.

Only a complete, verified test can enable new work under the reviewed scope. The installed Mac window can send a new Builder request or create a new run with explicit permissions. The occurrence grant binds the run, request and decision. The check repeats on every turn. Reopening an earlier run, a CLI request, a scheduled occurrence or an automatic trigger cannot use that approval. The test and evidence records must remain intact. An unfinished reservation blocks another attempt.
