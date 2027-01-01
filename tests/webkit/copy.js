async function editorGraph() {
  press('json');
  await until(() => find('dialog[open] #source'), 'Missing graph JSON');
  const value = JSON.parse(find('#source').value);
  press('close');
  return value;
}

function enter(id, value) {
  const field = find('#' + id);
  field.value = value;
  field.dispatchEvent(new Event('input', {bubbles: true}));
}

async function selectSaved(name, digest) {
  press('library');
  await until(() => find('dialog[open] #graphSearch'), 'Missing graph picker');
  const saved = find('#graphFilters [data-filter="saved"]');
  check(saved && !saved.disabled, 'No saved graphs in picker');
  saved.click();
  enter('graphSearch', digest);
  check(find('#graphPreview h3')?.textContent === name &&
        find('#graphPreview .graphID code')?.textContent === digest,
        'Missing saved snapshot for ' + name);
}

// The server can reorder object keys. Array order is part of the graph.
const canonical = value => JSON.stringify(value, (_, item) =>
  item && typeof item === 'object' && !Array.isArray(item)
    ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);
const pin = () => document.body.dataset.savedDigest;
const original = await editorGraph();
check(original.name === 'Title workshop' && !pin(), 'Expected the unsaved title example');
press('save');
await until(() => /^[a-f0-9]{64}$/.test(pin()), 'Missing original snapshot');
const originalDigest = pin();
await selectSaved(original.name, originalDigest);
press('copyListed');
await until(() => find('dialog[open] #copyName'), 'Missing copy form');

enter('copyName', '  ' + original.name.toUpperCase() + '  ');
check(find('#makeCopy').disabled && !find('#nameNotice').hidden,
      'The copy form accepted a duplicate name');
const copyName = 'Workshop for postcards';
enter('copyName', copyName);
check(find('#nameNotice').hidden, 'The name warning did not clear');
press('makeCopy');
await until(() => !find('dialog[open]') && pin() !== originalDigest && /^[a-f0-9]{64}$/.test(pin()),
            'The copy did not open with a new snapshot ID');
const copyDigest = pin();
const copied = await editorGraph();
check(canonical(copied) === canonical({...original, name: copyName, version: '1.0.0'}),
      'Copy changed the graph or its pinned packages');

await selectSaved(copyName, copyDigest);
press('close');
await selectSaved(original.name, originalDigest);
press('openSelected');
await until(() => !find('dialog[open]') && pin() === originalDigest, 'Original did not reopen');
check(canonical(await editorGraph()) === canonical(original), 'The saved original changed');
return {originalDigest, copyDigest, copyName};
