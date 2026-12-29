# Private graph registries

`registry.py` is an optional command-line reader for private repositories on
GitHub.com. Run it from `studio` with `/usr/bin/python3`. It has no background
process. It never publishes, changes access, installs packages, opens a graph
in Studio or runs graph instructions.

## Before you connect

Use an existing, authorized personal account in a trusted installation of
`gh`. Confirm the login, numeric user ID, repository name and numeric
repository ID through a trusted channel. GitHub's User type alone cannot
establish personal ownership or permission. Keep the account and configuration
stable during each operation. The reader rejects GH_TOKEN and GITHUB_TOKEN
overrides and never invokes login, account switching or access changes.

Local screening rejects some credential patterns in catalog entries and nested definitions. Review every field and obtain redistribution rights before you stage material. The project license does not grant rights to third-party content.

Use a private terminal. Command history, process arguments, JSON output and lock
files can disclose names, license notices or graph content. Keep them out of
public repositories, logs and agent prompts. Choose a private local directory
outside any checkout or synchronized folder. The `registry.py` default is
`~/.clauck-registries`. To change it, put `--root DIRECTORY` before the command.
Use a directory that you own, with mode 0700 and trusted parent directories.

## Find and install a Cycle

In **Local graphs**, choose **Cycle Library…**. Public starters come with
Studio. To connect a private repository, choose **Connect private source…**.
Check the account and repository IDs before you confirm. To browse a
connected source, select it and choose **Read from GitHub**. Filtering the loaded list stays on this Mac. Private suggestions
read the index again. The MCP catalog tools can search, suggest and inspect
public starters only.

Select a version. Inspect its steps, embedded Cycles, source and license.
Accept the license only if you agree. Installing saves a copy in **Local graphs**. It does not start a run or change steps in an existing graph.
An inserted step uses the exact installed content pin. Two versions with
the same name can have different pins.

## Propose a Cycle in Studio

In **Cycle Library**, select a private source. A proposal includes the
current graph, its embedded Cycles and unsaved edits.

1. Choose **Publish…**. Enter the package name and license notice.
   Choose **Review with GitHub**.
   Studio checks private repository access and saves a local receipt.
   It uploads nothing. The review expires after 30 minutes.
2. Verify the account, repository, audience, exact graph, embedded Cycles and
   license. Save the review ID privately. Cancel here to avoid an upload.
3. If authorized, confirm redistribution rights. Type the exact destination
   phrase shown. Choose **Submit draft PR**.

Submission can upload two commits, create a branch and open a draft pull
request. It may trigger notifications, workflows and storage or CI charges.
Studio does not merge, run the graph, change permissions or update consumer pins.

**If the result is unclear, do not resubmit.** Open **Submission receipts…**
with the review ID. This checks local records only. After a submission attempt,
a preview receipt alone cannot rule out an upload. Check the branch and pull
requests with the curator. To withdraw a proposal, ask the curator to close the pull request
and remove its branch. Copies and Git objects may remain.

The Studio CLI requires separate interactive confirmation for `publish-preview`
and `publish-submit`. Use `clauck studio describe publish-submit` to inspect
the required fields. `publish-status` reads a local receipt. Studio MCP
does not expose private catalogs or publication operations.

## Subscribe and select a version

These examples use fictional identifiers. Supply the real values only after
you have permission. Set the shell variables to independently reviewed values.
Never evaluate output from the catalog as shell code.

```sh
/usr/bin/python3 registry.py subscribe lab example/private --login reader --user-id 10 --repo-id 20
/usr/bin/python3 registry.py discover lab --login reader
/usr/bin/python3 registry.py pin lab draft demo 1.0.0 --login reader \
  --commit "$COMMIT" --sha256 "$SHA256" --accept-license "$NOTICE"
/usr/bin/python3 registry.py inspect lab draft --login reader
/usr/bin/python3 registry.py status lab
/usr/bin/python3 registry.py copy lab draft "$HOME/private-copy" --login reader \
  --commit "$COMMIT" --sha256 "$SHA256"
```

- `subscribe` binds a new local namespace to one account and repository.
  It checks both identities and requires private visibility. It creates no
  GitHub subscription or notification.
- `discover` reads the default branch tip and its catalog. It lists metadata
  only. Check the revoked flag and review the exact license notice, commit and
  SHA-256 before pinning. A catalog entry alone does not establish trust.
- `pin` verifies the selected bytes and appends a numbered revision for one
  consumer. For an upgrade, repeat the command with newly reviewed values.
  A consumer keeps the same package name. Other consumers keep their pins.
  Keep the repository ID, commit, content SHA-256, namespace, consumer and
  revision together. Removing a subscription resets the local revision counter.
  A namespace and revision alone do not identify immutable content.
  Existing Studio instances never follow the latest selection automatically.
- `inspect` returns the latest selection as **untrusted** escaped JSON text in
  the `text` field. Review it as data. Studio must separately validate the graph
  schema, embedded subcycles and compatibility on explicit open.
- `copy` fetches the current pin again and checks access, catalog, graph version
  and nested dependencies. Give it a new directory in a private location.
  It writes the exact `graph.json` and a separate `source.json` receipt
  with license, repository, revision, digest and requested effects. Review
  the contents and keep these files together. Use **File → Open Graph** to
  open the definition in Studio. Opening a copy grants no execution rights.
  A copy is independent and can outlive access. Recheck the registry before
  each use. Discard an incomplete copy if writing either file fails.
- `status` shows local source information and pin histories, oldest first.
  These are historical records. They cannot establish current permission.

## Roll back or disconnect

```sh
/usr/bin/python3 registry.py rollback lab draft 1 --login reader
/usr/bin/python3 registry.py revoke lab
/usr/bin/python3 registry.py remove lab
```

Rollback verifies the selected historical revision against the current catalog
and fetches the original bytes again. Success appends a revision. Missing
history, altered terms, changed bytes, revoked versions or denied access block
the operation and leave the prior selection in place.

`revoke` disables all online use of this namespace locally and retains its
history. `remove` deletes the namespace lock and its history. A new subscription
requires an explicit command. Neither action changes GitHub permissions or
recalls copies already made. A distributor can withdraw a catalog entry by
marking it revoked or removing it through a separate authorized process.

In `registry.py`, only status, local revocation, removal and staging work offline.
The client stores metadata in `<namespace>.lock.json` (format `lock-v1`) and keeps no graph
cache. Writers serialize under a directory lock and replace each namespace
lock file atomically. A failed export or staged handoff can leave incomplete
files. Discard the incomplete output and retry in a new directory. Treat local
files as sensitive. The lock has no signature or
protection against someone who can rewrite your files.

## Prepare an authorized private handoff

Review the entire graph, including all embedded pinned subcycles, for secrets,
rights and intended recipients. Confirm permission to redistribute those exact
bytes. Repository read access alone grants no redistribution rights.

```sh
/usr/bin/python3 registry.py stage demo 1.0.0 graph.json "$HOME/private-stage" \
  --sha256 "$SHA256" --license "$NOTICE" --authorized-redistribution
```

Use a new private output directory outside the checkout. Staging checks the
digest and copies the original bytes to `packages/demo/1.0.0.json`. It writes
a separate `entry.json` template without a commit. Discard incomplete staging
directories if a write fails. The flag is your assertion of permission.
The tool screens for common credential patterns. It can miss sensitive content.
Review the files and confirm redistribution rights before sharing them.

An authorized distributor separately places the graph at that path in the
private repository. After verifying the stored bytes, the distributor adds the
full graph commit to the template and includes the completed entry in
`registry.json` at the repository root in a later revision. Preserve required
notices. Never reuse a version for different bytes or terms.

### Catalog format

This structural example uses placeholder hashes.

```json
{
  "format": "registry-v1",
  "packages": [
    {
      "name": "demo",
      "version": "1.0.0",
      "commit": "1111111111111111111111111111111111111111",
      "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "license": "Synthetic private grant",
      "revoked": false
    }
  ]
}
```

Use exactly these fields. Each name and version pair must be unique.
Namespaces, consumer IDs and package names use 1–63 lowercase ASCII letters,
digits, underscores or hyphens, starting with a letter or digit. Versions have
three numeric components of up to nine digits each. Use lowercase hexadecimal
hashes. Supply a nonempty license notice of up to 4096 characters.

Each payload is one Studio format 1 graph with the same version as its catalog entry. Store it as one UTF-8 JSON object in a `.json` file. Include all pinned
subcycles in that object. The reader follows no links or dependencies in the
graph. Duplicate keys and nonfinite numbers fail validation. The size limit is 1,000,000 bytes per catalog, graph or namespace lock.

## Verification and operating limits

`registry.py` uses GET requests through `gh api`. Subscription takes two requests,
discovery seven and a successful pin, rollback, copy or inspection nine. Each call
has a 30-second timeout. Budget for GitHub rate limits and private repository
storage. No separate server or inference service is required.

The client checks the account, repository and catalog tip again before
returning graph data or saving a pin. It verifies the graph commit through
GitHub, checks Git blob IDs and sizes, and compares SHA-256 over the exact graph
bytes. These checks rely on GitHub and the local client. They cannot authenticate
an author, guarantee an atomic remote snapshot or detect a later withdrawal.

Successful commands emit JSON and exit zero. Operational failures exit 1.
Argument errors exit 2. Run the synthetic suite from `studio` with
`/usr/bin/python3 -B -m unittest -v test_registry`. The tests replace the
subprocess boundary and use temporary local directories.
