"""Command-line client for the local Studio bridge."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import signal
import sys
import threading

import cli_human
import graph


# Match Studio's HTTP request limit. Keep one request in memory at a time.
LIMIT = 4_100_000
RUNNER_HELP = """Commands
  validate      Check the graph and show its effects. No steps run.
  pin           Compute the graph digest and plan.
  run-to-plan   Inspect the path to --target without starting a run.
  rehearse      Try one step or the whole graph with optional sample replies.
  run           Execute offline in memory. A human decision stops the run.

Examples
  clauck-run validate --graph cycle.json --summary
  clauck-run run --graph cycle.json --input inputs.json --stable --json

Run exits 0 for success, 1 for an invalid request, 2 for a hold, 3 for failure.
There is no journal, network adapter, scheduler, or permission to call a model.
Use the full CLI with --home for durable work on macOS or Linux.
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
        raise ValueError(f'Check the command options. Use {self.prog} --help.')


class FileOrTarget(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            namespace.repeated = True
        setattr(namespace, self.dest, values)


def home_path(value):
    if not value:
        raise ValueError('Supply a workspace directory.')
    return Path(value)


def parser(*, runner=False):
    if not runner:
        from cli_help import HELP
    p = Parser(prog='clauck-run' if runner else 'clauck studio',
               description='Run a Cycle offline.' if runner else 'Inspect and operate local Studio Cycles.',
               allow_abbrev=False, epilog=RUNNER_HELP if runner else HELP,
               formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('command', nargs='?', metavar='COMMAND')
    p.add_argument('--json', action='store_true', help='Write compact JSON for scripts.')
    p.add_argument('--json-errors', action='store_true',
                   help='Use --json and include code, repair and exitCode in invocation errors.')
    if runner:
        p.set_defaults(operation=None, home=None, next=False, send_codex=False, allow_credits=False, review_plans=False)
        p.add_argument('--summary', action='store_true',
                       help='Show a short report for validate, rehearse, run-to-plan or run.')
    else:
        p.add_argument('operation', nargs='?', metavar='OP')
        p.add_argument('--home', action=FileOrTarget, type=home_path, metavar='DIR', help='Use this Studio workspace.')
        p.add_argument('--next', action='store_true',
                       help='Wrap one operation in JSON with result and optional read-only nextSteps.')
        p.add_argument('--summary', action='store_true',
                       help='Show a short report for graph-list, schedule-list, transfer-list, validate, rehearse, '
                            'run-to-plan, run, describe, provider, handoff-submit, handoff-list or handoff-open.')
    p.add_argument('--stable', action='store_true',
                   help='Sort run report keys and omit the unique run ID for comparisons.')
    p.add_argument('--input', '-i', action=FileOrTarget, metavar='FILE', help='Read FILE or - for standard input.')
    p.add_argument('--graph', action=FileOrTarget, type=Path, metavar='FILE', help='Supply a Cycle from a JSON file.')
    p.add_argument('--target', action=FileOrTarget, metavar='ID',
                   help='Choose a step for rehearse or run-to-plan.' if runner else
                        'Choose a step for rehearse, run-to-plan or plan-review.')
    p.add_argument('--max-nodes', action=FileOrTarget, type=int, metavar='N',
                   help='Limit expanded nodes for run (1 to 256, default 256).')
    p.add_argument('--call-limit', action=FileOrTarget, type=int, metavar='0',
                   help='Model attempt limit for offline run (always zero).')
    if not runner:
        p.add_argument('--review-plans', action='store_true',
                       help='Run local folder plans or review checklists with separate decisions. Requires run and --home DIR.')
        p.add_argument('--task-only', action=FileOrTarget, metavar='ID',
                       help='With ask, include and revise only this Agent’s instructions.')
        p.add_argument('--send-codex', action='store_true', help='Send this ask to Codex once.')
        p.add_argument('--allow-credits', action='store_true',
                       help='Permit credit use for this ask on a credit-enabled account.')
    return p


PLAN_COMMANDS = frozenset(('plan-list', 'plan-show', 'plan-review', 'plan-resume', 'plan-copy'))


def check_options(args):
    if getattr(args, 'task_only', None) is not None and (
            args.command != 'ask' or not graph.slug(args.task_only) or getattr(args, 'repeated', False)):
        raise ValueError('Use ask with one --task-only ID and no duplicate options.')
    if args.command in PLAN_COMMANDS or args.review_plans:
        if (args.home is None or args.next or args.stable or getattr(args, 'repeated', False)
                or args.review_plans != (args.command == 'run')):
            raise ValueError('Use --home DIR for plan commands. Add --review-plans only to run. '
                             'Omit --stable, --next and duplicate options.')
        if args.command in PLAN_COMMANDS and (args.input is not None or args.graph is not None):
            raise ValueError('Use the saved plan ID and --home DIR. Omit --input and --graph.')
    if args.command in ('validate', 'pin') and args.graph is not None and args.input is not None:
        raise ValueError('Supply the Cycle with --graph, or use --input for a complete request.')
    if args.command == 'plan-review' and args.target is not None and not args.target.strip():
        raise ValueError('Choose a waiting step with --target ID.')
    if args.target is not None and args.command != 'plan-review' and (args.command not in ('rehearse', 'run-to-plan')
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
    if args.next and args.command in ('commands', 'describe', 'import-records', 'session', 'mcp', 'run', 'ask'):
        raise ValueError('Use --next with one operation from clauck studio commands.')
    if args.summary and (args.json or args.stable or
                         args.command not in cli_human.COMMANDS):
        raise ValueError('Check --summary in --help. Omit --json and --stable for a summary.')
    if args.stable and args.command != 'run':
        raise ValueError('Use --stable only with run.')
    if args.command != 'run' and (args.max_nodes is not None or args.call_limit is not None):
        raise ValueError('Use --max-nodes and --call-limit only with run.')
    if args.command in ('plan-show', 'plan-review', 'plan-resume', 'plan-copy'):
        if not args.operation:
            raise ValueError('Supply the saved run ID. Use plan-list --home DIR to find it.')
    elif (args.command in ('describe', 'import-records')) != bool(args.operation):
        raise ValueError('Use describe OP or import-records JOB. Other commands take no second name.')
    if args.send_codex and args.command != 'ask' or args.allow_credits and not args.send_codex:
        raise ValueError('Use these options only with ask --send-codex.')
    if args.command in ('describe', 'import-records', 'commands', 'session', 'mcp') and (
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
    # A named graph is a complete request for these commands. A CI parent
    # can keep a pipe open on stdin for the entire life of this process.
    direct = args.command in ('run-to-plan', 'validate', 'pin') and args.graph is not None
    raw = None if direct else read_input(args.input)
    if direct:
        data = dict(target=args.target) if args.command == 'run-to-plan' else {}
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
    if args.task_only is not None:
        request['taskOnly'] = args.task_only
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
    if view.get('taskOnly') != args.task_only:
        raise ValueError('Studio could not verify the selected Agent. Review the request again.')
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
    if args.command == 'import-records':
        data = session.call('transfer-list', {})
        rows = [dict(batch=b['batch'], key=i['key']) for b in data['batches'] for i in b['items']
                if i['key'] == args.operation or i['name'] == args.operation]
        if len(rows) != 1:
            raise ValueError('Choose one import by batch and key. See transfer-list and describe transfer-history.')
        records = session.call('transfer-history', rows[0])
        if args.json:
            emit(records)
        else:
            from datetime import datetime, timezone
            for r in sorted(records['records'], key=lambda r: r['time'], reverse=True):
                date = datetime.fromtimestamp(r['time'], timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
                result = '' if r['exit'] is None else '  exit ' + str(r['exit'])
                print(f"{date}  {r['kind']:<11} {r['name']}{result}")
            print('Open Library → Imports in Studio to read an original file.')
        return 0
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


def runner_report(args):
    # This entry point never imports the bridge or creates a Studio workspace.
    data = arguments(args)
    if args.command in ('validate', 'pin'):
        import plan_inspection as inspection
        graph.shape(data, 'graph', 'Cycle')
        result = inspection.plan_report(graph.validate(data['graph'], check_fields=args.command == 'validate'))
    elif args.command == 'run-to-plan':
        import run_to
        result = run_to.plan(data)
    elif args.command == 'rehearse':
        import rehearsal
        result = rehearsal.request(data)
    else:
        raise ValueError('Choose an offline command. See clauck-run --help.')
    display(args, result, cycle=data.get('graph'))
    return 0


def offline(args, home, *, ephemeral=False):
    import portable
    if args.command in PLAN_COMMANDS:
        import plan_session
        code, report = plan_session.open_saved(home, args.command, args.operation, args.target)
        display(args, report)
        return code
    if args.graph is None or args.input is None:
        raise RequestError('options', 'Use run --graph cycle.json --input inputs.json or --input - for a pipe.')
    execute = portable.run
    if args.review_plans:
        import plan_session
        execute = plan_session.start
    code, report = execute(
        object_input(read_input(args.graph)), object_input(read_input(args.input)),
        home=home, max_nodes=256 if args.max_nodes is None else args.max_nodes,
        call_limit=0 if args.call_limit is None else args.call_limit, ephemeral=ephemeral)
    if args.stable:
        del report['id']
        report['issues'].sort(key=lambda issue: issue['node'])
    display(args, report)
    return code


class _ShellStop:
    """Leave pool synchronization before unwinding the offline workspace."""
    code = None
    starting = False

    def receive(self, signum, frame):
        if self.code is None:
            self.code = 128 + signum
            if not self.starting:
                raise SystemExit(self.code)

    @contextmanager
    def handoff(self):
        self.starting = True
        try:
            yield
        finally:
            self.starting = False
        if self.code is not None:
            raise SystemExit(self.code)

    @contextmanager
    def installed(self):
        import engine
        previous = {}
        token = engine.worker_handoff.set(self.handoff)
        try:
            # Remember both handlers before a signal can unwind installation.
            # Do not claim ignored interrupts or a caller's custom SIGINT handler.
            previous[signal.SIGTERM] = signal.getsignal(signal.SIGTERM)
            if signal.getsignal(signal.SIGINT) is signal.default_int_handler:
                previous[signal.SIGINT] = signal.default_int_handler
            for sig in previous:
                signal.signal(sig, self.receive)
            yield
        finally:
            engine.worker_handoff.reset(token)
            for sig, handler in previous.items():
                signal.signal(sig, handler)


def main(argv=None, *, runner=False):
    argv = sys.argv[1:] if argv is None else argv
    # Parse errors occur before argparse returns a namespace.
    flags = argv[:argv.index('--')] if '--' in argv else argv
    phase = 'options'
    stop = _ShellStop()
    try:
        p = parser(runner=runner)
        args = p.parse_args(argv)
        if not argv:
            p.print_help()
            return 0
        if runner and (args.command not in ('run', 'validate', 'pin', 'rehearse', 'run-to-plan')
                       or getattr(args, 'repeated', False)):
            raise ValueError('Use one offline command and supply each file once. See clauck-run --help.')
        if not args.command:
            raise ValueError(f'Choose a command. Use {p.prog} --help.')
        args.json = args.json or args.json_errors or args.next
        check_options(args)
        try:
            home = args.home.expanduser() if args.home is not None else None
        except RuntimeError:
            raise ValueError('Cannot resolve the workspace directory. Use an absolute path.') from None
        phase = 'offline_rejected' if args.command == 'run' else 'request_rejected'
        if args.command == 'rehearse':
            phase = 'rehearsal_rejected'
        if runner and args.command != 'run':
            return runner_report(args)
        if args.command == 'run' or args.command in PLAN_COMMANDS:
            if threading.current_thread() is not threading.main_thread():
                return offline(args, home, ephemeral=runner)
            with stop.installed():
                return offline(args, home, ephemeral=runner)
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
        # A separate cleanup error still needs a diagnostic, but must not
        # replace the shell's first observed stop with an ordinary failure.
        exit_code = stop.code or 1
        message = diagnostic(error)
        if phase == 'rehearsal_rejected' and not isinstance(error, (OSError, RequestError)):
            # Graph validators can quote untrusted identifiers in rejection messages.
            if args.summary:
                message = REPAIRS[phase]
            elif not args.json:
                message = json.dumps(message, ensure_ascii=True)[1:-1]
        repair = REPAIRS
        if runner:
            repair = dict(REPAIRS, options='Use clauck-run --help to check commands and options.',
                          rehearsal_rejected='Check the graph, input IDs, sample types and target.',
                          request_rejected='Check the supplied Cycle, step ID and inputs.',
                          offline_rejected='Check the Cycle, input IDs, types and limits.')
            if phase == 'rehearsal_rejected' and args.summary and message == REPAIRS[phase]:
                message = repair[phase]
        if '--json-errors' in flags:
            code = 'file_access' if isinstance(error, OSError) else phase
            if isinstance(error, RequestError):
                code = error.code
            emit(dict(error=message, code=code, repair=repair[code], exitCode=exit_code), file=sys.stderr)
        elif '--json' in flags:
            emit({'error': message}, file=sys.stderr)
        else:
            print('Clauck error —' if runner else 'Studio error —', message, file=sys.stderr)
        return exit_code


if __name__ == '__main__':
    sys.exit(main())
