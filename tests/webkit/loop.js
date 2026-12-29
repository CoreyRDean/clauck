// Read the editor's graph so the check covers pinned children and wires too.
async function readLoopGraph() {
  press('json');
  await until(() => find('#source')?.closest('dialog[open]'), 'Missing graph JSON');
  const snapshot = JSON.parse(find('#source').value);
  press('close');
  await until(() => !find('dialog[open]'), 'JSON editor stayed open');
  return snapshot;
}

function enterLimit(value) {
  const field = find('#cfg-limit');
  check(field && !field.disabled, 'Loop limit is unavailable');
  field.focus();
  field.value = value;
  field.dispatchEvent(new Event('input', {bubbles: true}));
  // An offscreen WebKit window has no native first responder. Send the same
  // commit events as a user leaving a text field, including change before blur.
  field.dispatchEvent(new Event('change', {bubbles: true}));
  if (field.isConnected) field.blur();
}

press('add');
press('new-loop');
press('loopAction');
await until(() => find('#cfg-limit'), 'Missing loop inspector');
const expected = await readLoopGraph();
const loops = expected.nodes.filter(node => node.kind === 'loop');
check(loops.length === 1 && loops[0].config.limit === 3, 'Unexpected starting loop');

enterLimit('26');
await until(() => find('#cfg-limit')?.getAttribute('aria-invalid') === 'true',
            'The editor accepted 26 passes');
check(find('#fieldError')?.textContent.includes('0 to 25') &&
      find('#cfg-limit').getAttribute('aria-describedby') === 'fieldError',
      'The field does not explain the allowed range');
press('json');
check(!find('dialog[open]') && find('#cfg-limit')?.value === '26' &&
      document.activeElement === find('#cfg-limit'), 'The invalid edit lost focus or its value');

enterLimit('25');
await until(() => !find('#fieldError') && !find('#revertField') &&
            find('#cfg-limit')?.value === '25' && find('#cfg-until')?.disabled === false,
            'The inspector did not recover at 25 passes');
press('undo');
check(JSON.stringify(await readLoopGraph()) === JSON.stringify(expected),
      'Undo did not restore the graph from before the invalid edit');
press('redo');
loops[0].config.limit = 25;
check(JSON.stringify(await readLoopGraph()) === JSON.stringify(expected),
      'Redo must change only the number of passes');
return {loop: loops[0].id, rejected: 26, accepted: 25};
