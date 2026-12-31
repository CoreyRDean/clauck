# Clauck site, docs and store

This directory builds a private preview of three static surfaces. The Title workshop is a fixed local exercise. It has no file picker, provider, account or upload path. The browser handles the typed example in memory. The downloadable Cycle, its pinned child and the test inputs live in [contracts/lessons/title](../contracts/lessons/title/). A run in Studio or the CLI is a separate operation.

## Try the offline build

From the repository root on macOS, use the installed Python 3.9 or later. Choose a new directory for each output.

```sh
work="$(mktemp -d)"
/usr/bin/python3 -ISB site/build.py "$work/preview" --draft
/usr/bin/python3 -ISB site/tests/test_preview.py
/usr/bin/python3 -ISB site/tests/test_editions.py
```

Open `preview/index.html` and `preview/docs/index.html`. Try a blank title. Then enter ` Herb garden `. Both pages should show **HERB GARDEN** and a count of **11**. Choose a different edition and follow the same example into the command reference. The draft includes the transcript. The recorded walkthrough requires the files pinned in [media.json](media.json).

Add `--surface site`, `--surface docs` or `--surface store` for an independent build. The site owns the root. Docs owns `/docs/`. The offline examples live under `/store/`. Keep those paths on one origin so links work. Site and docs each keep the lesson and its edition data. Each package excludes the other surfaces.

Open `preview/store/index.html`. Inspect both versions of the garden heading, follow the link to a pinned Cog, return to the Cycle and compare a download with the exact bytes under `contracts/packages/fixtures/`. See the [format and rights](../contracts/packages/README.md).

## Check the edition

Each input kit is a directory with the reviewed `clauck-cli.zip` and `clauck-run.pyz` for the specified build. [capture.py](capture.py) checks the pinned hashes before it runs the local commands and the MCP session in temporary homes. Provide build 65 first, then 64, 63, 62, 61, 60 and 59. The command also accepts any two reviewed kits in descending build order for a partial comparison. The site build requires the complete list. Review any difference before changing the checked-in reference.

```sh
/usr/bin/python3 -ISB site/capture.py --current "$KIT_65" --previous "$KIT_64" --older "$KIT_63" --older "$KIT_62" --older "$KIT_61" --older "$KIT_60" --older "$KIT_59" --out "$work/capture.json"
cmp "$work/capture.json" site/reference.json
```

For the local file preview, the build includes a copy of the six text downloads in `edition.js`. Opening raw JSON in the same tab can interrupt a lesson. The Save links use the embedded bytes under `file:` and the matching files over HTTP. Tests check each copy. The page never reads a visitor's files.

For a private review with video, set `MEDIA` to the directory containing the four recordings and their posters. `site/media.json` pins all eight files. Without media, each lesson retains its written steps. Build 64 links to **Check a private package**. Compare the two downloads under `contracts/lessons/labels`. Both use synthetic inputs and complete MIT notices. The video simulates a lost reply. It records one save and checks that Studio recognizes the copy. Use the written path for a normal save.

Build 65 adds recovery steps after the build 63 recording. They apply to missing save replies only. Build 63 adds a reader exercise in Tools. Use the six sample folders from `reader-exercise.zip`. It stops at setup. No provider call is needed. Preview changes for build 61 links to Two garden labels. That lesson shows the bundled Store, rejection of a modified file and the checked rehearsal result in a temporary Studio workspace. Earlier editions link to the build 61 guide. Keep the recordings private until publication is approved. Use the following checks with an existing Node installation that supports Fetch. Node is optional for the Python build. The request tests call the generated Worker modules in process. They use synthetic identities and have no network step.

```sh
/usr/bin/python3 -ISB site/build.py "$work/review" --media "$MEDIA"
/usr/bin/python3 -ISB site/tests/test_preview.py --requests --media "$MEDIA"
```

The build prints a SHA-256 value for each surface's `release.json`. Keep these values with the specific review. After review, supply the three accepted values independently as `SITE_ID`, `DOCS_ID` and `STORE_ID`. A hash identifies bytes. It cannot authorize a release.

```sh
/usr/bin/python3 -ISB site/staging/assemble.py site "$work/review" "$SITE_ID" "$work/site-worker" --media "$MEDIA"
/usr/bin/python3 -ISB site/staging/assemble.py docs "$work/review/docs" "$DOCS_ID" "$work/docs-worker" --media "$MEDIA"
/usr/bin/python3 -ISB site/staging/assemble.py store "$work/review/store" "$STORE_ID" "$work/store-worker" --draft
```

The packager compares the selected receipt, every file, the rebuilt content and the media pins. It rejects extra files, substitutions and existing output directories. Each result contains an inline Worker module, a proposed deployment definition and `preview-lock.json`. Record the printed lock hash separately. Keep the previous package, review and lock hash for each target. Store packages outside the source tree.

## Private staging

The [private preview workflow](staging/README.md) combines the site, docs and store under one isolated address per PR. The shared staging address has a separate deployment. Both delivery switches start off.

The individual packages above support a separately reviewed Worker per surface. The commands above do not provision or deploy anything. There is no public asset binding or direct storage URL. The [configuration template](staging/cloudflare.config.ts.in) uses [Cloudflare's typed Worker configuration](https://developers.cloudflare.com/cf/projects/cloudflare-config/). It declares no routes, domains, account settings or bindings and disables development and branch URLs.

Before an authorized staging deployment, verify these conditions independently for each target.

1. Use a dedicated preview Worker and a reviewer-only [Worker Access application](https://developers.cloudflare.com/changelog/post/2026-08-14-workers-access/). Exclude bypass policies. Protect all routes before any preview traffic. Keep production credentials, storage, bindings and audiences separate.
2. Set `CHANNEL` to `private-preview`. Set `PREVIEW_SURFACE` to `site`, `docs` or `store`. Set `PREVIEW_HOST` to the exact approved preview hostname on clauck.app and `PREVIEW_AUD` to that Worker's distinct Access audience. Do not commit account values. Route the docs and store paths to their respective Workers. Reserve the root for the site. Use a dedicated preview hostname with no shared production cookies.
3. Inspect the compiled definition and compressed size with the approved provider tooling. Disable shared caching for the entire preview. The handler also returns no-store headers for every response. It requires an authenticated identity from the platform and ignores identity claims in request headers.
4. Test with a real authorized reviewer, then repeat signed out, with expired access and with a different target's identity. Check the main origin, development and branch URLs, downloads, media ranges and any direct storage paths. Check production separately with the preview identity. Check the response after a previous authenticated visit. Deny access before activation if any request returns content to the wrong user.
5. Verify the release identifier and byte hashes against the reviewed receipt. If a check fails, remove the affected route from service or restore only its previously verified Worker version with the same restrictive policy. Compare all active identifiers and test access again. Keep the other target fixed. Never relax Access to recover a preview.

The tests rehearse all three rollbacks with synthetic earlier editions. They cannot establish provider policy, live cache behavior, production isolation or public readiness. The store, account dashboard and service require their own controls. The Mac app works separately from this preview.
