# Start with the guide

1. Identify the host, the requested scope and a reviewed Studio checkout or extracted Studio source bundle. Use Python 3.9 or later on macOS or Linux. If Python is elsewhere, use its full path with the same flags. Do not infer a personal installation from a project request. If the host cannot load local skills, use this guide in place. Leave settings and jobs alone.
2. From the source root, inspect the requested destination. These examples use Codex in one project. Replace the project path with the physical, absolute path the user selected. Use `--host claude` for Claude Code. Replace `--project PATH` with `--user` only for a personal installation.

```sh
/usr/bin/python3 -ISB tools/setup_skill.py inspect --host codex --project "/absolute/project"
```

3. If the user asked for setup and the result is `available`, install. If `verified`, reuse it. On any conflict or interrupted operation follow [recovery](recovery.md). Do not run the scheduler installer or plugin hooks.

```sh
/usr/bin/python3 -ISB tools/setup_skill.py install --host codex --project "/absolute/project"
/usr/bin/python3 -ISB tools/setup_skill.py verify --host codex --project "/absolute/project"
```

4. Read the returned `file` and its adjacent `references/build.json`. Check the release and open this setup reference from the installed directory. Verify that the selected host can find the guide in the intended project. In [Codex](https://developers.openai.com/codex/skills/) select it under `/skills` or type `$clauck`. In [Claude Code](https://code.claude.com/docs/en/skills) use `/clauck`. Ask for the offline example's name and the build number. Check both against the installed files. Reload discovery if needed. Do not restart an active session or claim discovery based on file verification alone.
5. Before any requested product setup, check [the offline example](recovery.md) and [choose an interface](interfaces.md). Report which checks actually passed. If installation or discovery is blocked, identify the host, outstanding step and the usable in-place alternative. Keep the user's edits and existing installation.

## Who owns the name

The standalone guide lives under `.agents/skills/clauck` in Codex or `.claude/skills/clauck` in Claude Code, relative to the selected project or home. Project files can enter version control. Keep them local unless the owner requests sharing. The earlier Claude plugin uses `/clauck:clauck`. Keep its settings, marketplace, CLI and hooks. A pre-existing scheduler cache at the personal path can coexist with a project install. Prefer project scope if the user also uses the scheduler. Older scheduler installers can remove a personal Claude skill. A `separateCache` result means a marketplace exists outside the guide's verification. An `otherScope` warning means that another copy or command may control discovery. Check the path in the host before using it. Never replace an existing custom command or skill. A pinned skill inside a Cog is a separate Studio resource.
