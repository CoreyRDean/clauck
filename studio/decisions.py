"""Pending human requests and private drafts. No action or inference on read."""
import os
from pathlib import Path

import engine
import gates
import graph
import inspection
import privacy


def pending(run):
    if run['status'] in engine.FINAL or run.get('needsBaseline'):
        return []
    nodes = {k:s for k,s in run['states'].items() if s['status']=='waiting' and s.get('token')}
    if not nodes:
        return []
    plan = engine._Plan(run['graph'])
    arrival = {e['node']:e for e in run['events'] if e['event']=='waiting'}
    result = []
    for key, state in nodes.items():
        n = plan.nodes[key]
        if n['kind'] == 'human':
            result.append(dict(id=run['id'], name=run['graph']['name'], node=key, label=n['label'],
                               prompt=n['config']['prompt'][:240], token=state['token'],
                               arrival=arrival[key]['time'], seq=arrival[key]['seq'],
                               mode=n['config'].get('form',{}).get('mode','approval'),
                               expiresAt=state.get('expiresAt')))
    return result


class Inbox:
    def __init__(self, home, service):
        self.service = service
        self.drafts = Path(home) / 'drafts'
        self.drafts.mkdir(mode=0o700, exist_ok=True)
        graph.require(not self.drafts.is_symlink() and self.drafts.stat().st_uid==os.getuid()
                      and not self.drafts.stat().st_mode & 0o077, 'Use a private drafts folder.')
        self.cache = {}

    def list(self, paths, warnings):
        items, updated = [], {}
        for path in paths:
            try:
                info = path.stat()
                mark = path.with_suffix('.head')
                identity = (path.name, info.st_ino, info.st_mtime_ns, info.st_size,
                            mark.stat().st_ino if mark.is_file() else None)
                # A writer may replace the file immediately after stat. A click
                # always reopens the exact token and checks it under the run lock.
                if identity in self.cache:
                    entries = self.cache[identity]
                else:
                    entries = pending(self.service.read(path.stem))
                updated[identity] = entries
                items.extend(entries)
            except (OSError, ValueError, KeyError, TypeError, RecursionError):
                warnings.append('Cannot read requests for ' + path.stem)
        self.cache = updated
        return dict(items=sorted(items,key=lambda x:(x['arrival'],x['id'],x['seq'])), warnings=warnings)

    def _file(self, rid, node, occurrence):
        # A renewal changes the permission token but not the waiting event.
        return self.drafts / (graph.digest([rid, node, occurrence]) + '.json')

    @staticmethod
    def _load(path, digest):
        if not os.path.lexists(path):
            return {}, ''
        graph.require(path.is_file() and not path.is_symlink() and path.stat().st_size <= graph.LIMIT,
                      'Private draft cannot be read safely.')
        payload = graph.loads(path.read_bytes())
        checksum = payload.pop('checksum')
        graph.require(checksum == graph.digest(payload) and payload['digest'] == digest,
                      'This draft belongs to another version.')
        return payload['draft'], checksum

    def read(self, rid, node, token):
        with self.service._edit(self.service._path(rid), inspect_only=True) as run:
            view = inspection.decision(run, node, token)
            path = self._file(rid, node, view['occurrence'])
            draft, revision = self._load(path, view['digest'])
            return dict(view, draft=draft, draftVersion=revision, runName=run['graph']['name'])

    def preview(self, data):
        rid, node, token = (data[k] for k in ('id','node','token'))
        with self.service._edit(self.service._path(rid)) as run:
            view = inspection.decision(run, node, token)
            graph.require(view['isForm'] and view['digest'] == data['candidate'],
                          'Decision changed. Check this version again.')
            values = gates.parse(view['candidate'], data['raw'])
            return dict(answers=values, digest=graph.digest(values))

    def defer(self, data):
        rid, node, token = (data[k] for k in ('id','node','token'))
        with self.service._edit(self.service._path(rid)) as run:
            view = inspection.decision(run, node, token)
            graph.require(data['candidate'] == view['digest'], 'Review the current request first.')
            path = self._file(rid, node, view['occurrence'])
            _, revision = self._load(path, view['digest'])
            graph.require(revision == data['draftVersion'], 'Another window saved a draft. Reopen this request.')
            draft = data['draft']
            graph.shape(draft, 'values note', 'Draft')
            graph.require(type(draft['note']) is str and len(draft['note']) <= 4000, 'Note exceeds 4,000 characters.')
            values = draft['values']
            allowed = set()
            if view['isForm']:
                allowed = {f['id'] for f in gates.fields(view['candidate'])}
            graph.require(type(values) is dict and values.keys() <= allowed
                          and len(graph.encode(draft)) <= 1_000_000, 'Invalid or oversized draft.')
            for value in values.values():
                graph.require(value is None or type(value) in (bool, str) or
                              type(value) is list and all(type(s) is str for s in value),
                              'Use text, choices or yes/no values for drafts.')
            saved = dict(digest=view['digest'], draft=draft)
            privacy.screen(saved)
            engine._save(path, saved)
            return dict(draftVersion=graph.digest(saved))

    def check_draft(self, rid, node, expected, digest, occurrence):
        path = self._file(rid, node, occurrence)
        _, version = self._load(path, digest)
        graph.require(version == expected, 'This decision has a newer draft. Reopen it first.')
