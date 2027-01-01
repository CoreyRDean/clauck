# Studio engine

Use `Engine(root, invoke)` from `engine.py` with the Studio directory on the Python import path.
Supply a private local runs directory and a thread-safe adapter. The engine imports
`graph` for validation, canonical digests, effect discovery and deterministic computation.
It has no default adapter or background service.

## Reviewed steps

- A `program` node waits for the local Studio window. The preview binds the run, node, attempt, input versions, source, configuration and journal sequence. A one-use decision releases only the reviewed attempt. The editor, rehearsal, scheduler, CLI and MCP cannot approve it. An interrupted process can have lasting effects.
- An Agent with `access` needs a reviewed selection. Studio rechecks the selected files by digest before adding their text to this Agent's request. The source reader advertises only the selected tools and checks the selection at call time. Reconnect the grant after restart. Use the same approved document selection for the run.
- A conditional repeat reserves the maximum expansion. After the first match the engine skips all further passes and binds the wrapper to that pass's version. If the condition remains unmet, inspection retains the final child output without publishing it from the wrapper.

## Compare the current draft with a separate approval

[Match an approved reference](NODES.md#match-an-approved-reference) binds two direct inputs. The engine checks the approval, the author's output schema and the minimum combined input size before reserving an author attempt. It compares again when the Check receives the actual draft. A successful comparison preserves the draft and both input versions. On inspection, Studio rechecks the saved values before displaying a verified match.

A repair preview can offer one local replacement when the reference determines the exact text. The normal edit path checks the current run and author version before saving. A later comparison and any final decision apply to the new version. A policy change, missing row or incompatible revision requires separate review. No comparison can establish external delivery.

## Halts and review decisions

A `halt` is a terminal step with no output. A reachable nested Halt adds `haltParent` before `inference` in the required grants. A Halt commits `status: "halted"` at the root, including when a child triggers it. Soft prevents new reservations and drains existing ones. Hard requests cooperative cancellation. Inspect `halt.pending` and the event history before treating external effects as settled. A halted run cannot resume.

For a settled denied review, the local window can preview an `exception` and confirm that exact decision through `repair-apply`. The server binds the operator decision to the checkpoint, review, input versions and findings. It retains the source output and failed assessments. It records a `review-exception` event before completing the gate. The decision cannot change the draft, grant access or satisfy a later human approval. It makes no correction calls.

### Local edits and review limits

An operator can submit a full edit or a single `passage` with `field`, `before` and `after`. Use an empty field name for a text result and a top-level key for a text field in an object. The server requires one exact match, including overlapping matches. It checks the run snapshot and producer version, validates the complete successor and invalidates affected results and decisions. No new journal format is required.

`localReview` counts direct reviews of the affected version with satisfied prerequisites. A new finding, a different finding, a repeated finding and a passing result use the check position, previous outcome, feedback and evidence. The comparison does not establish semantic equivalence.

When the allowance is exhausted, `reviewLimit: true` requests an edit and a standard limit hold in one local write. The server checks eligibility again. It neither schedules work nor adds attempts. A separate `extend` action needs the current event and hold token. The allowance applies to the run. Other paths include saving paused and resuming with the ordinary limit controls.

### Compare an unchanged draft with correction history

A local `repair-preview` can offer a `correction` for a failed text Check. The previous revision must have come from the same Check. Its author request must match the journal. A direct reader must have received the current draft alone. All current criteria must have passed. The comparison must consume both the Review and that reader. Only field projections can separate its result from the Check. The affected path must contain no other model steps, external actions or settled work beyond the comparison and its projections.

In `reconcile` mode, `repair-measure` and `repair-apply` require the current snapshot, version and correction ticket. The window accepts no new note, edit or file receipt in this mode. The `reconcile` event binds the affected steps, draft, prior result, journal position, next attempt and a digest of the record. The verifier reconstructs the record and checks the request. Earlier journals need no migration. Use build 36 or later to verify journals with this event.

One comparison request adds `studioCorrection` and a fixed instruction. The record has a 16 KiB limit. The preview measures the assembled request. Only matched excerpts of previous findings can accompany the version links and correction settings. Studio keeps the full note and private approval comments out of the added record. A matching excerpt can contain source text. Working files, web search and MCP are unavailable for this comparison. Existing read access to selected originals can still apply. A retry does not inherit the added record. The original Check and all subsequent approvals still apply.

### Agent tool history

Exact-search attempts record `publicSearchCount` and a checksum bound to `workBinding`. A missing count on older events is unknown. For Agent-chosen searches the start event records the search limit and binds the approved scope. Neither record can restore permissions. Tool records include successful Agent-chosen queries. Agent responses can also quote queries.

An explicit selection can include `runTools` with pinned instructions. This makes the Agent eligible for separate run approval. The file reader still checks the selected original tools. Exclude an Agent from tool dispatch when it has no approved tools of its own. Generated children cannot inherit this choice.

An Agent with a public topic starts with the topic, focus, optional suggestions and a schema with field names hidden. The local `open_task` tool closes search before returning the private assignment in the same turn. The adapter checks the result against both schemas and restores the original names. Strict replay verifies the handoff against the original prompt and schema. When a skill is selected, the adapter prepends a separate text item only after the search window closes. The private assignment receipt covers the original task. The inference receipt binds the full request digest and the selected instruction versions. Replay does not need the local catalog. It cannot prove that a model followed the instructions. Opening the task counts as a tool call. It provides no evidence of reading a file or inspecting a search result.

The window sends the current grant revision with a tool change. The host checks it under the same lock as the journal sequence. A successful save replaces only the window grant. It does not modify the graph or schedule an attempt. The authorization check for each public request still requires an exact approved query.

## Run a graph

1. Call `rid = engine.create(graph, inputs, grants)`. Supply exactly the root input IDs
   and their typed JSON values. Use `[]` for local computation and `["inference"]` to
   permit agent, review and model-designed human form calls. Creation validates grants across pinned children.
   It writes the initial snapshot and returns a 32-character lowercase hex ID.
2. Call `engine.advance(rid, step=False)` on a worker thread. It blocks until the run
   finishes, pauses, or has no more independent work. With `step=True` it dispatches at
   most one node attempt, including at most one review criterion, then pauses if more
   work is ready. Skips do not count as attempts.
3. Inspect `engine.peek(rid, activity=True)` to read without recovery. For a decision, use
   `engine.action(rid, command, node="", token="", note="")`. Both `action` and
   `advance` return run snapshots. Start another advance after resume, approve,
   revise or retry. A paused run still requires resume.

Snapshots contain `id`, `graph`, `digest`, `inputs`, `grants`, `status`, `states` and
`events`. Use slash paths such as `outer/inner/check` as state keys and action node IDs.
Each state has a status and counts for attempts, retries and revisions. Completed
states have `output` and `version`. The `versions` map records active source versions by
input port. Waiting states expose `candidate` and `token`. Inspect individual states
for simultaneous holds. At rest, uncertain takes precedence over limited, failed and waiting in that order.
An explicit pause persists across restarts. Completed, cancelled and rejected runs
are terminal. Invalid transitions and stale tokens raise `ValueError`. Storage errors
propagate to the caller.

| Command | Inputs and result |
| --- | --- |
| `pause` | Let dispatched work settle. Stop further dispatch. |
| `resume` | Clear a pause. All unresolved holds still apply. |
| `cancel` | Stop new reservations. Signal active adapters and discard late results. An admitted call can still reach the provider. |
| `extend` | Supply the current hold token and a positive integer `add`. A second grant needs a new hold. |
| `respond` | Supply the gate token, exact `candidate` digest and validated `answers` object. This supplies data only. |
| `approve` | Supply the waiting human node and its current token. Forward the exact candidate. |
| `reject` | Supply the waiting human node and token. End the run. |
| `revise` | Supply a waiting human node with a configured target, or a denied review node, and its token. A human revision needs a nonblank note. |
| `retry` | Supply a failed node. For an uncertain node, also supply its token and a nonblank note acknowledging possible duplicate cost. |

Notes are limited to 4,000 characters. A node has two standard retries. The local window can authorize one more at a time. A target
has two standard revisions per run, shared across its gates. Invalidation preserves these
counters. There are no automatic model retries. After a denied review the Studio window
can authorize one additional revision tied to the failed findings, source version and
current checkpoint. This does not extend the call limit. A manual correction records
an operator amendment. Both paths invalidate downstream results and require fresh checks
and approvals. The original versions stay in the event history. A correction to a
paused run leaves it paused. The window cannot use a correction to replay an uncertain call.

When `call_limit` is set on creation, protocol 4 records the starting limit
and every extension. Enter a whole number from 0 through 9,007,199,254,740,991.
Above that range the browser can round JSON integers. Studio warns above
100,000 attempts. A schedule applies the limit to each run separately.
A higher limit does not grant more provider access or credits. Each model start
reserves one attempt, even if preflight fails. Recovery never refunds it.
A held run may have unrelated human decisions waiting. Resolving them can
invalidate the hold. Refresh before extending. The verifier checks sequential
attempts for every model step, the aggregate count and single-use tokens.

### Trace approval inside a collection

The local results view derives item evidence when it opens the run. It follows the recorded ports and versions back to the approval. The projection adds no event, permission or approval to the saved run. An unsupported route can leave the item unconfirmed.

A working file observation needs a successful read on the recorded attempt after approval and before the comparison. A Script can instead report a path, byte count and digest. To compare that report, Studio also traces the approved material to the earlier text check. A matching Script report establishes agreement between records. It cannot establish independent execution, current disk contents or delivery.

## Branches and decisions

The engine runs up to four independent attempts in each batch per run. A join waits
for all predecessors to complete or skip. It receives only active ports and skips
when none are active. A pinned cycle connects its incoming edge to the child input
and forwards the child sink. Each instance has separate states. The engine checks
the package digest before using the child.

Each completion gets a digest of the run ID, qualified node ID, attempt number,
source versions and output. Identical text on a later attempt has a new version.
A revision clears the target and its downstream states, including old assessments
and approval tokens. Revising a cycle also clears its contents. Upstream and
unrelated branches retain their results. The target must have contributed to the
current candidate. Settle any running or uncertain attempts in that scope first.

The target receives the prior result, note and failed findings as feedback. For a
non-agent target, contributing agents within the affected scope also receive their
own prior output and the feedback. A purely deterministic path with unchanged
inputs can produce the same result again.

## Adapter contract

Implement `invoke(prompt, schema, cancel=None) -> (output, provenance)`. Start a
fresh context on **every** call. Poll `cancel()` for cancellation or rejection.
The adapter owns isolation, timeouts, spending controls and cost reporting.
Return JSON objects. The engine records valid provenance even when output validation
fails. Keep credentials out of responses, provenance and error messages.

Agent output must match the exact fields and optional versioned JSON contract.
Each criterion gets a separate call with that criterion, the artifact, its
target version and source context. Context can include original inputs,
revision feedback, relevant decisions, an attached report or a derived
supporting artifact. See [Node reference](NODES.md). Return exactly a boolean `pass`,
a string `evidence` and a nonblank string `feedback`. Evidence must be a nonblank,
case-sensitive substring of one artifact field value. The engine checks the literal
quote. The reviewer judges relevance. Each assessment records its criterion,
attempt and target version. All must pass before the artifact moves on. A malformed
response fails the attempt. A retry resumes at the unfinished criterion.

## Persistence and recovery

Keep `<id>.json`, `<id>.head`, `<id>.lock` and `<id>.worker` together on a local filesystem.
The worker lock serializes advances. A separate short file lock protects each
snapshot transaction so reads and actions can proceed during computation. Every
dispatch is durable before execution. Each result commits separately. A transaction
writes the snapshot and ordered event journal to one temporary file, syncs it,
replaces the JSON file atomically and syncs the directory. Events include sequence
numbers, Unix timestamps, node paths and transition details. Invalidations retain
prior states. The file checksum detects accidental changes. Anyone with write
access can recompute it. Treat the directory as trusted and private.

Studio polls with `peek`. It checks the current journal and retention marks
under a shared lock. It does not create a lock for an older run, reconcile
a pending checkpoint, or dispatch work. A lost worker produces a
`needsRecovery` digest. Use `engine.recover(rid, digest)` to record the
interruption. Recovery checks for an idle worker and an unchanged snapshot.
The worker must also finish pausing before a one-step advance can resume.
Studio binds that request to the observed event sequence.

For compatibility, `read`, `action` and `advance` still detect orphaned attempts. Local work
can run again. An interrupted model attempt becomes `uncertain` even if the worker
died just before calling the adapter. Further dispatch stops. Inspect the events and
possible charges. To accept the risk of a duplicate call, use the latest token.

```python
state = engine.read(rid)["states"][node]
engine.action(rid, "retry", node, state["token"], "I accept possible duplicate cost")
engine.advance(rid)
```

Resolve each uncertain attempt separately or cancel. Cancellation cannot undo a
charge. A crash may leave an unused temporary file. The engine rewrites the full
journal on each transaction, so storage and write costs grow with run history.

## Local tests

Run `/usr/bin/python3 -ISB studio/test_engine.py -v` from the repository root.
Tests use a synthetic graph module and adapter, including a child Python process
that exits during a review. They do not exercise live inference or server integration.

## Request identity and decision scope

The browser creates a new random occurrence ID for each run dialog. The server
calls `create_once(graph, inputs, grants, occurrence, step)`. Repeating the same
request with the same ID returns its existing run without starting work. Changing
the inputs, graph, grants or stepping mode with the same ID is a conflict.
After a lost response inspect **Runs** before you create a fresh request. Keep
the whole workspace together, including lock files.

Each occurrence uses a permanent request digest in its lock file and a separate
`.head` with the latest snapshot digest. Never clean up these files as stale
locks. A missing journal or an old snapshot with a newer head stops execution.
For a crash during file replacement the next read reconciles the previous or
new digest, then closes that recovery window. Dispatch waits for a committed
checkpoint. The same rule covers private delivery folders. The receipt records
the last observation. Use **Recheck copy** for a new readback.

For unfinished older journals, inspect **Events** in **Runs**. Compare the
digest, calls and any exports with trusted records. Only when you can verify
freshness and reconcile prior effects, select **Record my check**. This marks
the exact journal as the baseline. It grants no retry and starts no work.
Older unmarked delivery requests remain blocked. Inspect copies independently.
Studio cannot detect an earlier rollback, deletion of every marker, restoration of
the entire store, or coordinated changes by someone with write access. Restore
a complete backup to a separate directory and reconcile effects before you
authorize any new run. Never edit receipts to make a run advance.

A human gate can set `expiresAfter` to 1 through 604800 seconds. Expiry blocks
approval. A `refresh` action with the current token opens another decision window
on the unchanged artifact and invalidates the former token. This uses the Mac's
wall clock. Approval receipts supplied to downstream agents contain the gate
scope and candidate digest. The approval note stays local. Revision instructions
go to the affected author and the independent assessment.
