// A synthetic unresolved attempt followed by a local refusal. Never submit an action.
async function inspectHold() {
  await until(() => find('#run0'), 'Missing synthetic run');
  const row = find('#run0');
  check(!find('#run1') && row.textContent.includes('Seed label review'), 'Unexpected run list');
  const id = row.dataset.run;
  press('run0');
  await until(() => find('#stepPath')?.textContent === 'label' &&
      /original result unknown/i.test(find('#panel').innerText) &&
      /replay blocked/i.test(find('#panel').innerText), 'Missing read-only recovery explanation');
  check(find('#panel .runID').textContent === id, 'Opened a different run');
  check(!find('#cmd-retry') && ![...find('#panel').querySelectorAll('button')].some(
      b => /^retry\b/i.test(b.textContent.trim())), 'Retry was offered');
  check(!/confirming retry|only retry if/i.test(find('#panel').innerText), 'Found retry advice');
  return id;
}

press('runsTab');
const id = await inspectHold();
press('allRuns');
check(await inspectHold() === id, 'The selected run changed');
find('#callRecovery')?.scrollIntoView({block:'center'});
return {id, node:'label', reviewed:true};
