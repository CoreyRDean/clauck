# Studio guide

## Launch a private workspace

Run `./Clauck.command` from the repository root. Use `--no-open` to print a local address without opening the browser. Open the entire address in a private browser window on the same Mac. Keep its fragment private. Closing a tab leaves the server running. Control-C stops the server after active workers settle.

Studio requires an owner-only home. If a shared directory causes an error, select a new private directory. Do not put journals in a public checkout. For backup or rollback, stop Studio, preserve the whole home, then open a separate copy with `--home`. The old scheduler has a different installation and home.

## Edit a Cycle

Start with a graph in **Graphs** or choose **New graph**. Save creates a content-addressed snapshot. **JSON** opens the whole definition, including pinned children. Download it for reuse. Import displays the candidate before you apply it. Treat prompts, instructions and fixture data as untrusted.

Drag a node to move it. Drag an output to the next node. Select a wire to give the destination port a unique name. Branch a Boolean wire by changing **Follow wire** to true or false. A join waits for every predecessor and reads the active ports. If all incoming paths skip, the join skips too. Arbitrary back edges fail validation. Use a loop for bounded repetition.

Select **Outline** to reach nodes and wires without a pointer. Use **Connect** in the inspector to add a wire. Arrow keys move a selected node. Hold Shift for ten-pixel increments. Press F to fit, Command-Z to undo and Shift-Command-Z to redo. Open the keyboard menu for more controls.

**Fork to edit** creates a distinct child definition. **Pin to parent** changes only the selected instance. The parent must validate. Undo before saving or reopen a previous parent snapshot to roll back. Running instances retain their original graph.

## Describe a change

The local parser supports a short sequence of text operations. Try these requests in order.

1. `Trim text, uppercase it, then ask for approval`
2. `Rename step1 to Clean`
3. `Add a human gate`

Unknown commands leave the draft unchanged. Codex mode can propose more complex changes. It sends the current root graph, a package summary and your request to the selected personal route after confirmation. It does not send run history. A follow-up can edit a pending proposal. Check the full diff, especially prompts, branches, gates and inferred permissions. Discard a proposal if a question remains unresolved.

## Operations

| Kind | Contract |
| --- | --- |
| Input | Supply a text, Boolean, number, object or array at launch. |
| Script | Select a built-in operation. No shell, Python source or filesystem access. |
| Check | Assert nonempty, equals or contains. Forward the value on success. |
| Loop | Choose trim, upper, lower or append. Set a maximum from 0 to 25. An optional substring stops early. Missing it at the limit fails the step. |
| Agent | Define instructions and unique output fields. The model must return exactly those string fields in an object. |
| Review | Connect the target agent directly. Enter one criterion per line. A fresh assessment must quote the reviewed output for each decision. |
| Human | Read a candidate, approve, reject or leave it waiting. Select an upstream agent to allow revision. |
| Cycle | Pin a graph with one input and one terminal node. Output types must match the child. |

Use `join` with a delimiter, `collect` for a named object, `field` with a key, or `template` with placeholders such as `{headline}`. A template cannot run code. A missing placeholder stops the step, including when its source branch skips. `fixture` reads a fixed JSON map from a text key to an object. A missing key fails locally. `bundle` produces a byte count, SHA-256 and documents for a reproducible local ZIP. It writes nothing. Use `packet.bundle(documents)` to reconstruct the bytes. The journal export is a separate archive.

## Resume or review

Use **Step once** to stop after one node attempt. Continue from **Runs**. Pause allows current work to settle. Cancellation discards late results. If a process stopped during inference, inspect the uncertain attempt and account usage before deciding whether a new attempt is appropriate. A lost response may have used capacity. Never treat a successful process exit as an external receipt.

A review rejection requires a revision. Select the failed reviewer and supply instructions. Changing a reviewed result invalidates dependent decisions. Unrelated branches keep their outputs. A human approval applies only to that version of the displayed candidate. It does not establish legal identity or authorize an external action.

After completion, choose **Download private evidence**. Copy the displayed digest separately. To verify offline, substitute your filename and digest.

```sh
/usr/bin/python3 -B studio/packet.py evidence.zip --verify "$DIGEST"
```

Verification checks the manifest, journal structure, typed outputs, source versions, decisions and deterministic results. It cannot authenticate a dishonest local writer, establish semantic truth or repeat remote calls. Treat the archive as sensitive.

## Inspect older jobs

```sh
/usr/bin/python3 -B studio/legacy.py sample.md
```

The default output gives counts and a digest. Use `--archive private.json` to write a new private record. The disabled inspection record preserves original bytes, ordered dependency entries and trigger text. It reports unsupported fields. It cannot run or install jobs. Keep its output private. Rebuild a job as a new Cycle only after reviewing its effects. Leave live schedules alone.

To compare the producer graph of a few jobs, copy their Markdown files into an isolated folder. Select only the root and every reachable producer. The filenames must match the job names. For example, if `summary` depends only on `notes`, run these commands from the checkout or source bundle.

```sh
/usr/bin/python3 -B studio/shadow.py --root summary --archive comparison.json notes.md summary.md
/usr/bin/python3 -B studio/shadow.py --verify DIGEST comparison.json
```

Replace `DIGEST` with the returned SHA-256. Keep the digest separately. Review `layers`, `edges`, `timeouts` and `diagnostics` in that private file. It includes the original bytes. The comparison supports bare producer names and inline entries such as `{name: notes, timeout_seconds: 60}`. It refuses partial input and ambiguous producer declarations. Trigger text and unsupported fields are for inspection only. It cannot predict execution results, convert jobs or switch schedules.

## Check source fidelity

Give the source custodian a folder of nonempty UTF-8 Markdown or text files. Keep the inventory outside that folder.

```sh
/usr/bin/python3 -B studio/intake.py originals inventory.json
/usr/bin/python3 -B studio/intake.py originals inventory.json --verify "$INVENTORY_SHA"
```

Keep the first digest independently. The second command reports the verified count and digest. Reading files is a point-in-time check. Stop writers before capture. Compare again before a decision. A document missing from both the inventory and the directory remains unknown.

## Write a bounded transform

Select **Script**, set the operation to **program**, and choose **object** as the output. Connect one text port named `title`. Paste this JSON into **Argument**.

```json
{
  "version": 1,
  "steps": [
    {"let":"clean","op":"trim","args":["title"],"type":"text"},
    {"let":"length","op":"count","args":["clean"],"type":"number"},
    {"let":"card","op":"record","args":["clean","length"],"type":"object"}
  ],
  "result":"card"
}
```

Each step binds a new name. Operands refer to existing names, except for `literal`, which takes a single JSON value. Other operations are `field`, `upper`, `lower`, `concat`, `add`, `equals` and `array`. Values must match their declared types. The program permits at most 32 steps and 2 MB of intermediate results. No imports, file operations or network calls are available.

## Bring a source collection to a gate

Check the file list and the independently stored inventory digest first. Put the exact task description and authorized scope in a separate UTF-8 file.

```sh
/usr/bin/python3 -B studio/intake.py originals inventory.json --verify "$INVENTORY_SHA" \
  --request-file request.md --output input.json
```

This creates a private copy with the task, texts, hashes and a clipping control. Keep it outside the source directory. Connect an object input to a **Check** node. Set its operation to **sources**. Put the independent inventory digest in **Argument** to pin the expected set. An empty argument checks internal consistency only. The inventory covers the original source files. Keep the task file and the printed input digest separately.

Select **Run**, then **Load from a local file** to choose the input. The editor sends the text to your local server. An agent step also sends its supplied input to the selected model when authorized. Review the model call estimate and each decision before granting inference. Branches can skip turns. A correction requires additional turns.

Before a decision, repeat the source check against the original folder. If the folder or task changed, start a new run with a reviewed input. Studio cannot observe external files after you load a snapshot. At a gate, **Read artifact and checks** shows the exact candidate, upstream assessments and any private review ZIP. **Decide later** keeps the hold. An optional approval window expires after the configured number of seconds. Refresh the run, renew the window and review the candidate again.
