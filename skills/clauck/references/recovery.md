# Verify and recover

## Optional lesson

The example is **Title workshop**. Its child **Clean text** prepares a title. Two branches build a headline and count characters. Ask which result the person wants to review before proceeding.

From a verified installed skill directory use the offline checker. These commands start no Studio workspace, scheduler, provider or Cycle.

```sh
/usr/bin/python3 -ISB scripts/review.pyz --version
/usr/bin/python3 -ISB scripts/review.pyz assets/title.json
```

If you are using the guide directly from the matching checkout or extracted source bundle, run `/usr/bin/python3 -EsB studio/cycle_review.py examples/portable/title.json` at its root. Use `studio/build_id.py` for the source version. For an installed skill, compare the version with `references/build.json`. Look for a full digest, an empty effects list, zero model turns and the expanded child steps. Explain which check protects the title. If the user wants to learn about gates, suggest a human decision just before the output. Leave running it to a separate request.

## Interrupted or incompatible setup

- **No installation requested.** Answer from these files. No host changes are needed.
- **Name in use.** Preserve the existing location. A custom command, another guide version or the older marketplace may own it. Read this guide directly. Offer an unoccupied project when appropriate. A different scope needs permission.
- **Interrupted.** From the matching source, repeat `verify` with the same host and scope. If absent, inspect before retrying. A hidden `.clauck-setup-…` folder outside `skills` is incomplete. Do not load it or remove unknown files. Repeat setup never overwrites the destination.
- **Wrong build, missing content or rollback.** Keep the existing copy until the person chooses how to proceed. Compare the release, source and manifest. If a separate scheduler cache is present, leave that directory in place. Read the guide from source or use an authorized empty project scope. For a standalone directory without a cache and with explicit permission, move the whole verified skill to a new private backup outside discovery. Verify that the name is free before installing the intended release, or restore the original folder into an empty location. Never remove the scheduler cache or other skills.
- **Host does not list the skill.** Check the project, host and discovery scope. Keep the direct path usable. Record file verification and host discovery separately.
- **A Cycle is blocked.** Check the exact step, planned route, selected provider, grants and prior effects before a retry. Keep failed checks and uncertain results. Stay with the last verified draft while changing one dependency at a time. Never grant access, bypass a decision or resubmit a possible paid call during diagnosis.
