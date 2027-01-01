# Studio changes

## 0.1.53 · Mac preview · build 54

- [Revise one Agent’s instructions](GUIDE.md#edit-one-agent) without sharing other tasks. Check the exact request before sending one turn. Compare the proposed text with the original, then apply or discard it.
- Keep follow-up questions with that Agent. If you change the workflow, choose the target again. Use build 54 or later to reopen a saved receipt for this edit.

## 0.1.52 · Mac preview · build 53

- Update from a new, untouched graph without saving it. Review real changes and choose whether to keep a draft or discard the changes. See [update options](GUIDE.md#update-studio-with-a-graph-open).
- Combine selected instructions with run tools on the same Agent. Review the instructions and the run permissions separately. Keep build 53 or later to reopen graphs saved with this setting.
- Review the flagged Agents before you approve public research. Exclude them together or adjust individual assignments. A change to the recipients clears the previous approval.
- The offline runner now waits for the worker to finish registering or leave its synchronization lock before stopping.


## 0.1.49 · Mac preview · build 50

- Open **Graphs → Review a draft**. Enter a draft and one question per line. Inspect the generated plan, then review each question separately. The result is your original text. This example uses no model or network.
- After success, start another review with a clean planner. An editable copy of the generated child keeps its question count. Neither copy keeps your text or approvals. Use build 50 or later for checklists, their runs and new checklist-specific Builder receipts.
- The full CLI can retain these reviews with `--review-plans`. The single-file runner can check the definition and rehearse inputs. Only Studio and the full CLI can operate the generated plan.
- In sample requests the Builder guidance added 294 UTF-8 bytes when a Dynamic Cycle guide was already present and 667 bytes when both instructions were new. Unrelated requests added zero bytes. The change adds no model turns. Actual token usage depends on the request.

## 0.1.48 · Mac preview · build 49

- A run can finish without a final output when its last steps were skipped. The preview and Runs now say so. Select a final step and choose **Require this result** if that should stop the run. A missing result takes you to its source.
- Optional routes keep their behavior. The portable runner omits unused inputs alongside other steps. A single input by itself keeps its previous behavior. Use build 49 or later for graphs and runs that use the new Check.
- The Check runs locally without a model call. The Builder instructions add 154 UTF-8 bytes to each request that includes the graph rules. They add no model turns.

## 0.1.47 · Mac preview · build 48

- In a simple local run, choose **Correct inputs…** after completion, rejection or a failed Check. Compare the text and see what needs to run again before you decide. The original stays intact.
- The correction waits for **Continue**. It needs its own approvals. Compare it with the original in Runs. For the weekly notice, use **Find by input** to see the corrected and earlier records together.
- Keep both runs on this Mac. Use build 48 or newer to check correction links. Older builds can display a link warning.

## 0.1.46 · Mac preview · build 47

- If Builder stops at one missing source, choose the step you meant and check the same proposal locally. This takes no extra model turn. You can still edit the request.
- Review the proposed connection and other changes before applying them. A source choice cannot remove an existing approval. Use build 47 or newer to reopen a local proposal saved with this choice.

## 0.1.45 · Mac preview · build 46

- In a failed Review, see which tools the author can use next and what the last attempt actually received. A teammate’s search access stays separate.
- Choose **Set up search for this Agent**, review a public topic and let the author pick the queries. You can keep an existing group. Exact search lists stay separate. Saving tools preserves the note and starts no revision.
- If another window changes the saved tools, check the new settings before sending. Studio keeps your note.

## 0.1.44 · Mac preview · build 45

- Try **Weekly notice with booking ID** in Graphs. Compare the two room entries, check the exact notice against the booking and decide inside the reusable step. No message goes out.
- In **Runs → Find by input**, enter an exact starting value such as a booking ID. Compare decisions for the same value and read the approved copy. Studio flags incomplete searches and runs that continued past failed checks.

## 0.1.43 · Mac preview · build 44

- Try **Folder planner** in Graphs. Give it a title and headings. Review the proposed work, then check the names it returns. It creates no project folders.
- For a completed, simple folder planner, open **Inspect plan → Use with a new brief**. Start with a clean planner. An editable copy of the exact plan still contains the original paths and descriptions.
- In the full CLI, use [local plan review](PORTABLE.md#review-a-folder-plan-at-the-terminal) to leave and reopen a private run without opening Studio. A person decides each waiting step. The standalone runner and MCP cannot make these decisions.

## 0.1.42 · Mac preview · build 43

- **Next** moves between running steps. Checkmarks identify verified completions. **Show decision** takes you to a waiting step and leaves the decision to you.
- Use **Back to matches** after a node search. Studio keeps your place in Canvas and Outline. A search jump can minimize Builder to reveal the card. The draft stays available.
- **All runs** restores your filter, search and reading position. While a run opens, the list stays visible. Changing the search cancels the jump.

## 0.1.41 · Mac preview · build 42

- Review the named files that make up a complete decision. After final approval, use **Outputs → Save files & show in Finder** to get those files in their original formats. The full step outputs and ZIP stay available separately.
- In a decision, **Compare sources** puts cited text beside each recorded passage. If the author can revise the claim, **Prepare revision…** adds its source ID to an editable note. Review the note before sending.

## 0.1.40 · Mac preview · build 41

- Keep typing or edit the graph while Builder replies. Compare compatible edits locally. If both versions change a label, choose which version to preview. Check changes to decisions before applying them.
- To pick up later, open **Drafts… → Conversation copies → Keep conversation**. The copy stays on this Mac. It includes the discussion, unsent text and proposed changes. Opening it starts no work.
- Save shows when you have edited a newer draft. The library keeps the exact version that finished saving.

## 0.1.39 · Mac preview · build 40

- Compare two routes before spending a model attempt. If an answer loses its source when a branch skips the reader, select **Show steps** to see what changed and where to check.
- In Builder, compare a file lookup or reader change before you apply it. **Check local setup** compares proposed skills, saved versions and tool registrations on this Mac. It starts no server and grants no access.

## 0.1.38 · Mac preview · build 39

- If a reader needs file IDs, choose **Review file lookup** in Run. Compare the change before you approve it. You can supply IDs or passages instead. For large folders, Run shows the cost of listing every file.
- Builder can recover stray backslashes and reduce an oversized output limit on a new Script before review. Check the proposed text and code. Studio stops before sending an identical repair request.
- Use this version or newer to reopen new Builder receipts. Your existing receipts keep their original checks.

## 0.1.37 · Mac preview · build 38

- Builder proposals and repairs can keep running past four minutes. After two minutes choose **Keep waiting**, **Abort attempt** or **Retry**. You can change your mind. Review a stopped request before sending it again.
- If the editor has changed, find the interrupted request in **Drafts…** while the window stays open. Use **Keep draft** to save the text before closing.
- Select **Let Agents choose searches** in **Agent tools**. Review one public topic, the Agents and their search limits. Suggested queries are optional. Search closes before the private task opens. Existing exact searches retain their scope.

## 0.1.36 · Mac preview · build 37

- Builder flags research tasks that may need tools. Compare a change from an empty selection to run defaults, then apply it to the proposal or undo it. Review public searches separately in Run.
- Run shows which Agents may lack a search or a path to originals. An enabled Exa checkbox with no approved searches allows zero searches.
- Runs distinguishes folder listings, working file reads, original reads and web searches. Check the approved search count at the start of each new attempt. Older attempts can show an unknown count.
- From a failed review, check the author’s activity and change tools for future attempts without losing the revision note. Saving tools starts no work. Review the affected Agents first.

## 0.1.35 · Mac preview · build 36

- If a revised draft passed review but a separate comparison needs the earlier correction record, choose **Recheck with history**. Inspect the excerpts first. One new comparison can leave the draft, reader and passing checks in place.
- A failed comparison stays blocked. A later retry cannot reuse the history permission. If you choose a revision, the prepared note focuses on the remaining finding.

## 0.1.34 · Mac preview · build 35

- See what a text Check received, what it required and which failed findings went forward. Prepare a targeted revision directly from the failed step. Review and edit the note before sending.
- A direct supporting reader can receive just the revised draft for one review cycle. Reviewers and connected comparison steps can check the version link. Earlier decisions and review exceptions stay in history.
- Run can request exact quotes from a connected reader. Inspect quote matches against recorded reads. Builder and Run flag more ineffective routes and missing paths for evidence.

## 0.1.33 · Mac preview · build 34

- The slow call notice closes when Runs shows the attempt has finished. A late Inbox refresh cannot restore controls for a completed attempt in the open run.
- Route preview now uses your chosen theme for decisions, warnings and outcomes.
- The guide covers in-place reader fixes, sample routes, search approval and late evidence.

## 0.1.32 · Mac preview · build 33

- A long model call in a manual Studio run can keep going after two minutes. Wait, abort the attempt or review it before retrying. For an eligible interrupted call, **Review & retry** lets you retain completed work and confirm one new request.
- Review missing readers in Run, keep your selections and compare a temporary change with a new saved version. Builder can propose individual resources and check for ineffective conditions. Test routes before starting.
- Add evidence at a checkpoint, trace passages and check which decisions depend on a changed source. Public searches require an approved list. Exa starts on for new manual runs. An empty list permits no search.

## 0.1.28 · Mac preview · build 29

- **Automatic fixes** retain earlier validation findings across turns, so each correction can address more than one issue. The original sharing choices still apply.
- **Builder** checks nested fields and ZIP paths before showing a proposal. A reference to a missing field or incompatible type can trigger an automatic correction. Studio checks fixed form answers and the connections between a Cycle and its parent. Open inputs stay available for checks during the run.

## 0.1.27 · Mac preview · build 28

- **Builder** checks a complete proposal before showing it. It can restore private node settings and group inputs locally. For other validation errors it can request a correction without another click. Select the repair allowance beside Send to change it. You still decide whether to apply the result.
- **Send full request** lets you proceed when the Builder prompt exceeds 64 KiB. Review the size and possible extra turns first.
- **Agent tools** enables working files and public search for new manual runs. Turn off web search in Run to keep queries from going to Exa. Select originals separately. Open Agent activity in Runs to see working files and tool outcomes.

## 0.1.26 · Mac preview · build 27

- **Fix plan** lets you repair an invalid Dynamic Cycle in the same run. Inspect the proposed replacement before approving it. Earlier results stay in place.

## 0.1.25 · Mac preview · build 26

- **Run in background** lets you keep editing or start another graph. A busy model request queues. The Inbox shows queued requests, attempt limits and completed runs.
- **Continue review** keeps completed checks when the draft is unchanged. You can recheck failed criteria, repair plan references locally, and choose to send a complete correction over 64 KiB.

## 0.1.22 · Mac preview · build 23

- **Use draft anyway** lets you review the failed checks and continue with the unchanged draft. Studio keeps the findings and your decision. It makes no new calls for the correction. Later steps still need their own permissions.
- **Check & attach receipt** shows what the local check covered. Repeated failures explain which evidence is missing. If you choose to retry without new evidence, Studio shows the cost first.
- **Halt** stops a whole run. Soft lets active steps finish. Hard asks them to stop now. A nested Halt needs permission to stop the parent run.
- **Builder** lets you review a request over 6,000 characters and send it in full if it fits in the turn.

## 0.1.21 · Mac preview · build 22

- **Script** runs Bash or Python. Connect inputs to standard input and individual arguments. Send the text or JSON result to another node. Inspect the code and actual inputs before each run. **Transform** still handles built-in operations.
- **Loop** can stop after a pass meets your condition. Inspect the result that stopped it. Adjust several pass counts together, preview the extra work and undo in one step. Counts above 25 are available within the graph's expansion limits.
- In an Agent, choose local skills, add a skill to Studio, include your user instructions or choose which document tools to allow. Review selections at launch. You can see local MCP registration names here. They do not connect in this build.

## 0.1.20 · Mac preview · build 21

- Write in a wider Builder field. Open the provider menu for review, drafts and settings.
- Right-click a node or wire and choose **Add comment**. Notes are private to this exact graph version. Ask Builder a question or request a change from a selected note. Review the request before sending.
- Builder fixes unambiguous reserved node names locally and shows the change in the proposal. Ambiguous references still require correction.
- Recheck a busy review in place. Studio checks whether that run can continue, keeps your notes and lets you attach a local receipt before sending. It tracks each recurring failed check separately.
- See the active step, its elapsed time and when Studio last heard from the run. Motion stops when contact is delayed or reduced motion is on.
- Allow another retry or revision from the step that needs it. Review how it affects the run before confirming. You can raise your model attempt limit above 100,000. Provider, billing and access checks still apply.
- Choose **Loop** to repeat a Cycle. Try the editable checklist or use a saved Cycle. Each result becomes the next input. Existing text loops still work.

## 0.1.19 · Mac preview · build 20

- See which checks failed again, how many times and what the author could read. Inspect the original instructions and verify selected files before deciding what to send.
- Checking files stays local. Preview the exact evidence and choose whether to include it. A file check cannot prove a claim or replace research.
- If the same checks fail again, Studio asks for confirmation before another revision with no note or evidence. Edit the draft and choose **Save and pause before checks** to keep the correction without starting a model call.

## 0.1.18 · Mac preview · build 19

- Open **Outputs** in a completed run to preview files and save an editable copy in Finder. The full evidence archive stays separate.
- Go straight from **Inbox** to failed checks. Send the findings with an optional note or correct the draft yourself. Inspect the original documents and choose whether to include evidence. Keep earlier work and review the effect on dependent steps.
- **Starting inputs** shows the recorded request. **Edit inputs & run again** restores prior selections for review and asks for fresh permissions.
- Drag nodes from the drawer. Follow running steps, find failures at low zoom and see elapsed time while Builder works. Check MCP and scheduler status in the toolbar.
- Compare two connected values, invert text checks, or choose a pinned Cycle for Builder to inspect. Try the local Festival dispatch example or its separate AI review version.
- Includes build 18 recovery for interrupted manual requests. Existing holds and credit limits remain in force.

## 0.1.17 · Mac preview · build 18

- If a manual request was interrupted, open **Settings** or **Check Codex access** in Run. Studio checks for other clients locally. You can leave the request on hold or confirm that its result and usage will stay unknown and allow future manual requests.
- The decision never sends or retries a request. It preserves the earlier hold, keeps model schedules off and requires a separate decision in the Mac window. Automatic credit reload must stay off. Studio checks the same account, zero credits and included usage before each new request.

## 0.1.16 · Mac preview · build 17

- Studio coordinates short display reads with the start of a model request. A progress update could previously cause a false busy error before dispatch. The existing guard stays in force.
- The standalone CLI keeps the workspace you select with `logs --home DIR`. Checking or pinning a named graph no longer waits for unrelated input from an open pipe.

- Build a standalone offline runner or the CLI with MCP from a reviewed checkout. Neither requires the Mac window. The single-file runner uses memory for one occurrence, stops at a human decision and rejects requests for model access.
- Local activity names new MCP requests to list imports, inspect their file lists and check their contents. It keeps file names, contents and import IDs private. Earlier unidentified requests keep their original label.
- In Terminal, `clauck imports` preserves the spelling of imported names and counts every file. Each entry shows how many of those files are logs.

## 0.1.15 · Mac preview · build 16

- Choose **Graphs → Imports → Check all files** to verify each original against its import receipt. You can also use `transfer-verify` in the CLI or over MCP.
- Archived times and live schedules now have separate labels. Open **Schedules** to check the current state.
- A local command installation can use an explicitly selected, verified Studio bundle while a previous window stays open. Checking for updates by itself never changes the command tools.

## 0.1.14 · Mac preview · build 15

- Open **Graphs → Imports** to browse a prepared local import. Inspect the saved Cycle, original definitions, settings notes and dated files. The original log stays private to the window. No imported run can resume.
- Review an imported time against the exact saved Cycle. Check the time zone, fixed inputs and permissions before enabling a new schedule. An import grants no permissions and starts no timer.
- On a Studio-only installation, `clauck list`, `clauck imports`, `clauck logs JOB` and `clauck schedules` use the installed app. `clauck mcp` serves the same Studio operations. The launcher refuses an unverified app and never starts an older job.

## 0.1.13 · Mac preview · build 14

- Studio can use a separate, locally approved route for new Builder requests and manual runs after one fixed live test succeeds. The earlier result stays permanently unknown. Previous runs and model schedules stay blocked.
- The new route requires the reviewed personal account, available included usage and an explicit zero credit balance. Keep auto-reload off. A missing check, a changed account or a new unresolved attempt stops dispatch.
- Settings shows which work can proceed. The original run stays available for inspection. An old or duplicate start cannot acquire a new grant.

## 0.1.12 · Mac preview · build 13

- See other known Studio apps, workers and loaded background jobs before a permanent hold decision. Check again after you close them. If the check is incomplete or finds activity, confirmation remains unavailable. The check stops nothing. A snapshot can miss custom launchers or a later start.
- Right-click a step or press Shift–F10 to choose **Run to here**, **Try this step safely** or **Package a branch**. Run to here opens a new run setup with that step and its prerequisites. Review permissions before starting. A conditional branch can still skip the step.
- Try an individual step while an unrelated Check has no wires. Running the graph still requires valid connections.

## 0.1.11 · Mac preview · build 12

- In Runs, select an uncertain model step whose later retry stopped locally. Review permanent hold offers a separate Mac confirmation. Recording that the result is permanently unknown preserves the original evidence and blocks replay. It keeps Codex requests and model schedules on hold.
- Try the fixed Three herbs example once offline after recording the decision. It uses one sample reply. The live test stays unavailable because the current adapter cannot guarantee included-only use.
- Run, Step once and Run again now ask macOS to preserve exact typed input. Duplicate JSON keys and incomplete file reads block Start and identify the input to fix.
- A busy run no longer looks like a broken link to its original. The link becomes available after verification. Review close saves, pin changes and skipped records with more context. Recorded answers retain their labels through nested Cycles.

## 0.1.10 · Mac preview · build 11

- An interrupted hold update now blocks both inspection and ordinary use until the stored records agree. Studio will not silently select an earlier state.
- A schedule rechecks permission after reserving a run and before sending it to a worker. If a hold intervenes, inspect the unstarted run in Schedules. Resume applies only to future triggers.
- Workers check for a hold before counting a model attempt. A hold that arrives after a recorded start can still use a local attempt slot. The adapter checks again before starting a provider process.
- The original uncertainty remains on record. This update grants no permission to retire an attempt, run a model or resume any schedule.

## 0.1.9 · Mac preview · build 10

- Start with your inputs. Open **Run details** for the graph fingerprint and retry rules. Required permissions, possible credit use and attempt limits stay visible.
- Read recorded answers in question order in **Runs**. See **Full JSON** or **Original text** for exact values. Unmatched output uses the recorded keys or original text.
- A stopped or rejected run keeps your note in **Log → Whole run**. Only a completed run offers a private evidence ZIP, which includes operator notes.
- See why a local rehearsal counts a pinned Cycle once. A run shows its inner steps.
- Check the local evidence behind a blocked model retry. A hold prevents automatic model schedule activation. This build cannot authorize a recovery test or retire an unknown result.
- A failed update check clears old update information. A missing rollback copy has specific guidance.

## 0.1.8 · Mac preview · build 9

- Minimize Builder to make room on the canvas. Reopen it with your draft, proposals and hold guidance intact.
- See why an unconfirmed model step followed by a blocked retry cannot run again. Inspect its journal without repeating the request. This update leaves existing holds in place.
- Rehearsal lists inputs before the steps that depend on them. See which replies you supplied, which results used them and where the rehearsal stopped.
- Fork a completed local run from a step. Review the new run separately. The original history stays intact.
- See the file you loaded, compare saved snapshots and identify local records that a search skipped.
- Review schedules before starting due runs. See when a text count uses Unicode code points.

## 0.1.7 · Mac preview · build 8

- Change your included-use reserve in **Settings** while an earlier Codex turn is on hold. Saving this preference keeps the earlier result unknown and leaves credits off. The composer shows **Review hold** in place of Send.
- Compare the current account and balance with a saved reference separately. See which phase failed on new attempts. A comparison never verifies an earlier result.
- A due model schedule that encounters a pending turn pauses. Resume it separately to accept future triggers. Local schedules continue.
- Choose **Try safely** or **Try this step safely** to rehearse local steps without running a model, creating a run or granting access.
- Find prefill values by name. See errors next to the question that needs a change. Selecting an answer keeps the row height steady.
- Spot a missing search term on the affected graph in the library. Make a repair copy without changing the saved graph.
- See what a new Cycle version changes for connected steps. Review local package updates without moving a pin.
- The running Mac app draws its Dock icon in your selected accent.

## 0.1.6 · Mac preview · build 7

- Use the dark orange theme or choose another appearance. Press Command-K to find commands and open **Try an Agent layout** for a local practice decision.
- See what a run needs before starting. Inspect a step from its card, follow return paths and read cancellation notes in the log.
- Review answers in question order, edit individual answers and open **Exact answers** to inspect the values. Correcting an answer clears its error.
- Keep a scratch edit when graph JSON fails to parse. Fix an invalid loop limit in place before validating the graph.
- See how to resolve a stopped model session. An update leaves the hold and prior attempts in place.

- Try **Library welcome** offline. Enter a library name, check the greeting and decide whether to add a check mark.
- Mark a text input as required to stop blank values before a run starts.
- Open the **Stamped greeting** example file to inspect a reusable Cycle and two passes through a loop.

## 0.1.5 · Mac preview

- Put files in reading order with names like `00-START.md` and `01-Notes.txt`. The builder and file editor now use the same rules.
- Check the draft locally as you type. See the file count before sending. Use **Show in draft** to select a file name that needs attention.
- Keep an explicit file list intact across wrapped lines, source aliases and common list punctuation. Check known source types and duplicate keys before a model turn.
- Test a first proposal and an independently reopened ZIP from the packaged files before signing each Mac build. These checks use a simulated model.

## 0.1.4 · Mac preview

### Graphs and copies

- Search by name, step, version or ID. Review a diagram, ports and saved snapshots before opening or pinning a graph.
- Use **Make a Copy**, **File → Save As…** or **Save as copy…** in a proposal. The original and its version links stay intact.

### Scripts and loops

- Pick a named action. Edit templates, lookup examples, ZIP files and sequences of calculations without writing JSON. Inspect pinned steps without changing them.
- Add a **Loop** and choose a text action or a whole Cycle. Existing graphs keep their limits.
- Enable Undo as soon as the edited field loses focus.

### Run inspector

- Find active runs, follow work inside pinned Cycles and inspect recorded inputs, outputs and events for each step.
- Pause, step through individual attempts, resume or stop a run. Inspect an interrupted run before recovery.
- Preserve a single-step stop through recovery. Block stale retries and queued work from an earlier pause. Let active branches finish before resolving an uncertain model attempt.
- Require a renewed decision window before approving, rejecting or requesting changes after expiry.
- Keep pin lookups bounded. Flag missing journals and withhold unreadable filenames.

### Provider settings and proposals

- Set a reserve from 0 to 99% or allow Codex credits from **Settings** (⌘,). New workspaces keep no reserve and use included allowance. A change cannot grant credit use to existing runs.
- Keep an exact document map local, bind its field references to the proposed step, and validate the wiring. Ask for a correction without retyping the request.

### Personal Codex

- Choose Codex and send a request. Studio checks the account, remembers the choice locally and returns a proposal. Review or undo changes before starting a run.
- Use the sliders to preview the message or share additional settings. Use **Settings** to verify eligibility or forget a selection.
- Keep an uncertain call on hold across restarts. A cancellation before the first write leaves the provider usable.
- The builder now receives the requested version rule and valid document naming rules.

### Build a Cycle

- A normal build now produces a universal Mac app. The optional Codex route still requires the pinned Apple silicon CLI.
- Use the Mac window or launch the editor in a browser. The graph, text outline and JSON editor operate on the same definition.
- Draft an edit from natural language. Inspect the exact Codex message, choose whether to keep the proposal and compare each revision before applying it.
- Connect typed ports, run parallel branches, join conditional inputs and repeat a pinned child up to 25 times. Find all local references before you fork and repin one consumer at a time.

### Run and review

- Try **Exhibit labels** for two separately reviewed approvals and a private document ZIP.
- Compare selected originals against a separately retained inventory and SHA-256. Root collections are checked before scheduling parallel inference.
- Open a completed evidence ZIP without importing it. Check its digest, inspect approved documents, and search current and superseded assessments.
- Inspect task dependencies, simulate a hold and export revision-specific feedback in **Reading rehearsal**. Reopen the same projection in the evidence reader.
- If you explicitly accept shared usage risk, choose a 75% or 45% reserve for one guarded session. The unconfigured route refuses spendable credits.
- An uncertain guarded turn now blocks later guarded sessions on this Mac until you reconcile that exact attempt.
- Define structured output schemas. Use deterministic transforms, source checks, separate assessments and revision-bound approvals.
- Build forms by hand or let an agent arrange or design them. Compare alternatives, edit inputs and save private drafts in the decision inbox.
- Limit model attempts per run. Pause, cancel, reconcile interrupted work and recover unaffected results. Earlier unmarked runs require an explicit check before continuing.
- Verify original text, selected documents and full evidence archives. Recheck local deliveries without dispatching another copy.

### Access and compatibility

- Added optional personal Codex inference and an opt-in private GitHub registry reader. The bundled examples and tests use no private catalog.
- Added local screening for common credential formats. Inspect sensitive materials yourself before sharing.
- Kept the earlier scheduler separate. Its installer preview now exits before changing files or services. Updated relative cost test dates and added an offline dependency comparison.

The Mac build is locally signed. A public release, notarization and migration of existing jobs remain separate decisions. Earlier release notes are on [GitHub Releases](https://github.com/CoreyRDean/clauck/releases).
