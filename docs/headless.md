# Run Clauck without the Mac app

Use Python 3.9 or newer with the standard library and zlib. Start with a supported Python release. There is no pip install, login, background service or automatic update. A normal Mac installation can keep using its existing launcher.

| Choose | Use it for | What stays on disk |
| --- | --- | --- |
| `clauck-run.pyz` | An offline check in a script or CI job | Your input files and anything you explicitly redirect. No Clauck workspace or journal. |
| `clauck-cli.zip` | A terminal or MCP client on macOS, or a Linux test host | One directory for the tools, plus private state for workspace operations. |
| Clauck Studio | Visual editing, reviewing decisions and manual model runs on a Mac | The app and your local Studio workspace. |

## Get the exact files

From a reviewed checkout run `python3 -I -B tools/package_cli.py dist-headless` in the repository root. Use a new destination. The two archives and their SHA-256 list go there. Either archive works independently. Copy just the one you need and compare its hash with the trusted build record. A checksum from the same untrusted location cannot prove who made the archive.

## Run one Cycle without installing anything

Use an exported Cycle JSON file with all its pinned children. Give each Input a value under its exact node ID. For the example in the checkout, start in the repository root.

```sh
python3 -I -S -B dist-headless/clauck-run.pyz validate --graph examples/portable/title.json --summary
python3 -I -S -B dist-headless/clauck-run.pyz run --graph examples/portable/title.json \
  --input examples/portable/inputs.json --stable --json
```

For `validate` and `pin`, a named `--graph` reads only that file, even if your shell has an open input pipe. Omit `--graph` to send a complete request with the `graph` key on standard input.

For `run` and `rehearse`, use `--input -` to pipe in one JSON object. Use `run-to-plan --graph cycle.json --target step_id` to see the prerequisites. Use `rehearse --graph cycle.json --input inputs.json` to simulate a run. Check the rehearsal's `status` and `simulated` fields. A successful rehearsal command can describe a stopped step.

The runner has no provider, package registry, network adapter, scheduler or MCP transport. A real `run` rejects a graph that requires effects, even when the model step is inside a pinned child. Checks and limits still apply. The runner cannot grant permission, accept a decision, restart an old request or execute arbitrary shell commands. Only use trusted runner bytes. A Python archive is executable software.

| Run exit | Meaning |
| --- | --- |
| 0 | Completed. Read `outputs`. |
| 1 | Request rejected or local error. Read standard error. |
| 2 | Waiting or held. No partial outputs. Use the full CLI for a new saved run if someone needs to respond. |
| 3 | Failed or stopped. Review `issues`. No partial outputs. |

On POSIX, an interrupt or termination can exit with 130 or 143. Discard incomplete output. Keep private data out of CI logs. A sample job lives in `examples/portable/runner-job.yml` in the checkout. Verify identical runner and graph bytes in each environment. Protect the build before using a runner with sensitive input. Never give unreviewed pull requests production data or deployment credentials.

### Check required results

Use `validate --summary` to see the check, the conflicting step and the switch to inspect. In JSON, `plan.resultRoutes` appears when the assembled graph has an unreachable required source. Each finding names the check (`node`), its direct source (`source`), the step to inspect (`conflict`) and the Boolean source (`flag`, or null). A conditional finding can depend on child activation or an early stop. A true `blocked` value prevents a new run with effects. A successful validate command only confirms structure. For a smaller target, check its own plan with `run-to-plan`. Rehearse both choices after an edit.

### Check output destinations

A structurally valid graph can still require an unavailable destination. Both tools include `plan.destinations` when they recognize a Python Script that expects an existing folder in a new temporary home. Read `node`, `line` and `blocked`. A blocked step prevents a new full run. If `source` is present, inspect the smaller plan with `run-to-plan --graph FILE --target SOURCE --summary`. The source is a text milestone. Any omitted approval and delivery steps remain outstanding. Validation and planning do not run the Script or inspect host folders. No finding is a guarantee of successful delivery.

## Install the CLI and use MCP

Extract `clauck-cli.zip` into an empty, private directory. Keep the entire `clauck-cli` folder together. Add its directory to your PATH if you want. Use an explicit path for side-by-side installations. Check `command -v clauck` before using an existing command name.

```sh
./clauck-cli/clauck --version
./clauck-cli/clauck commands
./clauck-cli/clauck describe validate
./clauck-cli/clauck run --graph cycle.json --input inputs.json --summary
```

To preview a change to one Agent’s instructions, use its top-level ID. This example reads a local request and prints the preview without using a model.

```sh
./clauck-cli/clauck ask --task-only scout --graph cycle.json < request.txt
```

The preview includes your request, the Agent’s full instructions, label, input ports and conditions, output fields and access summary. Check for private details. Only `--send-codex` sends an `ask` request. If you choose to send, use the same files and repeat `--task-only scout`. Each invocation creates a new preview. The CLI checks the proposal and leaves the original file unchanged. For a saved, reviewable receipt, use the Studio window.

If the system cannot run the launcher directly, use `python3 -I -S -B ./clauck-cli/clauck`. To connect an MCP client use that same absolute launcher path with the argument `mcp`. The server reads standard input and writes standard output. It needs no HTTP listener. It exposes the reviewed subset of commands for agents. A human retains control of grants and decisions.

Default to the runner in CI. The full CLI supports private, retained runs on a local POSIX filesystem with working file locks. For an independent workspace, use `--home /absolute/private/path` on each operation. Use a directory you own with permissions 0700. Pass the same option after `mcp` to use that workspace with a client. Keep credentials, private inputs, journals and decision files out of Git. A saved journal contains plaintext. A plain `run` without `--home` uses a temporary workspace. Other workspace commands can open the default Studio workspace on this computer.

The CLI does not install the older scheduler. Installing tools never enables a scheduled run. Offline runs have a model limit of zero. Private GitHub operations use the optional GitHub CLI (`gh`) with an existing authorized login. Live model use has separate provider requirements and permissions. Installing this archive does not transfer Mac login state or enable restricted personal routes in an agent or in CI.

The current build was tested on macOS. Linux and Windows still need native runner tests. Native Windows support for the file-backed CLI and Studio is pending. For early Windows testing, run the single file with `py -3 -I -S -B clauck-run.pyz --help`. Linux users of WSL should keep retained workspaces on their Linux filesystem. Confirm the result with the same fixtures before relying on it.

## Review a local folder plan

The full CLI supports a Dynamic Cycle that generates a local folder plan or [review checklist](../studio/PORTABLE.md#review-a-draft-at-the-terminal). Start a new run with `--review-plans --home DIR` as well as the usual `--graph` and `--input`. Use a private workspace on a local POSIX filesystem. This saves your inputs, plan and decisions under `DIR/plan-runs`. The model limit stays at zero. The plan returns data and creates no project folders.

Use the same `--home DIR` for each command. `plan-list` shows saved IDs. `plan-show ID` inspects a record without deciding. Full reports can include private data. `--summary` hides values. At a foreground terminal, use `plan-review ID` to decide one step. Press Return to wait. If several steps are waiting, add `--target STEP_ID`. Approving a plan starts it. Each question or result approval still requires a separate decision. An unattended process cannot supply the answer through standard input.

After an interruption, inspect first. `plan-resume ID` continues eligible local work without approving or repeating a decision. A completed simple planner can yield fresh Cycle JSON with `plan-copy ID`. Check the new instructions, provide a new brief and make fresh decisions. Complex plans, live effects, timed decisions and forms need Studio. The single-file runner and MCP cannot open or decide these plans.

## Change versions or remove the tools

Put the new archive in a separate directory, verify it and test a synthetic input before changing paths. Keep the prior directory for rollback. Switching the executable does not roll back a workspace. Back up a workspace separately with all clients stopped. To remove the standalone tools, remove their PATH entry and their verified tool directory. Keep private workspaces separate from the software.
