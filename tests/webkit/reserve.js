// Exercise only the reserve edit. The fixture owns an isolated synthetic journal.
async function inspectReserve(expected, fromDock=false) {
  if(fromDock) press('builderHold');
  else await command('Settings');
  await until(() => find('dialog[open] #providerReview .holdAttempt time'),
              'The pending turn was not displayed');
  const field = find('#reserveValue'), slider = find('#reserveRange');
  check(field && slider && field.valueAsNumber === expected && slider.valueAsNumber === expected,
        'The two reserve controls disagree with the saved value');
  check(find('#includedChoice').checked && !find('#creditChoice').checked,
        'The included-only policy changed');
  const hold = find('#providerReview .holdAttempt');
  hold.scrollIntoView({block: 'nearest'});
  check(find('#creditChoice').disabled && find('#forgetChoice').disabled && find('#testCodex').disabled,
        'Provider changes or access checks were enabled during the hold');
  const bounds = hold.getBoundingClientRect();
  const seen = document.elementFromPoint(bounds.left + bounds.width / 2, bounds.top + bounds.height / 2);
  check(seen && hold.contains(seen), 'The pending turn is hidden or covered');
  check(!find('#providerReview .holdReview[open]'), 'The review disclosure opened unexpectedly');
  return hold.querySelector('time').dateTime;
}

press('builderToggle');
check(!find('#compose').getClientRects().length,'Builder did not minimize');
const earlier = await inspectReserve(45);
const original = find('#reserveValue');
original.scrollIntoView({block: 'center'});
check(!original.matches(':disabled') && original.getClientRects().length, 'Cannot edit the reserve');
original.value = '0';
original.dispatchEvent(new Event('input', {bubbles: true}));
original.dispatchEvent(new Event('change', {bubbles: true}));
check(original.validity.valid && find('#reserveRange').valueAsNumber === 0,
      'A zero reserve did not reach the slider');
check(find('#includedChoice').checked && !find('#creditChoice').checked,
      'A reserve change enabled credits');
find('#chooseCodex').scrollIntoView({block: 'center'});
press('chooseCodex');
await until(() => !find('dialog[open]'), 'Saving the reserve did not close Settings');

const link=find('#builderHold'), box=link.getBoundingClientRect();
check(document.activeElement===link,'Save must restore keyboard focus to the visible hold');
check(link.contains(document.elementFromPoint(box.left+box.width/2,box.top+box.height/2)) &&
      /Review hold.*Credits off/.test(link.textContent),'Missing compact hold or credit policy');
press('builderToggle');
const toast = find('#toast');
check(!toast.hidden && toast.getClientRects().length && toast.textContent.includes('0%') &&
      /hold/i.test(toast.textContent), 'Missing visible reserve and hold confirmation');
check(find('#mode').value==='codex'&&find('#send').hidden&&find('#reviewSend').hidden,
      'A send action was offered on hold');
check(!find('#providerLine').hidden && find('#sendScope').getClientRects().length &&
      /on hold.*0% reserve.*Credits off/i.test(find('#sendScope').textContent),
      'Saving lost the composer hold');
check(find('#providerSettings').textContent==='Review hold','Missing hold action');
press('builderToggle');
// click() alone does not establish a keyboard invoker. Start with focus on the
// real dock button, then leave restoration and subsequent focus to the dialog.
link.focus();
check(document.activeElement===link,'Cannot focus the compact hold');
const later = await inspectReserve(0,true);
check(find('#reserveValue') !== original, 'Expected a freshly opened dialog');
check(earlier === later && Number.isFinite(Date.parse(later)), 'A different turn is on hold');
// Escape invokes the dialog's cancel path. A synthetic keydown alone cannot
// perform the browser default action, so use the platform close request.
const dialog = find('dialog[open]');
find('#reserveValue').focus();
check(document.activeElement===find('#reserveValue'),'Reserve field did not take focus');
if(typeof dialog.requestClose==='function') dialog.requestClose();
else dialog.dispatchEvent(new Event('cancel',{cancelable:true}));
await until(() => !dialog.open,'Cancel did not dismiss Settings');
check(document.activeElement===link,'Cancel did not restore focus to Review hold');
// Reopen without refocusing. Close from the dialog button, not the input.
check(await inspectReserve(0,true)===later,'Cancel changed the pending turn');
find('#close').focus();
check(document.activeElement===find('#close'),'Close did not take focus');
press('close');
await until(() => !find('dialog[open]') && find('#toast').hidden,
            'Waiting for the transient confirmation to clear');
check(document.activeElement===link,'Close did not restore focus to Review hold');
const rect = id => find('#'+id).getBoundingClientRect();
const work = rect('work'), dock = rect('builderDock'), inspector = rect('panel');
const geometry = [work, dock, inspector, rect('builderToggle'), rect('builderHold')]
  .map(r => [r.left,r.top,r.width,r.height].map(Math.round).join(',')).join(' / ');
const measure = (condition,message) => check(condition, message+' · work/dock/panel/toggle/hold '+geometry);
measure(!find('#compose').getClientRects().length &&
        find('#builderToggle').getAttribute('aria-expanded')==='false', 'Builder reopened');
measure(dock.left>=work.right || dock.top>=work.bottom, 'Dock covers the workspace');
measure(dock.top>=inspector.bottom && inspector.height>0, 'Dock covers the inspector');
measure(dock.right<=innerWidth && dock.bottom<=innerHeight && dock.left>=0 && dock.top>=0,
        'Dock is outside the window');
for (const id of ['builderToggle','builderHold']) {
  const button=find('#'+id), r=rect(id);
  measure(r.height>=24 && r.width>=24 && r.top>=dock.top && r.bottom<=dock.bottom &&
          r.left>=dock.left && r.right<=dock.right && button.scrollWidth<=button.clientWidth,
          id+' is clipped or too small');
  measure(!button.disabled && button.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)),
          id+' is covered or disabled');
}
measure(/Review hold.*Credits off/.test(find('#builderHold').textContent) &&
        find('#send').hidden && find('#reviewSend').hidden, 'Hold or credit policy missing');
// Preserve the fixture's exact return shape. The native runner captures view.png next.
return {before: 45, after: 0, pendingAt: Date.parse(later) / 1000};
