# Node reference

Studio format 1 uses typed nodes and directed wires. Scripts perform bounded local data transformations. They have no shell or host access.

## Ports and wiring

Every node requires `id`, `label`, `kind`, `x`, `y`, `out` and `config`. Output types are `text`, `object`, `boolean`, `number` and `array`.

IDs and port names match `[A-Za-z][A-Za-z0-9_-]{0,47}`. Avoid reserved names `constructor`, `prototype`, `toString` and `hasOwnProperty`. Incoming port names must be unique per destination. Wire types must match the source output.

```json
{"from":"ready","to":"gate","port":"yes","type":"boolean","when":"true"}
```

Use `always` for unconditional wires. Boolean wires also accept `true`, `false`, `only-true` and `only-false`. The review router example sends `true` to port `yes` and `false` to port `no`, then connects both branches to `collect`. At a join, true and false filter only the matching port. Remaining ports can still run the node. Use only-true or only-false to skip the entire destination when a required condition fails. If all inputs skip, the destination skips too. Avoid templates that require missing branch ports.

## Node kinds

| Kind | Configuration and ports |
|---|---|
| `input` | No incoming wires. Use `{}` for any type or `{"required":true}` for [nonblank text](#required-text-inputs) |
| `script` | `op` and string `arg`, optional `target` |
| `check` | `op` and string `arg`, optional `target`. Passes one unchanged value on success |
| `loop` | One text input and output, `op`, `arg`, `until`, `limit` |
| `human` | `prompt`, optional `target`, `form`, `expiresAfter` in seconds from 1 to 604800. Plain approval preserves one input. Forms return objects |
| `agent` | `prompt`, 1–50 distinct `fields`, optional `contract`. Returns an object |
| `review` | `target` and 1–50 distinct nonblank `criteria`. Connect the target object directly or use object ports `artifact` and `context` |
| `cycle` | `pin` identifying a packaged child with one input and one sink |
| `repeat` | `pin` and integer `limit`. Child must preserve its input type |

A `target` must identify an upstream agent. Review `artifact` comes directly from that agent. Distinct supporting `context` must derive solely from that artifact through unconditional wires and `script`, `agent`, `check` or `review` nodes.

Studio presents `loop` and `repeat` as one **Loop** choice. A text action uses `loop`. Repeating a pinned Cycle uses `repeat`. Saved graphs retain their original node kinds.

## Required text inputs

Supply every top-level input ID when you start a run. With `"config":{}`, a text input accepts an empty string or whitespace alone.

To require nonblank text, set `"config":{"required":true}` on an `input` node with `"out":"text"`. To allow blanks again, restore `{}`. Studio rejects `"required":false` and rejects the field on other input types.

Studio treats text as blank if Python’s `value.strip()` returns an empty string. The check preserves the original text, including spaces and line breaks.

A blank required input at the top level prevents the run from starting. A pinned child Cycle checks its input when that step runs. If the child receives blank text, its input step fails. A repeat with a limit of zero skips the child check.

Existing graphs need no migration. Adding this rule to a child Cycle changes its content pin. Each parent keeps its previous behavior until you update the packaged child and its pin. Older Studio versions that require empty input configurations reject graphs with this field, including graphs that package such a child.

## Script operations

Supply `"arg":""` for unused arguments.

| `op` | Inputs, argument and result |
|---|---|
| `identity` | Preserve one value |
| `trim`, `upper`, `lower` | Transform one text value |
| `equals`, `contains` | Compare text with `arg`, return boolean |
| `join` | Combine active text inputs in wire order using `arg` as separator |
| `template` | Substitute named ports in text such as `{headline} · Source length {length}`. Nontext values become JSON |
| `collect` | Return an object keyed by incoming ports |
| `field` | Select `arg` from one object. Declare the selected type |
| `count` | Return text, array or object length as number |
| `fixture` | Look up text in a JSON object mapping keys to objects |
| `program` | Evaluate a version 1 expression program |
| `dependencies` | Analyze a task list in the named object field |
| `bundle` | Package 1–510 ports as JSON. Names must differ ignoring case. `manifest` is reserved |
| `documents` | Package explicitly mapped values |

## Expressions

Paste this script configuration with text port `title` and text output.

```json
{"op":"program","arg":"{\"version\":1,\"steps\":[{\"let\":\"clean\",\"op\":\"trim\",\"args\":[\"title\"],\"type\":\"text\"},{\"let\":\"headline\",\"op\":\"upper\",\"args\":[\"clean\"],\"type\":\"text\"}],\"result\":\"headline\"}"}
```

Use 1–32 steps and 1–32 arguments per step. `literal` takes one typed value. Other arguments name ports or earlier bindings. Bindings cannot shadow existing names. Additional operations include `lower`, `field` (object and text key), `concat`, `add`, `equals`, `count`, `record` and `array`. `record` requires distinct argument names. The result binding must match `out`.

## Dependency tasks

Use `{"op":"dependencies","arg":"tasks"}` with object input and output.

```json
{"tasks":[{"id":"draft","owner":"writing","needs":[],"points":2,"requirements":["R1"],"tests":["T1"],"output":"Draft","done":"Reviewed","risk":"Missing detail","rollback":"Restore draft"}]}
```

Supply 1–128 tasks with exactly these fields. Points must be integers from `1`, `2`, `3`, `5`, `8`. References must be distinct within each list. Requirements and tests are mandatory. Unknown prerequisites and cycles fail. Analysis reports a critical path, schedule and hold simulation using one slot per normalized owner. It grants no permission and starts no work.

## Documents

Connect object port `draft` containing nonblank text `title` and a `details` value. Declare object output.

```json
{"op":"documents","arg":"{\"version\":1,\"documents\":{\"Title.md\":\"/draft/title\",\"Details.json\":\"/draft/details\"}}"}
```

Start each name with an ASCII letter or digit. Use up to 64 ASCII letters, digits, underscores or hyphens before the dot. Use 1–128 flat, case-insensitively distinct filenames ending in `.md`, `.txt` or `.json`. Reserve `START-HERE.md` and `manifest.json`. Text documents reject blank strings and NUL characters. Both packaging operations return `sha256`, `bytes` and `documents`.

## Checks and bounds

- `nonempty` accepts zero and false. Text checks `contains` and `equals` use `arg`. Object checks `schema` and `sources` take a JSON-encoded version 1 contract and an optional lowercase 64-digit hexadecimal inventory digest respectively.
- `loop` supports `trim`, `upper`, `lower` and `append`. It checks nonempty `until` as a substring before each transformation and fails if still absent at the limit. Empty `until` uses the full count.
- Loop and repeat limits allow 0–25. Expanded graphs allow 256 nodes and 256 iterations, eight graph levels and 512 edges per graph. Circular wires fail.
- Encoded graphs, combined computation inputs and individual computation outputs each have a 2,000,000-byte ceiling. Program intermediate results share that budget.
