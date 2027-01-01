"""Private canvas threads for one exact editor snapshot.

Only a graph digest, anchors and local thread data reach this store. No graph
is saved, validated for execution, or changed here. Deleting the last thread
keeps an empty version marker so a delayed window cannot restore its contents.
"""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import secrets
import time

import drafts
import graph
import inspection
import privacy
import retention


OPS = frozenset(('comments-load', 'comments-change'))
_FIELDS = {'add': 'anchor text', 'reply': 'thread text', 'resolve': 'thread',
           'reopen': 'thread', 'delete': 'thread'}
_ID = re.compile('[0-9a-f]{32}')
_LIMIT = 1_000_000
_THREADS = 256
_MESSAGES = 1024


class Conflict(ValueError):
    """A different graph or a newer thread version is open."""


def _canvas(source):
    """Require unambiguous anchors, allowing disconnected or unfinished steps."""
    graph.shape(source, 'format name version nodes edges packages', 'Canvas')
    graph.require(len(graph.encode(source)) <= graph.LIMIT, 'The graph exceeds 2 MB.')
    privacy.screen(source)
    inspection.safe_numbers(source)
    nodes, edges = source['nodes'], source['edges']
    graph.require(type(source['format']) is int and source['format'] == 1
                  and type(source['name']) is str and type(source['version']) is str
                  and type(source['packages']) is dict and type(nodes) is list and len(nodes) <= 256
                  and type(edges) is list and len(edges) <= 512, 'Check the canvas format.')
    ids, ports, anchors = set(), set(), set()
    for node in nodes:
        graph.shape(node, 'id label kind x y out config', 'Node')
        key = node['id']
        graph.require(graph.slug(key) and key not in ids and graph.string(node['kind'])
                      and node['kind'] in graph.CONFIG
                      and (node['out'] == 'none' if node['kind'] == 'halt' else node['out'] in graph.TYPES)
                      and type(node['config']) is dict and type(node['label']) is str
                      and all(type(node[k]) is int for k in ('x', 'y')), 'Check the canvas nodes.')
        ids.add(key)
        anchors.add(graph.encode(dict(kind='node', id=key)))
    for edge in edges:
        named = type(edge) is dict and 'outlet' in edge
        graph.shape(edge, 'from to port type when' + (' outlet' if named else ''), 'Wire')
        pair = edge['to'], edge['port']
        graph.require(all(graph.slug(edge[k]) and edge[k] in ids for k in ('from', 'to'))
                      and graph.slug(edge['port']) and pair not in ports
                      and edge['type'] in graph.TYPES
                      and edge['when'] in ('always', 'true', 'false', 'only-true', 'only-false')
                      and (not named or graph.slug(edge['outlet'])), 'Check the canvas wires.')
        ports.add(pair)
        anchors.add(graph.encode(dict(kind='edge', **edge)))
    return graph.digest(source), anchors


def _check(threads, anchors):
    graph.require(type(threads) is list and len(threads) <= _THREADS,
                  'Keep up to 256 threads on this canvas.')
    ids, count = set(), 0
    for thread in threads:
        graph.shape(thread, 'id anchor resolved messages', 'Thread')
        key, messages = thread['id'], thread['messages']
        graph.require(type(key) is str and _ID.fullmatch(key) and key not in ids
                      and type(thread['resolved']) is bool and type(messages) is list and messages,
                      'Check the private comment thread.')
        graph.require(graph.encode(thread['anchor']) in anchors, 'Choose a node or wire on this canvas.')
        ids.add(key)
        count += len(messages)
        graph.require(count <= _MESSAGES, 'Keep up to 1,024 messages on this canvas.')
        for message in messages:
            graph.shape(message, 'text at', 'Comment')
            graph.require(graph.string(message['text']) and len(message['text']) <= 4000
                          and type(message['at']) is int and 0 <= message['at'] <= 9007199254740991,
                          'Enter a comment of up to 4,000 characters.')
            privacy.screen(message['text'])


@contextmanager
def _locked(home, write):
    home = Path(home)
    drafts._directory(home)
    folder = home / 'comments'
    if write:
        folder.mkdir(mode=0o700, exist_ok=True)
    try:
        drafts._directory(folder)
    except FileNotFoundError:
        if write:
            raise
        yield None
        return
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        drafts._directory(folder)
        graph.require(os.path.samestat(os.fstat(fd), folder.lstat()), 'The comments folder changed.')
        yield folder
    finally:
        os.close(fd)


def _current(path, pin, anchors):
    try:
        if path is not None:
            record, _ = drafts._read(path, _LIMIT)
            graph.shape(record, 'format pin nonce threads version', 'Private comments')
            version = record.pop('version')
            graph.require(type(record['format']) is int and record['format'] == 1
                          and record['pin'] == pin and type(record['nonce']) is str
                          and _ID.fullmatch(record['nonce']) and version == graph.digest(record),
                          'The private comments changed on disk.')
            _check(record['threads'], anchors)
            return dict(pin=pin, version=version, threads=record['threads'])
    except FileNotFoundError:
        pass
    # The first edit is also tied to the exact graph loaded by the window.
    return dict(pin=pin, version=graph.digest(['empty-comments', pin]), threads=[])


def _change(threads, data):
    action = data['action']
    if action in ('add', 'reply'):
        message = dict(text=data['text'], at=time.time_ns() // 1_000_000)
    if action == 'add':
        threads.append(dict(id=secrets.token_hex(16), anchor=data['anchor'],
                            resolved=False, messages=[message]))
        return
    target = next((item for item in threads if item['id'] == data['thread']), None)
    graph.require(target is not None, 'Choose an existing comment thread.')
    if action == 'delete':
        threads.remove(target)
    elif action == 'reply':
        graph.require(not target['resolved'], 'Reopen this thread before replying.')
        target['messages'].append(message)
    else:
        resolved = action == 'resolve'
        graph.require(target['resolved'] != resolved, 'This thread already has that status.')
        target['resolved'] = resolved


def request(home, op, data):
    """The caller must require an authenticated local window for both operations."""
    graph.require(op in OPS and type(data) is dict, 'Choose a comments operation.')
    write = op == 'comments-change'
    if write:
        action = data.get('action')
        graph.require(type(action) is str and action in _FIELDS, 'Choose a comment action.')
        graph.shape(data, 'graph version action ' + _FIELDS[action], 'Comment change')
    else:
        graph.shape(data, 'graph', 'Canvas comments')
    pin, anchors = _canvas(data['graph'])
    with _locked(home, write) as folder:
        path = folder / (pin + '.json') if folder else None
        slot = _current(path, pin, anchors)
        if not write:
            return slot
        if data['version'] != slot['version']:
            raise Conflict('The canvas or its comments changed. Reload comments before saving.')
        threads = slot['threads']
        _change(threads, data)
        _check(threads, anchors)
        record = dict(format=1, pin=pin, nonce=secrets.token_hex(16), threads=threads)
        record['version'] = graph.digest(record)
        raw = graph.encode(record)
        graph.require(len(raw) <= _LIMIT, 'Comments exceed 1 MB. Shorten a note or delete an old thread.')
        retention.atomic(path, raw)
        return dict(slot, version=record['version'])
