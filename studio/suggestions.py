"""Optional read-only follow-ups for successful Studio bridge calls."""
import re


def _identifier(value, length=64):
    return type(value) is str and len(value) == length and re.fullmatch('[a-f0-9]+', value)


def _rows(value):
    # Limit work even if a list contains only duplicates or malformed rows.
    if type(value) is list:
        for row in value[:100]:
            if type(row) is dict:
                yield row


def next_steps(name, result, *, actor):
    """Return up to three complete reads. Never copy prompts, grants or decision tokens."""
    if actor not in ('cli', 'mcp') or type(name) is not str or type(result) is not dict:
        return []
    steps = []

    def offer(title, operation, **arguments):
        if len(steps) < 3 and not any(s['operation'] == operation and s['arguments'] == arguments
                                      for s in steps):
            steps.append(dict(title=title, operation=operation, arguments=arguments))

    def run(row, title):
        if _identifier(row.get('id'), 32):
            offer(title, 'read', id=row['id'])

    def graph(pin):
        if _identifier(pin):
            offer('Open this Cycle version', 'graph-read', pin=pin)

    if name in ('start', 'action', 'recover', 'baseline', 'report'):
        run(result, 'Check the current run')
    elif name == 'inbox':
        for row in _rows(result.get('items')):
            run(row, 'Inspect a run awaiting a decision')
        for row in _rows(result.get('runs')):
            run(row, 'Inspect a recent run')
    elif name == 'read' and result.get('hasRoadmap') is True and not result.get('needsBaseline'):
        events = result.get('events')
        if type(events) is list and events and type(events[-1]) is dict:
            seq = events[-1].get('seq')
            if (type(seq) is int and 0 < seq <= 2**53 - 1 and
                    _identifier(result.get('id'), 32) and _identifier(result.get('digest'))):
                offer('Open the work list at this checkpoint', 'run-roadmap',
                      id=result['id'], digest=result['digest'], seq=seq)
    elif name in ('save', 'copy-graph', 'version-save', 'legacy-create'):
        graph(result.get('digest'))
    elif name == 'extract-save':
        graph(result.get('pin'))
    elif name == 'graph-list':
        for row in _rows(result.get('items')):
            if row.get('origin') in ('saved', 'example'):
                graph(row.get('pin'))
    elif name in ('build', 'proposals'):
        for row in _rows(result.get('items') if name == 'proposals' else [result]):
            if _identifier(row.get('receipt')):
                offer('Review the saved proposal', 'proposal', receipt=row['receipt'])
    elif name == 'handoff-submit' and _identifier(result.get('receipt')):
        offer('Review the handoff', 'handoff-open', receipt=result['receipt'])
    return steps
