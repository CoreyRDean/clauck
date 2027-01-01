"""Project a checked Studio journal. No file, provider, graph or grant operations.

Count prepared replies, even in attempts later replaced or interrupted. A successful
receipt proves neither delivery to the model nor use in a decision. Byte ranges
are half-open UTF-8 offsets in the original selection, independent of reply sizes.
"""
from collections import defaultdict
import json
import re

import audit
import graph
import privacy
import source_checks


_WORK = {'search_web', 'list_files', 'read_file', 'write_file', 'search_files'}
_END = {'inference', 'error', 'interrupted'}
_NODE = re.compile(r'[A-Za-z0-9_./:-]+')
_ID = re.compile(r'S[1-8]/[^\\:\x00-\x1f\x7f]+')
_INDEX = re.compile(r'The operator selected ([1-9][0-9]{0,5}) local documents\.')


def _safe(value, pattern):
    if type(value) is not str or not pattern.fullmatch(value) or source_checks._PATH.search(value):
        return False
    try:
        privacy.screen(value)
        return True
    except ValueError:
        return False


def _inventory(first):
    """Read only the full, digest-matched inventory in a creation receipt."""
    initial = first.get('initialEvidence')
    if not initial:
        return {}
    text = initial['text']
    count = int(re.match(r'Local byte verification\. Verified all (\d+) selected documents', text)[1])
    expected = re.search(r'\nDocument inventory SHA-256 ([0-9a-f]{64}) ', text)[1]
    rows = []
    prefix = ''
    for line in text.split('Selected ID, bytes, SHA-256\n', 1)[1].split('\n'):
        if line.startswith('Folder prefix '):
            prefix = json.loads(line[len('Folder prefix '):])
        elif line.startswith('"'):
            name, size, digest = line.rsplit(' ', 2)
            rows.append(dict(id=prefix + json.loads(name), bytes=int(size), sha256=digest))
    if (not count or len(rows) != count or len({r['id'] for r in rows}) != count
            or graph.digest(rows) != expected):
        raise ValueError
    return {r['id']: r['bytes'] for r in rows}


def _selection(run, events, omit):
    if not run.get('reference'):
        return 0, True, {}
    try:
        sizes = _inventory(events[0])
    except (AttributeError, KeyError, IndexError, TypeError, ValueError):
        sizes = {}
        omit('The saved byte inventory could not be verified.')
    counts = []
    for value in run.get('inputs', {}).values():
        units = value.get('units') if type(value) is dict else None
        if type(units) is list and len(units) == 1 and type(units[0]) is dict:
            row = units[0]
            if row.get('name') == 'Local-references.md' and type(row.get('text')) is str:
                match = _INDEX.match(row['text'])
                if match:
                    counts.append(int(match[1]))
    if sizes and (not counts or counts == [len(sizes)]):
        return len(sizes), True, sizes
    if not sizes and len(counts) == 1:
        return counts[0], True, {}
    omit('The number of selected originals is unknown. Zero is a placeholder.')
    return 0, False, {}


def _coverage(events, sizes, known, omit):
    listed, uncertain = set(), set()
    spans = defaultdict(list)
    for event in events:
        if event['kind'] != 'originals' or not event['ok']:
            continue
        for row in event['results']:
            name = row['id']
            if 'bytes' in row:
                listed.add(name)
                if sizes.setdefault(name, row['bytes']) != row['bytes']:
                    uncertain.add(name)
            elif row['start'] < row['end']:
                spans[name].append((row['start'], row['end']))
    total = full = 0
    for name, intervals in spans.items():
        previous = covered = 0
        for start, end in sorted(intervals):
            covered += max(0, end - max(previous, start))
            previous = max(previous, end)
        total += covered
        if previous > sizes.get(name, previous):
            uncertain.add(name)
        if name not in uncertain and covered == sizes.get(name):
            full += 1
    if uncertain:
        omit('Conflicting file sizes or byte ranges prevent a full coverage count for some originals.')
    if spans.keys() - sizes.keys():
        omit('Some original sizes are unknown. Full coverage requires a known size.')
    return dict(selectedKnown=known, listed=len(listed), excerpted=len(spans), bytes=total, full=full)


# Only a complete, delimited quote can be compared with a reply digest.
# Never infer which part of a paraphrase was read. Do not reopen any files.
_QUOTE = re.compile(r'^(?:[-*] )?(S[1-8]/[^\r\n]{1,512}?) \[([0-9]{1,8}), ?([0-9]{1,8})\):? (.+)$')
_WRAPPERS = {'“':'”', '"':'"', chr(96):chr(96)}


def _quotes(value):
    """Read supported citation formats in field order. Bound work per output."""
    from itertools import islice
    budget, visited, todo = 262144, 0, [(value, '$')]
    while todo and visited < 2048 and budget > 0:
        item, field = todo.pop()
        visited += 1
        if type(item) in (list, dict):
            if type(item) is dict and type(item.get('id')) is str and type(item.get('text')) is str and (
                    type(item.get('start')) is int and type(item.get('end')) is int):
                yield (item['id'], item['start'], item['end']), item['text'], field + '.text', None
                continue
            pairs = item.items() if type(item) is dict else enumerate(item)
            children = []
            for name, part in islice(pairs, 2048 - visited - len(todo)):
                if type(name) is int:
                    suffix = f'[{name}]'
                elif graph.slug(name) and _safe(name, _NODE):
                    suffix = '.' + name
                else:
                    suffix = f'[field {len(children) + 1}]'
                children.append((part, field + suffix))
            todo.extend(reversed(children))
        elif type(item) is str:
            if len(item) > budget:
                break
            budget -= len(item)
            for number, line in enumerate(item.split('\n'), 1):
                hit = _QUOTE.fullmatch(line)
                if hit:
                    name, start, end, text = hit.groups()
                    yield (name, int(start), int(end)), text, field, number


def quote_checks(run, plan, trace):
    """Local display only. Compare Agent output to its own current attempt.

    Return no text, hashes or inferred citations. An input can show these
    results only when it was bound to this exact version of the Agent output.
    """
    if not run.get('reference'):
        return {}
    import hashlib
    import engine
    rows = {}
    try:
        checked = False
        starts = {}
        for event in run['events']:
            key = event['node']
            if event['event'] == 'started':
                starts[key] = event
            if (event['event'] != 'inference' or event.get('role') != 'agent'
                    or not event.get('evidence') or not trace.get(key, {}).get('verified')):
                continue
            state = run['states'][key]
            if (event['attempt'] != state['attempts'] or starts[key]['versions'] != state['versions']
                    or event['configuration'] != graph.digest(plan.nodes[key]['config'])
                    or not engine.uses_references(run, plan, key)):
                continue
            probes = []
            for (name, start, end), text, field, line in _quotes(state['output']):
                if (0 <= start < end <= 16 * 1024**2 and len(text) <= 8194 and len(name) <= 515
                        and _safe(name, _ID)):
                    probes.append(((name, start, end), text, field, line))
                if len(probes) == 8:
                    break
            if not probes or event['response'] != graph.digest(state['output']):
                continue
            if not checked:
                audit.reference_trace(run, plan)
                checked = True
            saved = defaultdict(list)
            for number, call in enumerate(event['evidence'], 1):
                if call['tool'] in ('read_source', 'search_sources') and 'error' not in call:
                    for span in call['results']:
                        mark = span['id'], span['start'], span['end']
                        saved[mark].append((call['tool'], number, span['sha256']))
            matches = []
            for mark, text, field, line in probes:
                name, start, end = mark
                variants = [text]
                if line and len(text) > 1 and _WRAPPERS.get(text[0]) == text[-1]:
                    variants.append(text[1:-1])
                hashes = {hashlib.sha256(raw).hexdigest() for raw in (v.encode() for v in variants)
                          if len(raw) == end - start}
                # Prefer a read over a search for the very same bytes.
                receipts = sorted(saved.get(mark, ()))
                result = dict(id=name, start=start, end=end, status='missing',
                              field=field, line=line, attempt=event['attempt'])
                if receipts:
                    result.update(status='different')
                    if len({digest for _, _, digest in receipts}) > 1:
                        result.update(status='conflict')
                    else:
                        for tool, number, digest in receipts:
                            if digest in hashes:
                                result.update(status='read' if tool == 'read_source' else 'search', call=number)
                                break
                matches.append(result)
            rows[key] = matches
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
        # Inconsistent or legacy evidence cannot justify a positive badge.
        return {}
    return rows


def summarize(run: dict, key: str = '') -> dict:
    """Filter by exact expanded node path. Selection is always run-wide."""
    events = run['events']
    notes = {}
    omit = lambda message: notes.setdefault(message, None)
    selected, known, sizes = _selection(run, events, omit)
    history = []
    groups = defaultdict(list)
    starts = {}
    terminals = {}
    active = {}
    for event in events:
        node = event.get('node', '')
        if key and node != key:
            continue
        kind = event.get('event')
        identity = node, event.get('attempt')
        if kind == 'started':
            starts[identity] = event
            active[node] = identity
        elif kind in _END:
            # Work-only interruptions can omit the attempt number.
            current = active.pop(node, None)
            if kind == 'interrupted' and 'attempt' not in event and current:
                identity = current
            terminals[identity] = event
            if 'evidence' in event:
                groups[identity].append(event)
            elif kind == 'interrupted' and run.get('reference'):
                omit('An interrupted attempt has no saved source summary.')
        elif kind in ('work-tool', 'reference'):
            groups[identity].append(event)
        if event.get('mcpCalls'):
            omit('Separate MCP activity is outside these three tool counts.')

    for identity, records in groups.items():
        node, attempt = identity
        if not _safe(node, _NODE) or type(attempt) is not int or attempt < 1:
            omit('An invalid or sensitive tool location was omitted.')
            continue
        start = starts.get(identity, {})
        versions = {name: digest for name, digest in start.get('versions', {}).items()
                    if _safe(name, _NODE) and audit.digest(digest)}
        terminal = terminals.get(identity, {})
        loc = dict(node=node, attempt=attempt, versions=versions, outcome=terminal.get('event', 'unknown'))
        for field in ('request', 'response', 'configuration'):
            if audit.digest(terminal.get(field)):
                loc['inference' + field.title() + 'Digest'] = terminal[field]
        prepared = []
        for event in records:
            try:
                kind = event['event']
                seq = event['seq']
                if type(seq) is not int or seq < 1:
                    raise ValueError
                if kind == 'work-tool':
                    record = event['record']
                    tool, size = record['tool'], record['bytes']
                    if tool == 'open_task' and 'research' in start.get('workTools', {}):
                        continue  # Original assignment delivery, not evidence.
                    if (tool not in _WORK or type(record['ok']) is not bool or
                            type(size) is not int or size < 0 or type(event['ordinal']) is not int):
                        raise ValueError
                    row = dict(loc, seq=seq, ordinal=event['ordinal'], tool=tool, bytes=size,
                               kind='web' if tool == 'search_web' else 'files',
                               ok=record['ok'] and size > 0, operationOk=record['ok'])
                    for field in ('arguments', 'response'):
                        if audit.digest(record.get(field)):
                            row[field + 'Digest'] = record[field]
                    if not size:
                        omit('A tool prepared no reply for delivery. An operation may still have taken effect.')
                    history.append(row)
                    continue
                if kind == 'reference':
                    calls = [event['record']]
                    first = event['ordinal']
                    if type(first) is not int or first != len(prepared) + 1:
                        raise ValueError
                    prepared.extend(calls)
                elif prepared:
                    if prepared != event['evidence']:
                        omit('A terminal summary differs from the original checkpoints. Only checkpoints were counted.')
                    continue
                else:
                    # Legacy runs have only the terminal reader snapshot.
                    calls, first = event['evidence'], 1
                # A zero-byte budget rejection is valid only in its prefix.
                # Checked journals already enforce consistency across calls.
                verify = prepared if kind == 'reference' and not calls[0].get('bytes') else calls
                audit.reference_evidence(verify, start.get('workTools'))
                for index, record in enumerate(calls, first):
                    rows = record.get('results', [])
                    if any(not _safe(r['id'], _ID) for r in rows):
                        raise ValueError
                    count = sum(r['end'] - r['start'] for r in rows if 'end' in r)
                    row = dict(loc, seq=seq, ordinal=index, kind='originals', tool=record['tool'],
                               ok='error' not in record, bytes=record['bytes'], passageBytes=count,
                               results=[r.copy() for r in rows], terminalOnly=kind != 'reference')
                    if 'sha256' in record:
                        row['responseDigest'] = record['sha256']
                    if 'query_sha256' in record:
                        row['queryDigest'] = record['query_sha256']
                    history.append(row)
            except (KeyError, ValueError, TypeError, AttributeError):
                omit('Some malformed or sensitive tool records were omitted.')

    history.sort(key=lambda e: (e['seq'], e['ordinal']))
    report = {name: dict(attempted=0, succeeded=0, failed=0) for name in ('web', 'files', 'originals')}
    for event in history:
        summary = report[event['kind']]
        summary['attempted'] += 1
        summary['succeeded' if event['ok'] else 'failed'] += 1
    if history:
        omit('Counts describe saved tool replies. Delivery, reading and use in a claim are unverified.')
    if report['web']['attempted']:
        omit('These counts omit queries, URLs and result text. Agent tools shows successful Agent searches. A search does not prove a page was opened.')
    if report['files']['attempted']:
        omit('Working-file receipts contain no paths or contents. They are separate from the selected originals.')
    coverage = _coverage(history, sizes, known, omit)
    if selected or report['originals']['attempted']:
        omit('Selection and listing provide no passages. Read and search spans record prepared UTF-8 bytes, not the source text.')
    if not coverage['excerpted'] and run.get('reference'):
        omit('No nonempty original passages were recorded in this scope.')
    return dict(report, selected=selected, coverage=coverage, events=history, omissions=list(notes))
