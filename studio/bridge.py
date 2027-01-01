"""Local operation discovery and explicit authority for CLI and MCP clients.

Both transports call the same Studio methods as the foreground window. A JSON
field cannot make a tool a human, change the actor or choose a workspace.
"""
from copy import deepcopy
import secrets
import sys
from pathlib import Path

import activity_meta
import activity_store
import app
import codex_adapter
import graph

# Operations use a closed object envelope. Domain validators in Studio own the
# nested graph, journal, grant, package, and single-use ticket contracts.
_TYPES = dict(s='string', o='object', a='array', n='integer', b='boolean', z='null')
_OPERATIONS = {}


def _register(name, mode, title, fields='', detail=''):
    properties, required = {}, []
    for entry in fields.split():
        key, _, kind = entry.partition(':')
        if not key.endswith('?'):
            required.append(key)
        kinds = [_TYPES[k] for k in (kind or 's')]
        properties[key.rstrip('?')] = {'type': kinds[0] if len(kinds) == 1 else kinds}
    schema = dict(type='object', properties=properties, required=required, additionalProperties=False)
    _OPERATIONS[name] = dict(name=name, mode=mode, title=title, description=detail or title,
                             inputSchema=schema)


_register('capabilities', 'read', 'Discover MCP tools and limits without opening a workspace', 'tool?',
          'List MCP tools by mode and see which steps need a person. Supply a full tool name '
          'such as studio_start for its input schema. Discovery grants no permissions.')
_register('graph-list', 'read', 'List saved Cycles and built-in examples by immutable pin')
_register('transfer-list', 'read', 'List imported Cycle pins, inactive schedule suggestions and settings notes')
_register('transfer-verify', 'read', 'Check every original file against one immutable import index', 'batch')
_register('transfer-history', 'read', 'List original file receipts for one imported Cycle, without file contents', 'batch key')
_register('graph-read', 'read', 'Read the exact saved graph or example', 'pin')
_register('graph-edit', 'read', 'Preview ordered edits against an exact digest', 'graph:o expected changes:a',
          'Return a new graph without saving. Operations include add, remove, connect, disconnect, '
          'rename, move and update. Use the digest from validate as expected.')
for _name, _title in [('validate', 'Check a graph and plan its effects'), ('pin', 'Compute the content pin'),
                      ('save', 'Save an immutable local snapshot')]:
    _register(_name, 'write' if _name == 'save' else 'read', _title, 'graph:o')
_register('copy-graph', 'write', 'Save a new independent copy', 'graph:o name version originalName?')
_register('parse', 'read', 'Validate raw graph JSON', 'raw')
_register('script-config', 'read', 'Validate a local transform', 'op arg ports:o')
_register('form', 'read', 'Validate human fields and output bindings', 'form:o ports:a')
_register('contract', 'read', 'Validate an output contract', 'raw')
_register('capture', 'read', 'Check explicitly supplied source material', 'request files:a comparison?:o')
_register('consumers', 'read', 'Find uses of a pinned child', 'graph:o pin')
_register('extract-preview', 'read', 'Preview a reusable branch', 'graph:o selected:a name')
_register('extract-save', 'write', 'Save the exact previewed child', 'graph:o selected:a name preview')
_register('version-save', 'write', 'Save a successor without moving parent pins', 'previous:o graph:o')
_register('updates', 'read', 'Find updates for exact pins', 'pins:a')
_register('update-preview', 'read', 'Review the child update and broken connections', 'graph:o id pin')
_register('update-readiness', 'read', 'Check if this session is busy')
_register('legacy-preview', 'read', 'Inspect base64 Markdown without scheduling it', 'source')
_register('legacy-create', 'write', 'Create an inactive copy after reviewing every change', 'source choices:o')
_register('provider', 'read', 'Read the local provider policy without connecting')
_register('status', 'account', 'Check Codex availability without sending a prompt')
_register('select-provider', 'operator', 'Choose a local provider and usage policy',
          'choice revision:sz credits?:b reserve?:n')
_BUILD = 'mode graph:o intent keep?:b share?:b update?:o repair?:o taskOnly?'
_register('build-check', 'read', 'Check the request and attachments locally', _BUILD)
_register('build-preview', 'preview', 'Preview the exact request and issue one local ticket', _BUILD)
_register('build', 'effect', 'Propose an edit using local mode or an exact confirmed Codex ticket',
          _BUILD + ' ticket? material? confirmed?:b longRequest?:b')
_register('proposals', 'read', 'List saved local proposals')
_register('proposal', 'read', 'Open a saved proposal', 'receipt')
_register('draft-list', 'read', 'List retained drafts without request text')
_register('draft-load', 'read', 'Load one draft for a saved pin or the empty pin', 'pin')
_register('draft-save', 'write', 'Keep a private local draft at its current revision', 'pin version graph:o intent')
_register('draft-delete', 'operator', 'Discard the specified draft revision', 'pin version')
_register('run-to-plan', 'read', 'Prepare a fresh run through a top-level step, including prerequisites',
          'graph:o target', 'No run starts. Review the returned graph, effects and inputs before a separate start. '
          'Conditional routes can skip the selected step.')
_register('rehearse', 'read', 'Try a Cycle or one step offline without starting a run',
          'graph:o inputs?:o rawInputs?:o target? samples?:o rawSamples?:o',
          'Supply inputs keyed by input ID or rawInputs with text fields. Use {} for no inputs. '
          'Optional target is a top-level step ID. Its prerequisites are included. '
          'Use samples for agent outputs or rawSamples for JSON text keyed by agent ID. '
          'No provider, decision or journal. Check status and simulated. Results can include private inputs.')
_rehearsal_schema = _OPERATIONS['rehearse']['inputSchema']
_rehearsal_schema['oneOf'] = [dict(required=[key]) for key in ('inputs', 'rawInputs')]
_rehearsal_schema['not'] = dict(required=['samples', 'rawSamples'])
for _key in ('rawInputs', 'rawSamples'):
    _rehearsal_schema['properties'][_key]['additionalProperties'] = dict(type='string')

_INPUTS = 'graph:o grants:a step?:b inputs?:o rawInputs?:o callLimit?:n'
_register('start', 'effect', 'Start one occurrence with explicit grants', _INPUTS + ' occurrence',
          'Use a stable 32-character lowercase hex occurrence. Supply inputs or rawInputs. '
          'Repeating the same request does not dispatch it twice. MCP starts offline graphs only.')
_register('inbox', 'read', 'List runs and pending decisions')
_register('read', 'read', 'Inspect the frozen graph, nodes, events and results', 'id display?:b since?')
_register('action', 'effect', 'Control a run at its checkpoint',
          'id command node? token? note? expected?:n add?:n candidate? answers?:o raw?:o answerDigest? draftVersion?',
          'Pause, cancel, resume, step, continue or retry. Human decisions and grant changes require '
          'an operator. For step, resume or continue, set expected to the last event sequence from read.')
_register('decision', 'read', 'Inspect the exact pending decision', 'id node token')
_register('handoff-submit', 'write', 'Suggest a choice to a person in the Studio inbox',
          'id node token command note',
          'Use the current decision token and a short explanation. This only saves local advice. '
          'A person must open the decision in Studio and make their own choice.')
_OPERATIONS['handoff-submit']['inputSchema']['properties'].update(
    command=dict(type='string', enum=['approve', 'reject', 'respond', 'revise']),
    note=dict(type='string', minLength=1, maxLength=4000))
_register('handoff-list', 'read', 'List saved suggestions. Open a receipt to check the decision.')
_register('handoff-open', 'read', 'Read a suggestion and check whether its decision is pending', 'receipt')
_register('preview-answers', 'read', 'Validate answers without responding', 'id node token candidate raw:o')
_register('defer', 'operator', 'Keep a human decision draft', 'id node token candidate draftVersion draft:o')
_register('recover', 'write', 'Recover the specified interrupted checkpoint', 'id checkpoint')
_register('baseline', 'operator', 'Confirm reconciliation of an older journal', 'id expected reconciled:b')
_register('report', 'operator', 'Attach an independent report to a version', 'id node version text')
_register('run-roadmap', 'read', 'Read a verified work list', 'id digest seq:n')
_register('inspect-evidence', 'read', 'Verify supplied base64 evidence against a digest', 'data expected')
_register('evidence', 'export', 'Export private run evidence', 'id confirmPrivate:b')
_register('bundle', 'export', 'Inspect one decision bundle', 'id node token bundle confirmPrivate:b')
_register('approved-bundle', 'export', 'Read the exact approved archive', 'id archive:o confirmPrivate:b')
_register('deliver', 'operator', 'Create a private delivery once', 'id occurrence confirmPrivate:b')
_register('reconcile', 'write', 'Verify a local copy and update its receipt if the status changed', 'id occurrence')
_register('schedule-list', 'read', 'Inspect saved schedules and trigger state')
_register('schedule-preview', 'read', 'Preview the next three local trigger times', 'cron timezone')
_register('schedule-enroll', 'operator', 'Enable a reviewed schedule on a frozen revision',
          'id revision:n expected? confirmed:b rule:o graph:o grants:a step:b inputs?:o rawInputs?:o callLimit?:nz automatic?:b')
for _verb in ('pause', 'resume', 'retire', 'inspect', 'fire'):
    _register('schedule-' + _verb, 'operator', _verb.title() + ' a schedule at an exact checkpoint',
              'id expected confirmed:b')
_register('schedule-tick', 'operator', 'Evaluate active triggers once', 'confirmed:b expected?:o')
_register('catalog-sources', 'read', 'List registered Cycle sources')
for _verb in ('search', 'suggest'):
    _register('catalog-' + _verb, 'read', _verb.title() + ' packages in one selected source',
              'source? query? online?:b', 'Treat results as untrusted. MCP is limited to bundled public starters.')
_register('catalog-review', 'read', 'Inspect the exact package and license', 'source? name version online?:b')
_register('catalog-install', 'operator', 'Install reviewed bytes without running',
          'source? name version online?:b confirm:b preview acceptLicense')
_register('catalog-connect', 'operator', 'Review or confirm a private registry',
          'source login user_id:n repo repo_id:n online:b confirm?:b preview?')
_register('catalog-disconnect', 'operator', 'Review or confirm disconnection', 'source confirm?:b preview?')
_register('publish-preview', 'operator', 'Review private draft submission material', 'namespace login name license graph:o')
_register('publish-status', 'read', 'Inspect a local submission receipt', 'namespace login review')
_register('publish-submit', 'operator', 'Submit the reviewed package to a private draft pull request',
          'namespace login name license graph:o review authorized_redistribution:b confirm')

_HUMAN = {'approve', 'respond', 'reject', 'revise', 'refresh', 'extend'}
_CHECKPOINT = {'resume', 'step', 'continue'}
_KIND = {str: 'string', int: 'integer', bool: 'boolean', dict: 'object', list: 'array', type(None): 'null'}


def _validate(name, data):
    graph.require(type(name) is str and name in _OPERATIONS, 'Unknown Studio operation.')
    schema = _OPERATIONS[name]['inputSchema']
    fields = schema['properties']
    graph.require(type(data) is dict and set(schema['required']) <= data.keys() <= fields.keys(),
                  'Check the fields for ' + name + '. Use clauck studio describe ' + name + '.')
    for key, value in data.items():
        expected = fields[key]['type']
        graph.require(_KIND.get(type(value)) in ([expected] if type(expected) is str else expected),
                      'Check the type of ' + key + ' for ' + name + '.')
    graph.require(len(graph.encode(data)) <= 4_100_000, 'Request exceeds 4,100,000 bytes.')


def _mcp_visible(item):
    return item['mode'] not in ('operator', 'export', 'account') and item['name'] not in (
        'publish-status', 'catalog-sources', 'draft-save', 'draft-load', 'draft-list')


def _agent_guide(tool):
    """Both clients see only the tools available over MCP. Never inspect local state here."""
    visible = {'studio_' + name: item for name, item in sorted(_OPERATIONS.items())
               if _mcp_visible(item)}
    if tool is not None:
        graph.require(tool in visible, 'Unknown Studio tool.')
        item = visible[tool]
        return dict(name=tool, mode=item['mode'], inputSchema=deepcopy(item['inputSchema']))

    groups = {}
    for name, item in visible.items():
        groups.setdefault(item['mode'], []).append(name)

    def boundary(task, reason, *reads):
        return dict(task=task, reason=reason,
                    inspect=['studio_' + op for op in reads if 'studio_' + op in groups['read']])

    return dict(
        toolsByMode=groups,
        guidance='Pass {"tool":"studio_start"} for the start schema. Listing a tool grants no permission. '
                 'Workspace reads can return private data and record local activity.',
        boundaries=[
            boundary('Find a Cycle', 'Private drafts stay with the operator. Use a saved pin.',
                     'graph-list', 'graph-read'),
            boundary('Propose an edit', 'Set mode to "local" for studio_build. A person controls '
                     'whether to send a prompt that uses allowance.', 'graph-edit', 'validate'),
            boundary('Run a Cycle', 'MCP starts offline graphs only. Set grants to [] and omit '
                     'callLimit. A person must review model access.', 'validate', 'rehearse', 'read'),
            boundary('Resume work', 'Check the latest event sequence before continuing. '
                     'A person must reconcile uncertain attempts.', 'read'),
            boundary('Review a decision', 'Use studio_handoff-submit to save advice. '
                     'Only a person can decide.', 'inbox', 'decision', 'handoff-open'),
            boundary('Find a starter', 'MCP uses bundled public starters. A person must review '
                     'private sources and installations.', 'catalog-search', 'catalog-review'),
            boundary('Check a schedule', 'A person must approve changes that can trigger work.',
                     'schedule-list', 'schedule-preview'),
        ])


class Session:
    """A local transport owns one Studio and its short-lived proposal tickets."""
    def __init__(self, home=None, *, actor, ask_credits=None):
        graph.require(actor in ('cli', 'mcp'), 'Unknown Studio client.')
        # Only the one-shot ask command can supply this policy, never JSON.
        graph.require(ask_credits is None or (actor == 'cli' and type(ask_credits) is bool),
                      'Invalid ask credit policy.')
        self.ask_credits = ask_credits
        self.actor = actor
        self.session_id = secrets.token_hex(16) if actor == 'mcp' else None
        self.home = app.HOME if home is None else Path(home)
        self.studio = None
        self.closed = False

    def capabilities(self):
        return [dict(item) for item in _OPERATIONS.values() if self._visible(item)]

    def _visible(self, item):
        return self.actor == 'cli' or _mcp_visible(item)

    def _authorize(self, name, data):
        item = _OPERATIONS[name]
        graph.require(self._visible(item), 'Open Studio to review this operation.')
        command = data.get('command')
        if name == 'start':
            graph.require(not graph.has_program(graph.validate(data['graph'])),
                          'Start Script workflows in Studio for local approval.')
            graph.require(not graph.has_api(data['graph'], live=True), 'Review live API calls in Studio.')
            graph.require(not graph.has_dynamic(data['graph']), 'Review generated Cycles in Studio.')
            graph.require(not graph.has_access(data['graph']), 'Review Agent access in Studio.')
        if name == 'action':
            graph.require(command in _HUMAN | _CHECKPOINT | {'pause', 'cancel', 'retry'},
                          'Unknown run action.')
            if command in _CHECKPOINT:
                graph.require('expected' in data and data['expected'] > 0,
                              'Set expected to the last event sequence from read.')
        if self.actor == 'mcp':
            if name.startswith('catalog-'):
                graph.require(data.get('source', 'public') == 'public' and not data.get('online'),
                              'Review private sources in Studio.')
            if name == 'build':
                graph.require(data['mode'] == 'local', 'Send a Codex proposal from Studio or the CLI.')
            if name == 'start':
                graph.require(data['grants'] == [] and not graph.effects(data['graph']),
                              'Review inference permissions in Studio.')
            if name == 'action' and command in _HUMAN:
                # A rejected request must never open a workspace.
                if self.studio is not None:
                    self._record(name, data, 'denied')
                raise ValueError('Human decisions require the operator in Studio. '
                                 'Use handoff-submit to suggest a choice.')
        elif item['mode'] == 'operator' or (name == 'action' and command in _HUMAN):
            _confirm(name, data)

    def _authorize_workspace(self, name, data):
        if name == 'build' and data['mode'] == 'codex':
            credits = self.studio.provider_info()['credits']
            if self.ask_credits is not None:
                graph.require(credits is self.ask_credits, 'Credit policy changed. Review the request again.')
            elif credits:
                _confirm('build with credit use allowed', data)
        if name != 'action' or data['command'] not in _CHECKPOINT | {'retry'}:
            return
        # peek does not recover interrupted work or change a stale checkpoint.
        run = self.studio.engine.peek(data['id'])
        graph.require(not graph.has_access(run['graph']), 'Review Agent access in Studio.')
        graph.require(not graph.has_dynamic(run['graph']), 'Continue generated Cycles in Studio.')
        graph.require(not graph.has_program(run['graph']), 'Continue Script workflows in Studio.')
        graph.require(not graph.has_api(run['graph'], live=True), 'Continue live API calls in Studio.')
        if self.actor == 'mcp':
            graph.require(not run['grants'], 'Resume inference from Studio.')
        if data['command'] in _CHECKPOINT:
            graph.require(run['events'][-1]['seq'] == data['expected'],
                          'This checkpoint changed. Refresh before continuing.')
        else:
            state = run['states'][data['node']]
            if state['status'] == 'uncertain':
                graph.require(self.actor == 'cli', 'Reconcile uncertain work in Studio before retrying.')
                graph.require(data.get('token') == state['token'] and data.get('note', '').strip(),
                              'Use the current token and acknowledge possible duplicate cost in a note.')
                _confirm('retry with possible duplicate cost', data)
            else:
                graph.require(state['status'] == 'failed' and not data.get('token') and
                              data.get('expected') == run['events'][-1]['seq'],
                              'Check the failed attempt and its last event sequence.')

    def _record(self, name, arguments, status, request_id=None, result=None):
        # Activity is advisory. A storage error after dispatch must not
        # make the client repeat a successful operation.
        try:
            event = activity_meta.build(name, status, self.session_id, request_id or secrets.token_hex(16),
                                        arguments, result)
            activity_store.append(self.studio.home, event)
        except Exception:
            pass

    def _request(self, name, arguments):
        if self.actor != 'mcp':
            self._authorize_workspace(name, arguments)
            return self.studio.request(name, arguments)
        request_id = secrets.token_hex(16)

        try:
            self._authorize_workspace(name, arguments)
        except ValueError:
            self._record(name, arguments, 'denied', request_id)
            raise
        self._record(name, arguments, 'started', request_id)
        try:
            result = self.studio.request(name, arguments)
        except Exception:
            self._record(name, arguments, 'failed', request_id)
            raise
        # A successful start only confirms the request. The run can still fail.
        self._record(name, arguments, 'succeeded', request_id, result)
        return result

    def call(self, name, arguments):
        graph.require(not self.closed, 'Studio session closed.')
        try:
            _validate(name, arguments)
            self._authorize(name, arguments)
            if name == 'capabilities':
                return _agent_guide(arguments.get('tool'))
            if name == 'run-to-plan':
                import run_to
                return run_to.plan(arguments)
            if name == 'rehearse':
                # Use only supplied data, even if the session already has a workspace.
                import rehearsal
                return rehearsal.request(arguments)
            if self.studio is None:
                self.studio = app.Studio(self.home)
            result = self._request(name, arguments)
            if self.actor == 'mcp' and name == 'decision':
                result = {k: v for k, v in result.items() if k not in ('draft', 'draftVersion')}
            if self.actor == 'cli' and name in ('start', 'action', 'schedule-fire', 'schedule-tick'):
                self.studio.wait_for_work()
            return result
        except codex_adapter.AdapterError as exc:
            raise ValueError(app.adapter_failure(exc)['error']) from None
        except (TypeError, KeyError, IndexError, RecursionError, UnicodeError, OverflowError):
            raise ValueError('Invalid Studio request. Review the operation schema.') from None
        except OSError:
            raise ValueError('Cannot access the private Studio workspace.') from None

    def close(self):
        self.closed = True
        if self.studio is not None:
            self.studio.stop()


def _confirm(name, data):
    """Use a foreground terminal, never the JSON input stream, for human actions."""
    graph.require(sys.stderr.isatty(), 'Review this operation in Studio or an interactive terminal.')
    key = graph.digest([name, data])[:12]
    with open('/dev/tty', 'r', encoding='utf-8') as terminal:
        # Escape control characters from untrusted graph names and notes.
        import json
        sys.stderr.write('\nReview ' + name + '\n' + json.dumps(data, ensure_ascii=True, indent=2))
        sys.stderr.write('\nType ' + key + ' to confirm this exact request, or press Return to cancel. ')
        sys.stderr.flush()
        from plan_session import terminal_answer
        graph.require(terminal_answer(terminal).strip() == key, 'No confirmation. Nothing was submitted.')
