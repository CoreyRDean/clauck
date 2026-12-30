# Studio guide

## Launch a private workspace

Open the [locally built Mac app](../README.md#start-locally) or run `./Clauck.command` from the checkout or source bundle. In the app, use **File → Open Graph** to inspect a file, **Command-S** to save and **Command-I** for the inbox. Save your graph and pending forms before switching sessions or quitting. If Studio cannot confirm a save, check the last saved snapshot before continuing.

For the browser launcher, add `--open /path/to/graph.json` to select a graph. Use `--no-open` to print a local address without opening the browser. Open the entire address in a private browser window on the same Mac. Keep its fragment private. Closing a tab leaves the server running. Control-C stops the server after active workers settle.

Studio requires an owner-only home. If a shared directory causes an error, select a new private directory. Do not put journals in a public checkout. For backup or rollback, stop Studio, preserve the whole home, then open a separate copy with `--home`. The old scheduler has a different installation and home.

## Choose how far to go

Right-click a top-level step on the canvas or in Outline. With the keyboard, focus the step and press Shift–F10.

- **Try this step safely** previews the step and its inputs locally. You can supply sample answers. It never requests a model or saves a run. An unrelated Check with no wires can stay unfinished.
- **Run to here** prepares a new run through the selected step. Check the inputs, included steps and permissions. Only **Start run** or **Step once** begins the run. Conditions can skip the target. Both the original graph and the selected part must validate. If an output would start other work inside a pinned Cycle, Studio asks you to rehearse instead.
- **Package a branch** makes a reusable Cycle. You review it before saving.

## Review a permanent hold

Keep the hold pending if you are unsure. The installed Mac app looks for other Studio copies, common workers and loaded jobs for the current user. It checks when you open the review and before and after Mac confirmation. A loaded scheduler can run again even if it is idle. A custom launcher or a later start can escape the check. Save work before you close another copy. Leave other people's work alone.

If a check is incomplete, leave the hold in place. **Check again** takes a new snapshot without stopping anything. The review cannot prove a past result or cost. A permanent decision keeps requests and model schedules blocked.

## Edit a Cycle

Open **Graphs**. Search by graph name, version, step or snapshot ID. Choose **My graphs** to hide examples. Check the diagram and the input and output names. If you see several snapshots, select the version you want. Press Return or choose **Open graph**. You can also choose **New graph**.

Use **Make a Copy** or **File → Save As…** (⇧⌘S) before experimenting. Give the copy a new name. The copy has separate saves and retains each pinned Cycle. A pending prompt stays in the editor. To keep a proposed change separately, choose **Save as copy…** in the builder.

Save creates a content-addressed snapshot. **JSON** opens the whole definition, including pinned children. Download it for reuse. Import displays the candidate before you apply it. Treat prompts, instructions and fixture data as untrusted.

Drag a node to move it. Drag an output to the next node. Select a wire to give the destination port a unique name. Branch a Boolean wire by changing **Follow wire** to true or false. A join waits for every predecessor and reads the active ports. If all incoming paths skip, the join skips too. Arbitrary back edges fail validation. Use a loop for bounded repetition.

Select **Outline** to reach nodes and wires without a pointer. Use **Connect** in the inspector to add a wire. Arrow keys move a selected node. Hold Shift for ten-pixel increments. Press F to fit, Command-Z to undo and Shift-Command-Z to redo. Keep focus inside the graph or outline for graph shortcuts. Open the keyboard menu for more controls. Conditions `only-true` and `only-false` require a matching input before the step can use its other ports.

**Fork to edit** creates a distinct child definition. **Pin to parent** changes only the selected instance. The parent must validate. Undo before saving or reopen a previous parent snapshot to roll back. Running instances retain their original graph.

## Describe a change

The local parser supports a short sequence of text operations. Try these requests in order.

1. `Trim text, uppercase it, then ask for approval`
2. `Rename step1 to Clean`
3. `Add a human gate`

Unknown local commands leave the draft unchanged. Select **Codex** for free-form requests. For example, ask for a text input, a trim step, a check for blank text and a human review. Then ask to count the trimmed characters in parallel.

Press Return or choose the arrow to send one request. The first send checks your personal account and remembers Codex in this private workspace. It sends your prompt, layout, labels, port names and package summaries. A clarification includes the previous question and request. Studio leaves out run history, child definitions and existing node settings. Open **Settings** to change the reserve (0–99%), opt into Codex credits, check access or forget the provider. Credit spending requires a separate choice. Shared usage can cross the included limit during a turn.

To supply an exact list for one new ZIP step, name the new step and its sources as shown below. Put the JSON list on the last line.

```text
New script packet receives note as draft. Use op documents. Set the exact JSON below.
{"version":1,"documents":{"00-START.md":"/draft"}}
```

Check the file count below the request. Studio checks the names and known field types on this Mac while you type. Use **Show in draft** to select a file name that needs a change. Studio sends the source IDs, port names and count in place of the list. It restores your exact list in the proposed graph. New steps and open-ended input fields still need validation when the proposal or data arrives. If the graph fails validation, **Ask Codex to fix this** sends one fresh request with a fixed reminder about the failed rule. It does not resend the rejected response.

For an optional preview before sending, use these steps.

1. Choose the sliders beside the arrow, then **Exact prompt and output schema**. Check the proposed message.
2. Enable **Include editable node settings** only to send current prompts, form definitions or rules. Settings over 1,024 bytes stay local. Hidden settings appear as digests. The model must preserve those references to keep the existing configuration.
3. Decide separately whether to **Keep a private proposal receipt**. This saves the full original graph, request and exact reply on disk. With the option off, copy or apply the proposal before closing the session.
4. Choose **Send one turn**. The preview expires after five minutes. Studio checks the reviewed message and consumes the confirmation once. Studio retains your prompt on failure. Check usage before retrying an uncertain request.
5. Check **Exact changes**, especially removed gates, routes, pins, prompts and grants. Ask a follow-up or choose **Discard** or **Apply revision**. To revisit a saved receipt, open **Graphs → Local proposals**. Reopening verifies the recorded reply without another turn.

The preview applies to a single builder request. Grants and caps for a running Cycle are separate. Read [eligibility and cost](ADAPTER.md#eligibility-and-cost) first.

## Operations

| Kind | Contract |
| --- | --- |
| Input | Supply a text, Boolean, number, object or array at launch. |
| Script | Choose an action and enter only the values it needs. Insert fields into a template, match examples, combine actions or choose files for a ZIP. Scripts have no shell or filesystem access. |
| Check | Assert nonempty, equals, contains, a schema or a source inventory. Forward the value on success. |
| Loop | Choose a text action or a whole Cycle. Set a limit from 0 to 25. Zero passes the input through. A text action can stop early when a phrase appears. Missing it at the limit fails the step. A Cycle must preserve its input type and repeats a fixed number of times. |
| Agent | Define instructions and unique output fields. Use **Set output types** for numbers, arrays, nested objects and constraints. The default fields are strings. |
| Review | Connect the target agent directly. Enter one criterion per line. A fresh assessment must quote the reviewed output for each decision. |
| Human | Ask for an approval or collect a typed response. See [Human Gates](GATES.md) for the form designer, comparison cards and independent drafts. |
| Cycle | Pin a graph with one input and one terminal node. Output types must match the child. |

Use `join` with a delimiter, `collect` for a named object, `field` with a key, or `template` with placeholders such as `{headline}`. A template cannot run code. A missing placeholder stops the step, including when its source branch skips. `fixture` reads a fixed JSON map from a text key to an object. A missing key fails locally. `bundle` produces a byte count, SHA-256 and documents for a reproducible local ZIP. It writes nothing. Use `packet.bundle(documents)` to reconstruct the bytes. The journal export is a separate archive.

See the [node reference](NODES.md) for validation, program examples, document maps and review context.

## Resume or review

**Check Codex access** may contact OpenAI. A check starts no model turn. **Maximum model attempts for this run** defaults to one pass over the model steps. Each criterion, model-designed form, retry, revision or failed preflight uses an attempt when scheduled. Start at zero to inspect a hold. At the limit, use **Add attempts** to approve a specific increase. A run limit controls how many steps Studio starts. It cannot enforce account billing or measure provider retries.

### Watch a run

Choose **Runs**. The count shows active runs. Use **Active** for work in progress, **On hold** for paused runs and decisions, or **History** for completed, rejected and stopped runs. Search by name, status or run ID. Selecting a run opens its recorded graph. **Return to editor** restores your draft.

- **Following** tracks the current step, including steps inside a pinned Cycle. Select any node to stay there. Choose **Follow step** to follow progress again.
- **Inputs** shows the supplied value or each connected port and its source version. Select a source to inspect it. Previous attempts, inactive branches, pending data and unavailable versions have separate labels.
- **Output** shows the value once the step finishes. **Log** lists committed events with their time, attempt and review criterion when available. Select **Whole run** for the full sequence. The log records checkpoint events. It does not stream a model's private reasoning.
- Choose **Step once** when starting a run. Each **Step** dispatches at most one ready step or review criterion. Skips can settle without work. **Pause** lets current steps finish. **Resume** continues all eligible branches.
- **Stop** cancels future work and discards late results. Already reserved calls can still reach a provider. If the worker stopped unexpectedly, **Recover checkpoint** records the interruption without retrying. Check possible account use and external effects before retrying an uncertain step. A lost response may have used capacity.

A review rejection requires a revision. Select the failed reviewer and supply instructions. Changing a reviewed result invalidates dependent decisions. Unrelated branches keep their outputs. A human approval applies only to that version of the displayed candidate. It does not establish legal identity or authorize an external action.

After completion, **Download reviewed ZIP** retrieves a specific approved bundle when the graph produced one. **Download ZIP** under **Private evidence** includes all inputs, notes, earlier revisions and responses. **Save verified copy** writes a private evidence ZIP inside the workspace and checks the file. **Recheck copy** repeats that check without writing another ZIP. Copy the displayed digest separately. To verify offline, replace the example path with your evidence file. Replace `DIGEST` with the SHA-256 you kept separately.

```sh
/usr/bin/python3 -B studio/packet.py "$HOME/Studio Review/evidence.zip" --verify DIGEST
```

Verification checks the manifest, journal structure, typed outputs, source versions, decisions and deterministic results. It cannot authenticate a dishonest local writer, establish semantic truth or repeat remote calls. Treat the archive as sensitive.

## Read a completed run on another Mac

Choose **File → Open Evidence ZIP** in the app or **Runs → Open evidence ZIP** in the browser. Select the original private evidence ZIP for a completed run. A reviewed document ZIP alone has no journal. The reader accepts evidence files up to 3 MB. For a larger archive use the offline command above.

If you kept the SHA-256 separately, paste it and choose **Match digest and check**. Without that value, **Check contents** tests internal consistency only. The reader checks the manifest, graph, decisions and journal and recomputes deterministic outputs. Nothing is installed. No model calls run.

In **Overview**, compare the recorded approval with the separate document ZIP. Expand **Read approved documents** to inspect the recorded content. Use **Checks** to search current or superseded reviews. **Decisions** lists actions and notes. **Steps** shows individual results. **Journal** shows the original record. Close the reader to return to the same work.

The reader trusts neither the reported identity nor the quality of a decision. The displayed counts come from the file. A simulated run can pass all consistency checks. Keep both archives private.

## Inspect older jobs

Use an owner-only folder outside the checkout. The examples use `Studio Review` in your home folder. Copy the selected Markdown files there first. Run the commands from the checkout or source bundle.

```sh
private="$HOME/Studio Review"
/usr/bin/python3 -B studio/legacy.py "$private/sample.md"
```

The default output gives counts and a digest. Use `--archive "$private/inspection.json"` to write a new private record. The disabled inspection record preserves original bytes, ordered dependency entries and trigger text. It reports unsupported fields. It cannot run or install jobs. Keep its output private. Rebuild a job as a new Cycle only after reviewing its effects. Leave live schedules alone.

To compare a producer graph, select only the root and every reachable producer. The filenames must match the job names. For example, if `summary` depends only on `notes`, run these commands from the checkout or source bundle.

```sh
private="$HOME/Studio Review"
/usr/bin/python3 -B studio/shadow.py --root summary --archive "$private/comparison.json" \
  "$private/notes.md" "$private/summary.md"
/usr/bin/python3 -B studio/shadow.py --verify DIGEST "$private/comparison.json"
```

Replace `DIGEST` with the returned SHA-256. Keep the digest separately. Review `layers`, `edges`, `timeouts` and `diagnostics` in that private file. It includes the original bytes. The comparison supports bare producer names and inline entries such as `{name: notes, timeout_seconds: 60}`. It refuses partial input and ambiguous producer declarations. Trigger text and unsupported fields are for inspection only. It cannot predict execution results, convert jobs or switch schedules.

## Check source fidelity

Have the source custodian place nonempty UTF-8 Markdown or text files in `originals` under the private folder. Keep the inventory outside `originals`. Run the first command and keep the printed SHA-256 independently.

```sh
private="$HOME/Studio Review"
/usr/bin/python3 -B studio/intake.py "$private/originals" "$private/inventory.json"
```

Replace `DIGEST` with the independently retained SHA-256 before verifying.

```sh
/usr/bin/python3 -B studio/intake.py "$private/originals" "$private/inventory.json" --verify DIGEST
```

The verification command reports the verified count and digest. Reading files is a point-in-time check. Stop writers before capture. Compare again before a decision. A document missing from both the inventory and the directory remains unknown.

### Compare the selection in Studio

Connect an object input directly to a **Check** step with operation `sources`. A pinned Cycle may contain that check. Choose **Run**.

1. In **Input method**, choose **Check against inventory**. Enter your request and select the original files together.
2. Select the original inventory JSON. Paste the SHA-256 you kept separately. If the check pins that digest in **Inventory SHA-256**, Studio fills the field and locks it.
3. Choose **Check selected files**. Read the comparison and originals. Confirm the expected and measured inventory digests. An edit requires a new check.

The picker compares names and bytes. It cannot read the original permissions or detect an omission from both the selection and the inventory. Use the Terminal procedure to compare file modes. An expected digest in an input is a claim. A graph pin supplies a separate check.

**Select documents** makes a local inventory of the selection alone. That option is unavailable for a pinned inventory. **Prepared JSON** accepts a private input assembled earlier. Before a model can start, Studio checks root collections wired directly to source checks, including those inside a child. For later transformations, connect the check upstream of each step that needs the verified data.

## Choose files for a ZIP

Connect one or more inputs to a **Script**. Choose **Choose files for a ZIP → Edit files…**. For each file, select an input and give it a name. Use a name such as `Notes.md`, `Plan.txt` or `Data.json`. For a field inside an object, enter a path such as `notes.summary`. Leave the path empty to include the whole input. Use JSON for objects, numbers, lists and true or false values.

Studio adds `START-HERE.md` and `manifest.json`. Choose distinct names even if their capitalization differs. Select **Apply changes** to check the list. Then validate the complete graph. A field in an open object can still be missing at run time.

## Write a bounded transform

Select **Script** and connect a text input named `title`. For one action, try **Trim whitespace**. For several actions, choose **Combine several actions → Edit actions…**. Each step can use the input and values from earlier steps. Choose **Result** and **Apply changes**. Studio sets the output type. Undo restores the previous configuration.

To try this exact example, open **Advanced**, replace the configuration and choose **Back to editor**. Review the steps before you apply them.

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

## Take a fictional exhibit through two approvals

Open **Graphs → Exhibit labels**. Each of the two drafts and two independent checks uses one model turn. Use the [adapter guide](ADAPTER.md) to check eligibility first. For an offline example with a real human decision, use **Reading rehearsal** instead.

1. **Record the source.** Use `Tin lighthouse` for the name. For the collector paragraph try `The collector remembers a red tin lighthouse on the kitchen shelf. The maker and year are unknown.` The two local checks require nonempty input.
2. **Read the brief.** A separate reviewer gets the original inputs and the draft. Look for invented names, dates or claims of ownership. An assessment is a separate call to the same model family. It cannot establish authenticity.
3. **Approve the brief for drafting only.** Check the original words under **Sources**. **Request changes** retires the affected judgments. A revision requires extra attempts. Check the run limit before granting them. **Reject** ends this run.
4. **Check the label.** A new draft uses the source and the approved brief. A separate review checks the quote, attribution, length and uncertainty. The reviewer can still miss mistakes. Read the label yourself.
5. **Inspect the exact copy.** Review the mapped files and digest before deciding. Revising this label keeps the earlier brief approval. Final approval permits a local copy. **Download reviewed ZIP** saves the reviewed documents. The separate **Private evidence** archive also contains earlier drafts, notes and decisions. No step publishes the label.

## Check a shared dependency

Select a pinned node and choose **Find uses of this pin**. Inspect the current definition, saved versions and run snapshots in this workspace. Follow the node names from left to right in each path. Repeated calls count as one structural reference per node. The report flags unreadable records. It cannot see unrelated workspaces, exported files or another person's copies.

**Fork to edit** creates a separate draft. **Pin to parent** updates just the selected instance. Save the parent to retain that change. Reopening an earlier parent version restores its original pins. Existing runs keep the graph used at their start.

## Explore a plan before deciding

Choose **Graphs → Reading rehearsal**, select **Run** and enter a title. This example needs no model. At the decision open **Roadmap**. Select a task or follow a **Needs** or **Unlocks** link. **List** gives the same tasks in scheduled order. The estimate uses relative points and one slot per owner. It does not predict a delivery date.

Select **Hold Choose**. Three tasks depend on that choice, including the choice itself. The room setup can still start. This simulation does not change the run. To keep feedback, select a task and choose **Reference task in note**. Write your comment after the reference. **Save for later** keeps the draft. **Export feedback** saves the entire private note with the run, graph, candidate, analysis versions and task IDs. It sends nothing and makes no decision. Only **Request changes** on a revisable decision passes the note to the author.

After approval, download the private evidence ZIP and open it through **All runs → Open evidence ZIP**. Its **Roadmap** tab lets you revisit the projection. Feedback in the reader lasts only while the view is open. Export before closing. The feedback file identifies the evidence ZIP by digest.

A map appears for each contributing `dependencies` operation whose result Studio can reproduce. The reader shows the final projections from the completed run. A pasted task list alone cannot create a map. If additional display data would exceed 2 MB, inspect the full journal for that projection.

## Bring a source collection to a gate

Check the file list and the independently stored inventory digest first. Put the exact task description and authorized scope in a separate UTF-8 file named `request.md`. Replace `DIGEST` with the SHA-256 you retained when you created the inventory.

```sh
private="$HOME/Studio Review"
/usr/bin/python3 -B studio/intake.py "$private/originals" "$private/inventory.json" --verify DIGEST \
  --request-file "$private/request.md" --output "$private/input.json"
```

This creates a private copy with the task, texts, hashes and a clipping control. Keep it outside the source directory. Connect an object input to a **Check** node. Choose **Verify source files**. Put the independent inventory digest in **Inventory SHA-256** to pin the expected set. An empty argument checks internal consistency only. The inventory covers the original source files. Keep the task file and the printed input digest separately.

For a source check without a pinned inventory, select **Run → Select documents**. Enter the task, select all files together and choose **Check selected files**. The local comparison covers only the selection. To detect omissions from the original folder, use the independently pinned inventory. For a previously prepared input, choose **Prepared JSON** if offered, then **Load from a local file**. The editor sends the text to your local server. An agent step also sends its supplied input to the selected model when authorized. Review the model call estimate and each decision before granting inference. Branches can skip turns. A correction requires additional turns.

Before a decision, repeat the source check against the original folder. If the folder or task changed, start a new run with a reviewed input. Studio cannot observe external files after you load a snapshot. At a gate, inspect the candidate, original inputs, changes and assessments. Use **Save for later** or **Save & next** to preserve an unfinished response. The optional [decision window](GATES.md#set-a-decision-window) applies to approvals and forms. If it expires, the step keeps waiting. Choose **Renew window** in **Inbox** and review the item again before you decide.
