# Contributing to clauck

Start with one change someone can verify. Explain who needs it, what happens today and what should happen after the change. Humans and agents use the same review process.

For questions and reproducible bugs, [open an issue](https://github.com/CoreyRDean/clauck/issues/new/choose). Report vulnerabilities [privately](SECURITY.md#reporting-a-vulnerability). Follow the [code of conduct](CODE_OF_CONDUCT.md).

## Choose the scope

| If you are changing | Read first | Preserve |
| --- | --- | --- |
| Studio, its Mac window or an editor interaction | [Guide](studio/GUIDE.md) and [design guide](DESIGN.md) | Local control, keyboard access, legibility, clear choices and recovery |
| A Cycle, command or tool | [Engine](studio/ENGINE.md) and [portable runs](studio/PORTABLE.md) | Typed inputs and outputs, pinned children, saved decisions and explicit permissions |
| Scheduler or installer | [Earlier scheduler](LEGACY.md) and [intent contract](INTENT.md) | Existing jobs, trigger behavior, costs, logs and update choices |
| A marketplace contribution | [Job checklist](#adding-a-job-to-the-marketplace) | Customization, disclosed access and repeatable behavior |

Read [INTENT.md](INTENT.md) before proposing a nontrivial change. Cite the relevant primitive, constraint or architectural property in the PR. For the scheduler, explain why the work needs a local runtime and which of its six functions it serves. Simple fixes, routine marketplace entries and wording changes need no contract citation.

The Studio amendment is proposed. It keeps the scheduler and Studio separate. If behavior conflicts with the contract, change the design or propose a versioned amendment to `INTENT.md`. Obtain reviewer sign-off on the amendment before merging the behavior. Approval does not authorize a migration, installation or release.

## Branch and commit conventions

1. Use a checkout of your fork or an authorized clone. Verify the upstream repository and base commit. Start a short-lived branch from current upstream `main`, for example `fix/history-after-upgrade`. Target `main` for every PR. It is the only long-lived branch and can contain unreleased work.
2. Inspect the working tree and history before editing. Run these commands from the repository root. Substitute your verified upstream base for `main` if your local branch is stale.

   ```sh
   git status --short --branch
   git rev-parse HEAD
   git merge-base main HEAD
   git log --oneline main..HEAD
   git diff --stat main...HEAD
   ```

3. Reproduce the problem with fictional data. Add a regression check and confirm it detects the old behavior. Check a success, a refusal or failure, and the recovery path where relevant.
4. Keep each commit focused. Follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/). Examples include `fix: preserve job history after an upgrade`, `feat: show the selected Cycle version`, `docs: explain review limits` and `chore: update the marketplace index`.

## Code and compatibility

- Match the language and patterns of the surrounding files. Use the Python standard library. Keep the scheduler compatible with macOS system tools, including Bash 3.2 for Bash scripts. Follow each file’s interpreter. Keep test tools out of runtime dependencies.
- Give new job fields defaults that preserve existing behavior. Extend the small YAML subset only when needed and test its edge cases. Keep sizing logic in [lib/sizing.py](lib/sizing.py). Quantify per-run cost changes from prompts, model selection and tool descriptions.
- For public interface changes, describe the old behavior, new behavior and migration. Follow [the compatibility policy](INTENT.md#7-chosen-policies) for notice, parallel support, migration guidance and retirement. After 1.0 the transition lasts at least two releases or six months, whichever is longer.
- For saved data changes, test an earlier file, the new format and an interrupted operation. Check that earlier history remains readable. Show how to recover without losing user edits or repeating an external effect.
- Keep imported instructions inert until the operator chooses to act. Use synthetic accounts and responses. Never put personal paths, credentials, account details, private graphs, prompts or run journals in shared examples, screenshots or logs.

## Test the change

Run the checks that cover your change from the repository root. These focused checks need no installation of clauck. A syntax check alone cannot demonstrate behavior.

### Studio

```sh
/bin/zsh -n Clauck.command
PYTHONPATH=studio /usr/bin/python3 -B -m unittest test_graph.Contracts.test_boundary test_graph.Contracts.test_bad_graph
node studio/test_step_arguments.cjs
```

The Python tests exercise graph validation. The editor regression uses Node with a simulated document. Run it where Node is available. For UI changes, also exercise the changed interaction, keyboard path, error state and recovery using [the usability guide](studio/USABILITY.md). Label any unverified rendering or interaction.

### Scheduler and installer

```sh
PYTHONPATH=tests /usr/bin/python3 -B -m unittest test_scheduler.TestParseYamlSubset test_scheduler.TestCronMatches
bash -n install.sh && bash -n uninstall.sh
/bin/zsh -n lib/run-job.sh && /bin/zsh -n lib/trigger-job.sh
```

For installer changes, use a disposable home for the preview. Expect the final message to say that no preflight, downloads, registration or jobs ran.

```sh
preview_home=$(mktemp -d) && HOME="$preview_home" bash install.sh --dry-run --yes
```

A full scheduler install can register a LaunchAgent, install a plugin and fire a job. Test it separately only with authorization in an isolated environment. Studio needs no scheduler installation.

### History and compatibility

```sh
PYTHONPATH=tests /usr/bin/python3 -B -m unittest \
  test_runtime_history.RuntimeHistory.test_job_and_dag_placement_flat_history_and_exact_names \
  test_studio_compatibility.Compatibility.test_disabled_legacy_inspection
```

These checks cover old and new log locations, job and pipeline names, and disabled import of a Markdown job without dispatch.

Before opening a PR, run the applicable offline suites. Scheduler tests use `/usr/bin/python3 -B -m unittest discover -s tests -v`. Follow [Studio verification](studio/ARCHITECTURE.md#verify-a-source-bundle-or-checkout) for Studio changes. The opt-in loopback test starts a local service. Check the [CI workflow](.github/workflows/ci.yml) for platform, packaging and version checks. Run relevant JavaScript tests separately. Report any checks you could not run and why.

## Pull requests

Every PR, including documentation and agent-authored changes, uses the [PR template](.github/PULL_REQUEST_TEMPLATE.md). The first visible block is a Markdown image with meaningful alternative text or a Mermaid diagram with `accTitle` and `accDescr`. Show the changed behavior, such as a before-and-after screen or a decision path for a nonvisual change. Use fictional data and check the rendered preview.

Follow the visual immediately with `## Why`. Then complete `## What changed`, `## Risk`, `## How to test` and `## Decision` in order. Preserve the template labels. Explain who or what can be affected, privacy and compatibility risks, and how to undo the change. Give numbered reproduction steps, expected behavior, observed evidence and limits. Name the specific decision requested from the reviewer.

Check the [example](docs/pr-examples/guide.md) first. Replace the example path with your final PR body for the actual review.

```sh
/usr/bin/python3 -B tools/check_pr.py docs/pr-examples/guide.md
git diff --check
git diff --cached --check
git diff --check main...HEAD
```

A passing local check means the body has the required structure. The author checks accuracy, redaction and rendering. Inspect staged, unstaged, untracked and committed changes separately. Review every commit for unintended data before sharing. Keep the PR draft private until you have permission to share it. Open the PR against `main` when authorized. Deleting a file in the final commit can leave its contents in earlier commits.

Ask a reviewer familiar with the affected area to reproduce the change, check the failure path and assess rollback. Address findings in the same PR, rerun affected checks and update the evidence for the current commit. Follow the repository’s actual review and merge controls. The maintainer handles [stable releases](RELEASES.md). Agents should follow [the agent guide](AGENTS.md) and act only within the operator’s authorization.

## Adding a job to the marketplace

1. Create one self-contained `marketplace/<name>.md` file with standard frontmatter. Declare the MCP services it needs. Include a `<!-- CUSTOMIZE BEFORE INSTALLING: -->` block listing values the user must supply.
2. Make repeated runs safe. Describe how to detect completed work and avoid duplicate actions. Specify the schedule, realistic model and budget, and expected cost. Use the smallest suitable model. `setting_sources: ""` and `strict_mcp_config: true` control different things. The latter removes MCP access.
3. Add a matching entry to [marketplace/index.json](marketplace/index.json). Put the category first in the tags. Existing categories include verification, organization, productivity and monitoring. Add a new one if needed.

   ```json
   {
     "name": "<name>",
     "version": "1.0.0",
     "path": "<name>.md",
     "category": "<category>",
     "tags": ["<category>", "<topic>"],
     "one_line": "<single sentence: what it does, when it fires>",
     "schedule": "<plain English: 'daily at 09:00 UTC' or 'event-driven (file_added)'>",
     "cost_per_run_usd_approx": 0.04,
     "runs_per_month_approx": 30,
     "monthly_cost_usd_approx": 1.20,
     "requires": {
       "mcps": "<free-form: 'Slack' or 'none' or 'any chat MCP'>",
       "setup": ["<step 1>", "<step 2>"]
     }
   }
   ```

4. Check the index with `/usr/bin/python3 -B -m json.tool marketplace/index.json >/dev/null`. Verify the path, tags, setup and cost estimates by inspection.
5. The marketplace acceptance check is an authorized ad hoc run with `exit_code=0`. Confirm the intended result and repeat behavior. Include sanitized evidence in the PR. If authorization or an isolated test account is unavailable, mark this check pending. Never run a real job merely to complete a checklist.
