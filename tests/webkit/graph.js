press('json');
await until(() => find('#source')?.closest('dialog[open]'), 'Missing JSON editor');
const graph = JSON.parse(find('#source').value);
check(graph.name === 'Title workshop', 'Unexpected graph');
const child = graph.nodes.find(n => n.id === 'clean');
check(child.kind === 'cycle' && graph.packages[child.config.pin].name === 'Clean text',
      'Expected the pinned Clean text package');
press('close');
press('validate');
await until(() => find('#modal').open && find('#heading').textContent === 'Graph is valid',
            'Validation failed');
const digest = find('#content > pre:last-child').textContent.match(/^[a-f0-9]{64}$/)?.[0];
check(digest, 'Validation returned no digest');
press('close');
check(!document.body.dataset.savedDigest, 'The fixture already had a saved graph');
press('save');
await until(() => document.body.dataset.savedDigest === digest, 'Saved digest differs');
return {graph, digest};
