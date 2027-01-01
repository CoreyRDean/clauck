# Studio architecture

Studio is an optional local layer. The legacy scheduler tracks job launches and calls a full-trust runner. That behavior is unsuitable for importing untrusted definitions and resuming human decisions. Studio retains local files and dependency composition, with a separate contract and no automatic scheduler bridge.

The native shell uses Swift, AppKit and WebKit. It starts the same local service as the browser launcher, receives a private loopback URL over a pipe and owns that child process. Native save confirmation uses a main-frame message and the server snapshot digest. A normal close waits for checkpoints. After a crash, inspect the run before continuing.

## One representation

The canvas, outline, JSON editor and conversational drafts share format 1. The browser can hold incomplete edits. The server validates before save, pin or run. A node has one output. A wire declares its source, destination, input port, type and condition. Child references carry canonical SHA-256 pins. Validation rejects unknown fields, conflicting pins, accidental cycles, disconnected operations, incompatible ports, excessive depth and more than 256 expanded node instances. See [examples.py](examples.py) for complete definitions.

A new run freezes the graph, typed values and grants. A cycle instance uses a distinct path even when another instance has the same definition. An instance can only receive the grants reviewed at the root. Built-in transforms have no ambient command authority. The only model capability is inference.

### Setup review

The editor, proposal and run sheet use the assembled resource inventory. A configured file tool without an eligible source input is a setup gap. Prompt matches and possible upstream passages are advice. Local catalog comparisons require a separate action. They cannot approve a version or connect a tool. An idle check reads only the graph. Editor badges expire with the draft revision or editor scope.

The optional file input edit copies the definition, adds an object input and an inventory check, then compares the validated digest, model turn count and eligible recipients. The review shows all potential recipients before one undoable edit. A new Always wire can activate an otherwise skipped Agent, so the shortcut excludes conditional ancestry, packaged ancestors and generated plans. It never applies to an open Builder proposal. The check creates no grant and adds no fields to the graph format.

Agent requirements are portable task data. Builder can propose them and must preserve existing values on retained Agents. Local changes use the same proposal comparison or a graph edit. Static inspection follows expanded Boolean routes. The run sheet checks the current selections again. The scheduler checks the actual scope before reservation and the worker verifies it again before dispatch. An expired selection can pause the run without a provider attempt. A generated child cannot require an unavailable grant. A comparison that excludes run tools cannot invalidate a result if the comparison requires those tools.

Check and correction counts describe the active and possible plan before retries. A Review receives the author's connected inputs and any separate context. Evidence of an operation still requires a result. Studio measures the UTF-8 request after JSON escaping and includes review evidence and correction history. It checks the prompt and the output schema against the adapter's separate limits. Selected instructions get a final check when the worker resolves local pins.

### Required result routes

The expanded plan carries necessary Boolean conditions. A required input contributes its conditions. Alternative inputs contribute only conditions that they share. Direct Boolean forwarding preserves identity. Independent tests stay independent. The engine and the analysis share the required port rules for Scripts and API requests. The analysis never runs a model, program, service or predicate.

For a Check with the result operation, a provably unreachable source can block a new run that uses effects. Evaluate the selected plan for Run to here. Exclude inactive children. Keep findings advisory for a possibly inactive obligation or a plan with a halt. Do not change a recovered occurrence. The check itself still runs under the usual execution rules. Structural validation and rehearsal remain available. This analysis can miss contradictions that require combinations of alternatives, computed values or behavior outside the graph.

### Script destination checks

`script_readiness.py` reads Python tokens and follows dependencies in the expanded plan. It does not load the supplied module or query a directory. The check is limited to direct path assignments and immediate guards. Absence of a finding cannot establish readiness. The same result informs the Builder review, the full plan, the selected-step plan and new occurrence admission. Generated children are checked when proposed. Reopening a recorded child or finding an existing occurrence keeps its original record.

A branch that can skip the Script remains available. The single-use approval endpoint recomputes the finding from the recorded node and refuses an incompatible attempt before submitting work. Earlier work and the exact code and input remain inspectable. When a single text predecessor is suitable, the editor offers the existing Run to here preview. That preview requires separate confirmation, carries no grant and cannot complete the original handoff.

### Builder comparisons and conversation copies

A delayed main-graph reply keeps its original graph in the editor. Studio can replay changes to names, labels and positions against one complete graph through the same revision-checked edit operation that the CLI and MCP use. The comparison rejects a changed recipient. It keeps both versions separate if both changed executable settings or connections. The comparison grants no execution authority.

A scoped Agent request binds the entire source digest, selected ID, prompt, schema and receipt choice to a one-use preview. The model receives [the selected fields](ADAPTER.md#builder-scope). Studio accepts only the three text fields `prompt`, `question` and `summary`. A question must leave the prompt field empty. A change uses the same revision check as `graph-edit`. Studio checks the result against a copy of the source with only that prompt replaced and runs field, graph and evidence checks. A changed task still needs review of its resources. This path cannot grant access or replace a human decision.

Optional format 16 proposal receipts preserve the full source, exact request text and reply, selected ID and digests. Studio checks the source, request binding, reply and reconstructed result when it opens a receipt. It flags a change to Builder instructions. The workflow and run formats stay unchanged.

The window can explicitly save an immutable conversation copy alongside the separate draft slots. Each file has a unique content digest that covers a random nonce and the visible copy. Studio checks that digest and the graph before opening or deleting the copy. The window restores visible text and the selection into an unsaved graph. It requires a new review. The four conversation operations are absent from CLI and MCP discovery.

### Reviewed files and source comparisons

The window reads the active decision token and limits its comparison to the latest sources of contributing steps. Only the source ID enters a prepared revision note. A quotation, a matching ID and a review result cannot prove the inference. These previews add no agent permissions, prompts or calls.

The window offers named files separately when a final approval carries the complete result of a documents step. The server checks the checkpoint, reconstructs the reviewed archive and verifies its digest and manifest. It derives the filenames from the pinned graph. A separate private folder holds the files. CLI and MCP decision reads, the original outputs, the archive and the journal format stay unchanged.

### Search and run navigation

Node search keeps the committed query, list position and node ID in the open window. Reuse requires the same graph scope, revision and selection. A run list keeps a row ID and offset for return. Filter changes, editor changes and newer requests invalidate pending navigation. A visible list is only a summary. The detail must match its run and graph, and must be at least as recent as the latest accepted summary. A change to recovery or baseline state at the same event requires a fresh read. No decision token is taken from list state.

The activity strip uses running state paths and the start of each matching attempt. Only an explicit jump changes manual selection. A clock does not establish progress. A completion mark requires a verified trace. The existing transfer cue requires a matching source version and a used input port. These controls do not schedule work, change the journal or submit a decision.

## State and recovery

[The engine](ENGINE.md) holds an exclusive worker lock per run. Short state transactions use a separate file lock. A transaction persists the event history and current snapshot in a temporary file, syncs it and replaces the prior file. A checksum detects accidental edits. A separate head tracks the last committed digest. Missing or stale receipts block automatic repetition. See [recovery limits](ENGINE.md#request-identity-and-decision-scope). The journal contains sensitive plaintext. Keep it on a trusted local filesystem.

The adapter boundary accepts a prompt, a closed schema and a cancellation callback. It returns structured data and provenance. Provider details live in [the Codex adapter](ADAPTER.md). A future adapter must explicitly enforce its own eligibility, tool scope, cancellation semantics and output contract. A simulated transport cannot establish provider behavior.

There is no arbitrary external mutation node. Private registry reads are separate operator actions. The engine cannot authorize email, account changes, arbitrary scripts or publication. Adding an external write requires a durable occurrence ID, scoped authority, idempotency and independent readback. A local completion event alone would be insufficient.

## Headless distributions

The standalone CLI keeps regular modules on disk. The local bridge and tool server use the same private workspace contract as Studio. The command does not open a window or a port. The offline runner is a separate Python ZIP application. Its command parser accepts validation, digest inspection, rehearsal, dependency planning and one in-memory run. Its module inventory excludes the bridge, credentials, provider adapters, scheduler and registry. A checksum manifest describes each build. A trusted copy of the outer checksum is still required.

Both execution paths use the same graph validator, grant checks, expanded plan, ready-step selection, workers and output contract. A saved run acquires the worker lock and writes the dispatch before any worker starts. A one-shot run accepts no grants, uses a zero-call cap and keeps isolated snapshots under a process-local lock. It cannot resume, release a human gate or substitute for a durable journal. Missing file-lock support rejects durable engine construction. No fallback converts a request for a saved run into an in-memory run.

## Local trust boundary

The server binds IPv4 loopback. An ephemeral per-launch session value protects the API. Writes also require an exact origin, a custom header and JSON. The browser loads bundled scripts and styles. No analytics or public marketplace requests run at startup. Do not expose the server through a proxy. Anyone with access to the files or session can read data and act as the local operator.

[Private registries](REGISTRY.md) are an optional CLI surface. Review the repository identity, license, exact commit and package SHA before import. Inspection does not grant execution. A downloaded private graph remains sensitive even after revocation.

Studio screens some common credential patterns before sending model requests, saving graph definitions, recording proposals, exporting evidence and staging catalogs. It rejects suspected matches without quoting the data. This heuristic can miss credentials or block ordinary text. It cannot detect all private material, confirm license rights or prevent a user from copying sensitive files. Keep untrusted definitions and data separate from your production workspace.

The builder hides existing task settings by default. Labels, wiring, input types, package names, effects and digests remain visible. Choosing Codex and sending a message requests one proposal. The app binds a one-use ticket to the exact message and consumes it within five minutes. The sliders let the operator inspect the payload and opt into additional sharing. The account preference is separate from graph and receipt files. A saved proposal includes the full original graph, even if settings were withheld from the model. Saving is optional. The internal Python function `builder.propose` takes an invocation callback. A caller outside the app must obtain consent and control that callback itself.

The MIT license covers Studio source, native icon drawing code, bundled examples and screenshots. The Mac window relies on Apple system frameworks. Optional Codex and GitHub clients are separately installed. No model, authentication file, third-party CLI or private catalog belongs in either archive.

## Verify a source bundle or checkout

Run these commands at the root. The opt-in loopback test opens a temporary local server, checks the launcher, restarts the process and reads the previous result. Model and registry tests use synthetic responses.

```sh
/bin/zsh -n Clauck.command
CLAUCK_TEST_LOOPBACK=1 /usr/bin/python3 -B -m unittest discover -s studio
```

Only a full checkout contains the scheduler and these additional checks.

```sh
/usr/bin/python3 -B -m unittest discover -s tests
bash install.sh --dry-run --yes
```

Verify the installed browser separately with the [quickstart](../README.md). Check the selected account and billing controls before any live pilot. Keep release, adoption and migration decisions separate.

## Prepare a Mac preview

From a reviewed checkout or source bundle, use a new private directory.

```sh
work="$(mktemp -d)"
/usr/bin/python3 -B studio/package_mac.py "$work/first.zip"
/usr/bin/python3 -B studio/package_mac.py "$work/second.zip"
cmp "$work/first.zip" "$work/second.zip"
/usr/bin/ditto -x -k "$work/first.zip" "$work/source"
cd "$work/source/Clauck Studio"
/usr/bin/shasum -a 256 -c SHA256SUMS
CLAUCK_TEST_LOOPBACK=1 /usr/bin/python3 -B -m unittest discover -s studio
/usr/bin/python3 -B studio/build_mac.py "$work/build"
/usr/bin/ditto -x -k "$work/build/Clauck-Studio-Mac.zip" "$work/installed"
/usr/bin/codesign --verify --deep --strict "$work/installed/Clauck Studio.app"
```

The source ZIP has fixed entry order, timestamps, file permissions and a manifest. The native ZIP depends on the host toolchain. A normal build includes arm64 and x86_64. A smoke build targets the host architecture. The optional Codex adapter still requires its pinned Apple silicon CLI. Its ad hoc signature checks local integrity. It provides no publisher identity or notarization. Inspect the executable, icon, Info.plist and signing artifacts in addition to the source. Confirm that the files under `Contents/Resources` match the reviewed source manifest. Test graph editing, a decision, a save, restart and an offline replay. Use the [manual checklist](USABILITY.md) to record what a person can do independently. Keep signing, publishing and migration decisions separate.
