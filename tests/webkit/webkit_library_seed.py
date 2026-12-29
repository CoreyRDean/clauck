"""Two formerly accepted Contains snapshots and one sound control in a private fixture."""


def seed(app, studio):
    records = {}
    for name, kind, term in [('Garden check', 'check', ''), ('Garden test', 'script', '\u001c\u0085'),
                             ('Garden control', 'script', 'seed')]:
        node = app.examples.node
        graph = app.examples.cycle(name, [
            node('input', 'Plant name', 'input', 0),
            node('search', name + ' phrase', kind, 1, out='text' if kind == 'check' else 'boolean',
                 op='contains', arg='seed'),
        ], [('input', 'search')])
        if app.graph.effects(graph):
            raise ValueError('Library fixture must remain offline')
        # Bypass only the current save check to represent an old snapshot on disk.
        graph['nodes'][1]['config']['arg'] = term
        if not term.strip():
            try:
                app.graph.validate(graph)
            except app.graph.EmptyCriterion:
                pass
            else:
                raise ValueError('Expected a missing Contains criterion')
        key = app.graph.digest(graph)
        raw = app.graph.encode(graph)
        with (studio.library / (key + '.json')).open('xb') as stream:
            stream.write(raw)
        records[name] = (key, raw)
    return records


def verify(app, studio, result, records):
    if result['current'] != app.graph.digest(app.examples.library()[0]):
        raise ValueError('The current example changed')
    if result['seen'] != {name: key for name, (key, _) in records.items()}:
        raise ValueError('The picker did not inspect the seeded snapshots')
    expected = {key + '.json': raw for key, raw in records.values()}
    if {p.name: p.read_bytes() for p in studio.library.glob('*.json')} != expected:
        raise ValueError('Browsing changed a saved graph')
    if any(studio.runs.iterdir()):
        raise ValueError('Browsing created a run')
