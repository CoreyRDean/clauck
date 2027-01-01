"""Local shortcuts for a previously reviewed server and exact tool versions.

Only the Studio window can keep, inspect or forget them. A shortcut has no
session, account, grant or launch command. Reuse goes through mcp-preview,
mcp-launch and mcp-select with the original expected selection.
"""
import copy
import json
import os
from pathlib import Path
import re
import secrets

import agent_catalog as catalog
import graph
import privacy

_RELOAD = 'This saved setup changed. Reload saved tools and choose again.'
_REVIEW = 'Review and select the tools for this Agent before saving the setup.'
_FILENAME = re.compile(r'[a-f0-9]{64}\.json')


def _label(value):
    graph.require(type(value) is str and value == value.strip() and
                  re.fullmatch(r'[^\W_][\w .()-]{0,63}', value),
                  'Use a short name starting with a letter or number. Leave out account details.')
    privacy.screen(value)
    return value


def _validate(selection):
    graph._access(dict(instructions=[], tools=[], mcp=[selection]))
    catalog._server_name(selection['server'])
    for item in selection['tools']:
        privacy.screen(item['name'])


def _load(folder, name):
    graph.require(_FILENAME.fullmatch(name), _RELOAD)
    raw = catalog._read(folder, name, private=True, limit=2_000_000)
    row = json.loads(raw)
    graph.shape(row, 'version label selection revision', 'Saved MCP tools')
    graph.require(type(row['version']) is int and row['version'] == 1 and
                  type(row['revision']) is str and re.fullmatch('[a-f0-9]{32}', row['revision'])
                  and graph.encode(row) == raw.encode('utf-8') and graph.digest(row)+'.json' == name, _RELOAD)
    _label(row['label'])
    _validate(row['selection'])
    return dict(key=name[:-5], label=row['label'], selection=row['selection'])


def _list(folder):
    result = []
    skipped = False
    try:
        with catalog._directory(folder, private=True) as parent, os.scandir(parent) as entries:
            for entry in entries:
                if not entry.name.endswith('.json'):
                    continue
                try:
                    result.append(_load(folder, entry.name))
                except (ValueError, OSError, TypeError, RecursionError, OverflowError):
                    skipped = True
    except FileNotFoundError:
        if os.path.lexists(folder):
            raise
    result.sort(key=lambda x: (x['label'].casefold(), x['selection']['server'], x['key']))
    return dict(items=result, skipped=skipped)


def _keep(folder, selection, label):
    _validate(selection)
    for item in _list(folder)['items']:
        if item['selection'] == selection:
            graph.require(item['label'] == label, 'This tool selection already has a name. Check saved tools.')
            return item
        graph.require(item['label'].casefold() != label.casefold(), 'Use a different name for this setup.')
    row = dict(version=1, revision=secrets.token_hex(16), label=label, selection=selection)
    raw = graph.encode(row)
    graph.require(len(raw) <= 2_000_000, 'This selection is too large for a local setup file.')
    name = graph.digest(row)+'.json'
    with catalog._directory(folder.parent) as parent:
        try:
            os.mkdir(folder.name, 0o700, dir_fd=parent)
        except FileExistsError:
            pass
    with catalog._directory(folder, private=True) as parent:
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(parent)
    return _load(folder, name)


def request(studio, state, data):
    folder = Path(studio.home) / 'mcp-tool-sets'
    action = data.get('action')
    try:
        if action == 'keep':
            graph.shape(data, 'action ticket node selection label', 'Save reviewed MCP tools')
            label = _label(data['label'])
            graph.require(type(data['ticket']) is str, _REVIEW)
            with state.lock:
                server = state.tickets.get(data['ticket'])
                graph.require(server and not server.owner and server.selection and
                              server.node == data['node'] and server.selection == data['selection'], _REVIEW)
            # Use the same server -> state lock order as mcp-select.
            with server.use():
                server.check()
                with state.lock:
                    graph.require(not state.closed and not server.owner and not server.cancelled()
                                  and state.tickets.get(server.ticket) is server
                                  and state.staged.get((server.node, server.name)) is server, _REVIEW)
                    return _keep(folder, copy.deepcopy(server.selection), label)
        with state.lock:
            graph.require(not state.closed, _RELOAD)
            if action == 'list':
                graph.shape(data, 'action', 'Saved MCP tools')
                return _list(folder)
            graph.require(action in ('forget', 'read'), _RELOAD)
            graph.shape(data, 'action key', 'Saved MCP tools')
            key = data['key']
            graph.require(type(key) is str and re.fullmatch('[a-f0-9]{64}', key), _RELOAD)
            name = key+'.json'
            with catalog._directory(folder, private=True) as parent:
                row = _load(folder, name)
                if action == 'read':
                    return row
                os.unlink(name, dir_fd=parent)
                os.fsync(parent)
                return dict(forgot=key)
    except (OSError, UnicodeError, RecursionError, OverflowError, json.JSONDecodeError):
        raise ValueError('Cannot read or change this saved setup. Check local files and reload saved tools.') from None
