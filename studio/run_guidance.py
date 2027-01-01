"""Validate a run-only change to one Agent prompt. No grants, saves or model calls."""
from copy import deepcopy
import builder
import graph
import privacy


def revise(data):
    graph.shape(data, 'graph base path node prompt', 'Run instructions')
    source = graph.validate(data['graph'])
    graph.require(data['base'] == graph.digest(source), 'The graph changed. Open Run again.')
    prompt = data['prompt']
    graph.require(graph.string(prompt) and prompt.strip(), 'Enter instructions for the Agent.')
    local, _ = builder._scope(source, data['path'])
    draft = deepcopy(local)
    node = next((n for n in draft['nodes'] if n['id'] == data['node']), None)
    graph.require(node and node['kind'] == 'agent', 'Choose an Agent to edit.')
    node['config']['prompt'] = prompt
    privacy.screen(draft)
    # Use the same versioning and sibling preservation as an accepted Builder change.
    result = builder._assemble(source, dict(graph=draft, question='', summary=''), data['path'], None)
    updated = graph.validate(result['graph'])
    return dict(graph=updated, digest=graph.digest(updated))
