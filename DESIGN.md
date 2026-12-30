# Clauck Studio design system

Studio helps a person build a Cycle, follow one run and decide what happens next. Use this standard for human and agent contributions to the window, generated views, CLI and MCP. The [Studio intent](INTENT.md#studio-amendment) defines the authority boundaries.

## Start with the next decision

Before drawing a screen, name the person’s task, the evidence they need and the safest useful next action. Within a minute, a new user should be able to point to the current state, explain what changed and predict the result of that action.

| Where | Show first | Reveal on request |
| --- | --- | --- |
| Empty canvas | An editable example and a way to add the first step | Other starting points and import formats |
| [Step card](studio/web/cards.js) | Kind, title, output type and written status | Inputs, exact values and attempt history |
| [Snapshot picker](studio/web/library.js) | Version, time and a short comparison with an identified save | Full snapshot ID and ports |
| [Decision inbox](studio/web/inbox.js) | The question, current candidate, affected work and possible model calls | Source evidence, prior versions and clearly marked agent advice |

Give each task one primary action. Keep a safe exit visible. Suggest the next valid action after every change, including failure. If Studio blocks an action, put the reason and remedy beside it. Keep consequences, costs and missing permissions visible before confirmation.

## Use the shared materials

[Theme tokens](studio/web/themes.css) and the [appearance controller](studio/web/themes.js) own the palette. Default to **Dark · Orange**, a warm Gruvbox palette. Honor saved choices, System mode, increased contrast and reduced motion. Appearance belongs to the workspace. Keep it out of shared Cycles and prompts.

| Purpose | Tokens | Default dark values |
| --- | --- | --- |
| Canvas, panel, inset | `--canvas`, `--surface`, `--subtle` | `#1e1d1b`, `#282624`, `#34312d` |
| Reading, supporting text | `--text`, `--muted` | `#f4ebd7`, `#c6bba5` |
| Action, selection, text on action | `--blue` (active accent), `--wash`, `--on-accent` | Orange `#ff994f`, 14% tint, `#24190e` |
| Success, attention, failure | `--ok`, `--warning`, `--error` and matching `-bg` tokens | `#b6ce94`, `#f4d37d`, `#ffa392` |

Use `--line` for decoration, `--edge` for control boundaries and `--wire` for connections. Keep state colors stable when the accent changes. Pair color with text or shape. Require 4.5 to 1 contrast for text and 3 to 1 for essential boundaries, focus and wires against adjacent colors. Check hover, pressed and selected states.

For new controls, use the system font, 13 px body text, 12 px supporting labels, 16 px step titles and 18 px section headings. Use monospace for literal values. Prefer 4, 8, 12 and 16 px gaps. Start with 32 px buttons, 28 px compact controls and 40 px prominent actions. Keep interactive targets at least 24 × 24 CSS pixels. Preserve [card bounds and port centers](studio/web/cards.css). Allow long text to wrap and provide the full title in details.

## Show progress truthfully

Use 130–155 ms feedback for presses and hover. Let a confirmed connection trace once for 600 ms only when the receiving step used that output version. A verified completion may emit five small particles once at the last completed step. Keep the effect under 600 ms. Never celebrate an unverified result, a redraw or a pending decision.

Decorations must ignore pointer events and assistive technology. Preserve focus, hit areas and readable status. Remove motion when the user or system requests it. In forced colors, retain visible selection and focus without particles.

## Keep the person in control

- **Window.** Give controls accessible names. Support keyboard access to every context action. Keep Tab inside dialogs, restore focus on close and protect unsaved edits. Check native menu shortcuts in the focused editor and in dialogs.
- **Generated views.** Use [validated blocks](studio/gates.py) for fields, notes, sources, pairs, tables and metrics. Treat returned text as data. Studio owns validation, drafts, preview and submission. A suggestion cannot approve work.
- **Actions.** Use a verb and object. Explain that **Step once** starts real work. Show the exact scope and sharing before sending. Recheck the same version on confirmation. If it changed, preserve the draft and ask for another review.
- **Errors.** State what happened, what remains uncertain and how to recover. For example, “Studio lost the reply. Check run history before retrying. Another attempt could cost more.”
- **CLI and MCP.** Preserve script output and exit codes. Offer concise summaries and actionable errors. List only permitted tools. Keep suggested reads optional. Use the [surface matrix](studio/test_surface_matrix.py) to check which actions require a person.

## Review the changed path

Run the relevant checks from the repository root.

```sh
(cd studio && python3 -B -m unittest test_design_system test_theme_contrast test_surface_matrix)
node studio/test_design_defaults.cjs
node studio/test_library_keys.cjs
node studio/test_inbox_focus.cjs
```

Verify the real changed flow separately. Record the build, viewport, input method, expected result and observed result.

1. Try a blank state, a successful action, a stale or failed action and recovery. Verify the stored result and the absence of duplicate effects.
2. Check the Mac window at 830 × 560 points and a larger size. Check the web layout at 640 and 660 CSS pixels and 200% zoom. Keep focused controls and the footer reachable.
3. Repeat with keyboard only, a screen reader, light and dark themes, another accent, increased contrast and reduced motion. Check a long name and a private value. Keep private data out of evidence.
4. Block approval for a lost draft, hidden consequence, inaccessible action, incorrect status or failed check. Record any untested behavior and the verification still needed.
