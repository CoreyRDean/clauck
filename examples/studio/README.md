# Try an offline Cycle

## Approve a library greeting

Start with **Library welcome**. Studio waits for your decision before it adds a check mark. The greeting stays on your computer.

1. Choose **Library** in Studio. Select **Examples**, then **Library welcome**. Choose **Edit Cycle**.
2. Choose **Run**. Enter `River Library` in **Library name**. A blank name prevents the run from starting.
3. Check that **Required grants** shows **None**. Choose **Start run**.
4. When the run pauses, check that the greeting reads `Welcome to River Library!`. If the request does not open, choose **Inbox**, then **Review the greeting**.
5. Choose **Review approval**, then **Approve artifact**.
6. In **Runs**, select **Approved greeting** under **Execution**. Open **Output** to see `✓ Welcome to River Library!`.

To stop without adding the check mark, choose **Reject run…**, then **Reject run** at step 5.

Try `River library` on another run. **Check for Library** stops the run before review. The name must contain `Library` with a capital L.

The [graph file](library-welcome.json) and [sample input](inputs/library-welcome.json) match the built-in example.

## Open a graph file

In the editor, choose **JSON → Import file**. Select a graph file below and choose **Apply JSON**. Choose **Run** and enter one value per field. Check that **Required grants** shows **None** before you choose **Start run**.

### Add two stars to a greeting

Open [stamped-greeting.json](stamped-greeting.json). Enter `River Library` in **Place name**. See the [sample input](inputs/stamped-greeting.json).

Choose **Finished greeting → Output**. Expect `Greetings from RIVER LIBRARY ★ ★`. This Cycle finishes without asking for approval.

The file includes two smaller Cycles. To see how they work, open **Runs** and look under **Execution**.

1. Select **Prepare the name**. Choose **Open pinned graph**. The steps remove spaces at both ends and change the name to capital letters.
2. Return to **Stamped greeting**. Select **Add two stars** and choose **1** under **Inspect round**.
3. Select **Add one star → Output**. The first round gives `RIVER LIBRARY ★`. The second round uses that result and adds one more star.

### Check rehearsal cues

Open [cue-order.json](cue-order.json). Paste each list into its own field.

| Field | Value |
| --- | --- |
| Planned cue IDs | `["house-down","intro","solo","intro","bows"]` |
| Rehearsed cue IDs | `["house-down","intro","intro","solo","bows"]` |

Select **Rehearsal result → Output**. Both [rehearsal lists](inputs/rehearsal.json) have five entries. The third and fourth cues changed places.

Copy the planned list into both fields for a second run. With [matching lists](inputs/match.json), expect **All 5 cues match in order.** Keep repeated IDs and use the same capitalization.

### Check a kit return

Open [kit-return.json](kit-return.json). Enter `b2` from the [sample return](inputs/return.json). The Cycle pauses at **Inspect the kit**.

- Check the print kit against the list of one roller, two stamps and one ink pad.
- For a complete kit, choose **Review approval**, then **Approve artifact**. Read **Return slip → Output** for the shelf and contents.
- For a missing item, choose **Reject run…**, then **Reject run**. The run ends without a slip.

Try `A1` for the sketch kit. Unknown codes stop at **Find kit record**. The Cycle saves your decision locally. It does not update inventory.

### Plan an outing

Open [decision-desk.json](decision-desk.json). From the [two sample outings](inputs/decision-desk.json), copy the object after `optionA` into **First outing** and the object after `optionB` into **Second outing**. Include the braces around each object.

Compare both travel estimates. Choose an outing and enter a departure time. Choose **Review answers**, then **Submit answers**. Open **My outing plan → Output** to see your plan.

## Compare a plan or report with an approval

Use Studio build 71 or later. Each of these examples needs one Agent call for a first draft. You can open and validate either graph without making a call. A live run sends the reference to the selected model after your first approval.

- Open [Library test plan](library-plan.json). Paste the `original` object from the [sample plan](inputs/library-plan.json) into **Proposed reference**. The Agent puts the manual test first. A different order is fine. Test T2 must still cover R1 and R2 and preserve the expected title.
- Open [Library report](library-report.json). Use the [sample terms](inputs/library-report.json). The report must include the exact line `[status] Sharing remains untested.` The Agent can write a heading and suggest what to do next.

Inspect **Match the approval**. It compares the draft directly with the approved input. A mismatch stops the handoff. For one changed literal, review the local edit if Studio offers one. A match leaves **Review the handoff** for you. Check the meaning and decide whether to accept it.

## Verify the samples

From the repository root, run the tests in temporary workspaces.

```sh
/usr/bin/python3 -B studio/test_portable_samples.py -v
/usr/bin/python3 -B studio/test_decision_desk.py -v
/usr/bin/python3 -B studio/test_bridge.py BridgeTests.test_library_welcome_preserves_manual_review_across_clients -v
```
