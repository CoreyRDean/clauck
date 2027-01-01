"""Look up an exact starting value on this Mac. Never infer approval from equal text."""
import os
import re

import engine
import graph
import inspection
import rerun_node

_ERRORS = (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError, OverflowError)


def _record(run, plan, key):
    """Check this occurrence and its actual incoming versions without running any step."""
    state = run['states'][key]
    incoming = plan.inputs(run['states'], key)
    graph.require(state['status'] == 'completed' and incoming and state['versions'] == incoming[1]
                  and state['version'] == graph.digest([run['id'], key, state['attempts'],
                                                        state['versions'], state['output']])
                  and graph.matches(state['output'], plan.nodes[key]['out']), 'Unverified step.')
    return state, incoming[0]


def _from_input(run, plan, gate, roots):
    """Follow used ports only. A sibling or skipped input cannot establish the link."""
    visited, pending = set(), [gate]
    while pending:
        key = pending.pop()
        if key in visited:
            continue
        visited.add(key)
        state, _ = _record(run, plan, key)
        if key in roots and state['output'] == run['inputs'][key]:
            return True
        pending.extend(source for source, port, _ in plan.edges[key]
                       if port in state['versions'] and
                       run['states'][source].get('version') == state['versions'][port])
    return False


def _decision(run, key, state):
    """Local approval for this occurrence, immediately after completion."""
    events = [e for e in run['events'] if e['node'] == key and e['event'] == 'approve'
              and e.get('version') == state['version'] and e.get('graph') == run['digest']
              and e.get('actor') == 'local operator']
    if len(events) != 1:
        return None
    seq = events[0]['seq']
    if type(seq) is not int or not 1 < seq <= len(run['events']) or run['events'][seq - 1] is not events[0]:
        return None
    completed = run['events'][seq - 2]
    if (completed['node'], completed['event'], completed.get('version')) != (key, 'completed', state['version']):
        return None
    return seq


def _approval(run, roots):
    """One final text, approved directly or read verbatim from an approved object.

    Do not infer a decision across a formatter, a join, a form or another export.
    This says nothing about other runs, delivery, or the truth of the text.
    """
    if run['status'] != 'completed' or run.get('needsBaseline') or run.get('needsRecovery'):
        return None
    plan = engine._Plan.for_run(run)
    ends = graph.result_ports(run['graph'])
    if len(ends) != 1:
        return None
    key = ends[0]
    text = run['states'][key].get('output')
    if type(text) is not str or not text.strip():
        return None
    field = None
    seen = set()
    while key not in seen:
        seen.add(key)
        node = plan.nodes[key]
        state, values = _record(run, plan, key)
        kind, config = node['kind'], node['config']
        value = state['output']
        if kind == 'human':
            if 'form' in config or len(values) != 1 or next(iter(values.values())) != value:
                return None
            if field is not None:
                if type(value) is not dict or value.get(field) != text:
                    return None
            elif value != text:
                return None
            seq = _decision(run, key, state)
            if seq is None or not _from_input(run, plan, key, roots):
                return None
            return dict(node=key, label=node['label'], seq=seq, field=field,
                        text=text, version=state['version'])
        if len(values) != 1 or len(plan.edges[key]) != 1:
            return None
        source, port, _ = plan.edges[key][0]
        before = values[port]
        if kind == 'script' and config['op'] == 'field' and field is None:
            field = config['arg']
            if type(before) is not dict or before.get(field) != value:
                return None
        elif (kind == 'cycle' or (kind == 'script' and config['op'] == 'identity')
              or (kind == 'check' and config['op'] == 'result')):
            if value != before:
                return None
        else:
            return None
        key = source


def result_approvals(run):
    """Local display only. Bind the decision to an actual result and its version.

    No second copy of the output or starting values. Never infer delivery.
    """
    if (run['status'] != 'completed' or run.get('needsBaseline') or run.get('needsRecovery')
            or not run.get('finalOutputs')):
        return []
    try:
        proofs = []
        for item in run.get('reviewedFiles', []):
            archive = item['archive']
            gate, output = archive['gate'], archive['node']
            state, source = run['states'][gate], run['states'][output]
            seq = _decision(run, gate, state)
            if (seq and state['status'] == source['status'] == 'completed'
                    and state['output'] == source['output'] and source['output']['sha256'] == archive['sha256']):
                proofs.append(dict(node=gate, version=state['version'], seq=seq,
                                   output=output, outputVersion=source['version']))
        if not proofs and len(run['finalOutputs']) == 1:
            output = run['finalOutputs'][0]['node']
            if type(run['states'][output].get('output')) is not str:
                return []
            roots = {n['id'] for n in run['graph']['nodes'] if n['kind'] == 'input' and n['id'] in run['inputs']}
            found = _approval(run, roots)
            if found and graph.result_ports(run['graph']) == [output]:
                proofs.append(dict(node=found['node'], version=found['version'], seq=found['seq'],
                                   field=found['field'], output=output, outputVersion=run['states'][output]['version']))
        return proofs
    except _ERRORS:
        # A disputed link must never become a positive display claim.
        return []


def _match(studio, key, value):
    run, seal = rerun_node._snapshot(studio.engine, key)
    roots = [n for n in run['graph']['nodes'] if n['kind'] == 'input' and n['out'] == 'text'
             and run['inputs'].get(n['id']) == value]
    if not roots:
        return None
    summary = inspection.activity(run)
    row = {key: summary[key] for key in ('id', 'name', 'version', 'status', 'digest', 'when', 'seq')}
    row['exception'] = any(e['event'] == 'review-exception' for e in run['events'])
    row['inputs'] = [n['label'] for n in roots]
    if os.path.lexists(studio.engine._path(key).with_suffix('.fork')):
        # Recheck on a second read too. A missing source is an incomplete search,
        # never evidence that a corrected copy supersedes another approval.
        original = rerun_node.origin(studio.engine, key)
        if original['step'] == rerun_node.CORRECTION:
            row['correction'] = dict(id=original['parent'], changed=[v['key'] for v in original['changed']],
                                     labels=[v['label'] for v in original['changed']])
            seal = graph.digest([seal, original['checksum'], row['correction']])
    row['checkpoint'] = seal
    row['approval'] = _approval(run, {n['id'] for n in roots})
    return row


def request(studio, data):
    """Only a deliberate second read returns the exact copy. No durable query index."""
    value = data.get('value')
    graph.require(graph.string(value) and len(value.encode('utf-8')) <= graph.LIMIT,
                  'Enter a complete text value from the starting inputs.')
    if 'id' in data:
        graph.shape(data, 'id checkpoint value', 'Selected input match')
        try:
            row = _match(studio, data['id'], value)
        except _ERRORS:
            row = None
        graph.require(row and row['checkpoint'] == data['checkpoint'] and row['approval'],
                      'The result changed or cannot be verified. Search again.')
        return row['approval']
    graph.shape(data, 'value', 'Find by input')
    matches, warnings = [], []
    # Do not report a clean miss when a committed run is absent from the scan.
    try:
        names = list(studio.runs.iterdir())
    except OSError:
        return dict(matches=[], incomplete=True)
    records = {p.stem for p in names if p.suffix == '.head' and re.fullmatch('[a-f0-9]{32}', p.stem)}
    for path in studio.snapshots(studio.runs, warnings):
        records.discard(path.stem)
        try:
            row = _match(studio, path.stem, value)
            if row:
                if row['approval']:
                    del row['approval']['text']
                matches.append(row)
        except _ERRORS:
            warnings.append('unavailable')
    return dict(matches=matches, incomplete=bool(warnings or records))
