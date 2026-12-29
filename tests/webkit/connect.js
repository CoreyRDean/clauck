// Rebuild the numeric input of the card through Outline and the inspector.
async function readGraph() {
  press('json');
  await until(() => find('dialog[open] #source'), 'Missing graph JSON');
  const value = JSON.parse(find('#source').value);
  press('close');
  return value;
}
function outlineItem(selector) {
  const item = find('#outline button' + selector);
  check(item?.getClientRects().length && !item.disabled, 'Unavailable outline item ' + selector);
  item.click();
}
// A new wire can have a different property order from a loaded wire.
const canonical = value => JSON.stringify(value, (_, item) =>
  item && typeof item === 'object' && !Array.isArray(item)
    ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]]))
    : item);

const original = await readGraph();
const index = original.edges.findIndex(edge => edge.from === 'length' && edge.to === 'card');
check(index >= 0 && index === original.edges.length - 1, 'Expected the final length wire');
check(canonical(original.edges[index]) === canonical({
  from: 'length', to: 'card', port: 'length', type: 'number', when: 'always'
}), 'Unexpected numeric input in Title workshop');

press('outlineTab');
outlineItem('[data-node="card"]');
press('connect');
await until(() => find('dialog[open] #content details'), 'Missing blocked destinations');
check(!find('#make') && !find('#dest'), 'Offered a connection back to an ancestor');
check(find('#content details').textContent.includes('would create a cycle'),
      'Missing explanation for the blocked connection');
press('close');
check(canonical(await readGraph()) === canonical(original), 'Blocked connection changed the graph');

outlineItem('[data-edge="' + index + '"]');
check(find('#from')?.value === 'length' && find('#to')?.value === 'card',
      'Inspector selected the wrong wire');
press('remove');
const disconnected = {...original, edges: original.edges.slice(0, index)};
check(canonical(await readGraph()) === canonical(disconnected), 'Delete changed more than one wire');

outlineItem('[data-node="length"]');
press('connect');
await until(() => find('dialog[open] #dest'), 'Missing connection picker');
const destination = find('#dest');
check(!destination.querySelector('option[value="clean"]'), 'Offered a cycle through Clean text');
destination.value = 'card';
destination.dispatchEvent(new Event('change', {bubbles: true}));
check(destination.value === 'card', 'Card unavailable after disconnect');
press('make');
await until(() => !find('dialog[open]') && find('#port')?.value === 'length',
            'Missing numeric wire in inspector');
check(canonical(await readGraph()) === canonical(original), 'Reconnection changed the graph');
press('undo');
check(canonical(await readGraph()) === canonical(disconnected), 'Undo left a connection behind');
press('redo');
const restored = await readGraph();
check(canonical(restored) === canonical(original), 'Redo lost the original graph');
press('validate');
await until(() => find('#modal').open && find('#heading').textContent === 'Graph is valid',
            'Reconnected graph failed validation');
const digest = find('#content > pre:last-child').textContent.match(/^[a-f0-9]{64}$/)?.[0];
check(digest, 'Missing validation digest');
press('close');
return {graph: restored, digest};
