// Exercise the manual gate designer without starting a run.
function enter(id, value) {
  const control = find('#' + id);
  check(control?.getClientRects().length && !control.disabled, 'Unavailable field ' + id);
  control.value = value;
  control.dispatchEvent(new Event(control.tagName === 'SELECT' ? 'change' : 'input', {bubbles: true}));
}

press('add');
press('new-human');
press('designForm');
check(find('#mode-manual')?.getAttribute('aria-pressed') === 'true', 'Expected a manual form');
const prompt = 'Choose a print finish and enter the number of spare copies.';
enter('gatePrompt', prompt);
enter('fieldLabel', 'Which finish?');
enter('fieldId', 'finish');
enter('optionLabel0', 'Matte');
enter('optionValue0', 'flat');
enter('optionLabel1', 'Gloss');
enter('optionValue1', 'shiny');
check(find('#previewTitle').textContent === prompt, 'Instructions missing from preview');
press('checkSample');
check(!find('#sampleError0').hidden && find('#sampleResult').hidden, 'Missing choice accepted');
press('answer0opt0');
press('checkSample');
check(JSON.parse(find('#sampleOutput').textContent).finish === 'flat', 'Choice returned its label');

press('addField');
enter('fieldLabel', 'How many spare copies?');
enter('fieldKind', 'number');
enter('fieldId', 'finish');
enter('answer1', '0');
press('checkSample');
check(find('#fieldId').getAttribute('aria-invalid')==='true' && !find('#fieldIssue').hidden &&
      find('#fieldIssueText').textContent.includes('finish') && find('#sampleResult').hidden,
      'Missing inline diagnosis for duplicate output name');
enter('fieldId', 'spares');
press('up');
check(find('#answer0').value === '0' && find('#answer1opt0').checked, 'Answers changed on reorder');
press('checkSample');
check(!find('#sampleResult').hidden && find('#authorError').hidden, 'Corrected form rejected');
const preview = JSON.parse(find('#sampleOutput').textContent);
check(preview.spares === 0 && preview.finish === 'flat' && Object.keys(preview).length === 2,
      'Expected a numeric zero and the selected return value');

press('saveForm');
await until(() => !find('#modal').open && find('#useApproval'), 'Form was not applied');
check(find('#out').value === 'object' && find('#cfg-prompt').value === prompt, 'Gate settings lost');
press('designForm');
check(find('#fieldId').value === 'spares' && find('#fieldKind').value === 'number',
      'First field did not survive reopening');
check(find('#answer0').value === '' && !find('#field1 input:checked') && find('#sampleResult').hidden,
      'Preview answers leaked into the reopened form');
press('editSample1');
check(find('#fieldId').value === 'finish' && find('#optionLabel0').value === 'Matte'
      && find('#optionValue0').value === 'flat', 'Choice settings lost');
return {preview, reopened: true};
