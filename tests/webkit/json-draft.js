// The harness opens Title workshop and provides find, press, check and until.
async function openSource() {
  press('json');
  await until(() => find('#modal[open] #source'), 'Missing JSON editor');
  return find('#source').value;
}
function typeSource(raw) {
  const editor = find('#source');
  editor.value = raw;
  editor.dispatchEvent(new Event('input', {bubbles: true}));
}
const original = await openSource();
const graph = JSON.parse(original);
check(graph.name === 'Title workshop' && find('#undo').disabled, 'Expected a fresh workshop');
const revised = {...graph, name: 'Revised workshop'};
const complete = JSON.stringify(revised, null, 2);
const incomplete = complete.slice(0, -1);
typeSource(incomplete);
press('replace');
await until(() => find('#modal[open] #error:not([hidden])')?.textContent.trim(),
            'Incomplete JSON did not produce an error');
const error = find('#error').textContent;
check(/line \d+ column \d+/.test(error), 'Expected a JSON parse error, got ' + error);
check(find('#source').value === incomplete, 'Parse failure changed the draft');
press('keepJson');
check(!find('#modal').open && find('#json').textContent.includes('Draft'), 'Draft marker missing');
check(find('#title span').textContent === graph.name && find('#undo').disabled,
      'Invalid draft changed the canvas or history');
check(await openSource() === incomplete, 'Reopening lost the exact draft text');
typeSource(find('#source').value + '}');
press('replace');
await until(() => !find('#modal').open && find('#title span').textContent === revised.name,
            'Corrected JSON did not reach the canvas');
check(!find('#json').textContent.includes('Draft'), 'Applied draft still marked pending');
check(await openSource() === complete, 'Applying the repair changed other graph data');
press('close');
press('undo');
check(await openSource() === original, 'Undo did not restore the original graph and packages');
press('close');
check(find('#undo').disabled, 'Invalid draft created an extra history entry');
press('redo');
check(await openSource() === complete, 'Redo failed to restore the corrected graph');
press('close');
check(!document.body.dataset.savedDigest, 'Applying JSON unexpectedly saved a graph');
return {error, original: graph.name, applied: revised.name, undoRedo: true};
