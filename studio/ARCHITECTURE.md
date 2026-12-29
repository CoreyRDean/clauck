# Studio architecture

Studio is an optional local layer. The legacy scheduler tracks job launches and calls a full-trust runner. That behavior is unsuitable for importing untrusted definitions and resuming human decisions. Studio retains local files and dependency composition, with a separate contract and no automatic scheduler bridge.

The native shell uses Swift, AppKit and WebKit. It starts the same local service as the browser launcher, receives a private loopback URL over a pipe and owns that child process. Native save confirmation uses a main-frame message and the server snapshot digest. A normal close waits for checkpoints. After a crash, inspect the run before continuing.

## One representation

The canvas, outline, JSON editor and conversational drafts share format 1. The browser can hold incomplete edits. The server validates before save, pin or run. A node has one output. A wire declares its source, destination, input port, type and condition. Child references carry canonical SHA-256 pins. Validation rejects unknown fields, conflicting pins, accidental cycles, disconnected operations, incompatible ports, excessive depth and more than 256 expanded node instances. See [examples.py](examples.py) for complete definitions.

A new run freezes the graph, typed values and grants. A cycle instance uses a distinct path even when another instance has the same definition. An instance can only receive the grants reviewed at the root. Built-in transforms have no ambient command authority. The only model capability is inference.

## State and recovery

[The engine](ENGINE.md) holds an exclusive worker lock per run. Short state transactions use a separate file lock. A transaction persists the event history and current snapshot in a temporary file, syncs it and replaces the prior file. A checksum detects accidental edits. A separate head tracks the last committed digest. Missing or stale receipts block automatic repetition. See [recovery limits](ENGINE.md#request-identity-and-decision-scope). The journal contains sensitive plaintext. Keep it on a trusted local filesystem.

The adapter boundary accepts a prompt, a closed schema and a cancellation callback. It returns structured data and provenance. Provider details live in [the Codex adapter](ADAPTER.md). A future adapter must explicitly enforce its own eligibility, tool scope, cancellation semantics and output contract. A simulated transport cannot establish provider behavior.

There is no arbitrary external mutation node. Private registry reads are separate operator actions. The engine cannot authorize email, account changes, arbitrary scripts or publication. Adding an external write requires a durable occurrence ID, scoped authority, idempotency and independent readback. A local completion event alone would be insufficient.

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
