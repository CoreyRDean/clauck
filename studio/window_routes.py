"""Editor assets and request context for the authenticated Studio window.

Only the loopback HTTP handler consults LOCAL_POST. A request body cannot
select the context. Each operation still verifies its own permissions.
"""

import re

import graph

LOCAL_POST = frozenset({
    '/api/review-cycle', '/api/dashboard-read', '/api/dashboard-change', '/api/dashboard-review',
    '/api/graph-delete-preview', '/api/graph-delete', '/api/graph-deleted', '/api/graph-restore',
    '/api/library-origins', '/api/cog-list', '/api/cog-read', '/api/cog-check', '/api/cog-review', '/api/cog-save', '/api/cog-favorite',
    '/api/read', '/api/decision', '/api/inbox', '/api/inbox-stop-preview', '/api/notice-read', '/api/queue-inspect', '/api/queue-remove',
    '/api/transfer-preview', '/api/operator-note', '/api/find-input', '/api/approved-text', '/api/fork-preview', '/api/fork-stage',
    '/api/manual-preview', '/api/manual-record', '/api/retry-review', '/api/long-call',
    '/api/run-instructions', '/api/initial-evidence', '/api/source-desk',
    '/api/conversation-list', '/api/conversation-open', '/api/conversation-keep', '/api/conversation-delete',
    '/api/resource-plan', '/api/resource-check-save', '/api/reference-refresh', '/api/route-preview', '/api/resource-inventory',
    '/api/program-config', '/api/program-preview', '/api/program-run',
    '/api/api-config', '/api/api-preview', '/api/api-run',
    '/api/show-outputs', '/api/reveal-evidence', '/api/work-tools', '/api/work-files',
    '/api/repair-preview', '/api/repair-sources', '/api/repair-measure', '/api/repair-apply', '/api/dynamic-repair', '/api/dynamic-preview',
    '/api/services', '/api/set-service', '/api/provider-hold', '/api/status', '/api/build-check', '/api/build-preview', '/api/build', '/api/build-connect',
    '/api/store-list', '/api/store-keep', '/api/store-skill', '/api/store-inspect', '/api/store-save-file',
    '/api/start', '/api/action',
})

MIME = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css',
        '.svg': 'image/svg+xml', '.ico': 'image/x-icon'}


def review_cycle(data):
    import cycle_review
    graph.shape(data, 'raw expected', 'Cycle for review')
    graph.require(isinstance(data['raw'], str) and isinstance(data['expected'], str),
                  'Supply the Cycle text and reviewed digest')
    definition, report = cycle_review.review(data['raw'].encode(), data['expected'])
    return dict(graph=definition, report=report)


def review_file(path, expected):
    import cycle_review
    definition, _ = cycle_review.review(cycle_review.read_file(path), expected)
    return definition


def dynamic_action(studio, op, data):
    import dynamic_preview
    with studio.mutex:
        graph.require(not studio.stopping and data['id'] not in studio.active
                      and not studio.turns.for_run(data['id']), 'Open the latest idle checkpoint.')
        if op == 'dynamic-repair':
            return dynamic_preview.replace(studio.engine, data)
        snapshot = studio.engine.peek(data['id'], activity=True)
    # A read-only evaluation runs outside the window lock. Save checks the
    # checkpoint again under lock and requires a new approval.
    return dynamic_preview.inspect(snapshot, data)


def build_connect(studio, data):
    import engine
    graph.shape(data, 'editor token base source', 'Local connection')
    graph.require(all(type(v) is str for v in data.values()), 'Check the connection details.')
    with studio.mutex:
        entry = studio.connection_drafts.get(data['editor'])
        graph.require(not studio.stopping and entry and entry[:2] == (data['token'], data['base'])
                      and entry[2], 'This proposal changed. Review the current request.')
        # This callback can validate the captured reply, never dispatch a turn.
        result = entry[2](data['source'])
        result['provenance'] = engine._provenance(result['provenance'])
        # Closing a dialog or losing a response must not consume this
        # local check. Repeating the selection has the same receipt ID.
        return result


def inbox_actions(studio, result, warnings):
    result['queue'] = studio.turns.rows()
    eligible = stoppable(studio.engine, result['runs'], result['failures'])
    result['stoppable'] = sorted(key for key in eligible if not studio.turns.for_run(key))
    result['waitingCalls'] = studio.long_calls.list()
    try:
        result['finished'] = studio.inbox.finished(result['runs'])
    except (OSError, ValueError):
        warnings.append('Could not load completion notices. Finished runs are available in Runs.')


def editor_request(studio, op, data):
    if op == 'review-cycle':
        return review_cycle(data)
    if op == 'build-connect':
        return build_connect(studio, data)
    if op.startswith('resource-') or op in ('reference-refresh', 'route-preview'):
        return resources(studio, op, data)
    if op.startswith('dashboard-'):
        return dashboard_request(studio, op, data)
    return library_request(studio, op, data)


def dashboard_request(studio, op, data):
    import dashboard
    with studio.mutex:
        graph.require(not studio.stopping, 'Studio is closing.')
        if op == 'dashboard-read':
            graph.shape(data, '', 'Dashboard')
            return dashboard.read(studio.home)
        if op == 'dashboard-change':
            return dashboard.change(studio.home, data)
        graph.shape(data, 'pin revision', 'Dashboard shortcut')
        return dict(data, graph=dashboard.require(studio.home, data['pin'], data['revision']))


def check_shortcut(studio, data):
    studio.engine._path(data.get('occurrence'))
    graph.shape(data['dashboard'], 'pin revision', 'Dashboard shortcut')
    graph.require(graph.digest(data['graph']) == data['dashboard']['pin'],
                  'Review the pinned Cycle again.')


def queue_request(studio, op, data):
    payload = {k: v for k, v in data.items() if k not in ('whenBusy', 'queueBytes')}
    if op == 'start' and 'dashboard' in data:
        import dashboard
        ref = data['dashboard']
        # Serialize occurrence lookup and queue admission with direct starts.
        with studio.mutex:
            if studio.engine._path(data['occurrence']).exists():
                return studio.request(op, payload, local_log=True)
            dashboard.require(studio.home, ref['pin'], ref['revision'])
            return studio.turns.submit(op, payload, confirmed_bytes=data.get('queueBytes'))
    return studio.turns.submit(op, payload, confirmed_bytes=data.get('queueBytes'))


def dashboard_admission(home, ref, workflow):
    import dashboard
    return dashboard.admission(home, ref, workflow)


def library_request(studio, op, data):
    if op == 'library-origins':
        # Read-only snapshot. Do not block run decisions while inspecting local packages.
        import package_store
        graph.shape(data, '', 'Local package sources')
        with studio.mutex:
            graph.require(not studio.stopping, 'Studio is closing.')
        return package_store.library_origins(studio)
    with studio.mutex:
        graph.require(not studio.stopping, 'Studio is closing.')
        if op.startswith('cog-'):
            import cogs
            return cogs.request(studio, op, data)
        import graph_trash
        return graph_trash.request(studio, op, data)


def stoppable(service, summaries, failures):
    """Only current investigation rows offer Stop. Never act on a queued request."""
    actionable = {f['id'] for f in failures if f['reason'] not in ('blocked', 'checkpoint')}
    held = {f['id'] for f in failures if f['reason'] == 'blocked'}
    if held:
        from foreground_store import frozen
        actionable -= {rid for rid in held if frozen(service._path(rid))}
    return {s['id'] for s in summaries if s['id'] in actionable and not s['baseline']
            and not s['recovery'] and s['status'] in (
                'ready', 'running', 'waiting', 'paused', 'limited', 'failed', 'uncertain')}


def stop_preview(service, data):
    """Bind a single row to one run occurrence without returning results or decision tokens."""
    import decisions
    import engine
    import inspection
    rid, expected, ref = data['id'], data['expected'], data['inboxStop']
    graph.shape(ref, 'node reason digest', 'Review the Inbox step')
    run = service.peek(rid, activity=True)
    summary = inspection.activity(run)
    rows = decisions.failures(run)
    graph.require(type(expected) is int and expected == summary['seq'] and ref['digest'] == summary['digest']
                  and rid in stoppable(service, [summary], rows)
                  and any(f['node'] == ref['node'] and f['reason'] == ref['reason']
                          and f['reason'] not in ('blocked', 'checkpoint') for f in rows),
                  'This run changed. Review the latest Inbox before stopping.')
    plan = engine._Plan.for_run(run)
    affected = [dict(node=k, label=plan.nodes[k]['label'], status=s['status'])
                for k, s in run['states'].items() if s['status'] not in engine.DONE]
    return dict(summary, started=run['events'][0]['time'], steps=affected,
                uncertain=any(e.get('status') == 'uncertain' for e in run['events']) or
                          any(s['status'] == 'uncertain' for s in affected))


def inbox_stop(studio, op, data):
    preview = op == 'inbox-stop-preview'
    graph.shape(data, 'id expected inboxStop' if preview else 'id expected inboxStop command note',
                'Review one Inbox run')
    graph.require(type(data['id']) is str and (preview or data['command'] == 'cancel'),
                  'Review one Inbox run.')
    with studio.mutex:
        graph.require(not studio.stopping and not studio.turns.for_run(data['id']),
                      'Check the latest Inbox and any queued request before stopping.')
        current = stop_preview(studio.engine, data)
        if preview:
            return current
        # Reuse ordinary Stop. The engine checks the sequence again under its journal lock.
        return studio._request(op, data, local_log=True)


def resources(studio, op, data):
    if op == 'resource-check-save':
        return check_save(studio, data)
    if op == 'route-preview':
        import evidence_routes
        return evidence_routes.request(data)
    if op == 'reference-refresh':
        import ref_grants
        graph.shape(data, 'token selected', 'Review file versions')
        return ref_grants.Store(studio.home).refresh(data['token'], data['selected'])
    import resource_plan
    if op == 'resource-inventory':
        return resource_plan.inventory(data)
    return resource_plan.request(studio, data)


def check_save(studio, data):
    """Recompute a confirmed edit. Inspect exactly one immutable edge without recording anything."""
    import resource_plan

    graph.shape(data, 'graph base changes selection mode confirm', 'Check saved version')
    graph.require(data['mode'] == 'save' and type(data['confirm']) is str, 'Compare this save again.')
    with studio.mutex:
        graph.require(not studio.stopping, 'Studio is closing. Reopen the workspace.')
        result = resource_plan.request(studio, dict(data, confirm=None))
        check = result['originals']
        graph.require(data['confirm'] == result['comparison'] and
                      (check is None or check['status'] == 'checked'), resource_plan._REVIEW)
        a, b = result['original'], result['digest']
        versions = studio.versions
        link = versions.root / (a + '.json')
        target = versions.library / (b + '.json')
        versions.read(a)
        graph.require(not link.is_symlink() and not target.is_symlink(), 'The saved version is unsafe.')
        if link.exists():
            expected = graph.encode(dict(previous=a, next=b))
            graph.require(link.is_file() and link.stat().st_size == len(expected) and link.read_bytes() == expected,
                          'The version link differs. Check the saved workflow before making another change.')
            versions.read(b)
            state = 'linked'
        elif target.exists():
            versions.read(b)
            state = 'unlinked'
        else:
            state = 'missing'
        return dict(result, versionState=state)


def _editor_asset(web, name):
    """Use the ordered sheet list in index.html for both Studio entry points.

    macOS can cap the pending connection queue below the number of editor
    files. Serve the adjacent local styles as one same-origin resource.
    Keep the individual files available for inspection and development.
    """
    if name not in ('index.html', 'editor-styles.css'):
        return None
    index = web / 'index.html'
    if index.is_symlink() or not index.is_file():
        return None
    html = index.read_bytes()
    sheets = list(re.finditer(rb'(?m)^<link rel="stylesheet" href="([\w.-]+\.css)">\r?\n', html))
    if not sheets or any(a.end() != b.start() for a, b in zip(sheets, sheets[1:])):
        return html if name == 'index.html' else None
    if name == 'index.html':
        return (html[:sheets[0].start()] + b'<link rel="stylesheet" href="editor-styles.css">\n'
                + html[sheets[-1].end():])
    paths = [web / match[1].decode('ascii') for match in sheets]
    if any(p.is_symlink() or not p.is_file() for p in paths):
        return None
    return b'\n'.join(p.read_bytes() for p in paths)


def asset(web, name):
    """Return the requested local bytes and media type, or no resource."""
    if not re.fullmatch('[A-Za-z0-9_.-]+', name):
        return None
    path = web / name
    if path.suffix not in MIME:
        return None
    if name in ('index.html', 'editor-styles.css'):
        data = _editor_asset(web, name)
        if data is not None:
            return data, MIME[path.suffix]
    elif path.is_file() and not path.is_symlink():
        return path.read_bytes(), MIME[path.suffix]
    return None
