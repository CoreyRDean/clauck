"""Pending human requests, private drafts and step failures. No action or inference on read."""
import os
import stat
import time
import retention
from pathlib import Path

import engine
import evidence_scope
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
    plan = engine._Plan.for_run(run)
    arrival = {e['node']:e for e in run['events'] if e['event'] in ('waiting','dynamic-proposed','dynamic-replaced')}
    result = []
    for key, state in nodes.items():
        n = plan.nodes[key]
        if n['kind'] == 'dynamic':
            result.append(dict(id=run['id'], name=run['graph']['name'], node=key, label=n['label'],
                               prompt=n['config']['goal'][:240], token=state['token'],
                               arrival=arrival[key]['time'], seq=arrival[key]['seq'],
                               mode='dynamic', expiresAt=None))
        elif graph.live_api(n):
            result.append(dict(id=run['id'], name=run['graph']['name'], node=key, label=n['label'],
                               prompt='Review the exact API request before sending it once.',
                               token=state['token'], arrival=arrival[key]['time'], seq=arrival[key]['seq'],
                               mode='api', expiresAt=None))
        elif n['kind'] == 'program':
            result.append(dict(id=run['id'], name=run['graph']['name'], node=key, label=n['label'],
                               prompt='Review the code and inputs before running this Script.',
                               token=state['token'], arrival=arrival[key]['time'], seq=arrival[key]['seq'],
                               mode='program', expiresAt=None))
        elif n['kind'] == 'human':
            result.append(dict(id=run['id'], name=run['graph']['name'], node=key, label=n['label'],
                               prompt=n['config']['prompt'][:240], token=state['token'],
                               arrival=arrival[key]['time'], seq=arrival[key]['seq'],
                               mode=n['config'].get('form',{}).get('mode','approval'),
                               expiresAt=state.get('expiresAt')))
    return result


def failures(run):
    """Current step references for navigation only. Never expose decision or retry tokens."""
    if run['status'] in engine.FINAL:
        return []
    locked = engine.replay_locks(run) if 'inference' in run['grants'] else set()
    states = run['states']
    keys = {k for k, s in states.items() if s['status'] in ('failed', 'uncertain')} | locked
    sources = evidence_scope.holds(run)
    keys.update(sources)
    limit = run.get('callHold', {}).get('node') if run['status'] == 'limited' else None
    if limit in states:
        keys.add(limit)
    if not keys:
        return []
    plan = engine._Plan.for_run(run)
    last = {e['node']: e['seq'] for e in run['events'] if e['node'] in keys}
    result = []
    for key in sorted(keys, key=lambda k: (-last.get(k, 0), k)):
        # Expanded child keys identify the actual work. A parent can also
        # fail independently while assembling a result, so keep it then.
        if plan.nodes[key]['kind'] in ('cycle', 'repeat') and any(
                child.startswith((key + '/', key + ':')) for child in keys):
            continue
        state = states[key]
        reason = state['status']
        if key in locked:
            reason = 'blocked'
        elif run.get('needsBaseline') or run.get('needsRecovery'):
            reason = 'checkpoint'
        elif key in sources:
            reason = 'evidence'
        elif key == limit:
            reason = 'limited'
        elif key in plan.dynamic:
            import dynamic_runtime
            if dynamic_runtime.repair_options(run, plan, key):
                reason = 'proposal'
        elif state.get('denied'):
            reason = 'revision'
        elif state['retries'] >= engine.MAX_RETRIES:
            reason = 'exhausted'
        result.append(dict(id=run['id'], node=key, label=plan.nodes[key]['label'],
                           seq=run['events'][-1]['seq'], status=state['status'], reason=reason))
    return result


class Inbox:
    def __init__(self, home, service):
        self.service = service
        self.drafts = Path(home) / 'drafts'
        self.drafts.mkdir(mode=0o700, exist_ok=True)
        graph.require(not self.drafts.is_symlink() and self.drafts.stat().st_uid==os.getuid()
                      and not self.drafts.stat().st_mode & 0o077, 'Use a private drafts folder.')
        self.cache = {}
        self.opened = int(time.time())
        self.notices = Path(home) / 'inbox-read'

    def _folder(self):
        info = self.notices.lstat()
        graph.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                      and not info.st_mode & 0o077, 'Check the private Inbox folder.')

    def begin_notifications(self):
        # Establish a first-launch cutoff once, separate from run journals.
        # Older completions are searchable without flooding the new badge.
        self.notices.mkdir(mode=0o700, exist_ok=True)
        self._folder()
        path = self.notices / 'since'
        try:
            with path.open('xb') as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(str(self.opened).encode())
        except FileExistsError:
            pass

    @staticmethod
    def _ticket(item):
        return graph.digest([item['id'], item['digest'], item['seq'], item['status']])

    def finished(self, snapshots):
        since = self.opened
        if os.path.lexists(self.notices):
            self._folder()
            path = self.notices / 'since'
            if os.path.lexists(path):
                with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
                    info = os.fstat(stream.fileno())
                    graph.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                                  and info.st_nlink == 1 and 1 <= info.st_size <= 12,
                                  'Check the Inbox notification date.')
                    since = int(stream.read(12))
        out = []
        for item in snapshots:
            if (item['status'] not in ('completed', 'halted') or item['active'] or item['recovery']
                    or item['baseline'] or item.get('halt', {}).get('pending')):
                continue
            ticket = self._ticket(item)
            out.append(dict(id=item['id'], ticket=ticket, unread=item['when'] >= since and
                            not os.path.lexists(self.notices / ticket)))
        return out

    def mark_read(self, data):
        graph.shape(data, 'id ticket', 'Read notification')
        item = inspection.activity(self.service.peek(data['id'], activity=True))
        graph.require(item['status'] in ('completed', 'halted') and not item['active']
                      and not item['recovery'] and not item['baseline'] and not item.get('halt', {}).get('pending')
                      and data['ticket'] == self._ticket(item), 'The run changed. Refresh Inbox.')
        self.begin_notifications()
        retention.atomic(self.notices / data['ticket'], b'read')
        return dict(read=True)

    def list(self, paths, warnings):
        items, updated, runs, issues = [], {}, [], []
        for path in paths:
            try:
                def stamp(target):
                    try:
                        info = target.lstat()
                    except FileNotFoundError:
                        return None
                    return (info.st_ino, info.st_size, info.st_ctime_ns, info.st_mtime_ns)
                identity = (path.name, stamp(path), stamp(path.with_suffix('.head')),
                            stamp(path.with_suffix('.lock')))
                # A writer may replace the file immediately after stat. A click
                # always reopens the exact token and checks it under the run lock.
                cached = self.cache.get(identity)
                if cached and not cached[1]['active'] and cached[1]['status'] != 'running':
                    entries, summary, failed = cached
                else:
                    current = self.service.peek(path.stem, activity=True)
                    entries, summary = pending(current), inspection.activity(current)
                    failed = failures(current)
                updated[identity] = (entries, summary, failed)
                issues.extend(failed)
                runs.append(summary)
                items.extend(entries)
            except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
                warnings.append('Cannot verify one journal in the decision inbox.')
        self.cache = updated
        items.sort(key=lambda x: (x['arrival'], x['id'], x['seq']))
        return dict(runs=runs, failures=issues, items=items, warnings=warnings)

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

    def read(self, rid, node, token, *, local_details=False):
        run = self.service.peek(rid)
        view = inspection.decision(run, node, token)
        path = self._file(rid, node, view['occurrence'])
        draft, revision = self._load(path, view['digest'])
        records = evidence_scope.latest(run)
        if local_details and not view['isForm'] and view['bundles']:
            import run_outputs
            view['fileNames'] = run_outputs.document_names(
                engine._Plan.for_run(run), run['states'], view['bundles'], view['candidate'])
        if records:
            related = engine._Plan.for_run(run).contributors(run['states'], node)
            rows = [r for r in records.values() if r['node'] in related]
            if rows:
                if local_details and not view['isForm']:
                    import evidence_report
                    view['comparisons'] = evidence_report.comparisons(run, rows)
                checked = sum(r['stage'] == 'checked' for r in rows)
                exceptions = sum(r['stage'] == 'exception' for r in rows)
                view['evidenceStatus'] = (f'{checked} of {len(rows)} sources with a checked passage · '
                                          f'{exceptions} manual exceptions. Verify the claims.')
        return dict(view, draft=draft, draftVersion=revision, runName=run['graph']['name'])

    def preview(self, data):
        rid, node, token = (data[k] for k in ('id','node','token'))
        run = self.service.peek(rid)
        graph.require(not run.get('needsBaseline'), 'Reconcile this run before reviewing a decision.')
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
            if 'revision' in draft:
                graph.require((view['canRevise'] or view.get('extraRevision'))
                              and type(draft['revision']) is str and len(draft['revision']) <= 4000,
                              'Use up to 4,000 characters for revision instructions on a revisable item.')
            graph.shape(draft, 'values note' + (' revision' if 'revision' in draft else ''), 'Draft')
            graph.require(type(draft['note']) is str and len(draft['note']) <= 4000, 'Note exceeds 4,000 characters.')
            values = draft['values']
            graph.require(type(values) is dict and len(graph.encode(draft)) <= 1_000_000,
                          'Invalid or oversized draft.')
            if view['isForm']:
                gates.validate_draft(view['candidate'], values)
            else:
                graph.require(not values, 'Only forms accept draft answers.')
            saved = dict(digest=view['digest'], draft=draft)
            privacy.screen(saved)
            engine._save(path, saved)
            return dict(draftVersion=graph.digest(saved))

    def check_draft(self, rid, node, expected, digest, occurrence):
        path = self._file(rid, node, occurrence)
        _, version = self._load(path, digest)
        graph.require(version == expected, 'This decision has a newer draft. Reopen it first.')
