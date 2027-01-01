"""Help for the full Studio CLI. The one-shot runner carries only its own guide."""

HELP = """Start with a Cycle file
  clauck studio validate --summary --graph cycle.json
  Check the input names, types and required permissions before you run it.
  clauck studio run --summary --graph cycle.json --input inputs.json
  This offline summary hides output values. Omit --summary to read them.

Commands
  commands             List the operations available in this Studio.
  transfer-list        Show imported Cycles and their inactive schedule details.
  import-records JOB   Show dated file receipts. Open the originals in Library → Imports.
  describe OP          Show the arguments and effect of an operation.
  OP                   Call an operation with a JSON object. Default is {}.
  session              Exchange one JSON request and response per line.
  mcp                  Serve Studio tools on standard input and output.
  rehearse             Try a Cycle or one step without saving a run.
  run                  Run an offline Cycle and wait for its result.
  plan-list            List saved local plan IDs in --home DIR.
  plan-copy ID         Write a fresh planner as JSON for a new brief. No old values or decisions.
  plan-show ID         Inspect a saved plan, decisions and results offline.
  plan-review ID       Decide one waiting step at the terminal. Use --target ID to select it.
  plan-resume ID       Continue local work after interruption. Decisions stay pending.
  ask                  Preview a Codex proposal request locally.

Examples
  clauck studio provider
  clauck studio describe start
  clauck studio inbox --next
  clauck studio describe handoff-submit --summary
  clauck studio handoff-submit --input suggestion.json --summary
  clauck studio validate --graph cycle.json
  clauck studio rehearse --summary --graph cycle.json --input inputs.json
  clauck studio rehearse --graph cycle.json --input - --target title
  clauck studio run-to-plan --graph cycle.json --target title --summary
  clauck studio run --graph cycle.json --input inputs.json
  clauck studio --json graph-edit --input edit.json
  clauck studio ask --graph cycle.json < request.txt
  clauck studio ask --task-only scout --graph cycle.json < request.txt
  clauck studio ask --send-codex --graph cycle.json < request.txt

For rehearse with --graph, pass typed values keyed by input ID with --input.
Use {} for no inputs. --target includes the selected step and its prerequisites.
Without --graph, supply a full request via --input or stdin. See describe rehearse.
For example, {"graph": ..., "inputs": {}, "samples": {"draft": "example"}}.
Rehearsal never calls a model, opens a workspace or grants approval. A valid
report exits with 0 even if a step failed. Check status and simulated.
Use --summary to hide values. Full reports can include private inputs.

For run, supply a graph file and a JSON object keyed by input node ID.
Use --input - for a pipe. Use --home to retain journals, including inputs.
Default runs use a temporary folder. Exit codes are 0 for completion,
1 for invalid requests or storage errors, 2 for holds and 3 for failures.
An interrupted run exits with 130 for SIGINT or 143 for SIGTERM.

For a Dynamic Cycle with local folder plans or checklists, add --review-plans and --home DIR
to run. Studio stores private inputs and plans under DIR/plan-runs. No model,
external scripts or network access. A person reviews each generated plan
and any separate approval in a foreground terminal. Use plan-show ID with
the same --home DIR before deciding. Use --summary to hide private values.

For ask, supply {"graph": ..., "intent": "..."} or use --graph with
plain text input. Review the preview before you send. Sending uses your
configured Codex account once and returns a proposal. The original Cycle
stays unchanged. Studio leaves receipts and general settings sharing off.
With --task-only ID, the preview includes the selected Agent's full
instructions, label, input ports and conditions, fields and access summary.
Keep the same option and files if you choose to send.

Use handoff-submit to suggest a choice for one pending decision. Supply
id, node and token from the same inbox item, a command and a note.
A person must still review the decision. Open the receipt with handoff-open.

For session, send {"id":1,"name":"provider","arguments":{}} on one line.
Read {"id":1,"result":...} or {"id":1,"error":"..."} before the next request.
Use one session for a preview and the operation that consumes its ticket.
Keep request data in files or standard input. Results can contain private data.
"""
