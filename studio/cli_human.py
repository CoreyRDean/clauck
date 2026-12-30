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
    yield 'Cycle passed validation. No steps ran.'
    yield f"Steps including nested Cycles  {plan['expanded']}"
    yield f"Human steps  {len(plan['gates'])}"
    yield f"Planned model turns before retries or revisions  {plan['turns']}"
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
        yield 'Studio did not keep the journal.'
    for issue in report['issues']:
        yield f"  {_line(issue['node'])}  {_line(issue['status'])}"
    if report['status'] == 'waiting' and not report['retained']:
        yield 'To keep a new run for review, use --home DIR. This saves the inputs.'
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


_VIEWS = {'run-to-plan': _through, 'run': _run, 'rehearse': _rehearse, 'describe': _describe, 'provider': _provider,
          'handoff-submit': _submit, 'handoff-list': _list, 'handoff-open': _open}
COMMANDS = frozenset(_VIEWS) | {'validate'}


def render(command, result, *, cycle=None):
    lines = _validate(result, cycle) if command == 'validate' else _VIEWS[command](result)
    return '\n'.join(lines)
