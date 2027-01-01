# Human Gates

A Human Gate pauses a workflow step for your decision. You can approve an item, answer questions or request a revision when the author allows one. Open **Inbox** or press Command-I to see requests from all runs in this workspace.

## Try Compare two drafts

Open the bundled **Compare two drafts** example. Choose **Run**. Supply text for **First draft** and **Second draft**, then start the workflow. Two gates can be waiting in parallel. You can handle them in either order.

1. Open **Compare drafts**. Read the original text under each option. Answer **Which version reads better?** Your selection returns `left` or `right`. Add optional feedback under **What would you change?**
2. Choose **Review answers**. Check the values and the steps listed under **Next**. Choose **Back** to edit or **Submit answers** to send them.
3. Open **Set the format**. Answer **Include the title?** and optionally enter a character count under **Line length**. Review and submit these answers too.

**Decision record** collects both sets of answers. The example records your selection, feedback and settings. Both gates use manual forms and need no model turns.

## Review an approval

**Artifact approval** takes one input. Read **Approval scope** and inspect **Artifact**. Open **Sources**, **Checks** or **Exact data** for more detail. **Changes** appears when a previous version is available.

Choose **Review approval**, then **Approve artifact** to forward the exact item unchanged. Submitting form answers grants no approval or new permissions.

When available, **Request revision…** lets you enter revision instructions. **Send request** sends the note to the author, retires dependent results and may use additional model turns.

**Reject run…** followed by **Reject run** ends the entire run, including its other pending requests. Completed effects remain in place.

### Read a document

Choose **Read document** on a long draft, a supported file preview or a verified step output. The reader works offline. Links and HTML stay as text. **Back to decision** returns to the approval controls. Reading a passage makes no decision.

1. Choose **Contents** on a narrow screen. Search for text or an identifier. Press Return to open the first match. Press Escape to close Contents or return to Studio.
2. Select a requirement. Follow its linked tests. The links come from explicit references in the document. An author’s report does not prove that a test ran. Check **Source inputs** and **Upstream reviews** when available. Choose **Compare passage** to see a cited claim beside its recorded source. Studio only links a citation to a unique record for the current input version.
3. Choose **Original** for spaces, diagrams and line breaks. The JSON view formats structured values for reading. Use the saved file for exact file bytes.
4. Choose **Compare** for the first differing line and both passages. The **Changes** filter includes earlier passages with no current match. A missing match can mean removal or a new name. Check **Decision** for the waiting event and input versions. Identical text can occur in different decisions.
5. Choose **Flag for revision** to add a location to your revision instructions. In Compare, this points to the first differing line when it exists in the current text. If the author will revise a different value, use **Describe revision** and explain the change. Check the target and the instructions before you send them.

Choose **Decide later** to leave the decision pending. **Resume reading** can restore your place in the same Studio window. A new decision starts separately. If the reader cannot open, use **Artifact** and **Exact data**. File previews keep the approval on the whole candidate.

## Manage the queue and drafts

**All pending** opens the queue. **Save & next** saves your edits as a private draft and moves to another waiting request. **Save for later** postpones the request. Look for **Later** in the inbox and **Restored your private draft** when you reopen it.

Use Tab to move through controls. Press Escape to leave a dialog. Follow any prompts to save or discard edits. A decision requires explicit confirmation.

## Set a decision window

In the Human Gate inspector, leave **Decision window (seconds)** blank for no deadline. To set a deadline, enter a whole number from 1 to 604800 (seven days). The timer starts when the step asks for a decision. Pausing the run does not stop the timer.

At the deadline, the step keeps waiting. To approve, answer, reject or request changes, choose **Renew window** in **Inbox** and confirm. Studio keeps the item and draft and starts a new window. Review the item again before you decide. If you request changes, a new window starts when the revised item arrives.

## Design your own form

Connect at least one input to the gate on the canvas. Choose **Design a form** or **Edit form**. Describe the decision under **What do you need from the person?**

Select **Your form** for manual design. Enter a **Question**, choose an **Answer type** and give each **Output name** a unique name starting with a letter. Set **Required** as needed. Use **+ Field** and the arrows to arrange questions. Try the **Interactive preview**, then choose **Apply form**.

Each form returns an object containing named answers. Blank optional answers return `null`.

- **Choose one** returns the selected **Returned value** as text. **Choose several** returns a list of values.
- **Short answer** and **Long answer** return text.
- **Yes or no** returns true or false. **Number** returns a number.
- **JSON object** accepts named values. **JSON array** accepts a list. Both require valid JSON.

Open **Inputs** to find names. Edit them on the connecting wire. Use `/left` for a whole input or `/left/title` for a value inside it. **Initial value from input · optional** prefills an editable answer. **Show original from input** displays evidence beside an option. Referenced originals appear when the run pauses.

## Agent modes and privacy

For guided design, **Agent layout** keeps your fields and arranges questions and evidence. For adaptive design, **Agent questions** replaces authored fields and creates questions at run time. Output names can vary. Generated questions cannot prefill answers.

Both modes use one [Codex](ADAPTER.md) turn per attempt and send the design request to OpenAI. The interactive preview uses the fields you supply and makes no model calls. An agent can arrange short notes, original passages, comparisons, tables, numbers and answer controls. It cannot run code or click a decision button. Review **Instructions for the agent** and the connected inputs before granting model access. The design request includes the gate prompt, instructions, configured fields and inputs. Check **May send data to the model** for possible later uses.

Keep private review downloads secure. They can contain sensitive material. Check source collections for omissions even when the inventory matches.

## Limits

Forms support 1–24 questions and 2–24 options per choice. Decision views and responses each have a 2 MB limit. Repeated input references count toward a separate 2 MB limit.
