# Releases

Identify the deliverable first. A scheduler update, a Studio Mac preview and a private Cycle proposal use different versions and different approval paths. A merged PR alone publishes none of them. The scheduled nightly workflow can later publish changes on `main`.

| Deliverable | Version and evidence | Next decision |
| --- | --- | --- |
| Scheduler and plugin | [VERSION](VERSION), both plugin manifests and a release tag | The maintainer chooses the stable commit. The nightly workflow handles prereleases. |
| Studio Mac preview | App version and build in [build_mac.py](studio/build_mac.py), [Studio changes](studio/CHANGES.md) and the source manifest | Review the exact build and its distribution separately. |
| Private Cycle | Package version, graph pin, license and submission receipt | Follow the [private registry guide](studio/REGISTRY.md). A proposal opens a draft PR only after confirmation. |

## Branching

Target `main`, the only long-lived branch. Use short-lived branches for [contributions](CONTRIBUTING.md). Work on `main` can precede a stable release. Keep the reviewed commit ID with the test results. Confirm the selected commit again after any change to the branch.

## Scheduler channels

| Channel | Selection | Update behavior |
| --- | --- | --- |
| Stable | A published stable GitHub Release such as `v1.5.6` | The updater checks `/releases/latest`. |
| Nightly | A timestamped prerelease tag such as `v1.5.7-1681580000` | The updater looks for the first prerelease on the returned page of 20 releases and compares tags. |
| Local | A developer checkout, by default when installing from the tree | The updater skips remote release checks. This label has no branch or tag. |

The [update script](lib/update-check.sh) uses the selected release tag for the payload and downloads the installer from `main`. Review both before an authorized update. A channel choice alone does not pin the code used for a fresh install. The [installer](install.sh) defaults to cloning `main` unless `CLAUCK_BRANCH` selects a different branch or tag. A local checkout supplies its own files.

For an existing installation, inspect `clauck version` and the intended repository. An authorized operator can use `clauck config set auto_update.channel nightly` or `clauck config set auto_update.channel stable` to select a channel. Review the target before `clauck update --apply`. Applying an update changes the installation. Check the resulting version and build source. Never infer a successful update from the channel label.

## Versioning rules

`VERSION` names the next scheduler target, including the leading `v`. Keep these two versions equal to that value without the `v`.

- The top-level `version` in [plugin.json](plugins/clauck/.claude-plugin/plugin.json)
- The `clauck` plugin entry in [marketplace.json](.claude-plugin/marketplace.json)

The [CI version check](.github/workflows/ci.yml) compares all three. Keep the target stable for the cycle unless a significant change justifies a higher version. The scheduler changelog lives in GitHub Releases.

## Cutting a stable release

Only the maintainer cuts a stable scheduler release. These steps describe the process. They do not grant permission to tag, push or publish.

1. Verify the intended upstream `main` and its reviewed commit. Check the diff and history against the previous stable tag. Inspect the exact changes to installation, update behavior, job compatibility, plugin files and costs. Verify the three version values and the checks for that commit.
2. Check the proposed tag is unused and identify the previous working release and recovery procedure. If the selected commit changed, stop and review the new commit before releasing.
3. Create an annotated `vX.Y.Z` tag on the verified commit and push that tag. Confirm the remote tag resolves to the same commit. If publication was interrupted, inspect the existing tag and release before retrying.
4. Publish a GitHub Release at the verified tag with prerelease disabled. Write the release notes there. Include changes people will notice, compatibility or migration steps, recovery instructions and links to the relevant PRs.
5. Verify the published tag, commit, release status and stable channel selection. Report installation or update behavior only if someone checked it separately. If verification fails, preserve the release evidence and get a maintainer decision on correction or rollback.
6. In the first commit after the release on `main`, advance `VERSION` and both manifests to the next target. Follow the usual PR and review process.

## Nightly channel

The [nightly workflow](.github/workflows/nightly.yml) is scheduled for 07:00 UTC daily and supports manual dispatch. For an authorized manual run, select `main`. The workflow reads `VERSION` from its checkout and targets `main` for the tag.

It skips publication when the most recent nightly candidate already points to the selected commit. Otherwise it creates a new annotated `vX.Y.Z-<unix-seconds>` tag and publishes a prerelease. Check the tag and commit directly. The comparison link in generated notes is insufficient evidence of the previous stable tag.

## Studio Mac preview

Follow [Prepare a Mac preview](studio/ARCHITECTURE.md#prepare-a-mac-preview) in an isolated build directory. Compare two source archives and check their manifest. Verify the packaged tests, signature, architectures and extracted resources. Record the app version, build number, source commit and artifact digest. Identify any untested user interactions from the [manual checklist](studio/USABILITY.md).

A smoke build targets the host architecture. A normal build targets both supported architectures. The local ad hoc signature checks integrity. It provides no publisher identity or notarization. Distribution requires its own decision. Keep a known working copy and preserve the user’s workspace during recovery.

## Forks

Check the fork’s own workflow and release destination before enabling publication. `CLAUCK_REPO` selects the installer clone URL. `CLAUCK_BRANCH` selects the ref. The updater reads the configured repository. Verify the repository used for the installer, payload and plugin separately before relying on a fork.
