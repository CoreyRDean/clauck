# From the conversation to an editable Cycle

1. Interpret “it” as the process the user meant in this conversation. Retain later corrections over earlier suggestions. If two processes are plausible and the choice would change the outcome, ask one focused question. Do not turn this into a new intake interview.
2. Make a short private checklist of the intended trigger, required inputs, decisions and owners, steps and dependencies, exceptions, output files, verification, recovery and delivery. Mark open choices. Read only material the user included for this task. Keep account details, private side conversations, secrets and unrelated excerpts out. Use typed inputs for values that vary.
3. Build one format-1 JSON object. In the installed guide read `references/nodes.md` and use `assets/title.json` for shape. In a checkout use `studio/NODES.md` and `examples/portable/title.json`. Supply `format`, `name`, `version`, `nodes`, `edges`, and `packages`. Use unique IDs, compatible ports, readable positions and built-in transforms where possible. Include each referenced child once under its exact canonical digest. Use whole numbers for integer positions.
4. Keep the user's approval pauses and failed-check paths. An exception that forbids delivery needs a guard on the whole destination. Filtering one input at a join may leave it runnable. Trace an ordinary case and every exception. Show what reaches each final output. Where support or authority is missing, name the gap and stop at an honest review step. Do not invent success or an executable integration.
5. Write a new private JSON file without replacing any work. Compare its actual fields, edges, embedded children and expected effects with the checklist. Inspect the exact content for disclosure. Run the installed checker from the skill directory.

```sh
/usr/bin/python3 -ISB scripts/review.pyz "/private/path/cycle.json"
/usr/bin/python3 -ISB scripts/review.pyz "/private/path/cycle.json" --expect REVIEWED_DIGEST
```

Use the full digest from the first reviewed definition in the second command. Keep it outside the JSON. Check `effects`, `plan`, `resources`, `access`, `needsOriginals` and any `blocker`. Distinguish a declared need from an available tool or a grant. List any required originals, instruction pins and server connections. A generated child can introduce needs that Studio must verify later. A successful parse does not certify the result. If the source is available without skill installation, use `/usr/bin/python3 -EsB studio/cycle_review.py` with the same arguments from the matching source root.

## Handoff

When opening in Studio is part of the request, use the matching reviewed source root on macOS. Prefer a new browser window and an unused absolute workspace path under a private parent. Leave the current editor and decisions untouched. Keep the local server address private. The launcher stays active until you stop the new server.

```sh
./Clauck.command --open "/private/path/cycle.json" --review-digest REVIEWED_DIGEST --home "/private/path/new-review"
```

Studio rejects a mismatched file or existing directory. It checks the digest again after the browser reads the definition. Confirm **Cycle ready for review**, the title and the full digest in that window. If you cannot see them, say so and give the file. A shell launch alone cannot confirm an open. The new draft is unsaved. Do not leave a temporary process as the only copy.

When Studio cannot open the draft, provide the actual private JSON download, its full digest, matching version, one sentence on what it does and outstanding setup. In a clean matching Studio editor choose **JSON → Review a Cycle…**. Select the file and paste the separate digest. Choose **Check file**, inspect the steps and use **Open as new draft**. If the control is missing, provide the matching version and explain the limitation. Never substitute a link to a path the user cannot reach. If validation fails or the format is unsupported, keep the failing copy private and explain what must change. Never report a release, run, save or approval from a draft review.
