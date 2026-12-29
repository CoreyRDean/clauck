# Check a release note with GitHub Actions

Run the same offline Cycle on a laptop and a runner. The [sample note](note.md) must contain two exact lines, `## Verification` and `## Rollback`. This check is case-sensitive. It accepts either order, empty sections and lines inside code blocks. A pass says nothing about whether the rollback works.

## Try it locally

Use a reviewed Clauck checkout on macOS or Linux with Python 3.9 or later. Run this command from the repository root.

```sh
python3 -B examples/portable/release-note/check.py
```

Expect `Release note passed. Both stable reports match.` The [wrapper](check.py) reads up to 64 KiB of UTF-8 text from `note.md`, normalizes line endings and adds a newline at each end. It sends one JSON object to the CLI through standard input. The [four-step Cycle](cycle.json) reads the text, checks each marker and returns the character count. The wrapper checks that count and compares the full reports from two fresh runs. It prints no document text.

## See a failure without editing files

Run the CLI directly with only the first marker.

```sh
printf '%s\n' '{"note":"\n## Verification\n"}' |
  python3 -B studio/cli.py run --stable --json-errors --call-limit 0 --max-nodes 4 \
    --graph examples/portable/release-note/cycle.json --input -
```

Expect exit **3**, a failed `rollback` step and empty `outputs`. Replace the JSON with `{"note":"\n## Verification\n\n## Rollback\n"}` and repeat. Expect exit **0** and `outputs.characters` equal to **30**. The direct command receives the newlines exactly as supplied. A missing `note` key gives exit **1**. Treat every nonzero exit as a failed check. See [CLI reports and exit codes](../../../studio/PORTABLE.md#handle-the-result).

## Use the draft workflow

[check-note.yaml.example](check-note.yaml.example) is inactive. To use it in a repository that contains this checkout, review the workflow, checkout action revision, runner access and potential charges. Keep the bundled note or adapt the fixed path in `check.py` to a reviewed, non-sensitive document.

1. Copy the draft to `.github/workflows/check-note.yaml` through normal review on the default branch.
2. In **Actions**, select **Check a release note**. Choose **Run workflow** on a trusted revision.
3. Check the result of **Verify release note markers and repeatability**. If the check fails, fix the flagged line in the note and repeat the local command.

Only manual dispatch is configured. The job requests read access to repository contents and disables persisted checkout credentials. Hosted checkout and execution use GitHub services. The Cycle runs locally on the runner with no grants, no model calls, no package install and no retained journal on normal exit. A retry starts fresh. The job publishes nothing. Keep the workflow and runner code under review because they execute with the runner's access.
