"""Version 1 compares a declared plan or marked document with a separate approved input."""
import unicodedata

import structured
from graph import LIMIT, check_aggregate, encode, require, slug, string


def _list(item):
    return dict(type='array', items=item)


def _shape(**fields):
    return dict(type='object', required=list(fields), additionalProperties=False, properties=fields)


def schema(document=False, policy=False, evidence=False):
    """The Agent's submission. Report terms live in the document, never in a summary field."""
    def text():
        return dict(type='string')

    fields = dict(revision=text())
    if document:
        fields['document'] = text()
    else:
        fields['requirements'] = _list(_shape(id=text(), text=text()))
        fields['tests'] = _list(_shape(id=text(), requirements=_list(text()), expected=text(),
                                       method=dict(type='string', enum=['manual', 'automated'])))
        if evidence:
            fields['evidence'] = _list(_shape(id=text(), test=text(), revision=text(), observation=text()))
    if policy:
        fields['policy'] = text()
    return _shape(**fields, conflicts=_list(text()))


def _conforms(actual, wanted):
    kind = wanted['type']
    if actual.get('type') != kind:
        return False
    if kind == 'array':
        return _conforms(actual['items'], wanted['items'])
    if kind == 'object':
        fields = actual['properties']
        return fields.keys() == wanted['properties'].keys() and all(
            _conforms(fields[k], v) for k, v in wanted['properties'].items())
    return True


def declared(key, candidate):
    props = candidate.get('properties', {})
    require(_conforms(candidate, schema('document' in props, 'policy' in props, 'evidence' in props)),
            key + ': choose the structured output for a test plan or a document. Include revision and conflicts.')


def _rows(data, field, side):
    rows = data.get(field)
    require(type(rows) is list and rows, f'{side} needs a nonempty {field} list.')
    index = {}
    for number, row in enumerate(rows, 1):
        require(type(row) is dict and slug(row.get('id')), f'{side} {field} row {number} needs a valid ID.')
        key = row['id']
        require(key not in index, f'{side} repeats {key} in {field}.')
        index[key] = row
    return index


def _check_list(data, field, expected, side):
    rows = _rows(data, field, side)
    for key in expected:
        require(key in rows, f'{side} is missing {key} in {field}. Check for an incomplete section.')
    for key, row in rows.items():
        require(key in expected, f'{side} has an unapproved ID {key} in {field}.')
        baseline = expected[key]
        require(row.keys() == baseline.keys(), f'{side} has different fields for {key} in {field}.')
        for name, value in baseline.items():
            if name == 'requirements':
                _links(key, row[name], side)
                same = set(row[name]) == set(value)
            else:
                same = row[name] == value
            require(same, f'{side} changed {field} / {key} / {name}. Compare the approved input.')


def _links(key, links, side):
    require(type(links) is list and links and all(map(slug, links)) and len(set(links)) == len(links),
            f'{side} test {key} needs distinct requirement IDs.')


def baseline(record, contract=None):
    """Run before reserving an author turn and again when comparing the actual inputs."""
    require(type(record) is dict and string(record.get('revision')), 'Supply a separately approved revision.')
    document = 'terms' in record
    policy, evidence = 'policy' in record, 'evidence' in record
    keys = {'terms'} if document else {'requirements', 'tests'}
    if not document and evidence:
        keys.add('evidence')
    if policy:
        require(string(record['policy']), 'The approved policy is blank.')
        keys.add('policy')
    require(record.keys() == keys | {'revision'}, 'Check the fields of the approved plan or document terms.')
    if contract is not None:
        require(_conforms(contract['schema'], schema(document, policy, evidence)),
                'The author format cannot carry all approved fields. Update its output format first.')
    field = 'terms' if document else 'requirements'
    needs = _rows(record, field, 'Approved input')
    for key, row in needs.items():
        require(row.keys() == {'id','text'} and string(row['text']),
                f'Approved {field} / {key} needs exact text.')
        if document:
            require(row['text'].splitlines() == [row['text']], f'Approved term {key} must fit on one line.')
    indexed = {field: needs}
    if document:
        return indexed
    tests = indexed['tests'] = _rows(record, 'tests', 'Approved input')
    covered = set()
    for key, row in tests.items():
        require(row.keys() == {'id', 'requirements', 'expected', 'method'} and string(row['expected'])
                and row['method'] in ('manual', 'automated'), f'Check the approved outcome and method for {key}.')
        _links(key, row['requirements'], 'Approved')
        for ref in row['requirements']:
            require(ref in needs, f'Approved test {key} cites unknown requirement {ref}.')
            covered.add(ref)
    for ref in needs:
        require(ref in covered, f'No approved test covers {ref}.')
    if evidence:
        indexed['evidence'] = _rows(record, 'evidence', 'Approved input')
        for key, row in indexed['evidence'].items():
            require(row.keys() == {'id','test','revision','observation'} and slug(row['test'])
                    and row['test'] in tests and row['revision'] == record['revision'] and string(row['observation']),
                    f'Approved evidence {key} needs a current test, revision and observation.')
    return indexed


def preflight(record, contract):
    """Check that at least one exact answer can fit the contract and the two Check inputs."""
    indexed = baseline(record, contract)
    candidate = dict(record, conflicts=[])
    output = contract['schema']
    if 'terms' in indexed:
        terms = indexed['terms']
        del candidate['terms']
        spec = output['properties']['document']
        if 'const' in spec or 'enum' in spec:
            viable = []
            for body in ([spec['const']] if 'const' in spec else spec['enum']):
                if structured.matches(body, spec):
                    try:
                        _document(body, terms)
                    except ValueError:
                        continue
                    viable.append(body)
            require(viable, 'No permitted document contains the exact approved terms.')
            candidate['document'] = min(viable, key=lambda body: len(encode(body)))
        else:
            body = '\n'.join(f"[{key}] {row['text']}" for key, row in terms.items())
            width = spec.get('minLength', 0)
            require(width <= LIMIT, 'The minimum document size exceeds 2 MB.')
            if width > len(body):
                body += '\n' + ' ' * (width - len(body) - 1)
            candidate['document'] = body
    reason = structured.problem(candidate, output)
    require(not reason, 'The approved content cannot fit the author output format. ' + reason)
    try:
        check_aggregate(dict(approved=record, draft=candidate))
    except ValueError as error:
        raise ValueError('The approval and shortest matching draft exceed 2 MB. Split the material first.') from error


def _document(body, terms):
    require(string(body), 'Draft needs a document.')
    lines = {}
    for line in body.splitlines():
        prefix, bracket, _ = line.partition('[')
        if not bracket:
            continue
        # Do not let a BOM, zero-width separator or bidi control hide a duplicate.
        # Check the prefix only. The approved literal must still match byte for byte.
        if prefix:
            if all(c.isspace() or unicodedata.category(c) in ('Cf', 'Cc', 'Mn', 'Me') for c in prefix):
                raise ValueError('Remove indentation or invisible characters before a document term marker.')
            continue
        marker, split, value = line[1:].partition('] ')
        require(split and slug(marker) and marker in terms, 'The document contains an unknown or incomplete term marker.')
        require(marker not in lines, f'The document repeats term {marker}.')
        lines[marker] = value
    for key, row in terms.items():
        require(key in lines, f'Document is missing [{key}]. Check for an incomplete section.')
        require(lines[key] == row['text'], f'Document changed [{key}]. Compare the exact approved line.')


def compare(values):
    approved = values.get('approved')
    indexed = baseline(approved)
    draft = values.get('draft')
    require(type(draft) is dict, 'The author did not supply a draft.')
    require(draft.get('revision') == approved['revision'], 'The draft names a different revision. Review the current approval.')
    require(draft.get('conflicts') == [], 'Resolve all reported conflicts and supply an empty conflicts list.')
    if 'policy' in approved:
        require(draft.get('policy') == approved['policy'], 'The draft changed the approved policy.')
    keys = set(approved) | {'conflicts'}
    if 'terms' in indexed:
        keys = (keys - {'terms'}) | {'document'}
        _document(draft.get('document'), indexed['terms'])
    else:
        for field, expected in indexed.items():
            _check_list(draft, field, expected, 'Draft')
    require(keys == draft.keys(), 'The draft includes different fields from the approved scope.')
    result = {field: len(rows) for field, rows in indexed.items()}
    if 'tests' in indexed:
        result['manual'] = sum(t['method'] == 'manual' for t in indexed['tests'].values())
    return result
