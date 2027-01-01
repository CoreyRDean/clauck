"""Convert selected Markdown bytes to a disabled, local Studio draft.

No file lookup, scheduler imports, environment reads or command expansion.
Keep the review and original separate from the portable graph.
"""
from collections import Counter
import re

import examples
import graph
from intake import sha
import legacy
import privacy

MAX_BYTES = 512_000
_INACTIVE = {
    'cron': 'No schedule. Studio leaves the original schedule unchanged.',
    'disabled': 'The draft is manual only. Studio leaves the original job’s enabled or disabled state unchanged.',
    'external_triggers': 'No file, process or command triggers.',
    'semantic_hooks': 'No automatic delegation.',
    'producers': 'No upstream runs, timeouts or evidence.',
    'consumers': 'No downstream runs or output delivery.',
}
_SETTINGS = set("""
    model effort complexity max_turns max_budget_usd cwd setting_sources
    strict_mcp_config trace_tool_calls session_persist interactive debounce_seconds
    run_once max_runs valid_after expires_after tags notify revive
    concurrency timeout_seconds
""".split())


def _literal(text):
    """Keep lexical values. Reject constructs that need a full YAML parser."""
    text = text.strip()
    if text.startswith(("'", '"')):
        end = text.find(text[0], 1)
        if end < 0 or (text[end+1:].strip() and not re.match(r'\s+#', text[end+1:])):
            raise ValueError('Ambiguous quotes')
        return text[1:end]
    text = re.split(r'(?<!\S)#', text, maxsplit=1)[0].strip()
    if text.startswith(('[', '{', '|', '>', '&', '*', '!')):
        raise ValueError('Unsupported scalar')
    return text


def _input(line):
    # The runner splits on commas even inside quotes. Hold these cases.
    match = re.fullmatch(r'-\s+\{(.*)\}', line.strip())
    if not match:
        raise ValueError('Expected a flow object')
    fields = {}
    for part in match[1].split(','):
        key, sep, value = part.partition(':')
        key = key.strip()
        if not sep or key in fields or key not in ('name', 'default'):
            raise ValueError('Ambiguous input')
        literal = _literal(value)
        # The runner strips quotes but keeps inline comments inside braces.
        if literal != value.strip().strip('"').strip("'"):
            raise ValueError('Ambiguous input value')
        fields[key] = literal
    name = fields.get('name', '')
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,159}', name):
        raise ValueError('Invalid environment name')
    return dict(name=name, default=fields.get('default'))


def _sections(lines):
    sections = []
    for line in lines:
        text = line.strip()
        if not text or text.startswith('#'):
            continue
        if text.startswith('- ') and sections and sections[-1][1] == '':
            sections[-1][2].append(line)
            continue
        key, sep, value = text.partition(':')
        if not sep or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key.strip()):
            sections.append(('', None, [line]))
        else:
            value = value.strip()
            sections.append((key.strip(), '' if value.startswith('#') else value, [line]))
        graph.require(len(sections) <= 256, 'Review a copy with at most 256 declarations.')
    return sections


def preview(data):
    graph.require(type(data) is bytes and 0 < len(data) <= MAX_BYTES,
                  'Select a Markdown file up to 512 KB.')
    text = data.decode('utf-8-sig')
    privacy.screen(text)
    graph.require('\0' not in text, 'Remove binary data from the Markdown file.')
    lines = text.splitlines(keepends=True)
    header = []
    for line in lines:
        raw = line.rstrip('\r\n')
        graph.require(line[len(raw):] in ('', '\n', '\r', '\r\n') and
                      (raw == '---' or not raw.strip().startswith('---')),
                      'Use an exact --- delimiter on its own line.')
        if header and raw == '---':
            break
        header.append(raw)
    else:
        raise ValueError('Expected a Markdown job with closing ---')
    graph.require(header[0] == '---', 'Start the Markdown file with ---')
    body = ''.join(lines[len(header)+1:])
    # Malformed or multiline input declarations can span several review rows.
    # Screen their names before splitting, since the archive keeps all bytes.
    block = '\n'.join(header[1:])
    if re.search(r'''\binputs["']?\s*:''', block) and re.search(r'''\bdefault["']?\s*:''', block):
        for name in re.findall(r'''\bname["']?\s*:\s*["']?([A-Za-z0-9_-]+)''', block):
            privacy.screen({name: None})
    sections = _sections(header[1:])
    counts = Counter(key for key, _, _ in sections)
    result = dict(sha256=sha(data), enabled=False, schedule=None, body=body,
                  name='', description='', inputs=[], review=[])

    def row(status, source, destination):
        rows = result['review']
        rows.append(dict(id='R' + str(len(rows)+1), status=status,
                         source=source, destination=destination))

    for key, value, raw in sections:
        source = '\n'.join(raw)
        if not key or counts[key] > 1:
            row('unresolved', source, 'Exclude this duplicate or malformed declaration.')
        elif key in ('name', 'description'):
            try:
                literal = _literal(value)
            except ValueError:
                literal = ''
            if not literal.strip() or len(raw) > 1:
                row('unresolved', source, 'Exclude the ambiguous ' + key + '.')
            elif key == 'name' and (len(literal) > 120 or not literal.isprintable() or literal != literal.strip()):
                row('unresolved', source, 'Choose a printable Cycle name of up to 120 characters without outer spaces.')
            else:
                result[key] = literal
                row('preserved', source, 'Proposed Cycle name.' if key == 'name'
                    else 'Description stays in the private review.')
        elif key == 'inputs' and not value and len(raw) > 1:
            graph.require(len(raw) <= 256, 'A draft supports at most 255 inputs.')
            parsed = []
            for item in raw[1:]:
                try:
                    parsed.append(_input(item))
                except ValueError:
                    parsed.append(None)
            names = Counter(i['name'] for i in parsed if i)
            for item, spec in zip(raw[1:], parsed):
                if not spec or names[spec['name']] > 1:
                    row('unresolved', item, 'Exclude this ambiguous or duplicate input.')
                    continue
                port = 'Input' + str(len(result['inputs']) + 1)
                result['inputs'].append(dict(spec, id=port))
                row('changed', item, port + ' requires text at run time. No default is applied.')
        elif key in _INACTIVE:
            row('unsupported', source, _INACTIVE[key])
        elif key in _SETTINGS:
            row('unsupported', source, 'Studio ignores this legacy setting.')
        else:
            row('unresolved', source, 'Exclude this unknown or malformed declaration.')

    if not result['inputs']:
        row('changed', 'No unambiguous input', 'Add one required text input on port Input1.')
    else:
        row('changed', 'Legacy input values',
            'Studio ignores environment overrides, including empty values. It never expands defaults. '
            'Use the Input numbers in the prompt to refer to the JSON ports.')
    row('changed', 'Free-form reply', 'The agent must return an object with the fields you choose.')
    row('unsupported', 'Runtime context',
        'No global prompt, working directory, producer evidence, debounce, concurrency rules, '
        'session continuation, revival or notifications carry over.')
    if '{{cmd:' in body:
        row('unsupported', 'Command markers', 'These remain plain prompt text. Studio runs no shell commands.')
    row('changed', 'Legacy permissions and cost limits',
        'No permission bypass, credentials, model settings or budget carry over. Restricted inference '
        'needs a separate grant and stops if billing is unclear.')
    return result


def convert(data, choices):
    """Recompute the review from the exact bytes before accepting decisions."""
    plan = preview(data)
    graph.shape(choices, 'sha256 name inputs prompt fields accepted', 'Import decisions')
    graph.require(choices['sha256'] == plan['sha256'], 'Source changed. Review the file again.')
    graph.require(choices['accepted'] == [r['id'] for r in plan['review']],
                  'Review each change and exclusion before creating a draft.')
    labels = choices['inputs']
    expected = [spec['name'] for spec in plan['inputs']]
    graph.require(type(labels) is list and (labels == expected if expected else len(labels) == 1)
                  and all(graph.string(s) and s.isprintable() for s in labels),
                  'Confirm the text inputs or supply a missing input label.')
    name = choices['name']
    graph.require(graph.string(name) and len(name) <= 120 and name.isprintable() and name == name.strip(),
                  'Enter a printable Cycle name of up to 120 characters without outer spaces.')
    fields = choices['fields']
    graph.require(type(fields) is list and 1 <= len(fields) <= 50 and all(map(graph.slug, fields))
                  and len(set(fields)) == len(fields), 'Choose 1–50 distinct output field IDs.')
    graph.require(graph.string(choices['prompt']) and '\0' not in choices['prompt'],
                  'Supply an agent prompt.')
    privacy.screen(choices)
    privacy.screen(dict.fromkeys(fields))
    nodes, wires = [], []
    for index, label in enumerate(labels):
        port = 'Input' + str(index+1)
        nodes.append(examples.node(port, label, 'input', 0, 60+index*155))
        wires.append((port, 'Draft', port))
    nodes.append(examples.node('Draft', 'Generate reply', 'agent', 1, 60+(len(labels)-1)*155//2,
                               'object', prompt=choices['prompt'], fields=list(fields)))
    draft = examples.cycle(choices['name'], nodes, wires)
    privacy.screen(draft)
    return dict(graph=draft, original=legacy.inspect_job(data), choices=choices,
                review=plan['review'], sha256=plan['sha256'], enabled=False, schedule=None)
