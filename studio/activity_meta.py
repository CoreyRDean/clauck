"""Project a Studio request onto fixed metadata. Never persist request or error text."""
import datetime
import re

import graph


_RUN = frozenset('read action decision preview-answers defer recover baseline report run-roadmap '
                 'evidence bundle approved-bundle deliver reconcile handoff-submit'.split())
_RUN_TARGETS = _RUN | {'start', 'handoff-open'}
_SCHEDULE = frozenset('schedule-enroll schedule-pause schedule-resume schedule-retire schedule-inspect '
                      'schedule-fire'.split())
_INPUT_PIN = frozenset('graph-read consumers update-preview draft-load draft-save draft-delete'.split())
_OUTPUT_DIGEST = frozenset('graph-read graph-edit validate pin save copy-graph version-save legacy-create read'.split())
_OUTPUT_PIN = frozenset(('extract-preview', 'extract-save', 'catalog-review'))
_GRAPH = frozenset('start save validate pin version-save schedule-enroll'.split())
_PIN = _INPUT_PIN | _OUTPUT_DIGEST | _OUTPUT_PIN | _GRAPH | {'run-roadmap'}
_OPERATIONS = _RUN_TARGETS | _SCHEDULE | _PIN | frozenset(
    'transfer-list transfer-history transfer-verify '
    'handoff-list graph-list parse script-config form contract capture updates update-readiness legacy-preview '
    'provider status select-provider build-check build-preview build proposals proposal draft-list '
    'inbox inspect-evidence schedule-list schedule-preview schedule-tick catalog-sources catalog-search '
    'catalog-suggest catalog-install catalog-connect catalog-disconnect publish-preview '
    'publish-status publish-submit'.split())
_COMMANDS = frozenset('approve respond reject revise refresh extend resume step continue pause cancel retry retry-once'.split())
_REQUIRED = {'actor', 'operation', 'status', 'session_id', 'request_id', 'timestamp'}
_ALLOWED = _REQUIRED | {'pin', 'run_id', 'schedule_id', 'command'}


def _hex(value, size):
    return type(value) is str and len(value) == size and re.fullmatch('[0-9a-f]+', value) is not None


def _time(value):
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z', value):
        return False
    try:
        # Earlier Python versions accept only three or six fractional digits.
        # The pattern above checks the fraction. Validate the calendar and time here.
        datetime.datetime.fromisoformat(value[:19])
        return True
    except ValueError:
        return False


def validate(event):
    """Return a copy of one complete record or None. Reject extra fields on disk."""
    if (type(event) is not dict or not _REQUIRED <= event.keys() <= _ALLOWED
            or any(type(k) is not str or type(v) is not str for k, v in event.items())):
        return None
    op = event['operation']
    if (op not in _OPERATIONS and op != 'unknown'
            or event['actor'] not in ('cli', 'mcp')
            or event['status'] not in ('started', 'succeeded', 'failed', 'denied')
            or not _hex(event['session_id'], 32) or not _hex(event['request_id'], 32)
            or not _time(event['timestamp'])):
        return None
    if 'command' in event and (op != 'action' or event['command'] not in _COMMANDS):
        return None
    if 'run_id' in event and (op not in _RUN_TARGETS or not _hex(event['run_id'], 32)):
        return None
    if 'pin' in event and (op not in _PIN or not _hex(event['pin'], 64)):
        return None
    if 'schedule_id' in event and (op not in _SCHEDULE or not _hex(event['schedule_id'], 64)):
        return None
    return event.copy()


def build(operation, status, session_id, request_id, arguments=None, result=None, *,
          actor='mcp', timestamp=None):
    """Use caller-generated IDs. A successful request does not imply a completed run."""
    if timestamp is None:
        timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00', 'Z')
    op = operation if type(operation) is str and operation in _OPERATIONS else 'unknown'
    event = dict(operation=op, status=status, session_id=session_id, request_id=request_id,
                 actor=actor, timestamp=timestamp)
    data = arguments if type(arguments) is dict else {}
    output = result if type(result) is dict and status == 'succeeded' else {}
    if op == 'action':
        command = data.get('command')
        if type(command) is str and command in _COMMANDS:
            event['command'] = command
    run_id = None
    if op in _RUN:
        run_id = data.get('id')
    elif op == 'start':
        run_id = output.get('id', data.get('occurrence'))
    elif op == 'handoff-open' and type(output.get('arguments')) is dict:
        run_id = output['arguments'].get('id')
    # A misplaced decision token has the same shape as a run ID.
    if _hex(run_id, 32) and run_id != data.get('token'):
        event['run_id'] = run_id
    if op in _SCHEDULE:
        key = data.get('id')
        if type(key) is str and re.fullmatch('[A-Za-z0-9_-]{1,64}', key):
            event['schedule_id'] = graph.digest(['schedule', key])
    pin = None
    if op in _INPUT_PIN:
        pin = data.get('pin')
    elif op == 'run-roadmap':
        pin = data.get('digest')
    if op in _OUTPUT_DIGEST:
        pin = output.get('digest', pin)
    elif op in _OUTPUT_PIN:
        pin = output.get('pin')
    if op in _GRAPH and pin is None and type(data.get('graph')) is dict and status != 'denied':
        try:
            pin = graph.digest(data['graph'])
        except (ValueError, TypeError, OverflowError, RecursionError):
            pass
    if _hex(pin, 64):
        event['pin'] = pin
    if validate(event) is None:
        raise ValueError('Invalid activity metadata.')
    return event
