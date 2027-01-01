"""Offline impact analysis for validated Studio graph snapshots.

Only supplied definitions are visible. External libraries and files outside
the local workspace are neither inspected nor inferred.
No graph is executed or modified, and no node settings are returned.
"""
import os
from pathlib import Path
import re
import stat

from graph import digest, encode, loads, validate, require, LIMIT, EmptyCriterion, check_search_repair


_MAX_GRAPHS = 4096
_MAX_BYTES = 64_000_000
_MAX_PATHS = 10_000


def impact(graphs, pin):
    """Return saved consumers and their structural paths to a child pin.

    Each cycle or repeat contributes one reference, even at repeat limit zero.
    Shared definitions are searched once; distinct instance paths are retained.
    Unknown well-formed pins yield an empty report. Excessive input or output
    raises ValueError rather than returning an incomplete impact report.
    """
    if type(pin) is not str or not re.fullmatch(r'[0-9a-fA-F]{64}', pin):
        raise ValueError('Expected a 64-hex digest')
    pin = pin.lower()
    if type(graphs) is not list or len(graphs) > _MAX_GRAPHS:
        raise ValueError('Invalid or excessive graph library')

    roots = {}
    size = 0
    for graph in graphs:
        size += len(encode(graph))
        if size > _MAX_BYTES:
            raise ValueError('Graph library exceeds size limit')
        roots[digest(graph)] = graph

    memo = {}
    remaining = _MAX_PATHS * 8

    def paths(graph, key):
        nonlocal remaining
        if key in memo:
            return memo[key]
        found = []
        for node in graph['nodes']:
            if node['kind'] not in ('cycle', 'repeat'):
                continue
            child = node['config']['pin']
            if child == pin:
                tails = ((),)
            else:
                tails = paths(graph['packages'][child], child)
            if len(tails) > _MAX_PATHS - len(found) or len(tails) > remaining:
                raise ValueError('Too many structural paths')
            remaining -= len(tails)
            found.extend((node['id'],) + tail for tail in tails)
        memo[key] = tuple(sorted(found))
        return memo[key]

    consumers = []
    instances = 0
    for key in sorted(roots):
        graph = roots[key]
        matches = paths(graph, key)
        if not matches:
            continue
        instances += len(matches)
        if instances > _MAX_PATHS:
            raise ValueError('Too many structural paths')
        consumers.append(dict(digest=key, name=graph['name'],
                              version=graph['version'],
                              paths=[list(path) for path in matches]))
    return dict(pin=pin, consumers=consumers, instances=instances)


_MAX_ENTRIES = 32768
_MAX_RUNS = 4096
_MAX_RESPONSE = 4_000_000
_MAX_DETAILS = 40


def _invalid_snapshot(item, key):
    """Call only after matching the computed digest to the snapshot ID."""
    details = dict(digest=key, reason='definition')
    if type(item) is dict:
        version = item.get('version')
        if type(item.get('format')) is not int or item.get('format') != 1:
            details['reason'] = 'format'
        elif type(version) is not str or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
            details['reason'] = 'version'
        if type(version) is str and re.fullmatch(r'[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}', version):
            details['version'] = version
    return details


def workspace(library, service, current, pin):
    """Scan immutable checkpoints without the Studio scheduling lock.

    Charge invalid and duplicate inputs against the I/O budget before opening
    them. Distinct definitions and instance paths are bounded separately.
    """
    graphs, frozen, saved, missing, seen = {}, {}, set(), set(), set()
    remaining = _MAX_BYTES
    scanned = 0
    # Keep legacy warning categories separate from actual record counts.
    warnings = set()
    omitted = dict(saved=0, runs=0, missing=0, repairs=[])
    invalid = []
    for directory, is_run in ((library, False), (service.root, True)):
        with os.scandir(directory) as entries:
            for entry in entries:
                scanned += 1
                require(scanned <= _MAX_ENTRIES, 'Too many workspace files for a complete lookup.')
                path = Path(entry.path)
                if is_run and path.suffix == '.head':
                    missing.add(path.stem)
                if path.suffix != '.json':
                    continue
                if is_run:
                    require(len(seen) < _MAX_RUNS, 'Too many journals for a complete lookup.')
                    seen.add(path.stem)
                category = 'runs' if is_run else 'saved'
                error = 'Cannot verify one run graph' if is_run else 'Cannot open one saved Cycle.'
                try:
                    info = entry.stat(follow_symlinks=False)
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                            info.st_uid == os.getuid(), 'Not a local checkpoint.')
                except (ValueError, OSError):
                    warnings.add(error)
                    omitted[category] += 1
                    continue
                require(info.st_size <= remaining, 'Workspace too large for a complete lookup.')
                remaining -= info.st_size
                matched = False
                try:
                    if is_run:
                        r = service.peek(path.stem, limit=info.st_size)
                        item = validate(r['graph'])
                        require(r['status'] in ('paused','waiting','ready','uncertain','failed','limited',
                                                'running','cancelled','rejected','completed'), 'Run status')
                        key = r['digest']
                        frozen.setdefault(key, []).append(dict(id=r['id'], status=r['status']))
                    else:
                        require(info.st_size <= LIMIT, 'Graph too large')
                        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
                            require(os.path.samestat(info, os.fstat(stream.fileno())), 'Snapshot changed')
                            data = stream.read(info.st_size + 1)
                        require(len(data) == info.st_size, 'Snapshot changed')
                        item = loads(data)
                        key = digest(item)
                        require(key == path.stem, 'Changed snapshot')
                        matched = True
                        try:
                            validate(item)
                        except EmptyCriterion:
                            check_search_repair(item)
                            # Only verified IDs and validated version numbers may leave
                            # this branch. Never include a label, path or exception.
                            omitted['repairs'].append(dict(digest=key, version=item['version']))
                            warnings.add('A saved graph needs search text.')
                            continue
                        saved.add(key)
                    graphs[key] = item
                except (OSError, ValueError, KeyError, TypeError, RecursionError, IndexError, OverflowError):
                    if matched:
                        invalid.append(_invalid_snapshot(item, key))
                    warnings.add(error)
                    omitted[category] += 1
    omitted['repairs'].sort(key=lambda entry: entry['digest'])
    omitted['missing'] = len(missing - seen)
    if omitted['missing']:
        warnings.add('A reserved run has lost its journal. Results may be incomplete.')
    chosen = digest(current)
    graphs[chosen] = current
    report = impact(list(graphs.values()), pin)
    for info in report['consumers']:
        key = info['digest']
        runs = sorted(frozen.get(key, []), key=lambda x:x['id'])
        info.update(saved=key in saved, runs=runs)
    result = dict(report, current=chosen, warnings=sorted(warnings), omitted=omitted)
    if invalid:
        invalid.sort(key=lambda row: row['digest'])
        result['skippedRecords'] = dict(invalid=len(invalid), snapshots=invalid[:_MAX_DETAILS])
    require(len(encode(result)) <= _MAX_RESPONSE, 'Too many references to display.')
    return result
