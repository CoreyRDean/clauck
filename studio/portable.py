"""One offline Studio run. No scheduler, account, provider, or server imports."""
import os
from pathlib import Path
import tempfile

import engine
import graph
import inspection
import intake


def _journal(home):
    for folder in (home, home / 'runs'):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = folder.lstat()
        if folder.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('Use a private Studio home and runs directory owned by you, both with mode 0700.')
    return home / 'runs'


def _report(run, retained):
    status = run['status']
    code = 0 if status == 'completed' else 2 if status in ('paused', 'limited', 'waiting') else 3
    outputs = {}
    if status == 'completed':
        _, sinks = graph.interface(run['graph'])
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
                      outputs=outputs, issues=issues, callLimit=0, expanded=len(run['states']))


def run(cycle, inputs, *, home=None, max_nodes=256, call_limit=0):
    """Return (shell status, JSON report) after all runnable local branches settle."""
    graph.require(type(max_nodes) is int and 1 <= max_nodes <= 256, 'Use --max-nodes from 1 to 256.')
    graph.require(type(call_limit) is int and call_limit == 0, 'Offline runs require --call-limit 0.')
    graph.validate(inspection.safe_numbers(cycle))
    inspection.safe_numbers(inputs)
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

    def execute(directory):
        service = engine.Engine(_journal(directory), invoke=None)
        key = service.create(cycle, inputs, [], call_limit=0)
        return _report(service.advance(key), home is not None)

    if home is not None:
        return execute(Path(home))
    with tempfile.TemporaryDirectory(prefix='clauck-') as folder:
        return execute(Path(folder))
