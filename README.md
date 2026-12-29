# Clauck Studio

Build and run workflows on your Mac. Connect a few steps, inspect the results, and decide where a person must take over. Each workflow is a **Cycle** you can save as a JSON file and reuse inside another Cycle.

**Preview · macOS · MIT.** Studio opens in your browser and keeps run history on your Mac. You can edit graphs and run deterministic steps without an AI account. Optional agent and reviewer steps use the local Codex CLI and send their inputs to OpenAI.

![A title flows through a pinned text cleanup Cycle, then splits into a headline and a character count before the two join into a card.](docs/studio.png)

## Try it in two minutes

Use a checkout that contains `Clauck.command`. You need macOS, a modern browser and the system Python 3.9 or later from Apple’s Command Line Tools. No Python or JavaScript packages are required.

```sh
./Clauck.command
```

1. Open **Title workshop**. Select **Clean text**, then **Open pinned graph**. Return with the breadcrumb.
2. Enter **Add a human gate** in the Local builder. Review the changes and select **Apply revision**.
3. Select **Run**. Enter `Herb garden` and select **Start run**.
4. At the gate, check for `HERB GARDEN · Source length 11`. Approve or reject this local result.
5. After approval, download the private evidence ZIP. Keep it outside shared folders.

Select **Save** to keep this definition. Select **Graphs** to open a saved version. Use **Runs** to return to a waiting run. To stop Studio, press Control-C in Terminal. A restart opens a new browser session. It never resumes work automatically.

## Make it yours

- Drag between ports to connect nodes. Click a wire to edit the input name or condition. Use **Outline** for keyboard navigation.
- Try **Trim text, uppercase it, then ask for approval** in Local mode. Follow with **Rename step1 to Clean**. Local mode understands a limited set of commands.
- For free-form requests, select **Codex**. Review the data-sharing prompt. Inspect the proposed changes before applying them. A proposal cannot run a Cycle.
- Open **Review router** to try a Boolean branch. **Field notes** demonstrates structured generation, an offline lookup, a separate review and a human decision.
- Open a pinned graph, choose **Fork to edit**, make a change, then **Pin to parent**. Undo restores the previous pin. Save to retain the new parent.

## Before you enable inference

Studio checks personal ChatGPT sign-in and remaining capacity before each turn. The default adapter stops on unknown limits, spendable credits or an unsupported CLI. It has no API-key or alternate-provider fallback. [Read the exact eligibility rules and limitations](studio/ADAPTER.md).

Only use data you are allowed to send. A separate model assessment can be wrong. The person at the gate approves the displayed result only. A completed graph grants no authority to publish, spend or deploy.

## Storage and compatibility

Studio binds to a random loopback port. Keep its Terminal URL private. Definitions and journals are plaintext under `~/Library/Application Support/Clauck Studio/`. Back up that directory with Studio stopped. To try another workspace, run `./Clauck.command --home /path/to/private-folder` with an owner-only folder.

The [legacy scheduler](https://github.com/CoreyRDean/clauck/blob/main/LEGACY.md) uses Claude Code, a LaunchAgent and full user permissions. Studio does not install it, load its jobs or change its schedules. The legacy installer is unnecessary for Studio. [Inspect existing Markdown definitions without executing them](studio/GUIDE.md#inspect-older-jobs).

[User guide](studio/GUIDE.md) · [Architecture](studio/ARCHITECTURE.md) · [Engine](studio/ENGINE.md) · [Private registries](studio/REGISTRY.md) · [Changes](studio/CHANGES.md) · [Project contract](https://github.com/CoreyRDean/clauck/blob/main/INTENT.md) · [License](LICENSE)
