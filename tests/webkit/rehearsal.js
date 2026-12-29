// Use a real deterministic child graph. No save, run, grant or external call.
const oldDigest = document.body.dataset.savedDigest;
async function tryTitle(value) {
  const input = find('#tryValue0');
  check(input && !input.readOnly && !input.disabled, 'Missing a usable rehearsal input');
  input.value=value;
  input.dispatchEvent(new Event('input',{bubbles:true}));
  press('trySubmit');
  await until(() => !find('#trySubmit').disabled,'Local rehearsal did not settle');
  check(!find('#tryResults').hidden, find('#tryStatus').textContent);
  return [...document.querySelectorAll('#tryResults .tryStep')].map(row=>row.textContent);
}
press('trySafely');
const all=await tryTitle('  River Library  ');
check(all.some(item=>item.includes('RIVER LIBRARY · Source length 13')), 'Wrong final rehearsal value '+all.join('/'));
press('tryReset');
check(!find('#tryValue0').value && find('#tryResults').hidden, 'Reset did not clear input and output');
const again=await tryTitle('  Pond  ');
check(again.some(item=>item.includes('POND · Source length 4')), 'Second result is stale');
press('close');
press('outlineTab');
find('#outline button[data-node=headline]').click();
await until(()=>find('#tryStep')&&find('#tryStep').getClientRects().length, 'Inspector does not offer a rehearsal');
press('tryStep');
check(!find('#tryValue0').value,'Previous trial was retained');
const subset=await tryTitle(' Garden ');
check(subset.some(s=>s.includes('GARDEN'))&&!subset.some(s=>s.includes('Compose card')||s.includes('Count trimmed text')),'Wrong target scope '+subset.join('/'));
check(document.body.dataset.savedDigest===oldDigest,'Rehearsal saved a graph');
await new Promise(resolve=>setTimeout(resolve,270));
return {all:all.length, subset:subset.length, reset:true};
