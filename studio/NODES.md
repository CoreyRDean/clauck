# Node reference

Studio format 1 uses typed nodes and directed wires. Transform performs built-in data operations. Script runs code in a separate local process after explicit review.

## Ports and wiring

Every node requires `id`, `label`, `kind`, `x`, `y`, `out` and `config`. Halt has no output port. For all other nodes, output types are `text`, `object`, `boolean`, `number` and `array`.

IDs and port names match `[A-Za-z][A-Za-z0-9_-]{0,47}`. Avoid reserved names `constructor`, `prototype`, `toString` and `hasOwnProperty`. Incoming port names must be unique per destination. Wire types must match the source output.

```json
{"from":"ready","to":"gate","port":"yes","type":"boolean","when":"true"}
```

Use `always` for unconditional wires. Boolean wires also accept `true`, `false`, `only-true` and `only-false`. The review router example sends `true` to port `yes` and `false` to port `no`, then connects both branches to `collect`. At a join, true and false filter only the matching port. Remaining ports can still run the node. Use only-true or only-false to skip the entire destination when a required condition fails. If all inputs skip, the destination normally skips too. See the exception for a required result below. Avoid templates that require missing branch ports.

## Node kinds

| Kind | Configuration and ports |
|---|---|
| `input` | No incoming wires. Use `{}` for any type or `{"required":true}` for [nonblank text](#required-text-inputs) |
| `program` | Script. One or more incoming wires. See [Local scripts](#local-scripts). |
| `script` | Transform. `op` and string `arg`, optional `target` |
| `check` | `op` and string `arg`, optional `target`. Passes one unchanged value on success |
| `dynamic` | A single input, `goal`, `guidance`, `generator`, `maxSteps`, `maxIterations`, `allowInference`, `allowScripts` and `allowHalt`. [Review a generated plan](GUIDE.md#generate-a-cycle-from-an-input) before execution. |
| `halt` | One input. Terminal with `out: "none"`. Use `reason` (1–400 characters) and optional `mode` (`soft`, the default, or `hard`). A nested Halt can stop the whole run. |
| `loop` | One text input and output, `op`, `arg`, `until`, `limit` |
| `human` | `prompt`, optional `target`, `form`, `expiresAfter` in seconds from 1 to 604800. Plain approval preserves one input. Forms return objects |
| `agent` | `prompt`, 1–50 distinct `fields`, optional `contract`, `access` and `needs`. Returns an object |
| `review` | `target` and 1–50 distinct nonblank `criteria`. Connect the target object directly or use object ports `artifact` and `context` |
| `cycle` | `pin` identifying a packaged child with one input and one sink |
| `repeat` | `pin` and integer `limit`, optional `until`. Child must preserve its input type |

A `target` must identify an upstream agent. Review `artifact` comes directly from that agent. Distinct supporting `context` must derive solely from that artifact through unconditional wires and `script`, `agent`, `check` or `review` nodes.

Studio presents `loop` and `repeat` as one **Loop** choice. A text action uses `loop`. Repeating a pinned Cycle uses `repeat`. Saved graphs retain their original node kinds.

## Review checklists

A [local checklist](../examples/portable/checklist/cycle.json) uses `generator: "checklist"`. Give it one object with exactly two nonblank text fields, `draft` and `questions`. Separate questions with line breaks. Blank lines do not count. The result type is `text`. Set all three effect flags to `false` and iterations to zero. The local generator uses the input alone. It makes no model requests.

Reserve one step for each question and three for input, validation and output. The parent and all expansions must fit the existing 256-step limit. The planner first waits for local approval. The generated child checks the input and pauses once per question in order. Only the last approval lets the original draft through. Rejecting the plan stops that branch. Rejecting a question ends the run.

The generated Check uses `{"op":"questions","arg":"2"}` for two questions. Set `arg` to a positive decimal count. The Check forwards the object unchanged on success. A copy with two decision steps rejects one or three questions. Keep the Check and all matching decisions together. To change the count, run the planner again. The plan digest identifies the steps. A decision also depends on the exact input and occurrence. Matching step digests never transfer approval.

## Required text inputs

Supply every top-level input ID when you start a run. With `"config":{}`, a text input accepts an empty string or whitespace alone.

To require nonblank text, set `"config":{"required":true}` on an `input` node with `"out":"text"`. To allow blanks again, restore `{}`. Studio rejects `"required":false` and rejects the field on other input types.

Studio treats text as blank if Python’s `value.strip()` returns an empty string. The check preserves the original text, including spaces and line breaks.

A blank required input at the top level prevents the run from starting. A pinned child Cycle checks its input when that step runs. If the child receives blank text, its input step fails. A repeat with a limit of zero skips the child check.

Existing graphs need no migration. Adding this rule to a child Cycle changes its content pin. Each parent keeps its previous behavior until you update the packaged child and its pin. Older Studio versions that require empty input configurations reject graphs with this field, including graphs that package such a child.

### Reuse of approved text

Studio 0.1.67 can fill a plain text input with an approved result on this Mac. The selection belongs to the Run window. It identifies one saved result, its recorded decision, the destination Cycle digest, the input ID and a new run ID. Studio verifies the source again before it creates the run. A changed destination requires a new selection. Original-document collections have their own permission flow.

The receiving Cog gets an ordinary string. No graph field, approval, tool grant or persistent connection is added. The displayed SHA-256 covers the original UTF-8 bytes, including line endings. A formatted result with the same visible words does not inherit an earlier approval.

## Local scripts

The user-facing **Script** node has `kind: program`. Its six configuration keys are required. For a text result with the `body` port on stdin and `heading` as the first argument, use the following configuration.

```json
{"language":"bash","source":"printf '%s' \"$1\" && /bin/cat","stdin":"body","argv":["heading"],"timeout":60,"maxBytes":1000000}
```

Use `bash` or `python`. For `stdin`, choose a port, `@all` for a JSON object or `@none` for an empty stream. Each argument is one port name. Text passes as UTF-8. Other types use JSON. No shell evaluates a port value when Studio builds the argument list. Quote variables inside Bash. Use a positive whole timeout in seconds and 1 to 2,000,000 bytes for stdout. Return one value of the declared type. JSON output must parse as that type. A nonzero exit, invalid output or output overflow fails the step. The stderr limit is 65,536 bytes.

The working directory, `HOME` and `TMPDIR` refer to a fresh temporary directory for each attempt. The code still runs with the user's operating-system access. Use stdout and connected values for data that must survive the attempt.

Studio recognizes a narrow Python precondition. A module-level assignment such as `target = Path.home() / "Existing"` followed by a guard that raises when the folder is absent can yield `temporary_home`. The check uses the assembled plan, including expanded child steps. A mandatory occurrence blocks new starts. A conditional occurrence can be skipped and cannot execute if reached. Earlier records remain readable. See [recovery options](GUIDE.md#when-a-script-needs-a-folder-that-cannot-exist-yet).

The older `kind: script` with `op: program` remains a bounded Transform. It launches no process.

For a destination used only as a Script output folder, use a separate text Input such as `destination` and connect it to the Script’s `directory` argument. Studio can then distinguish the destination from requests to inspect original files. To use one folder for both purposes, also identify it in the request. Specify any required branch and exclusions. Review the selected sources and the Script separately.

## Agent resources

Studio 0.1.66 adds optional Agent `config.needs`. Omit it if the task has no declared needs. Use a nonempty object. Set each value to `required` or `optional`. For example, `{"needs":{"choose_searches":"required","working_files":"optional"}}` lets a researcher work without a folder. The operator must still approve a public topic and select the Agent.

- `list_sources`, `search_sources` and `read_source` describe distinct operations on selected originals.
- `working_files` uses the run folder. Choose at most one web mode. `search_web` accepts approved exact searches or an approved public topic. `choose_searches` requires the topic.
- `browser`, `images` and `commands` describe work that built-in Agent tools cannot perform. A separate Script or human step has its own scope. An instruction pin cannot satisfy an execution requirement.

The declaration travels with each definition and pin. It carries no device inventory, account, credential or run grant. A required gap on a known active route stops launch. Unknown routes get a check when they activate. Generated children cannot require local Agent tools. Older readers reject the new field.

The optional `access` object contains `instructions`, an ordered list of distinct local `{id,digest}` selections, and `tools`, a list of distinct names from `list_sources`, `search_sources` and `read_source`. Empty lists select none. Omitting `access` keeps the existing run defaults. Authorization is local to the Studio process and exact run. Graph data alone cannot grant file or tool access.

In Studio 0.1.52 or later, set `access.runTools` to `true` to let a manually configured Agent use run-approved working files and built-in web search alongside pinned guidance. Omit the field to retain the original behavior. Its only valid value is `true`. It requires at least one instruction and excludes `access.mcp`. The `tools` list still controls original files. An empty list allows no original file tools. A graph cannot grant access or prescribe a public search topic. Earlier Studio versions reject this field. Keep a compatible copy before editing a shared Cycle.

Optional `access.mcp` is a sorted list of `{server,registration,tools}` entries. Each `tools` list is sorted by name and contains exact `{name,digest}` pairs. The registration digest binds the local launch files or public endpoint to the reviewed settings. The graph omits program paths, arguments, URLs, server session IDs and credentials. Only the Studio window can prepare, review and connect the selected tools to an Agent. A run must use included usage. Each call and result has a separate operator decision.

## Transform operations

Supply `"arg":""` for unused arguments.

| `op` | Inputs, argument and result |
|---|---|
| `identity` | Preserve one value |
| `trim`, `upper`, `lower` | Transform one text value |
| `equals`, `not_equals`, `contains`, `not_contains` | Compare one text value with `arg`, return Boolean |
| `equals_input`, `not_equals_input` | Compare two values of the same type, return Boolean |
| `contains_input`, `not_contains_input` | Search the first text for the second, return Boolean |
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

For `field`, use a port ID from `collect` or a field ID from a declared object. Use `text` for a string and `number` for an integer. An open object can have keys that are known only at run time. A conditional wire may supply no value.

Use `validate` before starting new work. It also checks declared fields across approvals, grouped values, fixed forms and pinned child instances. The `pin` command can identify an earlier saved graph even if it needs correction. To fix that graph with `graph-edit`, submit the expected digest and all related changes together. Each new edit must leave a valid graph.

## Expressions

Paste this Transform configuration with text port `title` and text output.

```json
{"op":"program","arg":"{\"version\":1,\"steps\":[{\"let\":\"clean\",\"op\":\"trim\",\"args\":[\"title\"],\"type\":\"text\"},{\"let\":\"headline\",\"op\":\"upper\",\"args\":[\"clean\"],\"type\":\"text\"}],\"result\":\"headline\"}"}
```

Use 1–32 steps. An `array` step accepts 1–256 arguments. Other steps accept 1–32 arguments. `literal` takes one typed value. Other arguments name ports or earlier bindings. Bindings cannot shadow existing names. Additional operations include `lower`, `field` (object and text key), `concat`, `add`, `equals`, `count`, `record` and `array`. `record` requires distinct argument names. The result binding must match `out`.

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

### Match an approved reference

Build 71 adds `{"op":"coverage_v1","arg":"","target":"author"}`. Replace `author` with the ID of the Agent that writes the draft. Set the output type to `object`. Connect exactly two Always object inputs. Connect `approved` directly from a Person who approves an object without a form. Connect `draft` directly from the Agent. Connect the same approval directly to the Agent on one Always wire. In the Agent's output contract, choose **Start from a reference format**.

Both formats require a nonblank `revision` string. The optional `policy` is also a nonblank string. Include the same fields in the approval and the Agent contract. The Agent returns an additional `conflicts` list of strings. Resolve each conflict before returning an empty list.

- **Test plan** uses nonempty arrays of objects. Each requirement in `requirements` has `id` and `text`. Each test in `tests` has `id`, a nonempty `requirements` list of distinct approved requirement IDs, `expected` text and a `method` of `manual` or `automated`. Every requirement needs a test. An optional nonempty `evidence` array holds records with `id`, `test` (a test ID), the same `revision` and an `observation`. Each list uses unique IDs. The Check ignores row and link order. It compares the text exactly.
- **Marked document** uses a nonempty `terms` array of unique `id` and single-line `text` pairs in the approval. The Agent replaces that array with a `document` string. Each term must occur once on a line of its own, with no indentation. Use `[id]`, one space and the exact text. Other lines can carry context. Keep a leading `[` for term markers only.

The Check passes the draft through when the required values match. It cannot confirm that a test ran, verify claims in unmarked prose or approve the final result. Keep a separate decision for that work. Older builds cannot read this rule.

### Other checks

- Build 59 adds **Match a text receipt**. Use `{"op":"text_receipt","arg":"Notes.txt"}` with text output. Connect exactly two Always wires from different steps, one with the original text and one with a receipt object. The port names and wire order are immaterial.
- The receipt needs an exact `name` without a path, boolean `bytesMatch` set to true, integer `bytes` equal to the UTF-8 byte count, lowercase hexadecimal `sha256` for those bytes and `readback` equal to the exact text. Case, line endings and Unicode sequences matter. A match passes the original text through, including an empty string. A missing value on an active route fails the Check.
- This operation compares two submitted values. A fabricated but consistent receipt can pass. Verify provenance, actual delivery and program behavior separately. Older builds cannot open a graph that uses this operation.

- Build 49 adds a Check with `{"op":"result","arg":""}`. Use one `always` wire. The output type must match the input. The Check fails on a skipped source, blank text, an empty array or an empty object. It forwards any other value unchanged, including false and zero.
- A child Cycle that never starts owes no result. Inside a child with multiple inputs, any active input activates this rule. To require an output even if the whole child is skipped, put the Check after the child in the parent.
- The Check tests the outer value only. Test specific fields and files separately. A failed Check blocks its dependents. An independent step can still run. A schedule that waits for successful completion cannot advance on that failure.

- `empty` accepts only an empty string, array or object. `nonempty` accepts all other typed values, including spaces, zero and false.
- Check supports the eight comparison operations in the Transform table. On success, a Check forwards its first input unchanged. A false result fails the Check. A Transform returns a Boolean for routing.
- Text comparisons preserve case and whitespace. Both `contains` and `not_contains` need a nonblank `arg`. Equality allows an empty string.
- Each `_input` comparison requires `"arg":""` and two different outputs in incoming wire order. The first wire supplies the subject. The second supplies the comparison value. If only one input is active, the comparison fails. Normal skip rules still apply. For either containment rule, the second input must be nonblank text.
- Connected equality uses Studio’s canonical JSON encoding. Object key order does not matter. Array order matters. The encoded numbers `1` and `1.0` differ.
- Object checks `schema` and `sources` take a JSON-encoded version 1 contract and an optional lowercase 64-digit hexadecimal inventory digest respectively.
- `loop` supports `trim`, `upper`, `lower` and `append`. It checks nonempty `until` as a substring before each transformation and fails if still absent at the limit. Empty `until` uses the full count.
- For `repeat`, omit `until` for a fixed count. An optional rule matches the result after each pass and requires at least one pass. Examples include `{"op":"contains","value":"done"}` for text, `{"op":"equals","value":true}` for Boolean, `{"op":"atLeast","value":10}` for a number and `{"op":"field","field":"status","value":"ready"}` for an object. A field can also match a Boolean. Missing fields fail to match. A list uses a fixed count.
- Loop and repeat counts allow 0–256 within the shared limits. Each repeat pass adds the child’s expanded steps and consumes one iteration plus the child’s iterations. Each text pass consumes one iteration and adds no steps. Expanded graphs allow 256 nodes and 256 iterations, eight graph levels and 512 edges per graph. Circular wires fail.
- Encoded graphs, combined computation inputs and individual computation outputs each have a 2,000,000-byte ceiling. Program intermediate results share that budget.
