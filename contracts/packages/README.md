# Portable Cogs and Cycles

This directory holds a local preview of `clauck-release-1`. [Two garden labels](fixtures/garden-labels-1.0.0.json) uses the same **Clean a label** Cog twice. Trim the seed and harvest labels independently. The model-assisted examples add an instruction dependency. You can inspect all six without a model call, login or runtime connection.

In the matching Studio preview, open **Graphs → Cycle Library → Store preview**. **Match a download…** selects a built-in example only if every byte matches. Review the license, included definitions, destination and missing setup before you save. You can cancel without changing the graph. Saving the exact skill text and starting a run are separate choices. A browser can inspect the release. Native Windows and Linux clients remain unverified.

## Check the files

Run from the repository root with the system Python 3. Use a matching Studio source tree or the `studio` resources of a private test build for the last two commands.

```sh
/usr/bin/python3 -ISB contracts/packages/fixtures.py
/usr/bin/python3 -ISB -m unittest discover -s contracts/packages -p 'test_*.py'
/usr/bin/python3 -ISB contracts/packages/check_studio.py ../clauck-studio/studio
/usr/bin/python3 -ISB registry/build_index.py ../clauck-studio/studio
```

The generator compares the original files by default. To prepare a separate set, use `fixtures.py --out` with an empty directory. To review a different index, give `build_index.py --out` a new file path. A changed public example needs a new release and a new review. Keep existing versions available to their consumers.

## What a reader verifies

| Field | Rule |
| --- | --- |
| File | UTF-8 JSON. Use the exact output of `clauck_release.encode` with sorted keys, compact separators and no trailing line break. Reject duplicate keys, floating-point numbers and unknown fields. |
| `format`, `root`, `members` | Match the format. Resolve the selected root to a member. Verify all reachable members and reject extra ones. The current reader accepts up to 256 members and applies Studio's 2,000,000-byte limit to the file and expanded graph. |
| `identity`, `license` | Keep source, namespace, name, kind, version, license identifier and notice with each member. A hash can detect a change. It cannot establish authorship or the right to distribute. |
| `runtime`, `ports`, `graph` | Compare declared features and typed ports with the actual graph. A Cog holds one action. A Cycle pins each agent as a Cog. The preview accepts inputs, nested Cycles, selected text or collection transforms and structured agents. Reject unsupported nodes. |
| `locks` | Resolve each nested step by its own location and release pin. Refuse a missing child, recursive use, mismatched native pin or incompatible graph. Never fall back to the newest version. |
| `needs` | Declare the model, source tools, connection slots, exact skill references, secret requirements and possible effects. Keep actual accounts, credentials, permissions and run records local. |

The **file SHA-256** identifies the download. A **release pin** hashes one encoded definition, including the dependency locks. A **native graph pin** identifies the expanded Studio graph. Compare like with like. Pass the trusted root to `read(..., expected=..., validate=...)` and supply the matching native graph validator before use. A successful parse alone gives no authority to run anything.

[Setup checks](clauck_setup.py) exercise synthetic profiles, permissions, skill snapshots, secret availability and model choices. They make no remote calls. Recheck the selected use, actor, revision, scope, tool and requested effect before an operation. A missing selection stays unresolved. A matching name alone cannot replace a pinned skill. Model charges and external effects depend on a separately approved run.

## Compatibility

Use [the local registry rehearsal](../../registry/README.md) to test publication rules. The preview examples use a fictional source. Keep legacy graph JSON and private registry entries on their existing readers. Do not interpret an unknown release as a graph or silently rewrite it. Keep the original bytes and report the unsupported format or missing prerequisite. An upgrade needs its own review. Existing references retain the earlier pins.
