"""Studio operations shared by the window, command line and MCP sessions."""
import base64
import os
from pathlib import Path
import threading

import catalog
import clock_rules
import drafts
import edits
import examples
import graph
import legacy_import
import local_services
import provider_review
import publish
import schedules
import transfers

SCHEDULES = {'schedule-' + verb: 'schedule' + verb.title() for verb in
             ('list', 'enroll', 'inspect', 'pause', 'resume', 'retire', 'fire', 'tick')}
DRAFT = {'draft-list': '', 'draft-load': 'pin', 'draft-save': 'pin version graph intent',
         'draft-delete': 'pin version'}
OPS = (set(SCHEDULES) | set(DRAFT) | catalog.OPS | set(publish.ACTIONS) |
       {'transfer-list', 'transfer-history', 'transfer-verify', 'schedule-preview', 'legacy-preview', 'legacy-create', 'graph-edit', 'graph-list', 'graph-read'})


def legacy(studio, op, data):
    """Import selected bytes only. The existing Markdown file stays with its owner."""
    graph.shape(data, 'source' if op == 'legacy-preview' else 'source choices', 'Markdown import')
    source = data['source']
    graph.require(type(source) is str and len(source) <= 4 * ((legacy_import.MAX_BYTES + 2) // 3),
                  'Choose a Markdown file up to 512 KB.')
    try:
        raw = base64.b64decode(source, validate=True)
        graph.require(base64.b64encode(raw).decode() == source, 'Noncanonical encoding')
        if op == 'legacy-preview':
            return legacy_import.preview(raw)
        converted = legacy_import.convert(raw, data['choices'])
    except UnicodeError:
        raise ValueError('Use a UTF-8 Markdown file.') from None
    # Only persist the graph. Excluded commands, headers and the original bytes
    # must not accompany a graph when it is shared.
    digest = studio.save_graph(converted['graph'])
    return dict(digest=digest, graph=converted['graph'], enabled=False, schedule=None,
                sourceDigest=converted['sha256'])


class Workspace:
    def __init__(self, studio, registry_root):
        self.studio = studio
        self.registry = Path(registry_root)
        self.schedules = schedules.Schedules(studio.home, studio.engine, authorize=self._authorize,
                                             dispatch=lambda key, step: studio.schedule(key, step, 1))
        self.halt = threading.Event()
        self.thread = None
        self.warning = ''

    def _authorize(self, grants, *, enrolling=False):
        if 'inference' in grants:
            if not enrolling:
                hold = provider_review.reason(self.studio)
                if hold in ('prior_attempt', 'trial_storage'):
                    return schedules.PAUSE_FOR_REVIEW
                if hold:
                    return False
            info = self.studio.provider_info()
            graph.require(info['configured'] and not info['reason'],
                          'Choose a provider before scheduling inference.')
            if info['credits']:
                if enrolling:
                    grants.append('usageCredits')
                else:
                    graph.require('usageCredits' in grants,
                                  'Review the schedule before allowing credit use.')

    def _check(self):
        # Window-owned only. A CLI or MCP request never starts a polling service.
        while not self.halt.wait(15):
            if not os.path.lexists(self.schedules.path) and not os.path.lexists(self.schedules.lock):
                continue
            try:
                with self.studio.mutex:
                    if self.studio.stopping or self.halt.is_set():
                        return
                    if not self.studio.selecting:
                        self.schedules.poll()
            except (ValueError, OSError, RuntimeError, TypeError, KeyError, RecursionError):
                # Do not retry an ambiguous admission in the background.
                self.warning = 'Automatic checks stopped. Inspect schedules and runs, then check triggers manually.'
                break

    def running(self):
        return bool(self.thread and self.thread.is_alive() and not self.warning and not self.halt.is_set())

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._check, name='Studio schedules', daemon=True)
            self.thread.start()

    def stop(self):
        self.halt.set()
        if self.thread is not None:
            self.thread.join()

    def request(self, op, data):
        studio = self.studio
        if op in catalog.OPS:
            return catalog.request(studio, op, data, root=self.registry)
        if op in publish.ACTIONS:
            return publish.request(op, data, root=self.registry)
        if op in DRAFT:
            graph.shape(data, DRAFT[op], 'Builder draft')
            store = drafts.Drafts(studio.home)
            method = {'draft-list': store.list, 'draft-load': store.load,
                      'draft-save': store.save, 'draft-delete': store.delete}[op]
            return method(**data)
        if op in ('legacy-preview', 'legacy-create'):
            return legacy(studio, op, data)
        if op == 'transfer-list':
            graph.shape(data, '', 'Imports')
            return transfers.batches(studio.home)
        if op == 'transfer-verify':
            graph.shape(data, 'batch', 'Check import')
            return dict(verified=transfers.verify(studio.home, data['batch']))
        if op == 'transfer-history':
            graph.shape(data, 'batch key', 'Import history')
            return transfers.history(studio.home, data['batch'], data['key'])
        if op == 'graph-edit':
            return edits.edit(data)
        if op == 'graph-list':
            graph.shape(data, '', 'Graphs')
            view = studio.bootstrap()
            return dict(items=[dict(source, name=g['name'], version=g['version'],
                                    nodes=len(g['nodes']), effects=graph.effects(g))
                               for g, source in zip(view['graphs'], view['graphSources'])],
                        warnings=view['warnings'])
        if op == 'graph-read':
            graph.shape(data, 'pin', 'Read graph')
            pin = data['pin']
            for source in examples.library():
                if graph.digest(source) == pin:
                    return dict(graph=source, digest=pin)
            return dict(graph=studio.versions.read(pin), digest=pin)
        if op == 'schedule-preview':
            graph.shape(data, 'cron timezone', 'Schedule preview')
            zone = data['timezone']
            return dict(next=clock_rules.occurrences(data['cron'], int(self.schedules.clock()), zone, 3),
                        timezone=zone)
        graph.require(op in SCHEDULES, 'Unknown workspace operation')
        with studio.mutex:
            graph.require(not studio.stopping and not self.halt.is_set(), 'Studio is closing.')
            if op in ('schedule-enroll', 'schedule-fire', 'schedule-tick', 'schedule-resume'):
                graph.require(not studio.selecting, 'Finish choosing a provider first.')
            if op == 'schedule-enroll':
                graph.require(data.get('confirmed') is True, 'Review and confirm this schedule action')
                grants = graph.effects(graph.validate(data['graph']))
                self._authorize(grants, enrolling=True)
                graph.require(data['grants'] == grants, 'Check the current permissions before scheduling.')
            result = self.schedules.request(SCHEDULES[op], data)
            if op == 'schedule-list' and os.path.lexists(studio.home / 'transfers'):
                result = dict(result, hasImports=True)
            with local_services.access(studio.home) as state:
                return dict(result, automatic=self.running() and state['scheduler'],
                            scheduler=state['scheduler'], warning=self.warning)
