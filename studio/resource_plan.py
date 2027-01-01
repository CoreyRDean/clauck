"""Local, reversible Agent edits. Never issue a run grant or interpret a model's suggestions."""
from copy import deepcopy

import agent_access
import builder
import cycles
import engine
import graph
import initial_evidence
import inspection
import privacy
import ref_grants
import ref_tools

_REVIEW = 'The proposal or its sources changed. Compare the changes again.'


def _edit(home, draft, change):
    n = next((n for n in draft['nodes'] if n['id'] == change['node']), None)
    graph.require(n and n['kind'] == 'agent', 'Choose an Agent to edit.')
    cfg = n['config']
    old = deepcopy(cfg)
    if 'needs' in change:
        if change['needs'] is None:
            cfg.pop('needs', None)
        else:
            graph._needs(n['id'], change['needs'])
            cfg['needs'] = deepcopy(change['needs'])
    if 'prompt' in change:
        graph.require(graph.string(change['prompt']) and change['prompt'].strip(),
                      'Enter instructions for the Agent.')
        cfg['prompt'] = change['prompt']
    if 'useDefaults' in change:
        graph.require(change['useDefaults'] is True and not {'tools', 'instructions', 'runTools'}.intersection(change)
                      and cfg.get('access') == dict(tools=[], instructions=[]),
                      'Only an empty selection can switch to run defaults here. Review other selections in the editor.')
        del cfg['access']
    if {'tools', 'instructions', 'runTools'}.intersection(change):
        graph.require('access' in cfg or 'tools' in change, 'Choose the replacement for run defaults.')
        access = cfg.setdefault('access', dict(tools=[], instructions=[]))
        for field in ('tools', 'instructions'):
            if field in change:
                access[field] = deepcopy(change[field])
        if 'runTools' in change:
            graph.require(type(change['runTools']) is bool, 'Review the run tool choice.')
            if change['runTools']:
                access['runTools'] = True
            else:
                access.pop('runTools', None)
        graph._access(access)
        # The model never chooses a local pin. Recheck changes against bytes in this workspace.
        if 'instructions' in change and access['instructions'] != old.get('access', {}).get('instructions', []):
            agent_access._load(home, access)
    graph.require(old != cfg, 'The Agent already has these settings.')
    step = '/'.join([*change['path'], n['id']])
    row = dict(node=step, label=n['label'], before=old.get('access'), after=cfg.get('access'),
               forks=[])
    if old.get('needs') != cfg.get('needs'):
        row['needs'] = dict(before=old.get('needs'), after=cfg.get('needs'))
    if old['prompt'] != cfg['prompt']:
        row['prompt'] = dict(before=old['prompt'], after=cfg['prompt'])
    return row


def _batch(home, source, changes):
    """Compare all edits on one instance before making its single fork."""
    groups = {}
    for index, change in enumerate(changes):
        graph.require(type(change) is dict and change.keys() <=
                      {'path', 'node', 'prompt', 'tools', 'instructions', 'useDefaults', 'runTools', 'needs'} and
                      {'path', 'node'} < change.keys(), 'Select an Agent and a change.')
        builder._scope(source, change['path'])
        groups.setdefault(tuple(change['path']), []).append((index, change))
    draft, rows = source, [None] * len(changes)
    for path, items in groups.items():
        local, _ = builder._scope(draft, list(path))
        edited = deepcopy(local)
        seen = set()
        for index, change in items:
            key = change['node']
            graph.require(type(key) is str and key not in seen, 'Combine the changes to each Agent.')
            seen.add(key)
            rows[index] = _edit(home, edited, change)
        privacy.screen(edited)
        result = builder._assemble(draft, dict(graph=edited, question='', summary=''), list(path), None)
        draft = graph.validate(result['graph'])
    # Different nested targets can share an ancestor. Show only its final pin,
    # never a transient intermediate pin produced while assembling the graph.
    reported = set()
    for path, items in groups.items():
        original, updated = source, draft
        for depth, key in enumerate(path, 1):
            old = next(n['config']['pin'] for n in original['nodes'] if n['id'] == key)
            new = next(n['config']['pin'] for n in updated['nodes'] if n['id'] == key)
            if path[:depth] not in reported:
                rows[items[0][0]]['forks'].append(dict(id=key, before=old, after=new))
                reported.add(path[:depth])
            original, updated = original['packages'][old], updated['packages'][new]
    return draft, rows


def _recipients(definition):
    plan = engine._Plan(definition)
    return {k:list(n['config'].get('access', {}).get('tools', graph.REFERENCE_TOOLS))
            for k, n in plan.nodes.items() if engine.allows_references(n)}


def _measure(home, definition, selection):
    graph.shape(selection, 'references question receipt', 'Recheck originals')
    refs = selection['references']
    graph.shape(refs, 'input selected token confirmed', 'Selected originals')
    graph.require(refs['confirmed'] is True and type(selection['receipt']) is bool
                  and type(refs['input']) is str
                  and inspection.summary(definition)['collections'].get(refs['input']) == '',
                  'Confirm the local selection first.')
    try:
        documents = ref_grants.Store(home).preview_documents(refs['token'], refs['selected'])
    except ValueError:
        return dict(status='changed',
                    reason='A selected original changed or is unavailable. Check the versions before applying.')
    import source_checks
    out = dict(status='checked', count=len(documents), inventory=graph.digest(source_checks._measure(documents)),
               explicitBudget=ref_tools.listing_budget(len(documents)),
               size=sum(map(len, documents.values())))
    if selection['receipt']:
        try:
            out['receipt'] = initial_evidence._Selection(definition, refs, selection['question']).measure(documents)
        except ValueError as exc:
            # Removing the last eligible reader is allowed, but an old receipt cannot transfer.
            out['receiptProblem'] = str(exc)
    return out


def request(studio, data):
    graph.shape(data, 'graph base changes selection mode confirm', 'Compare Agent settings')
    source = graph.validate(data['graph'])
    mode = data['mode']
    graph.require(graph.digest(source) == data['base'], 'The workflow changed. Reopen this comparison.')
    changes = data['changes']
    graph.require(type(changes) is list and 1 <= len(changes) <= 256
                  and mode in ('run', 'save', 'proposal'), 'Choose a change and where to apply it.')
    graph.require(mode == 'proposal' or not any(isinstance(c, dict) and ('useDefaults' in c or 'runTools' in c or 'needs' in c) for c in changes),
                  'Change the Agent mode in Builder or the graph editor.')
    draft, rows = _batch(studio.home, source, changes)
    if mode == 'save':
        major, minor, patch = cycles._version(source)
        draft = graph.validate(dict(draft, version=f'{major}.{minor}.{patch+1}'))
        cycles.successor(source, draft)
    before, after = inspection.plan_report(source), inspection.plan_report(draft)
    graph.require(before['effects'] == after['effects'] and before['plan']['collections'] == after['plan']['collections'],
                  'This change needs a new setup.')
    if mode != 'proposal':
        graph.require(graph.has_access(source) == graph.has_access(draft)
                      and engine.work_agents(engine._Plan(source)) == engine.work_agents(engine._Plan(draft)),
                      'Keep the current run defaults. Change the Agent mode in the graph editor.')
    check = _measure(studio.home, draft, data['selection']) if data['selection'] is not None else None
    result = dict(after, graph=draft, changes=rows, mode=mode, original=before['digest'],
                  previousTurns=before['plan']['turns'], recipients=_recipients(draft),
                  previousRecipients=_recipients(source), originals=check)
    result['comparison'] = graph.digest(['agent-edit-v1', result['original'], mode, after['digest'],
                                         data['selection'], check])
    if data['confirm'] is not None:
        graph.require(data['confirm'] == result['comparison'] and
                      (check is None or check['status'] == 'checked'), _REVIEW)
        if mode == 'save':
            with studio.mutex:
                graph.require(not studio.stopping, 'Studio is closing. Reopen the workspace.')
                # Same immutable version link and competing-editor protection as the Cycle editor.
                studio.versions.record(source, draft, studio.save_graph)
            result['saved'] = True
        result['applied'] = True
    return result

def inventory(data):
    """Review the actual assembled graph locally, including repeated and retained children."""
    import builder_resources
    graph.shape(data, 'graph', 'Review workflow settings')
    g = graph.validate(data['graph'])
    result = inspection.plan_report(g)
    findings = []
    def walk(local, path):
        scoped = dict(graph=g)
        builder_resources.report(scoped, local, local, path)
        findings.extend(scoped.get('resourceFindings', []))
        for n in local['nodes']:
            c = n['config']
            if n['kind'] in ('cycle', 'repeat') and c.get('limit', 1) > 0:
                walk(local['packages'][c['pin']], path + [n['id']])
    walk(g, [])
    import evidence_readiness
    import capability_preview
    import plan_inspection
    plan = engine._Plan(g)
    return dict(result, findings=findings, recipients=_recipients(g),
                requirements=plan_inspection.resources(plan, design=True),
                coverage=capability_preview.inspect(plan, result['plan']),
                passages=evidence_readiness.passage_routes(plan))
