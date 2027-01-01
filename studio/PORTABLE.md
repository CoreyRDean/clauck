# Run a Cycle from a shell

For a single-file CI runner or the standalone CLI with MCP, see [Run Clauck without the Mac app](../docs/headless.md). The CI runner does not save journals. The commands below use the full CLI.

Use a checkout of this repository on macOS or Linux with Python 3.9 or later and a POSIX shell.
The offline command uses the standard library. It needs no installation, Studio window, account, or provider.

From the repository root, try the [Title workshop](../examples/portable/title.json).

```sh
sh examples/portable/run.sh
printf '%s\n' '{"title":"  Small pond  "}' | sh examples/portable/run.sh -
sh examples/portable/check.sh
```

The second command returns `"SMALL POND · Source length 10"` in `outputs.card`.
The Cycle trims the title in a pinned child Cycle. It checks for empty text, then combines the headline and character count.
The last command checks the result for the [sample input](../examples/portable/inputs.json).
Use zero arguments for the sample. The shell wrapper rejects empty filenames and extra arguments.

For a nested object and a list, try [Count seedlings from a tray record](../examples/portable/trays/README.md). Follow the examples to change the list and correct a type error.

## Review a folder plan at the terminal

Use the full CLI on a local POSIX filesystem. From the repository root, start the [Folder planner](../examples/portable/folders/cycle.json) with the [Mint brief](../examples/portable/folders/inputs.json). This example needs no account. It saves the graph, private inputs, generated plan, decisions and results under `plan-runs` in the selected workspace.

```sh
workspace=$(mktemp -d)
printf 'Keep this workspace path  %s\n' "$workspace"
python3 -B studio/cli.py run --home "$workspace" --review-plans \
  --graph examples/portable/folders/cycle.json \
  --input examples/portable/folders/inputs.json --summary
```

The first stop returns exit code 2. It shows a run ID. Keep the workspace and its lock files together. For long-term use, choose a private folder outside temporary storage. Reopen the record from any terminal with the same workspace. Replace `RUN_ID` with the ID shown.

```sh
python3 -B studio/cli.py plan-list --home "$workspace" --summary
python3 -B studio/cli.py plan-show RUN_ID --home "$workspace"
python3 -B studio/cli.py plan-review RUN_ID --home "$workspace" --summary
```

Check the paths, descriptions and plan identity before answering the terminal prompt. Press Return to keep waiting. Type the displayed approval or rejection with its code to decide only that step. If several decisions are waiting, add `--target STEP_ID`. Rejection stops this path. A changed record requires a fresh review.

Approving the plan runs the local transforms. The example then waits for a person to accept the actual list. Use `plan-review` again to inspect that result. On success, `plan-show` includes five entries in `outputs.accept`. These are proposed names and descriptions. The planner creates no project folders.

If a response is lost, inspect with `plan-show` first. Use `plan-resume RUN_ID --home "$workspace"` to continue interrupted local work. This cannot approve a decision or start a new attempt at a failed generator. Keep failed records for comparison. Only exit 0 from the run or its continuation indicates completion. Detailed inspection can show intermediate step data even when the final outputs are empty. Use `--summary` to keep that data out of logs.

To make a fresh planner from a completed simple path, use `plan-copy RUN_ID --home "$workspace"`. It writes Cycle JSON to standard output. Use a new filename if you save it. The new Cycle retains only the method and the step limit. Compare its digest with `planner.pin` in `plan-show`. The original child digest remains in `planner.sourcePin`. Review the standard instructions and use a different brief. A copy never inherits a prior decision.

This mode supports local folder generation, review checklists and simple approvals. The parent and all reserved expansions must fit `--max-nodes`. No model calls, live API requests, executable Scripts or child Halt grants are available. A root Halt still stops the run. For other generators or decision forms use Studio. Standard offline runs, the single-file runner, scheduled jobs and MCP do not gain this approval path.

## Review a draft at the terminal

Use the full CLI in build 50 or later. Start the [review planner](../examples/portable/checklist/cycle.json) with [two questions](../examples/portable/checklist/inputs.json) in a new local workspace.

```sh
workspace=$(mktemp -d)
printf 'Keep this workspace path  %s\n' "$workspace"
python3 -B studio/cli.py run --home "$workspace" --review-plans \
  --graph examples/portable/checklist/cycle.json \
  --input examples/portable/checklist/inputs.json --summary
```

The first exit is 2. Inspect the saved run with `plan-show`. At the same terminal, replace `RUN_ID` with its ID and use `python3 -B studio/cli.py plan-review RUN_ID --home "$workspace"`. Press Return to wait or type the displayed decision and code. The first approval starts the plan. Run the review command again for each question. The third approval in this example returns the unchanged notice in `outputs.build`. Rejecting a question ends the run without that result.

After completion, `plan-copy` returns a clean planner for the standard example. The new run has its own input digest and decisions even if it has the same number of questions. A saved child alone has a fixed number of approvals. [Compare the two copies](GUIDE.md#review-a-draft-one-question-at-a-time).

## Plan a run through one step

Review the dependencies of the headline without creating a workspace or starting work.

```sh
python3 -B studio/cli.py run-to-plan --graph examples/portable/title.json --target headline --summary
```

Omit `--summary` for the scoped graph, its digest, the full source digest, permissions and counts. The equivalent MCP tool is `studio_run-to-plan`. Supply `graph` and `target`. This operation only prepares the graph. Starting it requires separate review and normal permissions. A condition can skip the target. The run stores the scoped graph. Keep the full source digest from the plan if you need to identify the original precisely.

## Rehearse one step or the whole Cycle

Try the headline and its prerequisites without starting a run.

```sh
python3 -B studio/cli.py rehearse --graph examples/portable/title.json --input examples/portable/inputs.json --target headline --summary
```

Omit `--target headline` to try all steps. Supply a top-level step ID for a partial rehearsal.
With `--graph`, the input file contains typed values keyed by input ID. Use `{}` for no inputs.
Without `--graph`, pass the entire request in one file with `rehearse --input request.json`.
Use `--input -` to read from standard input. The MCP tool `studio_rehearse` takes the same full request.

- Supply `graph` and exactly one of `inputs` (typed values) or `rawInputs` (strings from input fields).
- Optionally include `target` and either `samples` (typed example agent outputs) or `rawSamples` (JSON text for each output). Key each sample by agent step ID.
- A rehearsal never contacts a provider, answers a decision or saves a journal, even with `--home`.
- Exit 0 means a report is available. Check `status` for blocked, skipped, failed or simulated work. Check `simulated` before trusting a result. A sample cannot verify model behavior.
- The summary lists step IDs and statuses. Full CLI and MCP reports can include private intermediate values, even when you target a single step. A large output can have `outputOmitted` set.

## Use your own Cycle

Save the complete Studio graph as JSON, including its pinned packages.
Create an input object with one property for each input node ID.
Use the declared JSON types. For example, use `false` for a Boolean and `"false"` for text.

```sh
python3 -B studio/cli.py run --graph cycle.json --input inputs.json --json
```

If your installed CLI includes Studio, use `clauck studio run` with the same options.
Use `--input -` to read a single UTF-8 JSON object from standard input.
Studio rejects duplicate keys, nonfinite numbers and input numbers outside the browser safe range.
A calculation can still produce a larger integer. Check the result before converting it to a JavaScript number.
The graph and inputs each have a 2,000,000-byte limit after compact JSON encoding.
The runner validates the graph and waits until all runnable branches settle.
It never answers a human gate or invokes a model. It rejects graphs that require inference, including model steps inside child Cycles.
The offline command does not use the macOS scheduler, launchd, the Mac app, or the Codex integration.

- Use `--max-nodes 20` to restrict the graph to 20 expanded nodes, including child and repeat instances. The default maximum is 256.
- The only supported model attempt limit is `--call-limit 0`. This is the default.
- Use `--home /path/to/private/workspace` to retain a Studio journal under `runs/`, including inputs and intermediate values. Select a directory you own with mode 0700.
- Without `--home`, the runner removes its temporary workspace on normal exit. A held run then has no saved decision to resume.

## Handle the result

Check the exit code before using any outputs. The runner writes one JSON report to standard output for completed, held, or failed runs.
Use `--json` for compact output and JSON diagnostics on standard error.
Use `--json-errors` to include `error`, `code`, `repair` and `exitCode` for invocation errors.
On exit 1, check standard error before parsing it. A broken pipe can leave both streams empty.

| Exit | Meaning | Next action |
| --- | --- | --- |
| 0 | Completed | Read `outputs` by final node ID. Inactive branches have no output. |
| 1 | Invalid request or local error | Read standard error. Check the graph, inputs, limits, or storage. |
| 2 | Held | Read `status` and `issues`. For a saved human decision, open that workspace in Studio. |
| 3 | Failed or stopped | Check the affected nodes in `issues`. The runner withholds partial outputs. |
| 130 | Interrupted by SIGINT | Discard partial output. Check the retained workspace if you selected one. |
| 143 | Interrupted by SIGTERM | Discard partial output. Check the retained workspace if you selected one. |

During an offline run, a stop can arrive as Studio starts a worker. Studio lets the worker register so it can wait for active writes before it closes the workspace. A separate file error during cleanup still appears on standard error. The exit status preserves the first handled stop. Inspect a retained checkpoint before you decide what to run next.

An optional route can return exit 0 with empty `outputs`. To require a result, add a Check with `{"op":"result","arg":""}` after the producer. Use one `always` wire and the same type. A skipped or empty result gives exit 3. On success, read the value under the Check’s ID. Use build 49 or later for that rule. See [Checks and bounds](NODES.md#checks-and-bounds).

A spare input no longer appears among final outputs. A one-node input graph still echoes its value in the runner. To return an input from a larger graph, connect it to an explicit identity step. Saved inputs and inspection reports can still contain the original data.

For a retained run, open Runs in Studio to inspect the last checkpoint before you decide whether to continue.
A forced stop such as SIGKILL can leave temporary files behind.

The default report includes a fresh run `id`, graph `digest`, `expanded` node count, `retained` flag, and `callLimit`.
A new invocation creates a new run. Keep private results out of build logs.
See [check.sh](../examples/portable/check.sh) for a shell script that checks the exit code and reads the JSON safely.

## Compare repeated runs

Stable output can still contain private values. Use `--stable --json` to omit the random run ID and sort report keys and issues.
Studio still creates a separate journal for each retained run. Omit `--stable` when you need the ID for a lookup.
Keep the same retention setting in both commands because the report includes `retained`.

```sh
python3 -B studio/cli.py run --stable --json \
    --graph examples/portable/title.json --input examples/portable/inputs.json
```

## Check a Cycle in GitHub Actions

For a manual workflow that checks a Markdown document twice, try [Check a release note](../examples/portable/release-note/README.md). It includes a failure you can reproduce without changing a file.

Rehearse both checks from the repository root. The second command uses [Library welcome](../examples/studio/library-welcome.json), which requires a decision.

```sh
sh examples/portable/check.sh
sh examples/portable/check.sh --gate
```

Expect `Title workshop passed` and `Library welcome stopped for review`.
The second check succeeds only when the runner exits with 2, the `review` node waits and outputs are empty.
This verifies the stop. It grants no approval. A workflow that requires a finished Cycle must accept only exit 0 from `run`.

The [complete workflow example](../examples/portable/github-actions.yml) lives outside the active workflows directory.
It includes checkout, both shell checks and the portable tests on Ubuntu and macOS.
For a job with the checkout and Python 3.9 or later already available, add these steps under `steps`.

```yaml
- name: Check the completed result
  run: sh examples/portable/check.sh
- name: Check the human decision boundary
  run: sh examples/portable/check.sh --gate
```

Review the triggers before copying the example to `.github/workflows/offline-cycle.yml`.
It accepts manual dispatch and runs for matching pull requests. Checkout uses read-only repository access and disables persisted credentials.
GitHub services and plan limits apply to hosted jobs. The Cycles themselves run offline.
Keep these checks on synthetic fixtures. Failed tests can print inputs and reports.
Do not upload private journals or pass decision tokens through job outputs.
The example keeps no journal for a person to resume.

## Keep a local decision for a person

Use a private terminal from the checkout root. Keep the same shell open for the next steps.
The commands below create a separate temporary directory. They retain the journal after the process exits.
The operating system can remove temporary files later. For longer retention, use a new directory under private storage.

```sh
review_dir=$(mktemp -d "${TMPDIR:-/tmp}/studio-review.XXXXXXXX") &&
(
  set -eu
  code=0
  python3 -B studio/cli.py run --json-errors --call-limit 0 \
    --home "$review_dir/workspace" \
    --graph examples/studio/library-welcome.json \
    --input examples/studio/inputs/library-welcome.json \
    > "$review_dir/report.json" 2> "$review_dir/error.json" || code=$?
  if [ "$code" -ne 2 ]; then
    printf 'Unexpected exit %s. Inspect the private files before continuing.\n' "$code" >&2
    exit 1
  fi
  python3 -B - "$review_dir" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
report = json.loads((root / 'report.json').read_bytes())
if (report['status'] != 'waiting' or not report['retained'] or report['outputs'] or
        report['issues'] != [{'node': 'review', 'status': 'waiting'}]):
    sys.exit('Unexpected checkpoint. Stop and inspect the report.')
args = {'id': report['id']}
(root / 'read.json').write_text(json.dumps(args), encoding='utf-8')
print('Waiting for review on run', report['id'])
PY
)
```

Stop if you do not see `Waiting for review`. Keep the printed ID. Running the command again creates another run.
Inspect the saved run without printing its private contents.

```sh
python3 -B studio/cli.py read --home "${review_dir:?}/workspace" --json-errors \
  --input "$review_dir/read.json" > "$review_dir/run.json" &&
python3 -B - "$review_dir/run.json" <<'PY'
import json, sys
run = json.loads(open(sys.argv[1], 'rb').read())
print(run['id'], run['status'], run['states']['review']['status'])
PY
```

### Inspect the same run through MCP

Use this local stdio example with the same checkout. It sends a single JSON-RPC request with protocol metadata and a final newline.
The response can contain private inputs and decision tokens. Studio can record the read in local activity.

```sh
(
  set -eu
  review_root=${review_dir:?}
  python3 -B - "$review_root/read.json" > "$review_root/request.jsonl" <<'PY'
import json, sys
args = json.loads(open(sys.argv[1], 'rb').read())
meta = {'io.modelcontextprotocol/protocolVersion': '2026-07-28',
        'io.modelcontextprotocol/clientCapabilities': {}}
params = {'_meta': meta, 'name': 'studio_read', 'arguments': args}
print(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': params}))
PY
  python3 -B studio/cli.py --home "$review_root/workspace" mcp \
    < "$review_root/request.jsonl" > "$review_root/reply.jsonl"
  python3 -B - "$review_root" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
reply = json.loads((root / 'reply.jsonl').read_bytes())
if reply.get('id') != 1 or 'error' in reply or reply['result']['isError']:
    sys.exit('MCP read failed. Check the private response.')
run = reply['result']['structuredContent']
if run['id'] != json.loads((root / 'read.json').read_bytes())['id']:
    sys.exit('Unexpected run ID.')
print(run['id'], run['status'], run['states']['review']['status'])
PY
)
```

Both reads should print the same ID followed by `waiting waiting`.
A client can use `studio_decision` with the run ID, node `review` and the current token from that node.
Use `studio_handoff-submit` only to save advice. MCP cannot approve, reject or answer for the operator.
For MCP starts, use an offline graph, set `grants` to `[]` and omit `callLimit`.

### Finish the saved run locally

On a Mac, open the new workspace in Studio. This starts a local browser session and checks automatic schedules in the selected workspace.
Use the example workspace above. Keep the terminal open.

```sh
python3 -B studio/app.py --home "${review_dir:?}/workspace" --inbox
```

Match the ID in **Runs** before deciding. In **Inbox**, open **Review the greeting**.
If the text matches `Welcome to River Library!` and you want to accept it, choose **Review approval**, then **Approve artifact**.
To decline, choose **Reject run** and confirm. A decision advances a waiting run. The `resume` command is for paused runs.
Check **Runs** for the outcome. After approval, **Approved greeting** shows `✓ Welcome to River Library!`.
The original report is a snapshot. Repeat the read commands for the current status.
