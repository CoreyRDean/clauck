"""Offline impact analysis for validated Studio graph snapshots.

Only supplied definitions are visible. External libraries and files outside
the local workspace are neither inspected nor inferred.
No graph is executed or modified, and no node settings are returned.
"""
import re

from graph import digest, encode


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
