"""Command-line client for the local Studio bridge."""
import argparse
import json
from pathlib import Path
import signal
import sys
import threading

import cli_human
import graph


# Match Studio's HTTP request limit. Keep one request in memory at a time.
LIMIT = 4_100_000
HELP = """Start with a Cycle file
  clauck studio validate --summary --graph cycle.json
  Check the input names, types and required permissions before you run it.
  clauck studio run --summary --graph cycle.json --input inputs.json
  This offline summary hides output values. Omit --summary to read them.

Commands
  commands             List the operations available in this Studio.
  describe OP          Show the arguments and effect of an operation.
  OP                   Call an operation with a JSON object. Default is {}.
  session              Exchange one JSON request and response per line.
  mcp                  Serve Studio tools on standard input and output.
  rehearse             Try a Cycle or one step without saving a run.
  run                  Run an offline Cycle and wait for its result.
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

For ask, supply {"graph": ..., "intent": "..."} or use --graph with
plain text input. Review the preview before you send. Sending uses your
configured Codex account once and returns a proposal. The original Cycle
stays unchanged. Studio leaves the receipt and node sharing options off.

Use handoff-submit to suggest a choice for one pending decision. Supply
id, node and token from the same inbox item, a command and a note.
A person must still review the decision. Open the receipt with handoff-open.

For session, send {"id":1,"name":"provider","arguments":{}} on one line.
Read {"id":1,"result":...} or {"id":1,"error":"..."} before the next request.
Use one session for a preview and the operation that consumes its ticket.
Keep request data in files or standard input. Results can contain private data.
"""


REPAIRS = {
    'options': 'Use clauck studio --help to check the command and its options.',
    'file_access': 'Check the local paths, access permissions and available space.',
    'invalid_utf8': 'Save the input as UTF-8.',
    'invalid_json': 'Supply one UTF-8 JSON object with unique keys and finite numbers. Check the nesting depth.',
    'request_too_large': 'Reduce the request to 4,100,000 bytes or less.',
    'rehearsal_rejected': 'Check the graph, input IDs, sample types and target. Use clauck studio describe rehearse.',
    'offline_rejected': 'Check the Cycle, input node IDs, input types, limits and journal directory.',
    'request_rejected': 'Use clauck studio commands to check the operation. Check for effects before you retry.',
}


class RequestError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse can include sensitive argument values in diagnostics.
        raise ValueError('Check the command options. Use clauck studio --help.')


class FileOrTarget(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            namespace.repeated = True
        setattr(namespace, self.dest, values)


def home_path(value):
    if not value:
        raise ValueError('Supply a workspace directory.')
    return Path(value)


def parser():
    p = Parser(prog='clauck studio', description='Inspect and operate local Studio Cycles.',
               allow_abbrev=False, epilog=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('command', nargs='?', metavar='COMMAND')
    p.add_argument('operation', nargs='?', metavar='OP')
    p.add_argument('--home', type=home_path, metavar='DIR', help='Use this Studio workspace.')
    p.add_argument('--json', action='store_true', help='Write compact JSON for scripts.')
    p.add_argument('--json-errors', action='store_true',
                   help='Use --json and include code, repair and exitCode in invocation errors.')
    p.add_argument('--next', action='store_true',
                   help='Wrap one operation in JSON with result and optional read-only nextSteps.')
    p.add_argument('--summary', action='store_true',
                   help='Show a short report for validate, rehearse, run-to-plan, run, describe, provider, '
                        'handoff-submit, handoff-list or handoff-open.')
    p.add_argument('--stable', action='store_true',
                   help='Sort run report keys and omit the unique run ID for comparisons.')
    p.add_argument('--input', '-i', action=FileOrTarget, metavar='FILE', help='Read FILE or - for standard input.')
    p.add_argument('--graph', action=FileOrTarget, type=Path, metavar='FILE', help='Supply a Cycle from a JSON file.')
    p.add_argument('--target', action=FileOrTarget, metavar='ID',
                   help='Choose a step with --graph for rehearse or run-to-plan.')
    p.add_argument('--max-nodes', type=int, metavar='N',
                   help='Limit expanded nodes for run (1 to 256, default 256).')
    p.add_argument('--call-limit', type=int, metavar='0',
                   help='Model attempt limit for offline run (always zero).')
    p.add_argument('--send-codex', action='store_true', help='Send this ask to Codex once.')
    p.add_argument('--allow-credits', action='store_true',
                   help='Permit credit use for this ask on a credit-enabled account.')
    return p


def check_options(args):
    if args.target is not None and (args.command not in ('rehearse', 'run-to-plan')
                                    or args.graph is None or not args.target.strip()):
        raise ValueError('Use --target ID with rehearse or run-to-plan and --graph FILE.')
    if args.command == 'run-to-plan' and (getattr(args, 'repeated', False) or
            (args.graph is not None and (args.input is not None or args.graph == Path('-') or args.target is None))):
        raise ValueError('Use run-to-plan --graph cycle.json --target ID or supply one request via --input.')
    if args.command == 'rehearse':
        if getattr(args, 'repeated', False):
            raise ValueError('Supply each rehearsal option only once.')
        if args.graph is not None and (args.graph == Path('-') or args.input is None):
            raise ValueError('Use rehearse --graph cycle.json --input inputs.json or --input - for a pipe.')
    if args.next and args.command in ('commands', 'describe', 'session', 'mcp', 'run', 'ask'):
        raise ValueError('Use --next with one operation from clauck studio commands.')
    if args.summary and (args.json or args.stable or
                         args.command not in cli_human.COMMANDS):
        raise ValueError('Check --summary in --help. Omit --json and --stable for a summary.')
    if args.stable and args.command != 'run':
        raise ValueError('Use --stable only with run.')
    if args.command != 'run' and (args.max_nodes is not None or args.call_limit is not None):
        raise ValueError('Use --max-nodes and --call-limit only with run.')
    if (args.command == 'describe') != bool(args.operation):
        raise ValueError('Only describe takes an operation name. Use clauck studio describe OP.')
    if args.send_codex and args.command != 'ask' or args.allow_credits and not args.send_codex:
        raise ValueError('Use these options only with ask --send-codex.')
    if args.command in ('describe', 'commands', 'session', 'mcp') and (
            args.input is not None or args.graph is not None):
        raise ValueError('Remove --input and --graph for this command.')


def stdin():
    return getattr(sys.stdin, 'buffer', sys.stdin)


def read_input(path):
    if path is None and sys.stdin.isatty():
        return None
    if path is None or path == '-':
        raw = stdin().read(LIMIT + 1)
    else:
        with open(path, 'rb') as source:
            raw = source.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise RequestError('request_too_large', 'The request exceeds 4,100,000 bytes.')
    try:
        return raw.decode('utf-8') if isinstance(raw, bytes) else raw
    except UnicodeError:
        raise RequestError('invalid_utf8', 'Use UTF-8 for input files and standard input.') from None


def object_input(text):
    try:
        value = graph.loads(text)
    except json.JSONDecodeError as error:
        message = f'Invalid JSON at line {error.lineno}, column {error.colno}.'
        raise RequestError('invalid_json', message) from None
    except (ValueError, RecursionError) as error:
        raise RequestError('invalid_json', diagnostic(error)) from None
    if type(value) is not dict:
        raise RequestError('invalid_json', 'Supply one JSON object.')
    return value


def arguments(args):
    direct = args.command == 'run-to-plan' and args.graph is not None
    raw = None if direct else read_input(args.input)
    if direct:
        data = dict(target=args.target)
    elif args.command == 'ask' and args.graph is not None:
        data = {'intent': raw}
    elif args.input is None and not raw:
        data = {}
    else:
        data = object_input(raw)
    if args.graph is not None:
        if args.command == 'rehearse':
            # All input IDs, including graph, target and samples, are ordinary keys.
            data = dict(inputs=data)
            if args.target is not None:
                data['target'] = args.target
        if 'graph' in data:
            raise ValueError('Supply the graph only once.')
        data['graph'] = object_input(read_input(args.graph))
    if len(graph.encode(data)) > LIMIT:
        raise RequestError('request_too_large', 'The request exceeds 4,100,000 bytes.')
    return data


def ask(session, data, args):
    if (data.keys() != {'graph', 'intent'} or type(data['graph']) is not dict or
            type(data['intent']) is not str or not data['intent'].strip()):
        raise ValueError('Supply a graph and a nonempty intent. See clauck studio --help.')
    request = dict(data, mode='codex', keep=False, share=False)
    check = session.call('build-check', request)
    if 'problem' in check:
        raise ValueError(check['problem'])
    if args.send_codex:
        provider = session.call('provider', {})
        if provider.get('configured') is not True or provider.get('reason'):
            raise ValueError('Choose a Codex account first. See clauck studio describe select-provider.')
        if provider.get('credits') is not args.allow_credits:
            raise ValueError('Check clauck studio provider. Use --allow-credits only when credits are enabled.')
        status = session.call('status', {})
        if status.get('available') is not True:
            raise ValueError('Codex is unavailable. Check clauck studio status.')
        if status.get('creditsAllowed') is not args.allow_credits:
            raise ValueError('Cannot verify the credit setting. Check clauck studio status.')
    view = session.call('build-preview', request)
    if not args.send_codex:
        # The ticket expires when this invocation closes its session.
        return {k: v for k, v in view.items() if k != 'ticket'}
    if not view.get('ticket') or not view.get('material'):
        raise ValueError('Studio could not verify the preview. Review the request again.')
    return session.call('build', dict(request, confirmed=True, ticket=view['ticket'],
                                      material=view['material']))


def emit(value, compact=True, file=None, *, sort_keys=False):
    print(json.dumps(value, allow_nan=False, sort_keys=sort_keys, indent=None if compact else 2,
                     separators=(',', ':') if compact else None), file=file, flush=True)


def display(args, result, *, cycle=None):
    if args.summary:
        print(cli_human.render(args.command, result, cycle=cycle), flush=True)
    else:
        emit(result, args.json, sort_keys=args.stable)


def diagnostic(error):
    if isinstance(error, OSError):
        return 'Cannot access a local file. Check the path, permissions and available space.'
    if isinstance(error, (UnicodeError, RecursionError)):
        return 'Use UTF-8 and check the nesting depth of your JSON.'
    return str(error)


def exchange(session):
    stream = stdin()
    failed = False
    while True:
        line = stream.readline(LIMIT + 2)
        if not line:
            return int(failed)
        if len(line.rstrip(b'\n' if isinstance(line, bytes) else '\n')) > LIMIT:
            # Do not interpret the tail of an oversized frame as another command.
            emit({'error': 'Request too large. Session closed.'})
            return 1
        reply = {}
        try:
            request = object_input(line.decode('utf-8') if isinstance(line, bytes) else line)
            if 'id' in request:
                if type(request['id']) not in (str, int):
                    raise ValueError('Use a string or integer id.')
                reply['id'] = request['id']
            if (request.keys() - {'id', 'name', 'arguments'} or type(request.get('name')) is not str
                    or type(request.get('arguments', {})) is not dict):
                raise ValueError('Supply name, optional arguments object and optional id.')
            reply['result'] = session.call(request['name'], request.get('arguments', {}))
        except (ValueError, RecursionError, OSError) as error:
            reply['error'] = diagnostic(error)
            failed = True
        emit(reply)


def dispatch(session, args):
    if args.command == 'session':
        return exchange(session)
    if args.command == 'commands':
        entries = session.capabilities()
        if args.json:
            emit(entries)
        else:
            for item in sorted(entries, key=lambda row: row['name']):
                print(f"{item['name']:<24} {item['mode']:<12} {item['title']}")
            print('\nUse clauck studio describe OP to see the input schema.')
        return 0
    if args.command == 'describe':
        for item in session.capabilities():
            if item['name'] == args.operation:
                display(args, item)
                return 0
        raise ValueError('Unknown operation. Use clauck studio commands.')
    if args.next:
        from suggestions import next_steps
    data = arguments(args)
    result = ask(session, data, args) if args.command == 'ask' else session.call(args.command, data)
    if args.next:
        # Return the original result even if optional guidance fails after a write.
        try:
            reads = {item['name'] for item in session.capabilities() if item['mode'] == 'read'}
            steps = [step for step in next_steps(args.command, result, actor='cli')
                     if step['operation'] in reads]
        except Exception:
            steps = []
        result = dict(result=result, nextSteps=steps)
    display(args, result, cycle=data.get('graph'))
    return 0


def offline(args, home):
    import portable
    if args.graph is None or args.input is None:
        raise RequestError('options', 'Use run --graph cycle.json --input inputs.json or --input - for a pipe.')
    code, report = portable.run(
        object_input(read_input(args.graph)), object_input(read_input(args.input)),
        home=home, max_nodes=256 if args.max_nodes is None else args.max_nodes,
        call_limit=0 if args.call_limit is None else args.call_limit)
    if args.stable:
        del report['id']
        report['issues'].sort(key=lambda issue: issue['node'])
    display(args, report)
    return code


def terminate(signum, frame):
    raise SystemExit(128 + signum)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    # Parse errors occur before argparse returns a namespace.
    flags = argv[:argv.index('--')] if '--' in argv else argv
    phase = 'options'
    try:
        p = parser()
        args = p.parse_args(argv)
        if not argv:
            p.print_help()
            return 0
        if not args.command:
            raise ValueError('Choose a command. Use clauck studio --help.')
        args.json = args.json or args.json_errors or args.next
        check_options(args)
        try:
            home = args.home.expanduser() if args.home is not None else None
        except RuntimeError:
            raise ValueError('Cannot resolve the workspace directory. Use an absolute path.') from None
        phase = 'offline_rejected' if args.command == 'run' else 'request_rejected'
        if args.command == 'rehearse':
            phase = 'rehearsal_rejected'
        if args.command == 'run':
            if threading.current_thread() is not threading.main_thread():
                return offline(args, home)
            # Unwind the engine and temporary workspace on shell cancellation.
            previous = signal.signal(signal.SIGTERM, terminate)
            try:
                return offline(args, home)
            finally:
                signal.signal(signal.SIGTERM, previous)
        if args.command == 'mcp':
            import mcp
            return mcp.serve(home=home) or 0
        import bridge
        if args.send_codex:
            session = bridge.Session(home=home, actor='cli', ask_credits=args.allow_credits)
        else:
            session = bridge.Session(home=home, actor='cli')
        try:
            return dispatch(session, args)
        finally:
            session.close()
    except BrokenPipeError:
        # Avoid a second flush at shutdown that replaces the exit code with 120.
        try:
            sys.stdout.close()
        except BrokenPipeError:
            pass
        return 1
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RecursionError) as error:
        message = diagnostic(error)
        if phase == 'rehearsal_rejected' and not isinstance(error, (OSError, RequestError)):
            # Graph validators can quote untrusted identifiers in rejection messages.
            if args.summary:
                message = REPAIRS[phase]
            elif not args.json:
                message = json.dumps(message, ensure_ascii=True)[1:-1]
        if '--json-errors' in flags:
            code = 'file_access' if isinstance(error, OSError) else phase
            if isinstance(error, RequestError):
                code = error.code
            emit(dict(error=message, code=code, repair=REPAIRS[code], exitCode=1), file=sys.stderr)
        elif '--json' in flags:
            emit({'error': message}, file=sys.stderr)
        else:
            print('Studio error —', message, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
