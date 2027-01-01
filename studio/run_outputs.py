"""Local working copies of final results. Runs, releases and delivery receipts stay separate."""
from contextlib import contextmanager
import base64
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import uuid

import engine
import graph
import inspection
import packet


def _result_sources(run):
    """Follow only unchanged, version-bound required checks to a document or approval."""
    nodes = {n['id']: n for n in run['graph']['nodes']}
    incoming = {e['to']: e for e in run['graph']['edges']}
    for end in graph.result_ports(run['graph']):
        current = end
        seen = set()
        while nodes[current]['kind'] == 'check' and nodes[current]['config']['op'] == 'result':
            graph.require(current not in seen, 'Check the output connections.')
            seen.add(current)
            edge = incoming[current]
            if 'outlet' in edge:
                break
            source = edge['from']
            prior, state = run['states'][source], run['states'][current]
            if (prior['status'] != 'completed' or state['status'] != 'completed'
                    or state.get('versions') != {edge['port']: prior.get('version')}
                    or graph.digest(prior['output']) != graph.digest(state['output'])):
                break
            current = source
        yield end, current


def _results(run):
    """Use declared output ports, excluding unwired inputs. Never guess from JSON keys."""
    nodes = {n['id']: n for n in run['graph']['nodes']}
    keys = [(end, source) for end, source in _result_sources(run)
            if run['states'][end]['status'] == 'completed']
    for i, (key, source) in enumerate(keys):
        node = nodes[source]
        prefix = ('%02d-' % (i + 1)) if len(keys) > 1 else ''
        if node['kind'] == 'script' and node['config']['op'] == 'documents':
            names = graph.loads(node['config']['arg'])['documents']
            for name in sorted(names):
                yield dict(node=source, name=prefix + name, document=name)
        else:
            suffix = '.txt' if isinstance(run['states'][key]['output'], str) else '.json'
            yield dict(node=key, name=prefix + key + suffix)


def index(run):
    if run['status'] != 'completed' or run.get('needsBaseline') or run.get('needsRecovery'):
        return []
    return list(_results(run))


def document_names(plan, states, bundles, candidate):
    """Only a complete documents result can stand in for the candidate itself."""
    if not bundles or type(candidate) is not dict:
        return []
    for bundle in bundles:
        key = bundle['node']
        node = plan.nodes[key]
        if (node['kind'] == 'script' and node['config']['op'] == 'documents'
                and candidate.get('sha256') == bundle['sha256']
                and graph.digest(candidate) == graph.digest(states[key]['output'])):
            return sorted(graph.loads(node['config']['arg'])['documents'])
    return []


def reviewed(run, plan, archives):
    """Keep the original output ports. A terminal approval may also carry named files."""
    if not index(run):
        return []
    final = {source for end, source in _result_sources(run) if run['states'][end]['status'] == 'completed'}
    sets = []
    for archive in archives:
        if archive['gate'] not in final:
            continue
        candidate = run['states'][archive['gate']]['output']
        names = document_names(plan, run['states'], [archive], candidate)
        if names:
            sets.append(dict(archive=archive, names=names))
    return sets


def _reviewed_files(run, selected):
    # Rebuild from current journal evidence. Ignore browser previews for all file bytes and names.
    graph.require(type(selected) is dict, 'Choose the exact reviewed archive.')
    options = reviewed(run, engine._Plan.for_run(run), inspection.bundles(run))
    match = next((item for item in options if graph.digest(item['archive']) == graph.digest(selected)), None)
    graph.require(match, 'Reopen Outputs and select the current reviewed files.')
    archive = match['archive']
    raw = base64.b64decode(inspection.bundles(run, archive)['data'], validate=True)
    files = packet.verify(raw, archive['sha256'])
    graph.require(set(files) == set(match['names']) | {'START-HERE.md'}, 'The reviewed file list changed.')
    return archive['sha256'], {name: files[name] for name in match['names']}


def _files(run):
    # Replay deterministic work and audit every recorded version and decision. The
    # private journal itself is never written to the working folder.
    packet.evidence(run)
    plan = engine._Plan.for_run(run)
    files, maps, used = {}, {}, set()
    for item in index(run):
        key, name = item['node'], item['name']
        graph.require(re.fullmatch(r'[A-Za-z0-9_-]{1,72}\.(?:md|txt|json)', name)
                      and name.casefold() not in used, 'Choose distinct, portable output names.')
        used.add(name.casefold())
        output = run['states'][key]['output']
        if 'document' in item:
            if key not in maps:
                config = plan.nodes[key]['config']
                values = plan.inputs(run['states'], key)[0]
                actual, raw = packet.documents(values, config['arg'])
                graph.require(graph.digest(actual) == graph.digest(output), 'The recorded documents changed.')
                maps[key] = packet.verify(raw, actual['sha256'])
            files[name] = maps[key][item['document']]
        else:
            files[name] = output.encode('utf-8') if isinstance(output, str) else graph.encode(output)
    graph.require(files, 'There are no finished outputs on this route.')
    return files


def _reveal(path):
    """Reveal only. Never launch a generated document or accept a caller-supplied path."""
    if sys.platform != 'darwin':
        return False
    try:
        return subprocess.run(['/usr/bin/open', '-R', str(path.absolute())], check=False,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=6).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@contextmanager
def _directory(name, parent=None):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        info = os.fstat(fd)
        graph.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077,
                      'Select a private output folder owned by you.')
        yield fd
    finally:
        os.close(fd)


def _same(fd, path):
    graph.require(os.path.samestat(os.fstat(fd), path.lstat()), 'The private output folder changed.')


def _checked_file(folder, name, contents, create):
    if create:
        mode = os.O_CREAT | os.O_WRONLY | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open(name, mode, 0o600, dir_fd=folder), 'wb') as handle:
            handle.write(contents)
            handle.flush()
            os.fsync(handle.fileno())
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=folder), 'rb') as handle:
        info = os.fstat(handle.fileno())
        graph.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_nlink == 1,
                      'A working file is no longer a regular private copy. Save a fresh copy.')
        return (not info.st_mode & 0o077 and info.st_size == len(contents)
                and handle.read(len(contents) + 1) == contents
                and os.path.samestat(info, os.stat(name, dir_fd=folder, follow_symlinks=False)))


def _save(home, key, files, fresh, *, reviewed_digest=None):
    # Stable first destination makes a repeated click harmless. A new folder
    # requires another explicit choice. Never fill gaps in an edited folder.
    root = home / 'outputs'
    suffix = '-' + uuid.uuid4().hex[:12] if fresh else ''
    prefix = 'Run-' + key
    if reviewed_digest:
        prefix += '-Reviewed-' + reviewed_digest
    name = prefix + suffix
    path = root / name
    with _directory(home) as parent:
        try:
            os.mkdir('outputs', 0o700, dir_fd=parent)
        except FileExistsError:
            pass
        with _directory('outputs', parent) as base:
            _same(base, root)
            try:
                os.mkdir(name, 0o700, dir_fd=base)
                created = True
            except FileExistsError:
                graph.require(not fresh, 'That working folder already exists. Save a fresh copy.')
                created = False
            with _directory(name, base) as folder:
                _same(folder, path)
                matches = True
                for filename, data in files.items():
                    try:
                        same = _checked_file(folder, filename, data, created)
                    except FileNotFoundError:
                        same = False
                    graph.require(same or not created, 'Could not verify the new files. Save a fresh copy.')
                    matches = matches and same
                if reviewed_digest:
                    matches = matches and set(os.listdir(folder)) == set(files)
                    graph.require(matches or not created, 'The new folder changed. Save a fresh copy.')
                _same(base, root)
                _same(folder, path)
                # For an edited or incomplete folder, select the directory
                # itself. Do not open any of its contents.
                shown = _reveal(path / next(iter(files)) if matches else path)
    return dict(created=created, matches=matches, shown=shown, path=str(path), count=len(files))


def request(studio, data):
    keys = 'id digest expected confirmPrivate fresh'
    graph.shape(data, keys + (' archive' if 'archive' in data else ''), 'Show outputs')
    graph.require(data['confirmPrivate'] is True and type(data['fresh']) is bool,
                  'Choose to save a private working copy in Studio.')
    run = studio.engine.peek(data['id'])
    graph.require(run['status'] == 'completed' and run['id'] == data['id']
                  and run['digest'] == data['digest'] and type(data['expected']) is int
                  and run['events'][-1]['seq'] == data['expected'],
                  'Open the latest completed run to save its outputs.')
    if 'archive' in data:
        digest, files = _reviewed_files(run, data['archive'])
        return _save(Path(studio.home), run['id'], files, data['fresh'], reviewed_digest=digest)
    files = _files(run)
    return _save(Path(studio.home), run['id'], files, data['fresh'])


def reveal_evidence(studio, data):
    graph.shape(data, 'id occurrence', 'Show evidence')
    key = data['occurrence']
    receipt = studio.delivery.inspect(key)
    graph.require(receipt['run'] == data['id'] and receipt['copies'].get('local') == 'verified',
                  'Recheck this private copy first.')
    receipt = studio.delivery.reconcile(key, 'local')
    graph.require(receipt['copies']['local'] == 'verified', 'The private evidence copy changed.')
    return dict(shown=_reveal(studio.delivery.paths(key)[0] / 'local.zip'))
