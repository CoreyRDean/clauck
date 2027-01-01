# Clauck Studio

Build a workflow on your Mac and decide where it should pause for a person. Studio calls each workflow a **Cycle**. You can edit it visually, describe a change in words, or reuse a specific version inside another Cycle.

**macOS preview · [MIT](LICENSE) · [User guide](studio/GUIDE.md) · [Earlier scheduler](#earlier-scheduler)**

![Title workshop on the canvas. Clean text feeds two branches. Compose card combines the headline and character count.](docs/studio.png)

In **Title workshop**, add a review step and watch the run stop at your decision. This example works offline without an account, a model or a scheduler.

## Ask your agent for Studio help

Start with the [Clauck Studio skill](skills/clauck/SKILL.md). Ask “Set up Clauck Studio for this project” to make it available in that project. The [setup guide](skills/clauck/references/setup.md) explains how to choose the host and scope, check the version and recover an interrupted installation. You can also read the guide without installing it.

After you discuss a process, ask for an editable Cycle. Use `/clauck it` in [Claude Code](https://code.claude.com/docs/en/skills) or `$clauck it` in [Codex](https://developers.openai.com/codex/skills/). Check the returned file and digest in Studio before saving. This step leaves your existing work alone. It grants no permissions and starts no run.

## Run without Studio

Use [the standalone runner or CLI](docs/headless.md) for scripts and CI. From a reviewed checkout, build both with the Python standard library.

```sh
python3 -I -S -B tools/package_cli.py dist-headless
python3 -I -S -B dist-headless/clauck-run.pyz run --graph examples/portable/title.json \
  --input examples/portable/inputs.json --stable --json
```

Copy just `clauck-run.pyz` for one offline run. It uses the same engine in memory. It cannot call a model or approve a decision. For retained runs or MCP on a POSIX host, extract `clauck-cli.zip`. See the [manual GitHub Actions example](examples/portable/runner-job.yml).

## Start locally

Use a reviewed checkout or Studio source bundle. You need Apple’s Command Line Tools with `/usr/bin/python3` 3.9 or later. There are no Python or JavaScript packages to install.

In Terminal, open the folder that contains `Clauck.command` and run this command.

```sh
./Clauck.command
```

Keep Terminal open while you use Studio in your browser. If the browser does not open, run `./Clauck.command --no-open`. Open the entire address on the same Mac and keep it private. Press Control-C in Terminal to stop the server.

## Make your first Cycle

A new workspace opens **Title workshop**. In an existing workspace, choose the original five-step example in **Library**.

1. Select **Local** below the canvas. Enter `Add a human gate` and press Return.
2. Open **Exact changes** and look for a new human step labeled **Review result**. Choose **Apply revision**, then **Save**.
3. Choose **Run**. Enter `Herb garden` in **Working title**. Check that **Required grants** says **None**, then choose **Start run**.
4. Wait for **Review result**. If the request is out of view, open **Inbox**. Check for `HERB GARDEN · Source length 11`.
5. Choose **Review approval**. Check the text again and choose **Confirm approve**. **Runs** should show **9 of 9 done** and **Finished**.

Why nine? The six steps on the canvas include **Clean text**, a Cycle with three steps of its own.

**Keep a record.** Under **Private evidence**, choose **Save verified copy** and confirm. Look for **Private copy · verified**. Studio reopened the ZIP and checked its bytes and manifest. The archive includes inputs, results, notes and earlier revisions. Keep it private. From the editor, use **Library → Open evidence ZIP** to [inspect a copy without running the Cycle](studio/GUIDE.md#read-a-completed-run-on-another-mac).

## Ask people for more than approval

If you are viewing a run, choose **Return to editor**. In **Library**, select **Compare two drafts**, then **Edit Cycle**. Choose **Run**, enter one paragraph in each field and choose **Start run**. Two requests can wait together. If **Set the format** appears first, use **All pending** to find **Compare drafts**.

![Two openings about a bakery appear side by side. The reviewer can pick a draft and add feedback while the format request waits.](docs/gates.png)

Choose **Save & next** to keep a private draft while you work through the queue. For each request, choose **Review answers**, check the response and choose **Submit answers**. Look for both responses in **Decision record**. A form supplies data. An approval applies to one exact revision. See [Human Gates](studio/GATES.md) to design your own questions or use a model to arrange a form.

## Explore the editor

- **Edit a branch.** Drag a wire from an output to another step. Select the wire to change its port name or condition. Use **Outline** for keyboard access. Try both Boolean inputs in **Review router**.
- **Reuse a Cycle.** Select **Clean text** in the original **Title workshop**. Choose **Open pinned graph**, then **Fork to edit**. Make a change and choose **Pin to parent**. Undo restores the previous version. Existing runs keep their original graph.
- **Review a plan offline.** Trace a schedule and export feedback in [Reading rehearsal](studio/GUIDE.md#explore-a-plan-before-deciding).
- **Inspect model workflows.** Open **Field notes** to see a typed agent response, a lookup and an assessment. [Exhibit labels](studio/GUIDE.md#take-a-fictional-exhibit-through-two-approvals) takes a fictional museum record through two drafts, two checks and two approvals. Running these examples with models requires Codex.

## Before you enable Codex

**Keep live use off if you need a guarantee of zero charges.** Studio checks allowance before a turn. Other sessions or an active turn can exhaust it and spend credits. Studio never buys credits or switches providers.

Read [eligibility, privacy and cost](studio/ADAPTER.md). The adapter requires a specific Apple silicon Codex CLI and a personal ChatGPT Plus or Pro login. New workspaces use included allowance with no reserve. Use **Clauck Studio → Settings** to set a reserve or explicitly allow credits.

For a free-form edit, select **Codex**. Use the sliders to inspect the prompt and output schema before sending. Pressing Return can send your request and selected workflow data to OpenAI. Studio remembers your provider choice in this workspace. Use only data you can share.

Review **Exact changes** before applying a proposal. You can ask for a revision or discard it. Applying a proposal leaves the Cycle ready for you to run. Check model judgments against the original evidence. A completed Cycle gives no authority to publish, spend or deploy.

## Build the Mac app

On macOS 14 or later, you can build a native window with the Apple Swift toolchain and macOS SDK. Choose a destination that does not exist yet.

```sh
/usr/bin/python3 -B studio/build_mac.py "$HOME/Clauck-Preview"
open "$HOME/Clauck-Preview/Clauck Studio.app"
```

The build creates a universal app for Apple silicon and Intel and a ZIP. It uses an ad hoc signature. The app has no Developer ID signature or notarization.

## Own your workspace

Both launchers use `~/Library/Application Support/Clauck Studio/` by default. Studio saves plaintext there. Stop Studio before backing up the entire folder, including lock files. Use `./Clauck.command --home /path/to/private-folder` for a separate owner-only workspace.

Reopen saved Cycles in **Library** and inspect past work in **Runs**. Startup never resumes a run automatically.

## Earlier scheduler

Studio leaves existing jobs in place. Neither Studio launcher installs a scheduler. The [earlier scheduler guide](https://github.com/CoreyRDean/clauck/blob/ca97faed9dabc5f59b18ff95de7ed6ffc4599779/README.md) covers the separate Claude Code runtime. Its LaunchAgent runs with your full user permissions. Studio can [inspect selected Markdown jobs offline](studio/GUIDE.md#inspect-older-jobs).

The scheduler can keep a job catalog next to a personal Claude skill. Use project scope for the Studio guide when the scheduler already occupies that directory. This checkout preserves existing skills and catalogs without a matching ownership receipt. If a catalog needs attention, check it before installing jobs.

The repository proposes a Studio amendment in `INTENT.md`. The existing scheduler contract remains in force.

## Reference

[Node reference](studio/NODES.md) · [Architecture and builds](studio/ARCHITECTURE.md) · [Engine](studio/ENGINE.md) · [Private registries](studio/REGISTRY.md) · [Changes](studio/CHANGES.md)

Retain the MIT notice when redistributing Studio. Review licenses and permissions separately for every imported Cycle, source file and output.
