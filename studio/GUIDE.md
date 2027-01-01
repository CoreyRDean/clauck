# Studio guide

## Bring a process from a conversation

The [Studio guide for agents](../skills/clauck/SKILL.md) can help you set up Studio and make a Cycle from your conversation. Ask for `/clauck it` in Claude Code or `$clauck it` in Codex. You can also use the [setup guide](../skills/clauck/references/setup.md) directly. This skill lives in your agent host. Skills pinned to Cogs are separate.

### Check a Cycle file

Get the JSON file and the full digest from the person or agent who reviewed it. Use a fresh editor or finish your current work first. Choose **JSON → Review a Cycle…**, select the file, paste the digest and choose **Check file**. Studio compares the definition and every embedded Cycle. A match confirms the content. It cannot confirm authorship, tool access or the outcome. Check the steps and possible effects. Choose **Open as new draft** to edit a separate copy. Save it when ready. Cancel leaves the canvas unchanged.

From a matching source folder, use `./Clauck.command --open /absolute/cycle.json --review-digest DIGEST --home /absolute/new-review`. Choose an unused directory under a private parent. Studio opens an unsaved draft in a new browser workspace. Compare **Cycle ready for review** with the full digest. If the file changed or the directory already exists, Studio stops. Keep the original and check which version you meant to use.

## Launch a private workspace

Open the [locally built Mac app](../README.md#start-locally) or run `./Clauck.command` from the checkout or source bundle. In the app, use **File → Open Cycle…** to inspect a file, **Command-S** to save and **Command-I** for the inbox. Save your Cycle and pending forms before switching sessions or quitting. If Studio cannot confirm a save, check the last saved snapshot before continuing.

For the browser launcher, add `--open /path/to/graph.json` to select a graph. Use `--no-open` to print a local address without opening the browser. Open the entire address in a private browser window on the same Mac. Keep its fragment private. Closing a tab leaves the server running. Control-C stops the server after active workers settle.

Studio requires an owner-only home. If a shared directory causes an error, select a new private directory. Do not put journals in a public checkout. For backup or rollback, stop Studio, preserve the whole home, then open a separate copy with `--home`. The old scheduler has a different installation and home.

## Ask Smith for help

Select a Cog or open a failed Check or Review. Choose **Ask Smith** to see local help. Opening help makes no model call. You can return to the design or inspect the failure without sending a request.

For an optional Codex explanation, review the question and the counts that describe the selected work. Keep private details out of your question. If you confirm, Studio sends one request. The answer does not edit the Cycle, retry a step or approve a result.

## Choose how far to go

Right-click a top-level step on the canvas or in Outline. With the keyboard, focus the step and press Shift–F10.

- **Try this step safely** previews the step and its inputs locally. You can supply sample answers. It never requests a model or saves a run. An unrelated Check with no wires can stay unfinished.
- **Run to here** prepares a new run through the selected step. Check the inputs, included steps and permissions. Only **Start run** or **Step once** begins the run. Conditions can skip the target. Both the original graph and the selected part must validate. If an output would start other work inside a pinned Cycle, Studio asks you to rehearse instead.
- **Package a branch** makes a reusable Cycle. You review it before saving.

## Review a permanent hold

Keep the hold pending if you are unsure. The installed Mac app looks for other Studio copies, common workers and loaded jobs for the current user. It checks when you open the review and before and after Mac confirmation. A loaded scheduler can run again even if it is idle. A custom launcher or a later start can escape the check. Save work before you close another copy. Leave other people's work alone.

If a check is incomplete, leave the hold in place. **Check again** takes a new snapshot without stopping anything. The review cannot prove a past result or cost. A permanent decision keeps requests and model schedules blocked.

## Save a step as a Cog

Select an Agent or Transform. Choose **Save as Cog…** in the Inspector to review a separate copy. To design a reusable Cog, open **Library → Cogs → New Cog**. Give each input a name and type. Mark the inputs you must supply. Check the output, the instructions and any conditions before you choose **Save Cog**.

For an Agent, **Design Cog** opens the step on its own canvas. Drag a tool or skill into the workspace or select it from the drawer. Connect it to the Agent to request it. Disconnect it to keep the card in the local layout without including it in the reusable step. Check the resource version in Properties. Select original files, accounts and public research separately when you run. Saving a Cog grants no access.

Search **Cogs** or show **Favorites**. Select a name or drag it into your workflow to use the saved version. Open **•••** to see the requirements or choose **Insert with inputs**. Connect missing inputs before running. To change only one use, choose **Add editable copy**. To offer an update, open **Design Cog** on a saved definition, keep its name and increase its version. Review each update in the parent workflow. Existing pins stay on their original version until you update them.

### Describe one Agent

Open **Library → Cogs → New Cog → Agent** or select an Agent and choose **Design Cog**. Open **Smith** and describe the job. **Use as instructions** proposes your words directly and makes no model call. **Review Codex request…** shows the exact prompt, response format, provider and allowance policy. The prompt includes your request and this Agent’s job, ports, fields, requirements and resource counts. Keep private data out of your text. **Send one turn** sends the reviewed request once. You can keep typing or switch to manual design while you wait.

Check the proposed instructions, inputs and output in **Compare**. Use **Connections** to see what each resource does. **Preview connections** adds eligible matches to the proposal. Review each version and any change to run defaults. A skill gives instructions. It cannot open a file or a service by itself. Choose accounts and operations separately in Agent resources. A proposed provider cannot change your settings.

Answer a question or describe a correction in Smith. You can discard a proposal and recover the comparison. If you change the design while Smith works, review the current design before sending another request. **Apply to draft** changes only this design. **Undo** reverses that edit. For a selected step, apply the design to that step separately. For a reusable Agent, review and save the Cog. Unsent requests and unconnected suggestions stay in the window. Only the selected requirements and resources enter the reusable definition. Review permissions when you run.

## Delete and restore local graphs

Open **Library → Cycles**, choose a saved snapshot and select **Delete graph…**. Check its name, version and ID. The default moves just that snapshot. To move a group, check every ID listed and select the option for all listed snapshots. Cancel to leave the library unchanged. A dependency or pending draft can block removal. A clean open copy stays in the editor as an unsaved graph.

Choose **Undo** straight away, or open **Library → Deleted graphs** later. You can restore one snapshot at a time if a newer save conflicts with a group. Studio keeps the original bytes and IDs. It does not overwrite an existing file. If Studio cannot confirm a move, check both lists before trying again. Built-in examples and run history stay available.

## Try a reusable Cog or Cycle

Open **Library → Store…**. The store contains offline examples. A Cog packages one step. A Cycle can use the same Cog several times. The examples use a fictional publisher. They do not connect to an online store.

1. Select **Two garden labels**. Open the **Clean a label** link to see what both inputs use, then go back. This example needs no model. A seed note of ` Mint ` and a harvest note of ` Basil ` return **Mint** and **Basil**.
2. If you have a store preview download, select **Match a download…**. Studio compares the whole file with the examples included in your build. A different name is fine. Changed bytes or an unknown version prevent a match. Keep your file. Use the standard graph import for graph JSON.
3. Check the release pin, definitions, license, and setup. **Review and save** shows what Studio keeps locally. Accept the terms to save the exact graph and package. This leaves the current draft and earlier graph versions alone. Starting a run requires a separate choice.
4. Use **Open graph** with a clean editor. To add the graph to an existing workflow, choose **Insert pinned Cycle**. This also works for a Cog. It adds one reference. Existing references keep their versions.

### Inspect a private package on this Mac

Open **Library → Store… → Inspect a private file…** and choose a `clauck-release-1` JSON file. Studio reads the selected file locally. It shows the declared source, each use of a Cog, requirements, terms, and pins. Studio can verify what the file contains. Check the publisher separately.

- For a bundled example, use **Match a download…**. For an ordinary Studio graph, use **Import graph JSON**. Each format has its own checks.
- Open **Licenses and release pins** and **Inspect complete package**. If you trust the file and accept its terms, select the checkbox and **Save to Library**. **Cancel** leaves your copies unchanged. Saving keeps the exact package and a separate local graph. It never runs the graph, grants access or updates a pin in another graph.
- Local transforms can be saved. Packages that need models or additional setup remain available for inspection. A different package at the same version, a changed dependency, or a conflicting local graph name and version prevents saving. Request a new version from the source.
- If Studio cannot confirm a save, choose **Check saved copy**. Studio checks the same bytes again without sending another save request. A private package copy can exist even if the graph save did not finish. The next review checks both files.

### Keep a version of the example skill

Compare the two versions of **Garden heading**. The two uses in **Two garden headings** share one version within each package. The download contains a reference to the skill. This Studio build also includes the example instructions under the same license.

After saving the graph, read the exact text before selecting **Keep skill**. It becomes available on this Mac to steps with that name and content pin. The action leaves existing skills intact. You can keep both versions. To restore a missing copy, choose the original version again, select **Use saved version** and review it. If the local copy differs, keep your existing work and check the source. Studio does not substitute a newer revision. Each run still needs a model and an access review. The skill grants no tools.

Older builds can read supported format 1 graphs. They cannot open a store package or resolve its separate version snapshots. Keep the original package, matching build and local setup for reuse. A file match alone cannot verify a publisher or grant permission to run.

## Edit a Cycle

Open **Library**. Search by name, version, Cog or snapshot ID. Use **Cycles** for saved workflows, **Cogs** for reusable steps and **Examples** for built-in examples. An exact saved example also appears under Examples. **All** shows it once. Check the version and ID before you act.

- **Prepare run…** opens inputs and permissions for the selected Cycle. You can close the sheet and return to your draft. Only **Start run** starts work.
- **View runs** finds runs of that exact snapshot. **Show all runs** clears the filter. Use **Return to editor** to go back to your draft after reading a result.
- **Edit Cycle** opens the selected version in the editor. Press Return in search to open the selection. Cancel the switch to keep your draft.
- **New Cycle** puts the cursor in Smith. Choose the Local example to fill in an editable request. If Codex is on hold, you can switch to Local for the example. Choose **Add a text input** to start directly on the canvas.
- Under **Cogs**, use the star to mark a favorite version. The drawer shares favorites. **Insert pinned Cog** adds the saved version and its inputs. **Add editable copy** makes an independent step. **Design Cog** opens its setup. A packaged Cog without a local Cog definition opens as a Cycle.
- Expand **Package source** to inspect local records. **Store…** opens offline packages. **Package sources…** opens Studio starters and private catalogs. Opening Library does not contact the publisher, install anything or publish a change.

Use **Make a Copy** or **File → Save As…** (⇧⌘S) before experimenting. Give the copy a new name. The copy has separate saves and retains each pinned Cycle. A pending prompt stays in the editor. To keep a proposed change separately, choose **Save as copy…** in Smith.

Save creates a content-addressed snapshot. **JSON** opens the whole definition, including pinned children. Download it for reuse. Import displays the candidate before you apply it. Treat prompts, instructions and fixture data as untrusted.

Choose **Add Cog** or press **N**. You can also drag a Cog from the **Cogs** drawer. Use **Show saved Cogs** for reusable Cogs. In a wide drawer, choose **Built-in** to return to the standard choices. Adding a Cog to a Cycle does not save it as a reusable Cog.

Drag a Cog to move it. Drag an output to the next Cog. Select a wire to give the destination port a unique name. Branch a Boolean wire by changing **Follow wire** to true or false. A join waits for every predecessor and reads the active ports. If all incoming paths skip, the join skips too. Arbitrary back edges fail validation. Use a loop for bounded repetition.

Press **⌘K** to open **Find commands and Cogs**. Search for a Cog and choose it under **Go to Cog**. Use **Back to matches** or **⌘K** to return to the same row. Type to replace the selected search. Changing Cycles or editing the definition clears this return point. If a card would be hidden behind Smith, Studio moves the view or minimizes Smith. Choose **Smith** to return to the request.

Select **Outline** to reach Cogs and wires without a pointer. Use **Connect** in the inspector to add a wire. Arrow keys move a selected Cog. Hold Shift for ten-pixel increments. Choose **Arrange Cycle** to group Cogs by dependency. Press F to fit the Cycle, Command-Z to undo and Shift-Command-Z to redo. Keep focus inside the canvas or outline for these shortcuts. Open the keyboard menu for more controls. Conditions `only-true` and `only-false` require a matching input before the step can use its other ports.

**Fork to edit** creates a distinct child definition. **Pin to parent** changes only the selected instance. The parent must validate. Undo before saving or reopen a previous parent snapshot to roll back. Running instances retain their original graph.

## Review setup

Open **Checks & corrections** in a proposal, **Validate** or **Run**. One pass includes one call per model check. For each task, the list shows which steps can return work and how many calls and Script confirmations a correction could need. If a proposal has ten calls, a correction that repeats the author and two checks can bring the total to thirteen. Studio keeps your limit. Generated steps and retries can add calls. Unused branches can reduce them. A file receipt checks supplied bytes. Use a separate test for behavior.

### Check what reaches the reviewer

1. Look at **Task instructions** and **Extra guidance** separately. An Agent can have a prompt without a skill. Adding a skill gives guidance. Check tools and permissions separately.
2. If a review needs an approved policy, choose **Inspect author inputs**. Connect the policy as an input to the author and check that it arrives on every required route. A Boolean approval alone cannot supply the policy text.
3. If the review asks for a file that a later step writes, use **Inspect later step**. Review the proposed content first. After the write, compare the exact file and require separate evidence for any interaction before approval. Studio raises these questions from the wording and wires. It cannot infer a Script’s behavior.
4. For a Script with a separate output folder, check **Output folder** in setup. To read the same folder as a source, also name it in your request and review access in **Evidence**. A destination grants no access. Before you continue, compare the available attempts with the cost of the first pass and any correction.

### Describe an Agent’s task requirements

1. In Smith, open **Tools by role**, expand the Agent and choose **Compare tools**. In the editor, use the Agent’s resource settings.
2. Expand **Task requirements**. Use **Required** only for an operation the Agent must perform itself. Use **Optional** when it can finish without the tool. A writer that returns source text needs no working folder. A researcher that must follow leads needs **Agent-selected searches**.
3. In Smith, compare the changes and choose **Update proposal**. You can still discard the proposal. In the editor, **Apply requirements only** keeps the existing access and closes any other unconfirmed choices in that window.
4. In **Run**, review **Requirements for this run**. Use **Show me** to find a missing choice. Approve a public topic and the Agents that can search for it, or use exact searches if the task allows them. A requirement cannot grant access. A skill supplies instructions. A browser check needs a separate way to run and inspect the page.

Studio checks a conditional step when it becomes active. If access expires, open **Agent tools**, review the new selection and resume. If the frozen workflow cannot provide the required tool, correct a copy before another run. In **Evidence**, check what each step actually used. Use Studio 0.1.66 or later for graphs that include task requirements.

### Check the setup by role

Open **Tools by role** in a Smith proposal, **Validate** or **Run**. Expand an Agent to see its incoming wires, output fields, planned calls, file tools and web eligibility. Review steps have their own access to originals. A tool-free writer can pass its draft to a Review that can read selected originals. Check all recipients before you select files.

In **Run**, the role list changes as you edit the setup. **No searches set** means that an Agent has no public searches to use. Choose **Review search** to set a topic, select Agents and confirm sharing. You can leave suggested searches blank. To limit Agents to an exact list, turn off **Let Agents choose searches** and approve the list. After a change, check which Agents still have a reviewed scope.

**Review originals** takes you to the file input. **Names only** means the step can list files but cannot read their contents. **Read by ID** needs a file ID. If **Review reader** is available, use it to find the proposed correction. These links move focus only. Starting a run still requires the applicable permissions.

For a plan, keep the planner tool-free when the brief is enough. For new public research, review the researcher's tools and approve a public topic for that Agent in Run or approve exact searches. An excerpt can support a claim only to the extent that the excerpt covers it. A link alone does not show that anyone read the source. Use **Evidence** to check actual tool activity.

In Smith, **Compare tools** opens the proposed Agent settings. In Validate, **Inspect Agent tools** takes you to the Agent. Inspecting a step grants no access. A connected tool or a pinned instruction can still be unavailable. Check local versions and review the permissions separately in Run.

Choose **Validate**. Studio checks the connections and looks for setup problems in the assembled workflow. **Needs setup** marks known gaps. **Review** points to a question, such as whether an earlier step supplies enough evidence. You can still edit the rest of the workflow. Inputs, access and approvals come later in Run.

- Choose **Inspect step** to find the step on the canvas. **Review workflow setup** in the Inspector returns to the list. Inside a pinned Cycle, inspect the parent and open the named child. For a misleading connection name, inspect **Follow wire**.
- Choose **Check local versions** to compare selected guidance with the local catalog and server tools with their registered names. This does not connect to a server. A match cannot establish permission, tool behavior or availability during a run.
- If an Agent needs original files and has no file input, choose **Preview file input** when available. Read the list of potential recipients. Other Agents and Review steps can also have access to selected originals. If you want this route, choose **Add input and check**. **Undo** removes the two steps and the two new wires together.

The preview supports an eligible Agent in the main workflow. It leaves conditional routes, existing file inputs, pinned children and generated steps for manual review. It cannot replace a pending proposal. The added input needs a value on each new run. Choose files and grant access separately. A name, a URL or a source inventory does not prove that an Agent inspected the material. Check the actual calls in Evidence.

### Keep the setup while adding files

From **Run**, select **Preview file input** on the missing input warning. Check the route and every step that could read the originals. **Back** or Escape returns to your setup. **Apply to draft** keeps the original values and attempt limit and adds the input and Check together. Review access again. No calls start. Use **Undo file input** before filling the new input. After you enter material, Studio protects it from this shortcut. Closing Run discards unsent form entries. You can undo the graph change in the editor.

An existing collection stays in place. Review its readers without adding another collection. If a supplied passage is enough, you may not need a file reader.

Expand the summary above **Start run** for the version, fingerprint and possible effects. **Step once** also starts real work. The limit counts model attempts, including retries. A zero limit still allows work that needs no model. A live API can send data after review. A sample API uses the local example. **Try safely** simulates the workflow.

### Use approved text in a new Cycle

1. Open **Run**. Beside a plain text input, choose **Use approved text**. Studio looks for completed runs on this Mac. A run must have one final text result. A person must have approved the text or an object with the exact result in one field.
2. Find the Cycle, Cog or run ID. Choose **Review**. Studio checks the saved record before it shows the text. Open **Source and version** to compare the source Cog, approval, version IDs and text digest. Check any warning about a failed review.
3. Choose **Use this text** or **Replace input**. Review permissions for the new run. The selection carries no previous permission or approval. Starting a run can send the text to tools and providers you authorize.
4. Start when ready. Studio checks the selection again, including after a wait in the queue. If the source changed, choose it again. To use the words without the check, choose **Keep as plain text**. Editing the value also removes the link.

The new run stores the text as an input. It does not keep a link to the old run. The check covers the saved text only. It cannot show that a separate file was saved, opened, tested or delivered.

### What a check proves

Read **What the checks cover** before starting. A required result can be present even if a field reports failure. **Match a text receipt** compares the exact text with a separately supplied readback, file name, byte count, digest and match flag. Compare the digest in the completed step with the intended revision. A match alone cannot establish who supplied it or whether an exported file opens. Test syntax, launch and the required interactions on that same revision before relying on it.

### Keep approved wording and test expectations intact

In build 71 or later, try the [library examples](../examples/studio/README.md#compare-a-plan-or-report-with-an-approval). A Person approves a reference before an Agent writes. A local Check then compares the draft with the same approval. A second Person step lets you review meaning and make the final decision.

1. Connect an object to a Person approval. Leave the form off. Connect that Person to the Agent and to a Check. Connect the Agent to the same Check. Choose **Always** for all three wires.
2. For the Agent, choose **Set output types** or **Edit output contract**. Open **Start from a reference format**. Select the options that match the reference. Choose **Test plan** or **Marked document**, review the fields and choose **Apply contract**.
3. In the Check, choose **Match an approved reference**. Verify the Person and Agent names. Use the [field reference](NODES.md#match-an-approved-reference) to prepare your input. Connect the Check to a separate Person decision.
4. If one expected result or approved line differs, choose **Preview exact edit** when available. Compare the values before saving. Studio checks the corrected draft again. The comparison uses no model attempts. Later reviews can use attempts.

A missing requirement, an extra test, an old revision or a reported conflict still needs attention. If the reference itself is wrong, correct it and request a new approval. A match confirms the specified values only. Check the actual work and read the surrounding text before accepting it.

### When a required result cannot arrive

A report needs the same switch to be true on one required wire and false on another. Neither position can produce the report. If a Check requires that result, Studio can identify the conflicting step before it starts a model call, Script or live API request.

1. In a Smith proposal, choose **Run blocked · Review required result**. You can still apply the proposal to the draft for editing. In the editor, choose **Validate**.
2. Inspect the step and its incoming wires. Check which condition should control the whole step. If a branch only supplies optional data, change that wire to filter its input alone. Keep the result check. Use **Undo** to reverse the edit.
3. Check both choices with **Try safely**. Use **Run to here** for an independent step and review its own permissions before starting it.

An inactive child does not owe a result. A conditional child or a workflow with an early stop can show advice instead of blocking the start. A local workflow without model calls, Scripts or live API requests can still record a failed check. A route that looks possible still needs a test with real inputs.

## Fix a field before you run

If a step reads a missing field, choose **Validate**. Studio shows the step and its source. Use a matching field, or choose **Inspect step** to check the connection. If several fields match, choose one explicitly. Studio offers to change the output type only when no other step uses it.

You can undo the edit. Validate again before running. In **Try safely**, correcting the field keeps your sample values. Choose **Rehearse** to check them again. **Run to here** checks the steps it would use. A single-step rehearsal can still follow just one named exit of a Cycle.

The check uses declared fields. An open object still needs a sample or a real value. A field from a conditional branch can be absent during a run. For a pinned Cycle, inspect the named step inside the Cycle. Edit a separate copy and check affected connections before changing a pin.

Earlier snapshots keep their original results. If a saved plan fails the current field check, **Open editable plan copy** works after Studio verifies the original version. The copy has its own edits. The original plan still needs a decision.

## Describe a change

To change only one Agent’s instructions, use [Edit one Agent](#edit-one-agent). For other changes, use the workflow review.

For requests over 6,000 characters, check **Use the full request for each approved turn**. If the workflow prompt or a repair can exceed 64 KiB, Studio shows **Send full request**. Check the size and content before sending. Each turn can take more time and use more allowance. The adapter accepts up to 2,000,000 prompt bytes. Studio keeps the full text for editing.

Studio checks the whole proposal before review. It checks field names and types through groups, fixed forms, approvals and pinned Cycles, including the paths used to make a ZIP. A field inside an open input object still needs real data at run time. It can restore private settings and group several inputs when a new pass-through step needs all of them. Review these changes in the summary. If a proposal still fails, Studio can try again with the same request and a reminder for each kind of error found so far. The reminders use fixed wording to keep private settings and rejected replies out of the next request. It retains the selected path, pins and sharing choices.

Smith can keep an unrecognized JSON escape as a literal backslash in a proposal. Check the resulting text and any Script code. For a new Script with an integer stdout limit above 2,000,000 bytes, Smith proposes 2,000,000. A larger result will fail. Change the Script or split the output if necessary. These local repairs use no extra model turns. They do not run code or change existing Script limits. JSON imports still require valid JSON.

If the next automatic repair would repeat the same request, Studio stops. Review the failure and change the request before trying again.

When Smith stops because one wire names a missing source, look for **Choose source…**. Search by step name or ID and select the output you meant. Check the destination and input name. **Check proposal** checks the full reply locally. This takes no model turn. Review **Exact changes** before you choose **Apply to draft**. You can cancel or change your request instead.

This option works in the main graph for a new destination and a single unconditional wire. Studio filters out incompatible output types and choices that would create a loop. It cannot infer what the missing step should do. If no step can supply the intended value, edit the request. Changes to existing approvals need separate review. A changed request or draft invalidates the choice. Keep the window open until you finish.

If you chose to keep a local proposal, a successful check saves the original reply and your choice separately in one receipt. Use build 47 or newer to reopen that receipt. Other proposals keep the previous format.

Use the link beside Send to set **Extra turns for fixes**. The default is two on included usage and zero when credits are allowed. Each extra turn uses allowance and can cost credits if you enabled them. Set zero to keep only local fixes. **Stop after this turn** prevents further requests. A changed draft, provider hold or lost response stops automatic repair. Check an uncertain turn before trying again.

The local parser supports a short sequence of text operations. Try these requests in order.

1. `Trim text, uppercase it, then ask for approval`
2. `Rename step1 to Clean`
3. `Add a human gate`

Unknown local commands leave the draft unchanged. Select **Codex** for free-form requests. For example, ask for a text input, a trim step, a check for blank text and a human review. Then ask to count the trimmed characters in parallel.

Press Return or choose the arrow to request one proposal. If the graph contains pinned Cycles, select the root or one nested path before sending. A matching saved name or a request to reuse a Cycle can also open the review. Use the sliders beside the arrow to review any request.

The first send checks your personal account and remembers Codex in this private workspace. Codex receives your request and the selected graph’s layout, labels, port names, wires and package summaries. Nested edits include the path of step IDs. A clarification includes the previous question and request. Studio keeps run history, enclosing definitions and unselected library entries local. Open **Settings** to change the reserve (0–99%), opt into Codex credits, check access or forget the provider. Credit spending requires a separate choice. Shared usage can cross the included limit during a turn.

To supply an exact list for one new ZIP step, name the new step and its sources as shown below. Put the JSON list on the last line.

```text
New script packet receives note as draft. Use op documents. Set the exact JSON below.
{"version":1,"documents":{"00-START.md":"/draft"}}
```

Check the file count below the request. Studio checks the names and known field types on this Mac while you type. Use **Show in draft** to select a file name that needs a change. Studio sends the source IDs, port names and count in place of the list. It restores your exact list in the proposed graph. New steps and open-ended input fields still need validation when the proposal or data arrives. If the graph fails validation, **Ask Codex to fix this** sends one fresh request with a fixed reminder about the failed rule. It does not resend the rejected response.

<a id="keep-working-while-builder-replies"></a>

### Keep working while Smith replies

You can type another request or edit the graph. Return keeps your text in the editor while a request is pending. When the reply arrives, review your next request before you send it. Minimize Smith if you need more room.

If a reply arrives after an edit, open **Compare reply** in Smith. For a main graph, **Compare edits** can carry over a name, a step label or a position while keeping one version of the connections and settings. When both versions change the same detail, check both values and choose which to preview. If the step changed purpose, both versions changed the workflow logic, or the request targeted a child, review the earlier result and revise the request. Studio will not combine two sets of workflow logic.

Open **Exact changes** and check the result. If a decision changed or its routes could have changed, review the affected steps and select the confirmation before applying or copying. **Apply to draft** makes one undoable edit. A run still needs its own approvals. If you save and then edit again while Studio is saving, save again to keep the later edits.

### Update Studio with a graph open

Choose **Check for Updates** in the title bar. Review the version and select **Install and Restart**. Studio checks for active work and unfinished edits before it restarts.

An untouched **New Cycle** can close without a save. If you change the Cycle name, version, Cogs or connections, Studio shows what will close. It also flags unsent requests to Smith.

- **Cancel** keeps the editor open. Use it to finish a pending proposal or to keep a conversation copy.
- **Save Draft and Update** keeps the main graph and unsent text together on this Mac. Open **Drafts…** after restart. If another draft occupies that slot, Studio stops so you can review it.
- **Discard changes and update** closes the work shown in the prompt. If only a request to Smith will close, look for **Discard request and update**. Saved graphs and other drafts stay in place. A later edit requires another review.

If the editor closes and Studio cannot confirm the update or relaunch, choose **Save Recovery Copy…**. Select a folder. Studio creates a private subfolder for the unsaved graph, request or both. Copy the contents of **Graph.json** into **JSON** and **Builder request.txt** into Smith as needed. Review both before you run anything.

These controls take effect after you install build 53. In an older build, if Studio blocks an update on a completely untouched graph, choose **Graphs**, open an example, then try the update again. Keep any edits or unsent text first.

### Resume a conversation on this Mac

1. In the main graph, wait for the current request and save to finish. In Smith options, open **Drafts…**.
2. **Keep draft** saves the graph and unsent request only. To keep the discussion as well, open **Conversation copies** and select **Keep conversation**. Each copy includes the visible messages, graph, proposed changes, selected step or connection and the text and cursor in the editor. Check for private details first. The copy stays on this Mac until you delete it.
3. In build 41 or newer, use **Open copy** to resume in an unsaved graph. Compare the earlier changes again. No request resumes automatically. The copy does not restore permissions, previous answers as new instructions or approvals.
4. To remove a conversation copy, choose **Delete** beside that entry. Your open draft stays in the editor.

If the combined material exceeds the local request size, use **Keep draft** and keep the discussion separately. A conversation copy is independent of the saved graph, draft slot and local proposal history.

### Edit one Agent

Use this option when the Agent has the right inputs and tools but needs different instructions. For example, ask an evidence scout to include one contrary observation or say when none was supplied.

1. Type the change in Smith. Choose **Codex** and open **Smith options → Edit one Agent or review sharing…**.
2. Under **What can Smith change?**, select the Agent by name and ID. A matching name can bring up this review. You choose the Agent. Only Agents in the current graph appear here.
3. Check **Current instructions to send** and **Exact prompt and output schema**. Codex receives your request, that Agent’s label, full instructions, input ports and types, route conditions, output fields and an access summary. Check the text for private details. Studio leaves other tasks, skill IDs, skill files and permission records on your Mac.
4. Choose **Send Agent request** for one turn. Studio checks the whole graph locally. It makes no automatic repair calls for this edit. If Smith asks a question, your reply stays with the same Agent. After a graph change, unlink the request and review the new target.
5. Compare **Before** and **Proposed**. Check **Exact changes** for any earlier edits in the proposal. Apply or discard the proposal. Applying an edit keeps the current view when only the instructions changed. Save the graph to keep the result.

A proposal can change only the selected instructions in this turn. To change a connection, a child Cycle, a tool selection or an approval, start a separate workflow edit. You still control grants at run time.

**Keep a private proposal receipt** stores the full source graph, request and reply as plain text on this Mac. Use build 54 or later to reopen these receipts. An edit of this kind uses the existing graph format.

<a id="review-a-builder-request"></a>

### Review a Smith request

1. For a nested edit, select the path in **Where should Smith edit?** Studio creates a new patch version for each changed child along that path. Other instances keep their original pins. All iterations of a selected repeat use its new pin. The versions stay inside your proposal until you apply and save the graph. Studio creates no library update.
2. To add a saved snapshot, choose **Reuse a saved Cycle**. Studio ranks possible matches locally. Only the selected snapshot’s name, version, pin, ports and required permissions go to Codex. Studio adds its full definition to the proposal locally. For a pin repair, finish the repair before starting a separate edit.
3. Enable **Include editable node settings** to share prompts, forms and rules up to 1,024 bytes per step. Choose **Also include larger settings in full** to share larger settings. Studio shows the size before sending a large prompt. Hidden settings appear as digests. Changing the path clears both sharing choices.
4. Decide whether to **Keep a private proposal receipt**. This saves the full source graph, selected snapshot, request and exact reply as plaintext on this Mac.
5. Check **Exact prompt and output schema**. Choose **Send request** or **Send full request**. The preview expires after five minutes. Studio checks the scope again before each automatic repair. Check usage before retrying an uncertain request.
6. Expand each path under **Changed pins** to compare its steps and wires. Check **Exact changes** for the full graph, including prompts, gates and packages. Check the model turns and permissions. Choose **Discard proposal** or **Apply to draft**. Save to keep an applied revision.

To revise a second child, select its path in a follow-up before applying. The comparison includes both revisions. To revisit a saved receipt, open **Library → Local proposals**. Studio verifies the recorded reply without another turn.

Once Studio sends a complete Smith request, the reply can take as long as needed. After two minutes Studio shows elapsed time and recent activity. No action is required to keep waiting. **Keep waiting** minimizes the alert. **Review** brings the choices back. **Abort attempt** stops this local attempt. Choose **Retry** and then **Stop and review in Smith** to check the request again. Neither action sends the request again. These choices also apply during a Smith repair.

If Studio stops before the reply arrives, check the restored text in Smith. If you typed something else or changed graphs, use **Drafts…** to find the earlier request while Studio is open. Before leaving Studio, open **Smith options → Drafts… → Keep draft**. **Save** keeps the graph. A remote turn might still use allowance. Check **Review hold** and usage before a new request. Only confirmed validation failures can use the extra fixes you allowed. Studio never repeats an uncertain turn automatically. **Preview the local stress test** opens an example without using Codex.

The preview applies to a single request to Smith. Grants and caps for a running Cycle are separate. Read [eligibility and cost](ADAPTER.md#eligibility-and-cost) first.

## Operations

| Kind | Contract |
| --- | --- |
| Input | Supply a text, Boolean, number, object or array at launch. |
| Transform | Choose an action and enter only the values it needs. Insert fields into a template, match examples, combine actions or choose files for a ZIP. Transforms have no shell or filesystem access. |
| Script | Run Bash or Python in Studio. Choose stdin, arguments and the stdout type. See [Run a local script](#run-a-local-script). |
| Check | Check for a value, compare text or two connected inputs, or verify a schema or source inventory. Forward the first value on success. |
| Dynamic Cycle | Generate a Cycle for this input. [Inspect the plan](#generate-a-cycle-from-an-input) before it runs. |
| Halt | Stop the entire run when a condition is met. |
| Loop | Repeat a saved Cycle or edit the checklist example. The result of each pass becomes the next input. [Choose when to stop](#choose-when-to-stop). |
| Agent | Define instructions and unique output fields. Use **Set output types** for numbers, arrays, nested objects and constraints. The default fields are strings. [Choose skills and tools](#choose-skills-and-tools) for each Agent. |
| Review | Connect the target agent directly. Enter one criterion per line. A fresh assessment must quote the reviewed output for each decision. |
| Human | Ask for an approval or collect a typed response. See [Read a document](GATES.md#read-a-document) for comparisons and revision notes. [Human Gates](GATES.md) also covers form design and independent drafts. |
| Cycle | Pin a graph with one input and one terminal node. Output types must match the child. |

**Check a single value.** Choose **Does not have a value** to accept an empty string, list or object. Spaces, zero and false count as values. **Does not contain text** checks that a phrase is absent. **Does not equal text** rejects an exact match. Both comparisons respect case and spaces.

**Compare two inputs.** For example, check whether a draft includes a required phrase.

1. Add a **Check** and choose **First input contains second**.
2. Select the draft source. Choose **Connect**, select the Check as the destination and confirm.
3. Repeat with the phrase source. Open the Check to see the order. Use **Swap inputs** to reverse it.

The phrase must contain a character other than whitespace. The Check passes the draft through on success. To branch on the result instead, choose the same comparison in a Transform and connect its true and false routes. For exact comparisons, choose **Inputs are equal** or **Inputs are different**. Both inputs must have the same type.

Use `join` with a delimiter, `collect` for a named object, `field` with a key, or `template` with placeholders such as `{headline}`. A template cannot run code. A missing placeholder stops the step, including when its source branch skips. `fixture` reads a fixed JSON map from a text key to an object. A missing key fails locally. `bundle` produces a byte count, SHA-256 and documents for a reproducible local ZIP. It writes nothing. Use `packet.bundle(documents)` to reconstruct the bytes. The journal export is a separate archive.

See the [node reference](NODES.md) for validation, program examples, document maps and review context.

### Require a final result

A finished run can have no output. For example, a route that sends a booking reminder can skip the draft when no one booked. Keep that behavior when the reminder is optional.

If you need the reminder for every run, select its last step in the editor. Choose **Require this result**. Studio adds a Check with an **Always** wire. The inspector shows the new output ID before you add the Check. Use that ID when you read the result. Undo removes both changes. Use build 49 or later for this graph.

Choose **Try safely**. First skip the draft, then supply a value. The first test should stop at the Check. The second should return the same value. In Runs, choose **Inspect** on a missing result to see its source. Check the route or correct the source value before you try again.

The Check rejects blank text, an empty list and an empty object. It accepts zero and false. It checks for a value only. Keep any checks for content, required files, approval or delivery. If another step needs this result, connect it after the Check. Other branches can still run.

## Resume or review

### When a model step takes a long time

After two minutes the installed window shows the step, elapsed time and recent activity. A quiet step can still finish. **Keep waiting** leaves it running. Select **Review** to change your mind. **Abort attempt** stops the local call. **Retry** stops it and opens the run for review. Neither sends another request. A remote call can still finish or use allowance. Closing Studio can interrupt active work.

For an eligible manual run, select **Review & retry** on the interrupted step. Check your usage and any possible result. If asked, review the interruption on this Mac. This decision leaves its outcome and usage unknown. It sends nothing. Reconnect any required Agent resources and review the saved inputs. Working file and search access can expire when the window closes.

Only choose **Retry this step** if you accept possible duplicate use. Studio checks the personal account and included allowance again. The new attempt counts toward this run’s limit. Other steps stay in place. Select **Resume** for further work or **Continue run** to add attempts when you reach the limit. Unresolved external effects and protected older runs stay on hold.

**Check Codex access** may contact OpenAI. A check starts no model turn. **Maximum model attempts for this run** defaults to one pass over the model steps. Each criterion, model-designed form, retry, revision or failed preflight uses an attempt when scheduled. Start at zero to inspect a hold. At the limit, select the highlighted action in Inbox, on the node or in Runs. For a review, **Continue review…** shows the remaining checks. Review the proposed increase and choose how many attempts to add. A run limit controls how many steps Studio starts. It cannot enforce account billing or measure provider retries.

### Work on another graph

Choose **Run in background** to keep the editor open. If you are watching a run, choose **Work in background** or open **Library**. Studio keeps each run on its own graph version. Open **Inbox** to answer a question, inspect a failure, continue a limited run or open a finished result.

Local work can run in parallel. When Codex is busy, Studio queues confirmed run requests and corrections in this window. Keep Studio open until they start. You can inspect or cancel queued work in Inbox. If the run, access or provider changes before a request starts, check Inbox and review the current version.

### Find a notice by booking ID

In **Library**, open **Weekly notice with booking ID**. Use the sample booking or replace all three entries. The example runs locally without a model. It sends nothing.

1. Enter a booking ID, the room on the original booking and the proposed room. A missing value stops the start. A room mismatch stops the workflow before approval.
2. Check the ID, room and time against the original. The two entries can agree and still be wrong. If the original is missing, leave the decision open. Reject an incorrect notice. For a correction, use **Correct inputs…**. The new notice needs its own decision.
3. In **Runs**, choose **All runs** if a run is open. Select **Find by input**. Enter the complete booking ID, including capitalization and spaces. Press Return to search or Shift-Return for a line break. The search covers starting text fields in local runs across all filters. Studio does not save a search history.
4. Check the field name and run ID. If more than one approval matches, compare the copies with the booking before you choose one. **Read approved text** checks that the record is still current. If Studio reports missing or busy records, search again after the run settles. An incomplete search cannot rule out another decision.

**Approved text** means a person approved the final text or an object containing that exact field. Studio must be able to follow the matching input to the decision and the unchanged text to one final output. A new transformation after approval can leave a completed run without that label. **Open run** shows the full record. Check failed reviews, the original and delivery separately.

### Correct a starting value

Open the original run and choose **Correct inputs…**. Change the text, then choose **Review changes**. For the notice, change both room entries if the booking changed. Changing only the proposed room can cause the same comparison to fail.

1. Compare the values, including any spaces inside the quotes. Check which steps depend on the change, which values Studio will reuse and which approvals the correction requires. **Back** keeps your edits.
2. Choose **Create correction**. Studio prepares a separate local run. Choose **Continue** when ready. The original keeps its full history, including rejections and unrelated approvals. Studio never copies an approval into a correction.
3. In the new run, use **Compare inputs** or **Open original run** to inspect the link. If a check fails or you reject the correction, **Revise correction…** starts from your last entries. Change a value to propose another correction of the same original.
4. Search again by booking ID. A correction can still be waiting or rejected. A later approval does not cancel an earlier one. Compare both with the booking. This example sends nothing.

This path supports simple local runs with text inputs and whole pinned Cycles. It can follow a completed run, one rejection or one failed local Check. A correction must reach the stopped step. If **Correct inputs…** is unavailable, open the full original and use **Edit inputs & run again** to review a separate run. This can repeat more work. Check permissions and possible effects first.

The correction link lives on this Mac. Keep both run records and use build 48 or newer to verify it. Earlier versions can show the history with an unverified link. A portable graph or run archive alone cannot establish this relationship.

### Watch a run

Choose **Runs**. The count shows active runs. Use **Active** for work in progress, **On hold** for paused runs and decisions, or **History** for completed, rejected and stopped runs. Search by name, status or run ID. Press Down Arrow in search to focus the first result. Selecting a run opens its recorded graph. While the row says **Opening…**, you can choose another result or change the search. **Checking…** means Studio is refreshing the list. If a run changed, refresh the list before you open it again. **All runs** returns to your previous search, filter and position. **Return to editor** restores your draft.

- The activity strip shows how many steps are running. **Next** takes you to another one. **Show** finds the named step. Its clock measures elapsed time for that attempt. A quiet step can still be running. When contact is delayed, the clocks and activity controls stop until Studio can read the run again.
- A checkmark on a completed card means Studio verified the recorded result for that step. Content can still need review. A brief trace can show which inputs the next step used. Labels and arrows stay visible with reduced motion.
- **Show decision** goes to a step that needs your input. It leaves the answer open.
- **Following** tracks the current step, including steps inside a pinned Cycle. Select any node to stay there. Choose **Follow step** to follow progress again.
- **Inputs** shows the supplied value or each connected port and its source version. Select a source to inspect it. Previous attempts, inactive branches, pending data and unavailable versions have separate labels.
- **Output** shows the value once the step finishes. **Log** lists committed events with their time, attempt and review criterion when available. Select **Whole run** for the full sequence. The log records checkpoint events. It does not stream a model's private reasoning.
- Choose **Step once** when starting a run. Each **Step** dispatches at most one ready step or review criterion. Skips can settle without work. **Pause** lets current steps finish. **Resume** continues all eligible branches.
- **Stop** cancels future work and discards late results. Already reserved calls can still reach a provider. If the worker stopped unexpectedly, **Recover checkpoint** records the interruption without retrying. Check possible account use and external effects before retrying an uncertain step. A lost response may have used capacity.

In **Inbox → Needs investigation**, choose **Stop run…** beside a failed step. Check the run ID and the other steps that will stop. **Keep run** cancels the request. **Stop run** affects the whole selected run, including other failed reviews in that run. If Studio shows a queued request or an unknown result, refresh and check the run before taking another action.

Open **Inbox** or choose **Fix** on a failed review. Read the failed checks first. Send the findings back with an optional note, or choose **Edit myself**. If the reviewer needs a source file, use **Check originals** and inspect the evidence before including it. File checks cannot prove the claims in a document. After two standard revisions, you can authorize one more at a time. All attempts still count.

To fix one line, choose **Edit myself** and **Replace one passage**. Select a text field if Studio lists more than one. Enter the exact passage and its replacement. Leave the replacement empty to delete the passage. Choose **Preview change** and check the lines before you save. If the passage occurs twice, include more text. For other changes, edit the full result.

Editing a word in a text field with consistent line endings preserves those endings. For a nested field with mixed endings, use **Edit JSON or paste text** to keep the exact escapes. For a whole text result with mixed endings, Studio asks before converting the breaks to LF.

**Review history** compares each check with its previous result. A different finding can describe the same problem. **Now passing** means the check passed on this draft. A person must still make any required decision.

Check the number of attempts left. A local edit skips the author call. Each affected review still needs one attempt per check. Other steps and retries can use more. **Save and pause before checks** saves the edit without starting a model call. With no attempts left, Studio can also offer **Save & review limit** for direct reviews. This saves the draft first. Check the suggested increase and choose **Stay paused** or confirm the number of attempts to add. If the reply is lost, check the saved draft and the attempt limit before you try again.

For a failed text comparison, check **Received** and the required value. When a field came from an Agent, inspect its current findings. Expand the forwarded checks to read the failed criteria, feedback and quotes. The same Check can fail for different reasons.

Choose **Prepare targeted revision** to put selected findings in an editable note. The note can include excerpts. Check it before sending. The author and reviewers can see the note. If the check stopped two successive drafts, Studio asks before repeating a request without new information. No correction skips the required checks.

If the revised draft passed review and the comparison questions an earlier correction, look for **Recheck with history**. Open **What the comparison will receive**. Check the recipient and excerpts, which can quote private material. Choose **Send history & recheck** to allow one comparison with that record. Choose **Later** to leave the run unchanged.

This option keeps the reviewed draft, its reader result and the passing criteria. Studio can show which correction fields and matching excerpts the author received. The comparison still decides whether the claims have support. Earlier failures stay in the journal. A file receipt cannot resolve a missing review record.

The option needs a recorded correction from the same Check, a direct reader that received only the revised draft, and no other model calls or external actions to repeat. If the comparison still fails, read the new finding. Choose **Request revision** to correct the draft. You must still approve the final artifact if the workflow requires it.

For a supporting Agent that reads one draft directly and has no tools or extra instructions, you can choose **Give the reader only the revised draft**. Preparing a targeted revision selects this option when available. Clear it to keep the usual decision summaries. This applies to the reader for one revision. The author and reviewers retain their context. Studio keeps the original graph and permissions.

Expand **Reader input matches this draft** to compare version IDs. The draft and the reader output have separate IDs. The reader input must match the draft. Studio gives the link to the Review and to an Agent that receives both that Review output and the same reader output directly. It compares the recorded reader request with the task, output format and single draft. This tests Studio's data flow. It cannot establish independent reasoning, provider isolation or factual accuracy.

If you decide the current draft is usable, choose **Use draft anyway…**. Review the unchanged draft and failed findings. **Back to corrections** returns to your edits. **Continue with failed checks** keeps the original draft, records your decision and discards unsent changes. The failed checks remain visible. This decision costs no review calls. Later steps can use the draft and spend attempts. A paused run stays paused. A human approval still requires a separate decision.

If only the evidence changed, choose **Recheck failed**. The draft and passing results stay in place. A revision or manual edit changes the draft and requires a new review. Check which receipt and passages are selected before you send. A receipt that Studio can verify again against the same inputs is available for reuse. You can remove it. A researcher still needs to read the material and evaluate the claims.

If **Check dependencies** rejects a test reference, inspect the suggested changes. **Use corrected plan** opens a draft with repaired references. Review any local IDs and descriptions. **Save and pause before checks** keeps the edit without starting any calls. A valid plan does not prove its tests ran.

The request size includes upstream inputs. Above 64 KiB, compare the parts and choose **Send full request** to keep them all. Larger requests can use more of your allowance or exceed the model’s context. **Keep editing** lets you reduce the size.

A failed step normally has two retries. Use **Retry once more** to authorize another settled attempt. It receives the same inputs and can repeat earlier effects. Edit incorrect inputs first. Reconcile an uncertain request before attempting it again. Human decisions can also allow an extra revision of the current draft. No retry or revision increases your attempt budget. If you increase that budget above 100,000, Studio explains the potential usage before you continue.

While a step runs, the activity strip shows elapsed time and the time since the last successful Studio read and journal event. These clocks help distinguish a quiet request from loss of contact. Studio cannot measure progress inside a model call. When status is delayed, check the run before retrying.

For a paused or failed run, select an eligible completed step and choose **Edit result**. The preview shows which work you can keep. Studio retains earlier versions, repeats dependent checks and asks for any affected approvals again. For a separate run, use **Starting inputs** and **Edit inputs & run again**. Check your restored text and file selection. Grant access again only if you want to use them.

When an approval includes sources that you attached to a contributing Agent, choose **Compare sources**. Compare the step’s cited text with the recorded passage. A matching citation can still contradict the source. Check source limits and shared origins. Use **Review or add sources** to inspect the record. For a checked passage on the revision target, **Prepare revision…** adds a request to check that source ID. Your existing instructions stay in the note. Review them and choose **Send request** separately.

If the exact candidate is a set of named documents, open a filename to read it. In a longer list, type part of a filename and press Return to open the first match. Clear the search to see all files. For a text file, **Select text** lets you copy the contents. Use the saved file for exact line breaks and JSON formatting. **Exact data** shows the full record.

After final approval of those documents, open **Outputs → Save files & show in Finder**. Studio checks the reviewed ZIP and writes only the selected files in a separate private folder. An earlier download, edited copy or additional file in that folder stays in place. Choose **Save a fresh copy** to get a separate set. This shortcut requires an approval at a final output that holds the complete documents result. For a decision that also contains other data, inspect the full output and use **Download reviewed ZIP** when available.

After completion, **Outputs** stays in the Runs toolbar as you scroll. **Save & show in Finder** creates a private working copy under the workspace’s `outputs` folder. It uses the final values or the named files from a final document step. Unconnected inputs and skipped branches stay out. Editing these copies does not change the run. **Save a fresh copy** makes a separate folder. These files can contain private data. They confer no approval.

After completion, **Download reviewed ZIP** retrieves a specific approved bundle when the graph produced one. **Download ZIP** under **Private evidence** includes all inputs, notes, earlier revisions and responses. **Save verified copy** writes a private evidence ZIP inside the workspace and checks the file. **Recheck copy** repeats that check without writing another ZIP. Copy the displayed digest separately. To verify offline, replace the example path with your evidence file. Replace `DIGEST` with the SHA-256 you kept separately.

```sh
/usr/bin/python3 -B studio/packet.py "$HOME/Studio Review/evidence.zip" --verify DIGEST
```

Verification checks the manifest, journal structure, typed outputs, source versions, decisions and deterministic results. It cannot authenticate a dishonest local writer, establish semantic truth or repeat remote calls. Treat the archive as sensitive.

### Check an item inside a collection

Open the completed run from **Inbox** or **Runs**. Under **Approved item**, check the field name and select **Approved at** to inspect the decision. **View approved item** shows the saved version. The decision covers the linked item. Other fields and the collection itself need their own evidence. Use **Outputs** to inspect the whole collection.

A matching read records the working file at that point in the run. A supplied receipt compares text. For a Script, open **Report** and **Earlier check** to compare the two records. **Approved file details** includes the recorded location, byte count and SHA-256. Even if the Script reports a runtime test, check the actual interaction separately. For example, record the version, test environment, key pressed and visible score before and after. Check delivery separately.

If Studio cannot trace the item, inspect its source and decision. Matching text in two fields does not tell you which field was approved.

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

When you start a manual run, Studio flags Agent instructions that may conflict with the tools or sources you selected. Review those Agents and edit the instructions for this run if needed. The saved graph and tool permissions stay the same.

For a fixed workflow with a connected Agent, select local references and enter your request. Choose **Check originals** to preview a byte count, a file inventory and a test that removes part of a copy. Review the recipients and the exact receipt. You can include it with the first draft and its reviews. A receipt increases the size of each request. It verifies the selected bytes. It does not show which files the Agent read or establish that a claim is true. If you change the selection, instructions or request, check the originals again before attaching the receipt.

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

## Choose when to stop

To stop all branches when a condition occurs, add **Halt**. Connect a Boolean output and choose **On true** or **On false**. With **Whenever a value arrives**, any value stops the run. Enter a reason so the next person can see why the run stopped. A skipped Halt does nothing.

**Soft** prevents new work and lets active steps finish. **Hard** also requests cancellation immediately. Work already sent to another process or service can still finish. Check its effects before starting again. Neither mode undoes earlier work or changes later schedules. In a child Cycle, review the permission to stop the parent and all its branches before starting.

### Generate a Cycle from an input

Connect one input to **Dynamic Cycle**. A saved Cycle runs the same steps each time. A Dynamic Cycle creates a plan for the value that reaches it on this pass. A Loop repeats a body and feeds its result into the next pass.

1. To try it locally, select **Local · PRD folder plan**. Enter a title followed by headings or bullets in a text input. Each section adds a folder. Increase **Maximum steps** for more sections. The result is a list of relative paths and descriptions. This mode uses the input alone and writes no files.
2. For a different task choose **Agent · custom Cycle**. Set the result type, describe the desired result and add optional guidance. The generator sends these details and the connected value in one model request. A generated plan can use model steps, Scripts or a parent Halt only if you select the corresponding option. Grant any required run permissions separately. Use connected values for source material. Attached reference libraries are unavailable in this mode.
3. Choose **Run**. Review the proposed steps, connections, permissions and input in Runs or Inbox. Only approve a plan you understand. The generated steps count toward the parent's step, iteration and model attempt limits. Each Script requires its own decision. A child Halt can stop every branch of the parent.
4. Choose **Inspect plan** to revisit the exact plan and its result. Use **Open editable plan copy** to make a normal Cycle. Editing the copy leaves the earlier run intact. Decline to stop this branch without starting the proposed work. For another proposal, edit a copy of the original and review the starting inputs and cost again.

If the generator returns an invalid plan, choose **Fix plan…** in Runs or Inbox. For a review that keeps the input unchanged, enter one question per line. Each question becomes a separate human approval. For a different task, paste a corrected Cycle definition in **Edit Cycle JSON**. **Review replacement** checks the plan locally and keeps the earlier steps and the record of the rejected result. It does not call a model. Check the replacement and approve it separately. The new steps can use the permissions and remaining attempts of this run. An interrupted call with an unknown result requires separate review.

For runs started in Studio, review the plan in the window. You can return to that decision after reopening Studio. For local folder plans or checklists started in the full CLI, [review at the terminal](PORTABLE.md#review-a-folder-plan-at-the-terminal). The two workspaces keep their decisions separate. Schedules, MCP and the single-file runner cannot approve a plan.

#### Review a draft one question at a time

Open **Library → Review a draft**. This local example requires no account. It checks a fictional notice. Nothing is sent.

1. Enter a draft and one question per line. Prefer a question you can answer yes to when the draft is ready. **Try safely** checks the step budget and stops before any decision.
2. Choose **Run**. Inspect the draft and the questions in order. Approve the plan to start the review. That leaves every question open.
3. Check each item against the draft. Choose **Review this decision** to see what your approval will do. **Decide later** keeps your place. **Reject run** ends the run. It cannot undo earlier effects.
4. After the last approval, compare the returned text with your draft. The example preserves it exactly. The questions and answers stay in the private run record.

In **Runs → Inspect plan**, choose **Start with a clean planner** to use a new draft and new questions. The offer appears after success for the standard planner. It keeps your step limit. If you changed the instructions or added steps, Studio leaves the original workflow intact and does not offer to remove them.

Choose **Open editable plan copy** to keep the same number of decisions. Its single input takes a JSON object with `draft` and `questions`. The copy has no answers. A different count fails the first Check. [See the input format](NODES.md#review-checklists).

To add this to another workflow, choose **Dynamic Cycle → Local · Review checklist**. Group two text inputs named `draft` and `questions`. Connect the resulting object. Allow three steps plus one per question under **Maximum steps**. The example reserves 18 steps, enough for 15 questions. Adjust that reservation within the parent’s remaining capacity.

#### Plan a second project

In **Library**, open **Folder planner**. Enter a title and headings. Approve the local plan if the proposed work fits the brief. Review the resulting names separately. The output is a list of paths and descriptions. It creates no project folders.

After completion, open **Runs → Inspect plan**. Choose the copy that fits your purpose.

- **Use with a new brief** opens a new planner with the same step limit, a blank input and standard instructions. Review the goal and final question before saving it under a new name. The new project needs its own plan and result decisions.
- **Open editable plan copy** keeps this particular set of paths and descriptions. Even if you type another project name, the copy returns the original list until you edit its steps. Keep that copy private if the names or descriptions are sensitive.

Studio offers a fresh planner only for a completed path with one text input, one local folder plan and optionally one simple approval. It cannot discard other checks, permissions or dependencies to make that copy. The original decision and evidence remain in the original run.

### Loop conditions

Choose **Loop** and select a Cycle with one input and one output of the same type. **Add checklist loop** gives you a working example. Open the pinned Cycle and choose **Fork to edit** to change what happens in each pass. Choose **Pin to parent** to use the edited version.

Use a fixed count to run every pass. Zero passes sends the original input through. Or choose **Repeat until…** and enter a condition. Set the maximum to at least one. Studio checks the output after each pass. It returns the first match and skips the remaining passes. If no pass meets the condition, open the last pass to inspect the result. Downstream steps that require that result stay blocked.

For example, have an Agent revise a draft and return an object with `draft` and a Boolean `ready`. In the Loop, use **Repeat until…**, enter `ready`, choose **True or false** and select `true`. Set the maximum to four. If the second result is ready, the third and fourth passes use no model turns. If your process requires independent review, put that Review in the Cycle.

Text can stop on a phrase, numbers on a whole-number threshold, and Booleans on true or false. Objects can stop on an exact text or Boolean value in a top-level field. Lists support a fixed count. Older text loops still support a stop phrase, including a match in the starting text. Use **Transform** for a one-time trim or case change.

Choose **Review loop limits…** in the inspector. Use **Fill preview** to try one count for all editable loops, then adjust individual counts. Check the maximum work before you choose **Apply changes**. One Undo restores all the counts. The whole plan must fit 256 expanded steps and 256 iterations. Expand a pinned child to see its own loops.

## Chain API calls

Open **Chain API calls** in Examples. Run it to pass the first ID from a GET response to a POST request. The example uses offline replies. You can edit its sample data and inspect every step without contacting a service.

Add **API call** and connect an input. In the Inspector, choose **Configure API call**. Select the method and give the service a fixed HTTPS address. Insert a named input such as `{item}` in a path, a query value or a header value. Studio encodes URL values. For a JSON body select a connected port. To send several values in one object, group them in a Transform first.

Map each response field to a name, type and JSON path such as `/items/0/id`. Leave the path empty to select the entire JSON value. Connect a field to another node. Studio adds a visible **Read one field** step. You can also connect the whole result. Use `ok` to branch or `status` to read the HTTP code. An error response can omit fields. If you need only the status, remove the other mappings.

**Live requests** use public IPv4 HTTPS endpoints on port 443. Studio does not follow redirects. Each request pauses for review in Runs and Inbox. Check the host, method, expanded URL, headers and body. If needed, enter a bearer token for this send only. Keep secrets out of the graph, samples, inputs and response mappings. The journal stores inputs and selected outputs. Anyone who receives the evidence may see them.

Choose **Send once** to approve that request. If the outcome is uncertain, check the service before retrying. Sending twice could repeat an order or another change. Reopening the run does not resend a request.

## Run a local script

1. Add **Script**, connect the upstream nodes, then choose **Edit script**. Wire input names appear in the menus.
2. Select **Bash** or **Python**. Choose one input, all inputs as a JSON object or an empty stream for **Standard input**. Use **+ Argument** for each positional argument. You can reorder them. Arguments can be visible to other processes. Keep secrets out.
3. Set **Standard output** to **Text** to keep all spaces and line breaks. For other types, print one JSON value of the selected type. Set the timeout and output limit. Choose **Apply script** and connect the result.
4. Start the run. From the waiting step or Inbox, choose **Review Script**. Check the code, exact data and limits. **Run once** starts that attempt. After success, work can continue with the existing permissions. Another attempt or pass needs a fresh decision.

For example, send a paragraph to stdin and a heading as the first argument. This Bash script returns text.

```bash
printf '# %s\n\n' "$1"
/bin/cat
```

To pass named values on, use Python and set the output to **JSON · object**. Connect a Transform to read the `body` field.

```python
import json
import sys

print(json.dumps({"heading": sys.argv[1], "body": sys.stdin.read()}))
```

**Only approve code you trust.** The process runs as your Mac user. It can read or change files and use the network. Studio uses a temporary working directory and a small environment. These do not restrict system access. A stop or timeout cannot undo changes the code already made. Check the effects before retrying. Use stderr for short diagnostics. If a large input cannot fit in an argument, move it to stdin.

### When a Script needs a folder that cannot exist yet

Each Script attempt starts in a new temporary folder. Studio sets HOME and TMPDIR to that folder. A Python Script that calls `Path.home()` sees the temporary folder. Creating a matching folder in your Mac home cannot help. Files from another attempt do not carry over.

Smith, Validate and Run can flag a specific Python check that requires a folder there before the Script can work. Inspect the named step and line. A required writer with this problem stops the new run before the first model call. A conditional route can still skip the writer. If the run reaches it, you can inspect the exact code and data, but Studio will keep the writer stopped.

- **Need only the text?** When available, choose **Review text-only run**. Compare its steps and planned calls with the full workflow. Review the inputs and permissions. Starting it makes a separate run through the named source and can repeat earlier model calls. After it completes, use **Outputs → Save & show in Finder** for a private `.txt` copy. You can reopen that run later.
- **Need the full delivery?** Inspect the Script. Return text on standard output and connect it to the step that needs it, or choose a delivery method that actually supports the destination. The text copy leaves the writer, later checks and final approval outstanding. It cannot establish that an application runs.

Studio does not read your destination, change the code or grant folder access during this check. Other ways of constructing a path can escape detection. Review all Scripts before you approve them.

## Fix an Agent without leaving Run

If a review needs support from original files, check the Agent named in the warning. A review can also use verified passages from earlier steps. In that case select **Use supplied passages only**. This choice acknowledges the advisory and keeps the existing review criteria.

1. Select **Review reader fix**. Read the requirement, current instructions and proposed tools. Clear tools the Agent does not need. If it knows the file ID, **Read files** can be sufficient. An instruction cannot grant file access.

   If this Agent has **Read files** alone, the index gives a count. Select **Review file lookup** to compare adding **List files**. This lets the Agent see the selected names, IDs and sizes. If an earlier step already supplies exact file IDs or enough evidence, choose **Use supplied IDs or passages**. This keeps access unchanged. Check those inputs before relying on them.

   For a large selection, compare the number of calls needed to list every ID with this Agent’s budget. **Search text** can find a passage and its ID without listing the whole selection. Check the actual read before you rely on a quotation.
2. Choose **This run only** or **Save a new workflow version**. Check the recipients and estimated calls. Studio rechecks your selected originals. If a file changed, review its new version before proceeding.
3. Apply the change or cancel it. **Undo last change** restores the previous setup. A separately saved version stays in your library. Review the approvals that changed. The same brief and valid selections remain in the sheet. Applying a change starts no run.

If Studio loses the reply to **Save version & use here**, select **Check saved version**. This reads the local copies, their link and the selected originals. It makes no change.

- **Use saved version here** appears when both versions and their link match. Studio checks them again when you select it.
- **Finish save & use here** adds the missing link between matching copies. **Save again & use here** is available if the new copy and link are both missing.
- If a file or a version differs, compare again or cancel. Confirm access for the new version separately.

If a connected Agent can already read the files, **Request quotes from…** opens a proposed change to that Agent’s instructions. Compare it before applying. **Add exact quote instructions** asks for the source ID, byte range and exact passage. In Runs, compare a citation with the bytes returned to that Agent in the same attempt. A matching quote shows a text match only. A search excerpt or a different range cannot establish that match. Studio checks up to eight recognized quotes by field.

In Smith, use **Review resources** to inspect the proposed tools and guidance for each Agent. Resolve missing skills locally. A saved skill supplies instructions. It gives no permission to open a file, contact a service or spend credits.

If Smith flags a missing reader, check whether an earlier step already supplies the passages. Use **Compare file lookup** to add name lookup for a reader that needs IDs. Use **Compare file readers** to compare adding **List files** and **Read files**. When several Agents appear, select only the ones that need the files. Review the change, then choose **Update proposal** or **Cancel**. You still choose which files to share in Run.

**Check local setup** compares selected and suggested guidance with the catalog on this Mac. It also checks registered tool names. A name alone cannot establish a working connection. If a version changed, choose **Compare guidance**, then **Check local catalog**. Preview the file before choosing a replacement. To add the skill and keep working files and public search available, choose **Use this version with run tools**. Select original file tools separately. To use guidance alone, choose individual file tools and leave them all off. Compare the choices before updating the proposal.

Select **Review research access** if Smith flags a research step. Compare the suggestion with the Agent’s instructions and review criteria. A connected tool can have a different purpose. If an Agent has an empty explicit selection, **Use run defaults for this Agent** can replace it in the proposal. This can include working file writes, approved originals and public search. Check the other recipients first. Choose **Update proposal** or **Cancel**. **Undo resource change** returns to the previous proposal.

### Check a choice before running

Select **Test routes locally**. Enter sample answers and choose **Update preview**. Select **Pin for comparison**, then change one answer. Check which steps can run or skip and which inputs reach each join. A port named only-true cannot enforce a branch. Use the wire condition. The preview uses sample values and counts expected model attempts. Actual model responses, tool results and costs can differ.

An Agent can still run when an earlier reader is skipped. Choose **Show steps** or **Needs attention** to review possible gaps. Expand **Possible tools and evidence** on an active Agent to see what it can use if approved. Compare an example passage or web lead with the previous route. An input can keep the same name while losing its source. A preview cannot establish that an Agent received a passage, used a tool or verified a claim. Check the actual attempt in **Evidence**.

### Add evidence to a saved run

1. Open **Runs → Evidence → Inspect**. At a checkpoint select **Add source**, or review a source that Studio detected in a response. A path or URL can identify a requested source. You still decide whether to open it.
2. Choose the receiving step, claim and scope. For a local repository, confirm the exact branch or revision and exclusions. If the revision is unavailable, supply a matching checkout or a reviewed excerpt. Do not rely on a different branch.
3. Select **Approve & open once** to inspect the source. Opening and reading leave entries in the run history even if you cancel. Review the passage, version, location, omissions and other copies. Focused allows three lookups per inspection. Deep allows twelve and can find a phrase across the selected text.
4. Check which judgments and approvals would need another review. Apply the evidence, defer it or decline. Continue separately. A required gap can keep one decision on hold while unrelated work proceeds. An explicit exception stays in the record. A verified passage establishes the text at that location. You must still check whether it supports the claim.

## Choose skills and tools

If Run shows **Review sources**, check which Agents need evidence. **Review public searches** takes you to the search options. **Review document inputs** takes you to the source selection when one is available. These warnings use the task, review criteria and possible routes. You can proceed with adequate supplied evidence. A cleared warning does not show that an Agent inspected a source.

### Find what used an attempt

In **Runs**, choose **See breakdown** beside the model attempt count. Choose **Attempts and tools** on a step to start with that step. The totals at the top cover the whole run. The filter changes the list below. Open an attempt to see its setup and recorded activity. Choose **View step** to inspect the step in its current state.

A draft with two revisions and two checks on every draft uses nine attempts. Three are for the drafts. Six are for the checks. A recheck of just one failed criterion uses one more. A skipped step uses none. Setup can fail after the attempt starts and before Studio contacts a model. Check the provider for actual use. If a result is uncertain, check for effects before retrying.

- **Originals** count reads that returned bytes. Looking up file names and searching for passages are separate. A folder listing can succeed without reading a single file.
- **Web** counts recorded replies. A blocked search stays local. A missing reply can leave the result uncertain. A returned excerpt cannot establish that an Agent opened the page.
- **Connected tools** show results approved for return. An action can take effect even if its result never reaches the Agent. Check the service before repeating it.
- **Guidance** shows the selected instructions and whether the attempt recorded them with a reply. A completed run can also show that Studio checked the request record. This does not establish that the Agent followed the instructions. Choose **Check local versions** to compare only the named files on this Mac. That check grants no access. Restore a missing version or select different guidance for a new run.

### Choose tools for a manual run

For each new manual run, check **Agent tools** before you allow Codex. Check **Who gets run tools**. It lists Agents that use run defaults and those you have set up to use run tools with instructions.

- **Working files** lets Agents list, search, read and write text files in a private folder for the run. In **Runs**, open **Agent activity** or **Agent tools** to inspect those files. To provide original documents, use the file picker. Originals stay read-only. A working copy, a hash or a search result cannot show which original passages the Agent read.
- **Search the web with Exa** starts on. For exact searches, enter one per line and confirm sharing them. Agents can repeat these searches within the budget. With no approved terms or topic, no searches go out. Turn Exa off for private work.
- **Let Agents choose searches** allows selected Agents to follow leads. Enter one public topic or select **Use starting text** and review the copy. Keep private details out. Review the selected Agents and their focus, set the number of searches per Agent per attempt and confirm. You can suggest searches or leave them blank. Each retry or repeat gets a fresh budget. Agents outside the selection have no built-in web access in this mode.
- Check the names under **Choose Agents and focus**. Studio leaves likely private and supplied-only tasks out of new search suggestions. It can misread a prompt. You can include a flagged Agent or use **Exclude flagged Agents** to remove those selections together. The topic and other roles stay in place. Confirm the new group before sending. Exact searches still apply to all Agents using run tools.
- Each selected Agent searches with the public topic, its assigned focus and any suggestions. Search closes before Studio gives the Agent the private task, files or revision notes. The Agent cannot use private details to refine those searches. One tool call opens the task. Successful Agent-chosen queries appear in local run history. Exa returns excerpts that can mislead. Review each deciding source separately.
- Open **Tool budget per attempt** to change the default of 64 calls and 128 KiB of replies. This budget includes calls to selected source tools. More calls and larger replies can increase wait time and use more allowance.

The choices apply to the current run while Studio stays open. They can override a general instruction in the Agent prompt to avoid tools. They apply only to the listed Agents. An existing selection of instructions or file tools stays separate unless you enable run tools for that Agent in the editor. Generated child steps, reviews, Smith and schedules stay separate. To change access on an unfinished run, pause work, open **Runs → Agent tools**, and choose **Save for this run**. Working files stay on this Mac when access ends.

### Fix an Agent’s research access

In a failed Review, choose **Request revision** and open **Tools for** the author. **Next attempt** shows that Agent’s current settings. **At start** describes the attempt that produced the draft. Missing history stays unknown. Compare the recorded replies with the inputs. A folder listing contains no file text. Web search can return excerpts. If the check requires an original, use **Evidence → Inspect** to verify the passage or keep the gap open.

1. For an eligible author with no approved search, choose **Set up search for this Agent**. This selects the author alone for a new topic or adds it to the existing group. In a repeated step, the selection covers every pass of that Agent. Other uses of a shared Cycle keep their own selections.
2. Check the public topic, selected Agents, search limit and sharing notice. Search terms are optional. To keep a fixed list of queries, use **Review tools for this run**. A task can restrict search. Check the instructions before changing access. If the author cannot use run tools, review the Agent in the editor for a new run.
3. Save the settings or cancel. Neither choice starts a model call. If another window changes the settings during editing, cancel tool changes to see the saved version. Review your note and the cost, then send the revision separately. If the settings change before submission, review them again.

### Choose instructions and connected tools

Select an **Agent**, then **Choose skills & tools…**. Search the local catalog, preview a skill or include your user `AGENTS.md` file. **Add a local skill** copies an instruction file into Studio. It does not install software or change Codex. Selected instruction text goes into the Agent prompt in the order shown. More text uses more context. A changed file needs a new review.

For a research Agent that needs a skill and web search, select the skill and turn on **Use run tools with these instructions**. Then choose **Apply to Agent**. In Run, review the instructions and approve the tools separately. You can approve a public topic and leave suggested searches empty. When Agents choose their own searches, Studio sends the skill text to Codex only after public search closes. Use **Runs → See breakdown** to check the recorded replies.

Keep run tools off for an Agent that needs only guidance. An Agent can use MCP tools or run tools. To use both in a workflow, assign them to different Agents and check what each step passes on. **Use run defaults** removes added instructions and MCP tools. A saved run keeps the choices in its snapshot.

Select any combination of list, search and read tools. **Select all** selects all three. The run still needs approved files. **Use run defaults** allows all three reader tools when you approve originals. A restriction applies to that Agent. Other steps can still send it data.

### Connect a server for one Agent

1. Choose **MCP servers**. Search the registrations in your Codex settings. Listing names does not connect to a server. Some registrations need authentication or start options that Studio cannot import.
2. Choose **Review launch** for a local command. Check the program and arguments. Launching the server lets it use your file and network access immediately, even to list tools. Choose **Review connection** for a public HTTPS server. Check the address before you connect. Studio does not use your Codex sign-in for the server.
3. Choose individual tools or **Full access to these tools**. The latter selects every eligible tool shown for that server. **Use selected tools** saves the choice in the editor. Only these tool versions are included. New tools need a new review.
4. Choose **Apply to Agent**. Choose **Run** and **Review Agent access**. Use included usage. You can disconnect tools from the active run. A connection that has yet to start a run expires in five minutes.
5. When **Tool call waiting** appears, choose **Review**. Check the exact arguments before allowing the call. Review the result separately before sending it to Codex. You can decline either step. Declining a result cannot reverse the call. If a reply is lost, check what happened at the server before allowing a repeat.

Only use servers you trust. Tool names, descriptions and argument formats go to the selected Agent. Servers can change files, send data or charge for their own services. A run can take longer while you review each call. Local servers need direct installed commands with no extra credentials. Public servers need an HTTPS `/mcp` endpoint that accepts unsigned requests and returns JSON. Studio supports simple argument types and text results. Servers that need their own account, package installation or event streams need a different connection.

### Reuse a set of MCP tools

After you review a registered server and select its tools, choose **Keep setup…**. Name the selection and choose **Save tool set**. Use a name that distinguishes the purpose, such as *Club reader*. Keep account details out of the name. Saving a set is separate from **Apply to Agent**. You can keep it even if you cancel the graph edit.

On another Agent, open **Choose skills & tools… → MCP servers → Saved tool sets on this Mac**. Check the registration and tool names under the label. Choose **Review setup**. Compare the command or public endpoint before connecting. Studio checks the registration and the exact versions of the selected tools. It leaves other tools out. A mismatch requires a new review. Choose **Apply to Agent** to keep this choice in the graph.

For two different registrations, review each independently. Choose the appropriate set on each Agent. A set contains a local label, the server name, its registration digest and the selected tool names and digests. The label stays on this Mac. Only the usual server and tool pins go into the graph. The name cannot verify an account. Studio cannot sign into an authenticated server through this feature.

- **Forget…** removes the shortcut. Existing graphs keep their pins. To remove the selection from an Agent, choose **Remove** and then **Apply to Agent**. Disconnect a running session separately.
- Reopening Studio keeps the tool sets. Review the connection again before use. Existing account policy, run consent, tool call and result approvals still apply. Saving, listing or forgetting a set starts no server and makes no model call.

### Review before you run

Choose **Apply to Agent**. Before launch, choose **Review Agent access** and check the exact instructions. If Studio restarts, reconnect access from the run before continuing. The review sends no model request.

## Choose files for a ZIP

Connect one or more inputs to a **Transform**. Choose **Choose files for a ZIP → Edit files…**. For each file, select an input and give it a name. Use a name such as `Notes.md`, `Plan.txt` or `Data.json`. For a field inside an object, enter a path such as `notes.summary`. Leave the path empty to include the whole input. Use JSON for objects, numbers, lists and true or false values.

Studio adds `START-HERE.md` and `manifest.json`. Choose distinct names even if their capitalization differs. Select **Apply changes** to check the list. Then validate the complete graph. A field in an open object can still be missing at run time.

## Write a bounded transform

Select **Transform** and connect a text input named `title`. For one action, try **Trim whitespace**. For several actions, choose **Combine several actions → Edit actions…**. Each step can use the input and values from earlier steps. Choose **Result** and **Apply changes**. Studio sets the output type. Undo restores the previous configuration.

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

Open **Library → Exhibit labels**. Each of the two drafts and two independent checks uses one model turn. Use the [adapter guide](ADAPTER.md) to check eligibility first. For an offline example with a real human decision, use **Reading rehearsal** instead.

1. **Record the source.** Use `Tin lighthouse` for the name. For the collector paragraph try `The collector remembers a red tin lighthouse on the kitchen shelf. The maker and year are unknown.` The two local checks require nonempty input.
2. **Read the brief.** A separate reviewer gets the original inputs and the draft. Look for invented names, dates or claims of ownership. An assessment is a separate call to the same model family. It cannot establish authenticity.
3. **Approve the brief for drafting only.** Check the original words under **Sources**. **Request changes** retires the affected judgments. A revision requires extra attempts. Check the run limit before granting them. **Reject** ends this run.
4. **Check the label.** A new draft uses the source and the approved brief. A separate review checks the quote, attribution, length and uncertainty. The reviewer can still miss mistakes. Read the label yourself.
5. **Inspect the exact copy.** Review the mapped files and digest before deciding. Revising this label keeps the earlier brief approval. Final approval permits a local copy. **Download reviewed ZIP** saves the reviewed documents. The separate **Private evidence** archive also contains earlier drafts, notes and decisions. No step publishes the label.

## Check a shared dependency

Select a pinned node and choose **Find uses of this pin**. Inspect the current definition, saved versions and run snapshots in this workspace. Follow the node names from left to right in each path. Repeated calls count as one structural reference per node. The report flags unreadable records. It cannot see unrelated workspaces, exported files or another person's copies.

**Fork to edit** creates a separate draft. **Pin to parent** updates just the selected instance. Save the parent to retain that change. Reopening an earlier parent version restores its original pins. Existing runs keep the graph used at their start.

## Explore a plan before deciding

Choose **Library → Reading rehearsal**, select **Run** and enter a title. This example needs no model. At the decision open **Roadmap**. Select a task or follow a **Needs** or **Unlocks** link. **List** gives the same tasks in scheduled order. The estimate uses relative points and one slot per owner. It does not predict a delivery date.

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
