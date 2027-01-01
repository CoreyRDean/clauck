```mermaid
flowchart LR
  accTitle: Check the offline Clean text example before starting
  accDescr: Open Clean text and check Permissions for this run. Start only if Studio reports no Codex requests.
  A[Open Clean text] --> B[Run]
  B --> C{No Codex requests?}
  C -->|Yes| D[Start run]
  C -->|No| E[Stop and check the example]
```

## Why

The [first-run guide](../../studio/FIRST-RUN.md) tells readers to look for **Required grants**. The Run dialog uses **Permissions for this run**. Beginners need to know what confirms that the example runs offline.

## What changed

This example proposes a short **Clean text** walkthrough before **Title workshop**. It shows readers how to check permissions and see which spaces Studio removes.

## Risk

- **Boundary** Only the guide changes.
- **Privacy** Studio saves inputs locally. Use the sample title.
- **Compatibility** Older versions may use different permission labels.
- **Rollback** Remove the walkthrough and restore the previous instructions.

## How to test

1. On the welcome screen, choose **Open Clean text**.
2. Choose **Run**. Keep the sample in **Raw text**.
3. Under **Permissions for this run**, look for **No Codex requests**. Stop if that message is missing.
4. Choose **Start run**.
5. Select **Trim whitespace**. Open **Output**.

- **Expected** The result is `A new beginning`. The spaces between words remain.
- **Verified** The [trim function](../../studio/graph.py) removed two spaces from each end of the [sample title](../../studio/examples.py). The [dialog source](../../studio/web/studio.js) contains the permission message.
- **Limits** I checked the function and source. I did not run the Mac app.

## Decision

Should the guide start with **Clean text** so readers can check one result before they try **Title workshop**?
