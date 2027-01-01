"""One offline Studio run. No scheduler, account, provider, or server imports."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
import secrets
import threading
from pathlib import Path
import tempfile

import engine
import graph
import plan_inspection as inspection
import intake


class _Once(engine.Engine):
    """One offline occurrence with no paths, service, adapter, retry or resume API."""

    def __init__(self, cycle, inputs):
        # Use the same checks as create_once. Even a nested model step requires
        # grants, and this runner can never supply one.
        run = self._initial(cycle, inputs, [], secrets.token_hex(16), False, 0, None)
        self.model_ready = self.invoke = self.authorize = self.reader_factory = None
        self._data = engine._json(run)
        self._mutex = threading.Lock()

    @contextmanager
    def _edit(self, path):
        # A worker must see its frozen dispatch snapshot while its siblings
        # commit independently. As with the journal, a failed edit rolls back.
        with self._mutex:
            record = json.loads(self._data)
            yield record
            self._data = engine._json(record)

    def execute(self):
        with ThreadPoolExecutor(engine.WORKERS) as pool:
            return self._drive(None, False, 1, pool)


def _journal(home, group='runs', *, create=True):
    for folder in (home, home / group):
        if create:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = folder.lstat()
        if not folder.is_dir() or folder.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('Use a private Studio home and runs directory owned by you, both with mode 0700.')
    return home / group


def _report(run, retained):
    status = run['status']
    code = 0 if status == 'completed' else 2 if status in ('paused', 'limited', 'waiting') else 3
    outputs = {}
    if status == 'completed':
        definition = run['graph']
        sinks = graph.result_ports(definition)
        # Preserve the original single-input echo contract. A spare input
        # alongside real work must never become a returned result.
        if len(definition['nodes']) == 1 and definition['nodes'][0]['kind'] == 'input':
            sinks = [definition['nodes'][0]['id']]
        for key in sinks:
            state = run['states'][key]
            if state['status'] == 'completed':
                outputs[key] = state['output']
    issues = []
    for key, state in run['states'].items():
        if state['status'] in ('waiting', 'failed', 'uncertain', 'rejected'):
            issue = dict(node=key, status=state['status'])
            if 'error' in state:
                issue['error'] = state['error']
            issues.append(issue)
    return code, dict(id=run['id'], digest=run['digest'], status=status, retained=retained,
                      outputs=outputs, issues=issues, callLimit=0, expanded=len(run['states']),
                      **({'halt': run['halt']} if 'halt' in run else {}))


def _validate(cycle, inputs, max_nodes, call_limit, *, review_plans=False):
    graph.require(type(max_nodes) is int and 1 <= max_nodes <= 256, 'Use --max-nodes from 1 to 256.')
    graph.require(type(call_limit) is int and call_limit == 0, 'Offline runs require --call-limit 0.')
    graph.validate(inspection.safe_numbers(cycle), check_fields=True)
    inspection.safe_numbers(inputs)
    if not review_plans:
        graph.require(not graph.has_dynamic(cycle), 'Review generated Cycles in Studio. '
                      'For local folder plans or checklists use the full CLI with --review-plans and --home DIR.')
    graph.require(not graph.has_program(cycle), 'Scripts need approval in Studio.')
    graph.require(not graph.has_api(cycle, live=True), 'Live API calls need approval in Studio.')
    graph.require('haltParent' not in graph.effects(cycle), 'Approve child Halt permissions in Studio.')
    graph.require(not graph.effects(cycle), 'Offline runs cannot use inference. Review model steps in Studio.')
    plan = inspection.summary(cycle)
    graph.require(plan['expanded'] <= max_nodes, 'Cycle exceeds --max-nodes.')

    # Check supplied values before the engine creates a persistent directory.
    sources = graph.input_nodes(cycle)
    graph.require(type(inputs) is dict and inputs.keys() == sources.keys(),
                  'Supply inputs for these node IDs: ' + ', '.join(sources))
    for key, node in sources.items():
        graph.require_input(node, inputs[key])
    graph.require(len(graph.encode(inputs)) <= graph.LIMIT, 'Inputs exceed 2 MB')
    for key, pin in plan['collections'].items():
        if pin:
            intake.check_sources(inputs[key], pin)


def run(cycle, inputs, *, home=None, max_nodes=256, call_limit=0, ephemeral=False):
    """Return (shell status, JSON report) after all runnable local branches settle."""
    _validate(cycle, inputs, max_nodes, call_limit)
    if ephemeral:
        graph.require(home is None, 'An in-memory run cannot keep a journal.')
        return _report(_Once(cycle, inputs).execute(), False)

    def execute(directory):
        service = engine.Engine(_journal(directory), invoke=None)
        key = service.create(cycle, inputs, [], call_limit=0)
        return _report(service.advance(key), home is not None)

    if home is not None:
        return execute(Path(home))
    with tempfile.TemporaryDirectory(prefix='clauck-') as folder:
        return execute(Path(folder))
