// The fixture starts with one pending Review router decision.
async function openReview() {
  press('inbox');
  await until(() => find('#modal[open] #ticket0'), 'No pending decision');
  check(!find('#ticket1'), 'Expected one decision');
  const ticket = find('#ticket0 small').textContent.trim();
  const runPrefix = ticket.match(/^Review router · gate · ([a-f0-9]{8})$/)?.[1];
  check(runPrefix, 'Unexpected decision: ' + ticket);
  press('ticket0');
  await until(() => find('#modal[open] #reviewAnswers'), 'Review did not open');
  check(find('#heading').textContent === 'Confirm review', 'Wrong decision title');
  check(find('.queueBar .cut').textContent.trim() === ticket, 'Opened another request');
  check(find('#reading pre')?.textContent.trim() === 'true', 'Wrong review value');
  const digest = JSON.parse(find('#responseBody > details pre').textContent).sha256;
  check(/^[a-f0-9]{64}$/.test(digest), 'Missing candidate digest');
  return {runPrefix, digest};
}

// An offscreen WKWebView does not poll while its document is hidden. Opening the inbox refreshes it.
if(!document.hidden) await until(() => find('#inboxCount').textContent === '1', 'Review missing from inbox');
const first = await openReview();
check(find('#note').value === '', 'Expected a new request');
find('#notes summary').click();
const note = 'Check the sample before deciding.';
find('#note').value = note;
find('#note').dispatchEvent(new Event('input', {bubbles: true}));
check(find('#later').textContent === 'Save for later', 'Draft edit went unnoticed');
press('later');
await until(() => !find('#modal').open, 'Draft did not save and close');

const restored = await openReview();
check(restored.runPrefix === first.runPrefix && restored.digest === first.digest,
      'Returning changed the run or candidate');
check(find('#notes').open && find('#note').value === note &&
      find('#draftState').textContent === 'Private draft restored', 'Draft was not restored');
press('reviewAnswers');
await until(() => find('#confirmAction')?.getClientRects().length, 'No confirmation step');
check(find('#reviewDetails .reading pre')?.textContent.trim() === 'true' &&
      find('#reviewDetails .mono').textContent === 'SHA-256 ' + restored.digest,
      'Confirmation changed the candidate');
press('editAnswers');
check(find('#confirmation').hidden && find('#note').value === note, 'Back lost the draft');
press('allTickets');
await until(() => find('#ticket0'), 'Preview removed the pending request');
check(find('#ticket0 small').textContent.endsWith(restored.runPrefix) && !find('#ticket1'),
      'Inbox changed after preview');
const waiting = Number(find('#inboxCount').textContent);
check(waiting === 1, 'Pending count changed after preview');
return {...restored, note, waiting};
