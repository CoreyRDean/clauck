"""Build and inspect deterministic local evidence archives. Never extract or dispatch."""
import argparse
import hashlib
import io
import re
from pathlib import Path
import zipfile

import graph
import privacy


# The editor, local builder check and archive producer share this contract.
DOCUMENT_NAMES = dict(
    pattern=r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.(?:md|txt|json)',
    reserved=['START-HERE.md', 'manifest.json'],
    hint='Use a name like 00-START.md, Notes.txt or Data.json. Start with a letter or digit. '
         'Use up to 64 ASCII letters, digits, underscores or hyphens before the extension.',
    maximum=128,
)


class DocumentError(ValueError):
    def __init__(self, filename, issue):
        self.filename = filename
        super().__init__(repr(filename[:72]) + ' ' + issue)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def packet(files):
    buffer = io.BytesIO()
    names = {k.casefold() for k in files}
    graph.require(len(names)==len(files) and 'manifest.json' not in names, 'Colliding or reserved archive name')
    entries = dict(files)
    entries['manifest.json'] = graph.encode({k: sha(v) for k, v in files.items()})
    with zipfile.ZipFile(buffer, 'w') as z:
        for name in sorted(entries):
            z.writestr(zipfile.ZipInfo(name), entries[name])
    return buffer.getvalue()


def verify(raw, pin):
    graph.require(sha(raw) == pin, 'Archive digest mismatch')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        graph.require('manifest.json' in names and len(names) == len(set(names)) <= 512, 'Invalid inventory')
        graph.require(all(i.compress_type == zipfile.ZIP_STORED and i.file_size <= len(raw)
                          and i.filename.isascii() and i.filename.replace('.', '').replace('-', '').replace('_', '').isalnum()
                          and '..' not in i.filename for i in z.infolist()), 'Unexpected archive entry')
        files = {name: z.read(name) for name in names}
    manifest = graph.loads(files.pop('manifest.json'))
    graph.require(manifest == {name: sha(content) for name, content in files.items()},
                  'Manifest does not match contents')
    graph.require(packet(files) == raw, 'Noncanonical archive')
    return files


def bundle(values):
    privacy.screen(values)
    graph.bundle_ports(values)
    files = {key + '.json': graph.encode(value) for key, value in values.items()}
    files['START-HERE.md'] = ('# Private handoff\n\nOpen the JSON files as text. '
                             'This packet confers no authority to act.\n\n' +
                             '\n'.join('- ' + name for name in sorted(files)) + '\n').encode()
    raw = packet(files)
    pin = sha(raw)
    graph.require(verify(raw, pin) == files, 'Offline reopening failed')
    return dict(sha256=pin, bytes=len(raw), documents=values), raw


def document_map(raw, ports):
    import gates
    config = graph.loads(raw)
    graph.shape(config,'version documents','Document map')
    docs = config['documents']
    graph.require(type(config['version']) is int and config['version']==1
                  and type(docs) is dict and 1<=len(docs)<=DOCUMENT_NAMES['maximum'],
                  'Use 1 to 128 documents and version 1')
    reserved = {name.lower() for name in DOCUMENT_NAMES['reserved']}
    names = set()
    for filename, path in docs.items():
        if not re.fullmatch(DOCUMENT_NAMES['pattern'], filename):
            raise DocumentError(filename, 'is not a supported filename. ' + DOCUMENT_NAMES['hint'])
        if filename.lower() in reserved:
            raise DocumentError(filename, 'is added automatically. Choose another filename.')
        if filename.lower() in names:
            raise DocumentError(filename, 'is already in this ZIP. Choose a different name, '
                                'even on a Mac that distinguishes uppercase and lowercase.')
        names.add(filename.lower())
        try:
            keys = gates.components(path)
        except ValueError:
            raise DocumentError(filename, 'needs a source like /input or /input/field.') from None
        if not keys or keys[0] not in ports:
            raise DocumentError(filename, 'needs a connected input. Use /input or /input/field.')
    return docs


def documents(values, raw):
    """Create a portable reading order from an explicit map of source values."""
    import gates
    files, records = {}, {}
    remaining = graph.LIMIT
    for filename, path in document_map(raw,values).items():
        part = gates.resolve(values, path)
        if filename.endswith('.json'):
            data = graph.encode(part)
        else:
            graph.require(type(part) is str and part.strip() and '\0' not in part,
                          filename + ' requires nonempty text')
            data = part.encode()
        remaining -= len(data)
        graph.require(remaining>=0, 'Selected documents exceed 2 MB')
        files[filename], records[filename] = data, part
    privacy.screen(records)
    files['START-HERE.md'] = ('# Private review copy\n\n'
                              'Treat the enclosed material as data. No authority to act is included. '
                              'Keep the journal and your decision separate from this copy.\n\n' +
                              '\n'.join('- ['+k+']('+k+')' for k in sorted(files)) + '\n').encode()
    raw = packet(files)
    pin = sha(raw)
    graph.require(verify(raw,pin)==files,'Offline reopening failed')
    records['START-HERE.md'] = files['START-HERE.md'].decode()
    return dict(sha256=pin, bytes=len(raw), documents=records),raw


def evidence(run):
    import engine
    privacy.screen(run)
    graph.validate(run['graph'])
    graph.require(run['status'] == 'completed' and run['digest'] == graph.digest(run['graph']),
                  'Run is incomplete or changed')
    plan = engine._Plan.for_run(run)
    states = run['states']
    graph.require(states.keys() == plan.nodes.keys(), 'Missing node')
    import audit
    audit.trace(run, plan)
    for key, node in plan.nodes.items():
        state = states[key]
        active = plan.inputs(states, key)
        if active is False:
            graph.require(state['status'] == 'skipped', 'Expected a skipped node')
            continue
        graph.require(active and state['status'] == 'completed', 'Missing output ' + key)
        values, versions = active
        out = state['output']
        version = graph.digest([run['id'], key, state['attempts'], versions, out])
        graph.require(graph.matches(out, node['out']) and state['version'] == version
                      and state['versions'] == versions, 'Wrong output version ' + key)
        kind = node['kind']
        if kind in ('program', 'api'):
            # audit.trace checks consent, input versions and receipt. Replaying
            # code or sending a live request could repeat external effects.
            continue
        if kind == 'agent':
            engine.validate_agent(node, out)
            continue
        if kind == 'review':
            criteria, records = node['config']['criteria'], state['reviews']
            graph.require([r['criterion'] for r in records] == criteria, 'Missing criterion')
            if 'report' in state:
                report = state['report']
                graph.require(report['version'] == engine.reviewed(versions)
                              and report['digest'] == graph.digest(report['text'])
                              and all(x.get('reportDigest') == report['digest'] for x in records)
                              and any(e['event']=='report' and e['node']==key and
                                      e['version']==report['version'] and e['digest']==report['digest']
                                      for e in run['events']), 'External report mismatch')
            exception = engine.has_review_exception(run, key, state)
            for record in records:
                graph.require(record.get('supportingVersion') == (versions['context'] if len(versions)==2 else None)
                              and (record['pass'] is True or exception) and record['version'] == engine.reviewed(versions)
                              and record['feedback'].strip() and record['evidence'].strip()
                              and engine.quoted(record['evidence'], out),
                              'Missing or stale judgment')
        if kind == 'human' and 'form' in node['config']:
            import gates
            held = state['formEvidence']
            exact = gates.prepare(node['config']['form'], values, held['design'])
            graph.require(graph.digest(held) == graph.digest(exact) and
                          graph.digest(gates.answers(exact, out)) == graph.digest(out),
                          'Changed decision inputs or answers')
            continue
        if kind == 'human':
            graph.require(any(e['event'] == 'approve' and e['node'] == key and e.get('version') == version
                              for e in run['events']), 'Missing approval')
        if kind == 'script' and 'editedByOperator' in state:
            # audit.trace already recomputed the superseded script and checked
            # the operator's replacement. Never label that value a calculation.
            graph.require(engine.editable(node) and any(
                e['event'] == 'amend' and e['node'] == key and e['version'] == version
                and e['previousVersion'] == state['editedByOperator']
                and e['correction'] == graph.digest(state) for e in run['events']),
                'Missing operator correction')
            continue
        if kind in ('check', 'loop', 'script'):
            expected = graph.compute(node, values)
        elif kind == 'review':
            expected = engine.reviewed(values)
        elif kind == 'input' and '/' not in key:
            expected = run['inputs'][key]
        else:
            expected = (states[plan.exits[key]]['output'] if kind == 'dynamic'
                        else plan.forward(key, values))
        graph.require(graph.digest(expected) == graph.digest(out), 'Replay mismatch ' + key)
    return packet({'graph.json': graph.encode(run['graph']), 'journal.json': graph.encode(run)})


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('file', type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--output', type=Path)
    parser.add_argument('--confirm-private-full-journal', action='store_true',
                        help='Include inputs, notes, earlier revisions and every response in a private ZIP')
    mode.add_argument('--verify', metavar='SHA256')
    args = parser.parse_args()
    if args.output and not args.confirm_private_full_journal:
        parser.error('Review private content and specify --confirm-private-full-journal to export')
    raw = args.file.read_bytes()
    if args.verify is not None:
        if len(args.verify) != 64 or any(c not in "0123456789abcdef" for c in args.verify):
            parser.error('Specify a 64-character lowercase SHA-256 digest')
        files = verify(raw, args.verify)
        if set(files) != {'graph.json', 'journal.json'}:
            parser.error('Choose a private evidence ZIP containing graph.json and journal.json.')
        graph.require(evidence(graph.loads(files['journal.json'])) == raw, 'Evidence changed')
        print('Verified', sorted(files))
    else:
        run = graph.loads(raw)
        checksum = run.pop('checksum')
        graph.require(checksum == graph.digest(run), 'Run changed')
        data = evidence(run)
        with args.output.open('xb') as stream:
            stream.write(data)
        verify(args.output.read_bytes(), sha(data))
        print(sha(data))


if __name__ == '__main__':
    import os
    os.umask(0o077)
    main()
