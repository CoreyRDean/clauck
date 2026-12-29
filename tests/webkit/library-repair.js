// A warning belongs to the saved snapshot, even when the active editor is healthy.
const toast = find('#toast');
check(toast?.hidden && !toast.textContent, 'A library warning reached startup');
const changes = [];
const watcher = new MutationObserver(events => changes.push(...events));
watcher.observe(toast, {attributes:true, attributeFilter:['hidden'], childList:true, subtree:true, characterData:true});
function quiet(where) {
  check(toast.hidden && !toast.textContent && !changes.length && !watcher.takeRecords().length,
        'Global notice during ' + where);
  check(!find('dialog[open] #error:not([hidden])'), 'Dialog error during ' + where);
}

async function editorGraph() {
  press('json');
  await until(() => find('dialog[open] #source'), 'Missing graph JSON');
  const value = JSON.parse(find('#source').value);
  press('close');
  return value;
}
const canonical=JSON.stringify;
const initial = await editorGraph();
check(initial.name === 'Title workshop' && !document.body.dataset.savedDigest, 'Expected the bundled graph');
quiet('initial editor');
press('library');
await until(() => find('dialog[open] #graphSearch'), 'Missing local graphs');
quiet('opening the picker');
const filter = find('#graphFilters [data-filter=saved]');
check(filter && filter.getClientRects().length && !filter.disabled, 'Missing saved graphs filter');
filter.click();
const rows = [...document.querySelectorAll('#graphRows [role=option]')];
check(rows.length === 3, 'Expected three saved graphs');
const seen = {};
for (const name of ['Garden check','Garden control','Garden test','Garden control']) {
  const broken = name !== 'Garden control';
  const row = rows.find(item => item.querySelector('strong')?.textContent === name);
  check(row && !row.disabled && row.getClientRects().length, 'Missing row for ' + name);
  check(row.querySelector('.entryStats').textContent.includes('Needs search text') === broken,
        'Warning on the wrong row for ' + name);
  row.click();
  check(row.getAttribute('aria-selected') === 'true' && find('#graphPreview h3')?.textContent === name,
        'Selection failed for ' + name);
  const warning = find('#graphPreview .bad');
  if (broken) {
    check(warning?.getClientRects().length && warning.textContent.includes(name + ' phrase') &&
          warning.textContent.includes('Text to find') && warning.textContent.includes('Make a Copy'),
          'Missing specific repair guidance for ' + name);
  } else {
    check(!warning && !find('#graphPreview').textContent.includes('Needs search text'),
          'Repair message leaked into the valid preview');
  }
  check(find('#graphStatus').textContent.includes('Needs search text') === broken,
        'Incorrect accessible warning for ' + name);
  check(!find('#openSelected').disabled && !find('#copyListed').disabled, 'Open or copy unavailable');
  seen[name] = find('#graphPreview .graphID code').textContent;
  quiet(name);
}
press('close');
await until(() => !find('dialog[open]'), 'Library did not close');
quiet('closing the picker');
check(!find('#graphPreview') && canonical(await editorGraph()) === canonical(initial),
      'Browsing changed the active graph or left its preview behind');
press('validate');
await until(() => find('dialog[open]') && find('#heading').textContent === 'Graph is valid',
            'Current graph failed validation');
const current = find('#content > pre:last-child').textContent;
press('close');
quiet('return to the valid editor');
watcher.disconnect();
return {current, seen};
