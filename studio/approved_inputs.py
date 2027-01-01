"""Select one previously approved text per plain input. Window only, no new journal or grants."""
import os
import re

import engine
import graph
import inspection
import intake
import rerun_node
import run_lookup
import run_outputs

_ERROR = 'Studio could not verify this result. Choose the approved text again or use an edited copy.'
_HEX = re.compile('[0-9a-f]{64}')


def _record(studio, key, *, preview=False):
    run, seal = rerun_node._snapshot(studio.engine, key)
    files = run_outputs.index(run)
    if len(files) != 1 or not files[0]['name'].endswith('.txt'):
        return None
    roots = {n['id'] for n in run['graph']['nodes'] if n['kind']=='input' and n['id'] in run['inputs']}
    proof = run_lookup._approval(run, roots)
    if not proof:
        return None
    gate = proof['node']
    plan = engine._Plan.for_run(run)
    state = run['states'][gate]
    producer, = [source for source, port, _ in plan.edges[gate] if port in state['versions']
                 and run['states'][source].get('version') == state['versions'][port]]
    source = run['states'][producer]
    graph.require(graph.encode(source['output']) == graph.encode(state['output']), _ERROR)
    output = files[0]['node']
    text = proof.pop('text')
    raw = text.encode()
    graph.require(run['states'][output]['output'] == text and len(graph.encode(text)) <= graph.LIMIT, _ERROR)
    if preview:
        # A list row is a lead. Before showing or using its text, audit the journal
        # and rebuild the actual declared output. Never read an editable copy.
        graph.require(run_outputs._files(run) == {files[0]['name']:raw}, _ERROR)
    parent = None
    if os.path.lexists(studio.engine._path(key).with_suffix('.fork')):
        prior = rerun_node.origin(studio.engine, key)
        parent = dict(run=prior['parent'], checkpoint=prior['checksum'])
    item = inspection.activity(run)
    row = {k:item[k] for k in ('id','digest','name','version','seq','when')}
    row.update(checkpoint=seal, output=output, outputVersion=run['states'][output]['version'],
               label=plan.nodes[output]['label'], bytes=len(raw), sha256=graph._digest_bytes(raw),
               decision=proof, producer=dict(node=producer, label=plan.nodes[producer]['label'],
                                            version=source['version']),
               parent=parent, exception=any(e['event']=='review-exception' for e in run['events']))
    row['revision'] = graph.digest(row)
    return row, text


def _list(studio):
    # As in Find by input, never imply a complete search when a saved journal
    # or its current checkpoint couldn't be read. No durable index of decisions.
    warnings, matches = [], []
    try:
        known = {p.stem for p in studio.runs.iterdir() if p.suffix=='.head' and
                 re.fullmatch('[a-f0-9]{32}',p.stem)}
        paths = studio.snapshots(studio.runs,warnings)
    except OSError:
        return dict(matches=[], incomplete=True)
    for path in paths:
        known.discard(path.stem)
        try:
            record = _record(studio,path.stem)
            if record:
                matches.append(record[0])
        except run_lookup._ERRORS:
            warnings.append('unavailable')
    matches.sort(key=lambda row:(row['when'],row['id']), reverse=True)
    return dict(matches=matches, incomplete=bool(known or warnings))


def _select(studio, key, revision, target, digest, occurrence):
    try:
        graph.require(type(key) is str and type(digest) is str and _HEX.fullmatch(digest)
                      and graph.slug(target) and occurrence != key, _ERROR)
        studio.engine._path(occurrence)
        row, text = _record(studio,key,preview=True)
        graph.require(row['revision']==revision, _ERROR)
    except run_lookup._ERRORS:
        raise ValueError(_ERROR) from None
    # A consistency check on a local choice. Never grants access to a run or a tool.
    binding = graph.digest(['approved-text/1',revision,digest,target,occurrence])
    return dict(record=row, text=text, selection=dict(id=key,revision=revision,binding=binding))


def request(studio, data):
    if not data:
        return _list(studio)
    graph.shape(data,'id revision target digest occurrence','Approved text')
    return _select(studio,data['id'],data['revision'],data['target'],data['digest'],data['occurrence'])


def check(studio,g,data,inputs):
    """Recheck selected bytes for a fresh start, including a queued start."""
    choices = data['approvedText']
    raw = data.get('rawInputs')
    roots = graph.input_nodes(g)
    graph.require(type(choices) is dict and choices and type(raw) is dict and choices.keys() <= roots.keys()
                  and 'occurrence' in data, _ERROR)
    collections = intake.collection_inputs(engine._Plan(g))
    graph.check_aggregate(inputs)
    digest = graph.digest(g)
    for key, choice in choices.items():
        graph.shape(choice,'id revision binding','Approved text selection')
        graph.require(key not in collections and roots[key]['out']=='text', _ERROR)
        result = _select(studio,choice['id'],choice['revision'],key,digest,data['occurrence'])
        graph.require(choice==result['selection'] and inputs.get(key)==raw.get(key)==result['text'], _ERROR)
