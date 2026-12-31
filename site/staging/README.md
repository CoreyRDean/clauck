# Private Clauck previews

Each pull request against `main` has its own review address, Worker and Access application. Use `https://pr-N-preview.clauck.app/_preview` with the pull request number in place of `N`. The shared staging page is `https://preview.clauck.app/_preview`. The index shows the exact commit or local snapshot and the three release identifiers. Treat a PR as untrusted. Use sample data and inspect downloads before opening them.

## What runs where

1. [CI](../../.github/workflows/ci.yml) checks the change without deployment credentials. Its preview job checks out the PR head, builds the site, guides and store with sample data, then uploads a single `surfaces.json`. Treat the artifact as public. Exclude private recordings, real accounts and customer data.
2. [The PR event handler](../../.github/workflows/preview-lifecycle.yml) passes a numeric PR identifier to the trusted workflow on `main`. It runs no checkout or PR script. A change of head, close, reopen or change of base triggers a fresh decision.
3. [The delivery workflow](../../.github/workflows/preview-delivery.yml) runs on `main` after CI or by dispatch. It reads the current PR from GitHub. It verifies the repository, branch, commit, CI workflow, most recent run, attempt and job results. For a fork with an empty PR list, it looks up the commit's PRs and checks the live head again. Only a push to `main` can select shared staging.
4. The controller checks the [artifact metadata and archive digest](https://docs.github.com/en/rest/actions/artifacts). It reads one regular data file in memory, validates all three manifests, and encodes file bytes inside a Worker assembled from trusted code on `main`. It never runs an artifact, extracts paths, restores a PR cache or forwards a token to an artifact redirect. See [GitHub's workflow security guidance](https://docs.github.com/en/actions/reference/security/secure-use).
5. Delivery creates a reviewer-only Access policy and a deny-only Worker before attaching a hostname. It disables both development and preview aliases. The Worker also requires the correct host, audience and [Cloudflare identity](https://developers.cloudflare.com/workers/runtime-apis/context/access/). There is no public asset endpoint, application data, storage binding, account login, OAuth callback, telemetry or Studio update service here.
6. Each slot serializes changes. A new head awaiting CI or a failed PR check gets a status page with no previous product files. A failed main check leaves shared staging alone. Closing, merging or retargeting a PR removes its hostname, then its Worker, then its Access application. A concurrent event causes a fresh decision. Never infer success from the URL alone.

## Enable each channel separately

Both switches start off. A draft PR can demonstrate the candidate under a separate authorized deployment. It cannot install these trusted event handlers on the default branch.

1. Review and merge the workflows through the repository's release process. Protect `main` and review changes to the workflows, controller and Worker before merging.
2. Configure protected GitHub environments `clauck-preview` and `clauck-staging`. Restrict deployments to the upstream `main` branch and preserve the applicable reviewer rules. Keep the secrets at environment scope. Do not expose them as repository-wide secrets or upload a personal Cloudflare token.
3. In each environment, set `CLAUCK_CF_ACCOUNT` and `CLAUCK_CF_ZONE` as variables. Confirm the active `clauck.app` zone belongs to the selected account. Set `CLAUCK_PREVIEW_OWNER` to the single reviewer's email and `CLAUCK_DELIVERY_TOKEN` to that channel's dedicated scoped API token. Verify Access application and policy management, identity provider read, Worker script and custom domain management, and zone, route and DNS read access. Keep production credentials separate. Require a single existing one-time PIN provider.
4. Enable PR delivery with the repository variable `CLAUCK_PREVIEW_DELIVERY=enabled`. For an existing PR, select **Deliver a private Clauck preview** on `main` and enter its number. The workflow resolves the current head. Run the complete CI suite again if the artifact has expired or the attempt was partial.
5. Enable checked main delivery with `CLAUCK_STAGING_DELIVERY=enabled`. Verify the next successful main CI run against the current main commit. Production remains outside this workflow. Confirm the service, target, approvals and rollback separately before any production deployment.

## Check delivery and recover

- Open the index with the approved identity. Match the full revision to GitHub and the release identifiers to the build. Test all three pages, assets, downloads and range responses. Repeat with a signed-out session, expired session and another PR's identity. Check aliases and direct routes. A redirect alone proves only the anonymous challenge.
- Compare two simultaneous PRs. Change one, fail a check, then repair it. The second PR and shared staging must retain their revisions. Close one PR and verify only its resources disappear. Verify the same behavior for a fork. Keep a copy of the previous verified bundle, module hash and active version for each deployment.
- For an interrupted write, inspect the active deployment, its version bindings, Access policy, domain, aliases and code readback before another dispatch. The latest upload can differ from the serving version after rollback. Leave Access in place if any resource still exists. If the release is uncertain, protect the route and take the preview out of service. Disable the relevant switch to stop new requests. A disabled PR switch also stops automated cleanup.
- To undo a shared staging change, stop new staging deliveries and use a previously verified version with its matching policy and bindings. Check the active version, revision and all three receipts after the switch. For a single-surface correction, prepare a new local candidate from two independently recorded bundles. For example, to restore the guides, run the following from the repository root.

```sh
/usr/bin/python3 -ISB site/staging/restore_surface.py docs \
  "$CURRENT" "$CURRENT_HASH" "$PREVIOUS" "$PREVIOUS_HASH" "$NEW_DIRECTORY"
```

The command writes a new snapshot and a Worker marked as a rollback. Check that the site and store receipts stay fixed. Review the new hash before any authorized staging upload. A PR always follows its own head. Push a correction there.

## Local verification

Run `/usr/bin/python3 -ISB site/tests/test_delivery.py` with Python 3.9 or later and Node.js 20 or later. The tests use synthetic identities, simulated provider responses and a local Worker harness. They leave accounts and live services untouched. For the separate per-surface packages and optional recording checks, see the [offline build instructions](../README.md).
