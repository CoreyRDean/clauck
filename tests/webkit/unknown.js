// A declined native prompt consumes the first review. No live operation is allowed.
press('runsTab');
await until(() => find('#run0'), 'Missing synthetic run');
const id = find('#run0').dataset.run;
press('run0');
await until(() => find('#stepPath')?.textContent === 'label' && find('#unknownReview'),
            'Missing permanent hold review on the affected step');
check(find('#panel .runID').textContent === id && !find('#cmd-retry') &&
      /replay blocked/i.test(find('#panel').innerText), 'Wrong run or replay offered');
press('unknownReview');
await until(()=>find('#unknownRefresh')&&find('.unknownBlockers'),'No client guidance');
check(!find('#unknownClosed')&&!find('#unknownRecord')&&
      find('.unknownBlockers').children.length===3&&/start again while idle/.test(find('#unknownPanel').innerText),
      'Clients can be ignored or the scheduler is not explained');
press('unknownRefresh');

async function submitReview() {
  await until(() => find('dialog[open] #unknownClosed:not(:disabled)'), 'Missing fresh review');
  const box = find('#unknownClosed');
  check(!box.checked && find('#unknownRecord').disabled, 'Consent carried over');
  press('unknownClosed');
  check(box.checked, 'Missing explicit acknowledgement');
  press('unknownRecord');
  return box;
}

const old = await submitReview();
await until(() => find('#unknownRefresh:not(:disabled)') ||
            (find('#unknownClosed') && find('#unknownClosed') !== old),
            'Decline did not offer a fresh review');
check(!find('#unknownOffline:not(:disabled)'), 'Decline enabled the example');
if (find('#unknownRefresh')) press('unknownRefresh');
await submitReview();
await until(() => find('#unknownOffline:not(:disabled)'), 'No offline example after confirmation');
function checkBlocked() {
  const live = find('#unknownLive');
  check(live?.getAttribute('aria-disabled') === 'true' && !live.matches('button,a') &&
        !live.querySelector('button,a') && /three herbs.*live.*1 attempt/is.test(find("#unknownPanel").innerText) &&
        find('#unknownReason')?.innerText.trim(), 'Live action available or missing explanation');
}
checkBlocked();
press('unknownOffline');
await until(() => find('#unknownOutput')?.innerText.trim() &&
            /no provider calls/i.test(find('#unknownStatus')?.innerText), 'Missing offline result');
find('#unknownOutput').scrollIntoView({block:'center'});
return {id, output:find('#unknownOutput').textContent};
