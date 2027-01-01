"""Local display of verified decisions and evidence for individual fields in a collection."""
import os

import engine
import graph
from run_lookup import _record, _decision, _ERRORS


def _input_key(plan, key, port):
    """Resolve one expanded edge, including the selected outlet of a pinned Cycle."""
    source, = [name for name, slot, _ in plan.edges[key] if slot == port]
    return source


def _binding(plan, key, state, port, **attributes):
    return dict(port=port, source=_input_key(plan, key, port),
                version=state['versions'][port], **attributes)


def _wrapper(plan, key):
    node = plan.nodes[key]
    return key in plan.aggregates or (node['kind'] == 'script' and node['config']['op'] == 'collect')


def _forward_port(plan, key, ports):
    """Forwarders may keep a decision. An equivalent value from a formatter cannot."""
    node = plan.nodes[key]
    kind, op = node['kind'], node['config'].get('op')
    if ((kind == 'check' and op == 'result') or (kind == 'script' and op == 'identity')
            or (kind == 'cycle' and key not in plan.aggregates)
            or (kind == 'input' and '/' in key) or kind == 'review'):
        if kind == 'review' and len(ports) == 2 and 'artifact' in ports:
            return 'artifact'
        if len(ports) == 1:
            return next(iter(ports))


def _forwarder(plan, key, state, values):
    port = _forward_port(plan, key, values)
    if port is not None:
        graph.require(graph.digest(state['output']) == graph.digest(values[port]), 'Changed result.')
        return _binding(plan, key, state, port)


def _observation(run, agent, attempt, path, text, after, before):
    """Reconstruct a recorded first read. Never open the file or trust the Agent's report."""
    import json
    arguments = {graph.digest(dict(path=path)), graph.digest(dict(path=path, offset=0))}
    raw = text.encode()
    result = dict(text=text[:8192], sha256=graph._digest_bytes(raw), bytes=len(raw),
                  next=8192 if len(text) > 8192 else None)
    encoded = json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode()
    for e in reversed(run['events'][after:before-1]):
        if e['event'] != 'work-tool' or e['node'] != agent or e['attempt'] != attempt:
            continue
        record = e['record']
        if record['tool'] == 'read_file' and record['arguments'] in arguments:
            if (record['ok'] is True and record['response'] == graph._digest_bytes(encoded)
                    and record['bytes'] == len(encoded)):
                return e['seq']
            break


def _receipt(run, plan, key, state, values):
    name = plan.nodes[key]['config']['arg']
    graph.require(graph.text_receipt(values, name) == state['output'], 'Changed receipt.')
    text_port, = (p for p in values if type(values[p]) is str)
    claim_port, = (p for p in values if type(values[p]) is dict)
    author = _input_key(plan, key, claim_port)
    record, _ = _record(run, plan, author)
    claim = dict(check=key, checkVersion=state['version'], claim=author,
                 claimVersion=record['version'], name=name)
    return _binding(plan, key, state, text_port), claim


def _approval_item(run, plan, gate, state, values, field, claims):
    if 'form' in plan.nodes[gate]['config'] or len(values) != 1:
        return
    seq = _decision(run, gate, state)
    port, = values
    if not seq or graph.digest(values[port]) != graph.digest(state['output']):
        return
    child = state['output']
    for name in field:
        child = child[name]
    item = dict(gate=gate, version=state['version'], seq=seq, fields=list(field), ports=[], routes=[],
                source=_input_key(plan, gate, port), sourceVersion=state['versions'][port], receipts=[])
    if type(child) is str:
        item.update(sha256=graph._digest_bytes(child.encode()), bytes=len(child.encode()))
    for claim in claims:
        author = claim['claim']
        record = run['states'][author]
        if plan.nodes[author]['kind'] == 'agent' and not record.get('editedByOperator'):
            completed, = (e['seq'] for e in run['events'] if e['event'] == 'completed'
                          and e['node'] == claim['check'] and e['version'] == claim['checkVersion'])
            observation = _observation(run, author, record['attempts'], claim['name'], child, seq, completed)
            if observation:
                claim['observation'] = observation
        item['receipts'].append(claim)
    return item


def _checked_field(run, plan, source, receipt):
    """Match the wire that supplied the checked text, even when equal copies are present."""
    _, inputs = _record(run, plan, receipt['check'])
    text_port, = (p for p, value in inputs.items() if type(value) is str)
    selected = ()
    key = _input_key(plan, receipt['check'], text_port)
    origins = {}
    while key not in origins:
        state, values = _record(run, plan, key)
        origins[key] = selected
        node = plan.nodes[key]
        if node['kind'] == 'script' and node['config']['op'] == 'field':
            selected = (node['config']['arg'],) + selected
            key = _input_key(plan, key, next(iter(values)))
        elif node['kind'] == 'check' and node['config']['op'] == 'equals_input':
            # This rule returns the first value after testing the pair.
            key = _input_key(plan, key, next(iter(values)))
        else:
            step = _forwarder(plan, key, state, values)
            if not step:
                break
            key = step['source']
    pending = [(source, ())]
    matches = []
    while pending:
        key, path = pending.pop()
        if key in origins:
            matches.append(path + origins[key])
        elif _wrapper(plan, key):
            _, values = _record(run, plan, key)
            pending.extend((_input_key(plan, key, port), path + (port,)) for port in values)
    if len(matches) == 1:
        return list(matches[0])


def _file_evidence(run, plan, source):
    """Find a checked receipt whose actual file fields were collected for approval."""
    if not _wrapper(plan, source):
        return
    state, values = _record(run, plan, source)
    fields, checks = {}, {}
    for port in values:
        key = _input_key(plan, source, port)
        node = plan.nodes[key]
        if _wrapper(plan, key):
            yield from _file_evidence(run, plan, key)
            continue
        op = node['config'].get('op')
        if node['kind'] == 'script' and op in ('field', 'count'):
            result, inputs = _record(run, plan, key)
            slot, = inputs
            author = _input_key(plan, key, slot)
            if op == 'field':
                name = node['config']['arg']
                if name in ('path','sha256','bytes') and type(inputs[slot]) is dict:
                    if graph.digest(inputs[slot].get(name)) == graph.digest(result['output']):
                        fields.setdefault(author, set()).add(name)
                continue
            key = author
            node = plan.nodes[key]
        if node['kind'] == 'check' and node['config']['op'] == 'text_receipt':
            _, receipt = _receipt(run, plan, key, *_record(run, plan, key))
            # One writer can feed two checks on different fields with
            # identical bytes. Never let traversal order choose the evidence.
            checks.setdefault(receipt['claim'], {})[key] = receipt
    for author, names in fields.items():
        if names == {'path','sha256','bytes'} and author in checks and plan.nodes[author]['kind'] == 'program':
            record, _ = _record(run, plan, author)
            data = record['output']
            if len(checks[author]) != 1:
                continue
            proof, = checks[author].values()
            name = proof['name']
            path = data.get('path')
            if (type(path) is str and path.isprintable() and os.path.isabs(path)
                    and os.path.normpath(path) == path and os.path.basename(path) == name):
                yield data, proof


def _reports(run, plan, collector, items):
    """A local Script can report a final comparison. It cannot attest to its own file I/O."""
    _, values = _record(run, plan, collector)
    for port in values:
        key = _input_key(plan, collector, port)
        node = plan.nodes[key]
        if node['kind'] != 'program' or type(values[port]) is not dict:
            continue
        state, inputs = _record(run, plan, key)
        slot = node['config']['stdin']
        if slot not in inputs:
            continue
        gate = _input_key(plan, key, slot)
        item = items.get((gate, ()))
        if not item or state['versions'][slot] != item['version']:
            continue
        approved = inputs[slot]
        if type(approved) is not dict:
            continue
        candidates = list(_file_evidence(run, plan, item['source']))
        if len(candidates) != 1:
            continue
        original, proof = candidates[0]
        material = _checked_field(run, plan, item['source'], proof)
        if not material:
            continue
        text = approved
        for segment in material:
            text = text[segment]
        if text != original['readback']:
            continue
        finished, = (e for e in run['events'] if e['event'] == 'completed'
                     and e['node'] == key and e['version'] == state['version'])
        if finished['seq'] <= item['seq'] or not finished.get('scriptResult'):
            continue
        result = state['output']
        if not all(k in result for k in ('sha256','bytes','path','bytesMatch')):
            continue
        same = (result['bytesMatch'] is True and type(result['bytes']) is int and
                all(result[k] == original[k] for k in ('path','sha256','bytes')) and
                all(k not in result or result[k] == original[k] for k in ('readback','name')))
        item.setdefault('reports', []).append(dict(port=port, node=key, version=state['version'],
            seq=finished['seq'], name=proof['name'], material=material, receipt=proof['claim'], receiptVersion=proof['claimVersion'],
            check=proof['check'], checkVersion=proof['checkVersion'], stdin=slot,
            status='consistent' if same else 'disputed'))


def _parts(run, plan, collector):
    """Trace each active port to a decision, including boxed and selected Cycle outlets."""
    items = {}
    pending = [(collector, (), (), (), ())]
    while pending:
        key, path, route, field, claims = pending.pop()
        state, values = _record(run, plan, key)
        node = plan.nodes[key]
        kind, op = node['kind'], node['config'].get('op')
        if _wrapper(plan, key):
            graph.require(graph.digest(values) == graph.digest(state['output']), 'Changed collection.')
            for port in ([field[0]] if field else reversed(values)):
                step = _binding(plan, key, state, port, collected=True)
                nested = path if field else path + (port,)
                pending.append((step['source'], nested, route + (step,), field[1:], claims))
            continue
        if kind == 'human':
            part = _approval_item(run, plan, key, state, values, field, claims)
            if part:
                group = items.setdefault((key, field), part)
                group['ports'].append('.'.join(path))
                group['routes'].append(route)
                for claim in part['receipts']:
                    if claim not in group['receipts']:
                        group['receipts'].append(claim)
            continue
        if kind == 'check' and op == 'text_receipt':
            step, claim = _receipt(run, plan, key, state, values)
            claims = claims + (claim,)
        elif kind == 'script' and op == 'field':
            port, = values
            name = node['config']['arg']
            graph.require(graph.digest(values[port][name]) == graph.digest(state['output']), 'Changed field.')
            step = _binding(plan, key, state, port, field=name)
            field = (name,) + field
        else:
            step = _forwarder(plan, key, state, values)
        if step:
            pending.append((step['source'], path, route + (step,), field, claims))
    _reports(run, plan, collector, items)
    return list(items.values())


def collected_result(runtime, run):
    """Rebuild local display from a committed record. Never duplicate stored contents."""
    if run['status'] != 'completed' or run.get('needsBaseline') or run.get('needsRecovery'):
        return None
    try:
        ends = graph.result_ports(run['graph'])
        if len(ends) != 1 or type(run['states'][ends[0]].get('output')) is not dict:
            return None
        output, = ends
        plan = engine._Plan.for_run(run)
        collector, forwarding = output, []
        while not _wrapper(plan, collector):
            step = _forwarder(plan, collector, *_record(run, plan, collector))
            if not step:
                return None
            forwarding.append(step)
            collector = step['source']
        import audit
        import retention
        latest, pending = retention._head(runtime._path(run['id']).with_suffix('.lock'), engine._binding(run))
        if pending or latest.hex() != graph.digest(run):
            return None
        # Replay the record without invoking an Agent, external script or API.
        audit.trace(run, plan)
        items = _parts(run, plan, collector)
        if items:
            return dict(output=output, version=run['states'][output]['version'], forwarding=forwarding,
                        collector=collector, collectorVersion=run['states'][collector]['version'], items=items)
    except _ERRORS + (StopIteration,):
        return None

def describe_routes(trace, plan):
    """Describe the actual operations independently of proposed approval paths."""
    for key, record in trace.items():
        node = plan.nodes[key]
        if _wrapper(plan, key):
            record['collects'] = True
        elif node['kind'] == 'script' and node['config']['op'] == 'field':
            record['selectedField'] = node['config']['arg']
        else:
            ports = [w['port'] for w in record.get('ports', ()) if w.get('use') == 'used']
            port = _forward_port(plan, key, ports)
            if port is not None:
                record['forwardPort'] = port
