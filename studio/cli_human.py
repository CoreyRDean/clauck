"""Optional plain-text views. Keep full JSON results available to scripts."""
import json

import graph


def _line(value):
    # Keep untrusted identifiers on one line and outside terminal control sequences.
    return json.dumps(value, ensure_ascii=True)[1:-1]


def _describe(item):
    yield f"{_line(item['name'])}  [{_line(item['mode'])}]  {_line(item['title'])}"
    if item.get('description') and item['description'] != item['title']:
        yield _line(item['description'])
    schema = item['inputSchema']
    properties = schema.get('properties', {})
    if not properties:
        yield 'No arguments.' if schema.get('additionalProperties') is False else 'See the full JSON schema.'
    for key, field in properties.items():
        kind = field.get('type', 'any')
        if isinstance(kind, list):
            kind = ' or '.join(kind)
        if 'enum' in field:
            kind = ' or '.join(field['enum'])
        need = 'required' if key in schema.get('required', ()) else 'optional'
        yield f'  {_line(key)}  {_line(kind)}  ({need})'


def _validate(result, cycle):
    plan = result['plan']
    if plan.get('resultRoutes'):
        yield 'Structure checked. Review required results. No steps ran.'
    elif plan.get('destinations'):
        yield 'Structure checked. Review output destinations. No steps ran.'
    else:
        yield 'Cycle passed validation. No steps ran.'
    yield f"Steps including nested Cycles  {plan['expanded']}"
    yield f"Human steps  {len(plan['gates'])}"
    yield f"Planned model turns before retries or revisions  {plan['turns']}"
    for item in plan.get('halts', []):
        yield f"Stops the entire run  {_line(item['node'])}  {item['mode']}  {_line(item['reason'])}"
    for item in plan.get('resultRoutes', []):
        status = 'Cannot start' if item['blocked'] else 'Check branch' if item['conditional'] else 'Missing result'
        yield f"{status}  {_line(item['node'])}  {_line(item['message'])} {_line(item['fix'])}"
    for item in plan.get('destinations', []):
        status = 'Cannot start' if item['blocked'] else 'If reached'
        yield f"{status}  {_line(item['node'])}  line {item['line']}  {item['message']}"
        if item.get('source'):
            yield f"Review Run to here at {_line(item['source'])} for source text only."
    if plan.get('programs'):
        yield f"Scripts requiring approval in Studio  {len(plan['programs'])}"
    if plan.get('apis'):
        yield f"Live API calls requiring approval in Studio  {len(plan['apis'])}"
    if result['effects']:
        yield 'Offline run unavailable. Required permissions include ' + ', '.join(
            _line(effect) for effect in result['effects']) + '.'
    if plan.get('inputAliases'):
        yield 'This Cycle uses older input names. Check inputAliases in the JSON report.'
    sources, sinks = graph.interface(cycle)
    for label, ports in [('Inputs', sources), ('Outputs', sinks)]:
        yield label + '  ' + (', '.join(f'{_line(key)} ({_line(kind)})'
                                       for key, kind in ports.items()) or 'none')
    required = [_line(key) for key, n in graph.input_nodes(cycle).items() if n['config'].get('required')]
    if required:
        yield 'Enter nonblank text for ' + ', '.join(required) + '.'
    yield 'Digest  ' + _line(result['digest'])


def _rehearse(report):
    yield 'Offline rehearsal  ' + _line(report['status'])
    yield 'No model call, approval or saved run.'
    if report['simulated']:
        yield 'This preview uses sample results.'
    for step in report['steps']:
        yield f"  {_line(step['id'])}  {_line(step['status'])}"
    if report['status'] == 'blocked':
        yield 'Check the blocked steps. Rehearsal cannot perform agent reviews or make human decisions.'
    yield 'Omit --summary for details. The report can include private inputs.'


def _run(report):
    yield 'Offline run  ' + _line(report['status'])
    if report['retained']:
        yield 'Studio saved the journal and inputs. Run ID  ' + _line(report['id'])
    else:
        yield 'Clauck did not keep a journal.'
    for issue in report['issues']:
        yield f"  {_line(issue['node'])}  {_line(issue['status'])}"
    if report['status'] == 'waiting' and not report['retained']:
        yield 'To keep a new run for review, use the full CLI with --home DIR. This saves the inputs.'
    if 'plans' in report:
        yield f"Expanded steps  {report['expanded']} of {report['reserved']} reserved. Model calls  0."
        if report.get('planner'):
            yield 'Use plan-copy ' + _line(report['id']) + ' with the same --home DIR for a new brief.'
        if report.get('interrupted') or report['status'] == 'ready':
            yield 'Use plan-resume ' + _line(report['id']) + ' with the same --home DIR to continue local work.'
        elif report['status'] == 'waiting':
            yield 'Use plan-review ' + _line(report['id']) + ' with the same --home DIR at a terminal.'
            if len(report['issues']) > 1:
                yield 'Choose one waiting step with --target ID.'
        if report['status'] == 'waiting' or report.get('interrupted'):
            yield 'Use plan-show with this ID to inspect the record without deciding.'
    if report['outputs']:
        yield 'Outputs  ' + ', '.join(_line(key) for key in report['outputs'])
    yield 'Omit --summary for output values and error details. These can contain private data.'


def _through(result):
    yield 'New run through ' + _line(result['target']) + '. Conditions can skip the target.'
    yield from _validate(result, result['graph'])


def _provider(info):
    yield 'Local Codex policy. Studio did not check account availability.'
    if info.get('reason') or info.get('configured') is not True:
        yield 'Studio cannot confirm a provider. Review the provider in Studio.'
    elif info.get('credits') is True:
        yield 'This policy allows usage credits.'
    elif info.get('credits') is False and type(info.get('reserve')) is int:
        yield f"Included usage only. Reserve  {info['reserve']}%"
    else:
        yield 'Credit policy unknown.'


def _submit(result):
    yield 'Suggestion saved. Studio did not apply it.'
    yield 'Receipt  ' + _line(result['receipt'])
    yield 'A person must review the decision in the Studio inbox.'


def _list(result):
    yield 'Saved suggestions. Use handoff-open with a receipt to check the decision.'
    for warning in result['warnings']:
        yield 'Warning  ' + _line(warning)
    for item in result['items']:
        yield '  unchecked  ' + _line(item['receipt'])
    if not result['items'] and not result['warnings']:
        yield 'No saved suggestions.'


def _open(result):
    yield 'Receipt  ' + _line(result['receipt'])
    yield 'Decision  ' + _line(result['status'])
    if result['status'] == 'pending':
        yield 'Suggested action  ' + _line(result['arguments']['command'])
        yield 'Review the suggestion and make your own choice in the Studio inbox.'
    else:
        yield 'Studio could not verify that this decision is still pending.'


def _graphs(result):
    for warning in result['warnings']:
        yield 'Warning  ' + _line(warning)
    for item in result['items']:
        yield f"{_line(item['name'])}  v{_line(item['version'])}  {item['nodes']} nodes  {item['pin'][:12]}"
    if not result['items']:
        yield 'No saved Cycles.'


def _imports(result):
    if result['unreadable']:
        yield 'Some imports need attention. Check the private backup.'
    if not result['batches']:
        yield 'No readable imports.'
    for batch in result['batches']:
        # Imports validate printable, single-line labels. Retain the exact spelling.
        yield batch['label'] + '  (imported times are inactive)'
        for item in batch['items']:
            pin = item['pin'][:12] if item['pin'] else 'archive only'
            files, logs = item['files'], item['logs']
            count = f"{files} file" + ('' if files == 1 else 's')
            if logs:
                count += f" ({logs} log" + (')' if logs == 1 else 's)')
            yield f"  {_line(item['key']):<24} {item['name']}  {pin}  {count}"
    if result['batches']:
        yield 'Use clauck logs JOB for file receipts. Add --json for exact data.'


def _schedules(result):
    if result.get('warning'):
        yield _line(result['warning'])
    if not result['schedules']:
        yield 'No schedules enrolled. Imported times stay off until you enable a new schedule.'
    for row in result['schedules']:
        mode = 'retired' if row['retired'] else 'paused' if row['paused'] else (
            'automatic' if row['automatic'] else 'manual checks')
        yield f"{_line(row['id'])}  {_line(row['name'])}  {mode}  {_line(row['status'])}"


def _plans(report):
    if not report['runs']:
        yield 'No saved folder plans in this workspace.'
    for row in report['runs']:
        yield _line(row['id']) + '  ' + _line(row['status'])


_VIEWS = {'plan-list': _plans, 'plan-show': _run, 'plan-review': _run, 'plan-resume': _run,
          'transfer-list': _imports, 'schedule-list': _schedules, 'graph-list': _graphs,
          'run-to-plan': _through, 'run': _run, 'rehearse': _rehearse, 'describe': _describe, 'provider': _provider,
          'handoff-submit': _submit, 'handoff-list': _list, 'handoff-open': _open}
COMMANDS = frozenset(_VIEWS) | {'validate'}


def render(command, result, *, cycle=None):
    lines = _validate(result, cycle) if command == 'validate' else _VIEWS[command](result)
    return '\n'.join(lines)
