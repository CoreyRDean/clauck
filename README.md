# Clauck Studio

Build a workflow on your Mac. Describe what you want, edit the graph, and decide which steps need a person. Each saved workflow is a **Cycle**. Pin it inside another Cycle to reuse the same version.

**Open-source preview for macOS · [MIT](LICENSE)**

The editor and deterministic steps work offline. Optional Codex calls send the prompts, schemas and selected workflow data to OpenAI. Select Codex and press Return to propose an edit. Use the sliders to inspect the exact message first. Studio keeps local files in plaintext.

![A pinned Clean text Cycle feeds a headline and a character count in parallel. Compose card combines their outputs.](docs/studio.png)

## Start locally

Use a reviewed checkout or the Studio source bundle. You need Apple’s Command Line Tools with `/usr/bin/python3` 3.9 or later. There are no Python or JavaScript packages to install.

**Try it in a browser** from the folder that contains `Clauck.command`.

```sh
./Clauck.command
```

**Build the Mac app** on macOS 14 or later with the Apple Swift toolchain and macOS SDK. Pick a new output folder. The local build compiles a universal app for Apple silicon and Intel, signs it with an ad hoc signature and creates a ZIP for inspection. It has no Developer ID signature or notarization.

```sh
/usr/bin/python3 -B studio/build_mac.py "$HOME/Clauck-Preview"
open "$HOME/Clauck-Preview/Clauck Studio.app"
```

Both launchers use the same workspace. Neither installs a scheduler.

## Make your first Cycle

1. In **Title workshop**, select **Clean text** and choose **Open pinned graph**. Return with the breadcrumb.
2. Type `Add a human gate` in the **Local** builder. Check **Exact changes**, then choose **Apply revision**.
3. Choose **Save**, then **Run**. Enter `Herb garden` and choose **Start run**.
4. Open **Inbox** if the gate is not already visible. Check for `HERB GARDEN · Source length 11`. Approve that result or leave it waiting.
5. Return to the run in **Runs**. After approval, choose **Save verified copy** to write and reopen a private evidence ZIP.

Check the result on another Mac with **Runs → Open evidence ZIP**. Use the [read-only viewer](studio/GUIDE.md#read-a-completed-run-on-another-mac) to inspect steps, decisions and superseded judgments without starting a run.

## Ask people for more than approval

Open **Graphs → Compare two drafts**. Enter two short paragraphs and run the Cycle. Two requests can wait together. Choose a draft, add feedback, or edit settings. **Save & next** keeps a private draft while you work through the queue.

![A Human Gate shows two fictional bakery descriptions side by side, a feedback box and two pending requests.](docs/gates.png)

Design your own form in the inspector. A model can also arrange questions or design a response form from the actual inputs. Studio validates and renders standard controls. A form answer supplies data. A separate approval binds a decision to an exact revision. See [Human Gates](studio/GATES.md).

## Explore the editor

- Drag a wire from an output to a step. Select it to change the port name or condition. Use **Outline** to work from a keyboard.
- In **Review router**, try the two sides of a Boolean branch. In **Field notes**, inspect a typed agent response, a deterministic lookup, a separate assessment and a final human decision.
- Trace a proposed schedule and export feedback in [Reading rehearsal](studio/GUIDE.md#explore-a-plan-before-deciding). It works offline.
- Take a fictional museum record through [two drafts, two checks and two approvals](studio/GUIDE.md#take-a-fictional-exhibit-through-two-approvals) with **Exhibit labels**. This example requires Codex.
- Select **Codex** for free-form edits. Inspect the data, optional storage and proposed changes before applying them. You can follow up on a proposal. Applying it never starts a run.
- Select a child and choose **Find uses of this pin**. Open it, select **Fork to edit**, make a change and select **Pin to parent**. Undo restores the earlier pin. Existing runs keep their original definition.

## Before you enable Codex

The current adapter requires the pinned Apple Silicon Codex CLI and an eligible personal ChatGPT login. Choosing Codex and sending remembers this provider for the private workspace. Studio checks included allowance before and after each turn. It has no API-key, paid tier or alternative provider fallback. Keep automatic reload off. With a credit balance, the adapter requires a weekly personal Pro allowance and keeps 45% in reserve. Other clients could exhaust shared capacity and spend credits during a turn. **Keep live use off if you require a guarantee of zero charges.** Read [eligibility, privacy and limitations](studio/ADAPTER.md).

Only use data you are allowed to send. A second model opinion can be wrong. Review the original evidence. A completed Cycle gives no authority to publish, spend or deploy.

## Own your workspace

Keep the loopback address private. Back up `~/Library/Application Support/Clauck Studio/` with Studio stopped, including all lock files. Use `./Clauck.command --home /path/to/private-folder` to choose another owner-only folder. Stop the browser server with Control-C. Reopen saved work in **Graphs** or **Runs**. Startup never resumes a run automatically.

The [earlier scheduler guide](https://github.com/CoreyRDean/clauck/blob/ca97faed9dabc5f59b18ff95de7ed6ffc4599779/README.md) describes the separate Claude Code runtime. It uses a LaunchAgent with full user permissions. Existing jobs remain in place. Studio can [inspect selected Markdown jobs offline](studio/GUIDE.md#inspect-older-jobs).

[User guide](studio/GUIDE.md) · [Node reference](studio/NODES.md) · [Architecture and builds](studio/ARCHITECTURE.md) · [Engine](studio/ENGINE.md) · [Private registries](studio/REGISTRY.md) · [Changes](studio/CHANGES.md)

The repository contains a proposed Studio amendment to `INTENT.md`. The existing scheduler contract remains in force. Retain the MIT notice when redistributing Studio. Review licenses and permissions separately for every imported Cycle, source file and output.
