# Studio architecture

Studio is an optional local layer. The legacy scheduler tracks job launches and calls a full-trust runner. That behavior is unsuitable for importing untrusted definitions and resuming human decisions. Studio retains local files and dependency composition, with a separate contract and no automatic scheduler bridge.

## One representation

The canvas, outline, JSON editor and conversational drafts share format 1. The browser can hold incomplete edits. The server validates before save, pin or run. A node has one output. A wire declares its source, destination, input port, type and condition. Child references carry canonical SHA-256 pins. Validation rejects unknown fields, conflicting pins, accidental cycles, disconnected operations, incompatible ports, excessive depth and more than 256 expanded node instances. See [examples.py](examples.py) for complete definitions.

A new run freezes the graph, typed values and grants. A cycle instance uses a distinct path even when another instance has the same definition. An instance can only receive the grants reviewed at the root. Built-in transforms have no ambient command authority. The only model capability is inference.

## State and recovery

[The engine](ENGINE.md) holds an exclusive worker lock per run. Short state transactions use a separate file lock. A transaction persists the event history and current snapshot in a temporary file, syncs it and replaces the prior file. A checksum detects accidental edits. The journal contains sensitive plaintext. Keep it on a trusted local filesystem.

The adapter boundary accepts a prompt, a closed schema and a cancellation callback. It returns structured data and provenance. Provider details live in [the Codex adapter](ADAPTER.md). A future adapter must explicitly enforce its own eligibility, tool scope, cancellation semantics and output contract. A simulated transport cannot establish provider behavior.

There is no arbitrary external mutation node. Private registry reads are separate operator actions. The engine cannot authorize email, account changes, arbitrary scripts or publication. Adding an external write requires a durable occurrence ID, scoped authority, idempotency and independent readback. A local completion event alone would be insufficient.

## Local trust boundary

The server binds IPv4 loopback. An ephemeral per-launch session value protects the API. Writes also require an exact origin, a custom header and JSON. The browser loads bundled scripts and styles. No analytics or public marketplace requests run at startup. Do not expose the server through a proxy. Anyone with access to the files or session can read data and act as the local operator.

[Private registries](REGISTRY.md) are an optional CLI surface. Review the repository identity, license, exact commit and package SHA before import. Inspection does not grant execution. A downloaded private graph remains sensitive even after revocation.

## Verify a checkout

```sh
/usr/bin/python3 -B -m unittest discover -s studio
/usr/bin/python3 -B -m unittest discover -s tests
bash install.sh --dry-run --yes
```

The Python suites use synthetic model and registry responses. Verify the installed browser separately with the [quickstart](../README.md). Check the selected account and billing controls before any live pilot. Keep release, adoption and migration decisions separate.

## Prepare a Mac preview

From a reviewed source checkout, run `/usr/bin/python3 -B studio/package_mac.py /tmp/studio-preview.zip` with a new output path. Build a second copy and compare the digests. Extract the ZIP into a new directory. In the extracted folder, run `shasum -a 256 -c SHA256SUMS` and the Studio tests. Verify launch, editing, a human gate and evidence replay. Keep personal workspaces, credentials, private definitions and the legacy scheduler outside this bundle. The archive contains source. It is not a signed or notarized application.
