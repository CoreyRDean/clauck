"""Offline producer graph comparison only; never authorizes conversion or execution."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import stat

import graph
from legacy import inspect_job, restore
import privacy


_NAME = r'[A-Za-z0-9_][A-Za-z0-9_.-]*'
_BARE = re.compile(_NAME)
_MAPPING = re.compile(
    r'\{ *name *: *(' + _NAME + r') *, *timeout_seconds *: *([1-9][0-9]*) *\}'
)


def _producer(line):
    match = re.fullmatch(r' *- +(.+?) *', line)
    if not match:
        raise ValueError('Malformed producer row')
    value = match.group(1)
    if _BARE.fullmatch(value):
        return value, 600
    match = _MAPPING.fullmatch(value)
    if not match:
        raise ValueError('Unsupported or ambiguous producer row')
    return match.group(1), int(match.group(2))


def _inspect(name, data):
    if name in {'scheduler','run-job','trigger-job','update-check','prompt'}:
        raise ValueError('Reserved job name')
    if not data.startswith((b'---\n', b'---\r\n')):
        raise ValueError('Use a plain Markdown header')
    record = inspect_job(data)
    if 'name' in record and (name.isnumeric() or name.lower() in ('true', 'false', 'null')):
        raise ValueError('Ambiguous job name')
    if record.get('name', name) != name:
        raise ValueError('Job name does not match key: ' + name)
    for message in record['diagnostics']:
        if (message.startswith('Review malformed or duplicate line ')
                or message == 'No automatic conversion for producers'):
            raise ValueError('Ambiguous frontmatter: ' + name)
    parents = {}
    indent = None
    for line in record['producers']:
        width = len(line) - len(line.lstrip(' '))
        if indent is not None and width != indent:
            raise ValueError('Ambiguous producer indentation: ' + name)
        indent = width
        parent, timeout = _producer(line)
        if parent in parents:
            raise ValueError('Duplicate producer: ' + parent + ' in ' + name)
        parents[parent] = timeout
    return record, parents


def analyze(root: str, jobs: dict[str, bytes]) -> dict:
    """Require the reachable closure. Edges are [producer, consumer] pairs."""
    if not isinstance(root, str) or not _BARE.fullmatch(root):
        raise ValueError('Invalid root name')
    if (not 1 <= len(jobs) <= 256 or len({k.casefold() for k in jobs}) != len(jobs)
            or sum(len(data) for data in jobs.values()) > graph.LIMIT):
        raise ValueError('Use distinct definitions up to 2 MB total')
    records = {}
    degree = {}
    forward = defaultdict(list)
    timeouts = {}
    edges = []
    pending = [root]
    while pending:
        name = pending.pop()
        if name in records:
            continue
        if name not in jobs:
            raise ValueError('Missing job: ' + name)
        record, parents = _inspect(name, jobs[name])
        records[name] = record
        degree[name] = len(parents)
        for parent, timeout in sorted(parents.items()):
            forward[parent].append(name)
            edges.append([parent, name])
            timeouts[parent] = max(timeouts.get(parent, 0), timeout)
            pending.append(parent)

    if records.keys() != jobs.keys():
        raise ValueError('Select exactly the reachable definitions')
    layers = []
    ready = sorted(name for name, count in degree.items() if not count)
    processed = 0
    while ready:
        layers.append(ready)
        processed += len(ready)
        following = []
        for producer in ready:
            for consumer in forward[producer]:
                degree[consumer] -= 1
                if degree[consumer] == 0:
                    following.append(consumer)
        ready = sorted(following)
    if processed != len(records):
        raise ValueError('Cycle detected in producer graph')

    triggers, fields = {}, {}
    for name in sorted(records):
        record = records[name]
        if record['triggers']:
            triggers[name] = list(record['triggers'])
        messages = list(record['diagnostics'])
        if record['consumers']:
            messages.append('No automatic conversion for consumers')
        if messages:
            fields[name] = messages
    return dict(format='legacy-shadow/1', disabled=True, root=root,
                layers=layers, edges=sorted(edges),
                timeouts=dict(sorted(timeouts.items())),
                records=dict(sorted(records.items())),
                diagnostics=dict(unsupported_triggers=triggers,
                                 unsupported_fields=fields))


def _read(path, limit):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('Expected a regular file')
        raw = stream.read(limit + 1)
        if len(raw) > limit or not os.path.samestat(info, path.lstat()):
            raise ValueError('File changed or exceeded the size limit')
        return raw


def verify(data, pin):
    report = graph.loads(data)
    if graph.digest(report) != pin:
        raise ValueError('Comparison record changed')
    jobs = {key:restore(record) for key, record in report['records'].items()}
    if graph.encode(analyze(report['root'], jobs)) != graph.encode(report):
        raise ValueError('Comparison does not match the originals')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root')
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--verify', metavar='SHA256')
    parser.add_argument('files', nargs='+', type=Path)
    args = parser.parse_args()
    try:
        if args.verify:
            if len(args.files) != 1 or args.root or args.archive:
                parser.error('Select one comparison file for verification')
            report = verify(_read(args.files[0], 16_000_000), args.verify)
        else:
            jobs, remaining = {}, graph.LIMIT
            for path in args.files:
                if path.suffix != '.md' or path.stem in jobs or len(jobs) >= 256:
                    raise ValueError('Use distinct Markdown files')
                jobs[path.stem] = _read(path, remaining)
                remaining -= len(jobs[path.stem])
            report = analyze(args.root, jobs)
            if args.archive:
                for data in jobs.values():
                    privacy.screen(data.decode('utf-8'))
                raw = graph.encode(report)
                if len(raw) > 16_000_000:
                    raise ValueError('Archive too large')
                with os.fdopen(os.open(args.archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
                    f.write(raw)
                    f.flush()
                    os.fsync(f.fileno())
                verify(_read(args.archive, 16_000_000), graph.digest(report))
        print(json.dumps(dict(disabled=True, jobs=len(report['records']), layers=len(report['layers']),
                              warnings=sum(map(len,report['diagnostics'].values())),
                              sha256=graph.digest(report))))
    except (OSError, TypeError, KeyError, ValueError, RecursionError):
        parser.error('Check input coverage, dependencies, private data and the comparison digest.')


if __name__ == '__main__':
    main()
