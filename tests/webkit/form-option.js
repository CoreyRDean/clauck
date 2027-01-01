// Connect a real text output. The original shown with an option is separate
// from the string returned by that option and from the field's initial value.
function enter(id, value) {
  const input = find('#' + id);
  check(input?.getClientRects().length && !input.disabled, 'Unavailable input ' + id);
  input.value = value;
  input.dispatchEvent(new Event('input', {bubbles: true}));
}

function selectNode(id) {
  const row = find('#outline button[data-node="' + id + '"]');
  check(row?.getClientRects().length && !row.disabled, 'Missing step ' + id);
  row.click();
}

function sample(index, expected) {
  press('answer0opt' + index);
  press('checkSample');
  check(!find('#sampleResult').hidden, 'Sample rejected for option ' + index);
  const answer = JSON.parse(find('#sampleOutput').textContent);
  check(answer.action === expected, 'Option returned its label, source or a coerced value');
}

press('add');
press('new-human');
press('outlineTab');
selectNode('card');
press('connect');
await until(() => find('dialog[open] #dest'), 'Missing connection picker');
const dest = find('#dest');
dest.value = 'human';
dest.dispatchEvent(new Event('change', {bubbles: true}));
check(dest.value === 'human', 'Human destination unavailable');
press('make');
await until(() => !find('dialog[open]') && find('#port')?.value === 'card',
            'Missing wire from Compose card');
selectNode('human');
press('designForm');
enter('gatePrompt', 'Choose how to handle the title.');
enter('fieldId', 'action');
enter('fieldLabel', 'Keep this title?');
enter('optionLabel0', 'Keep original');
enter('optionValue0', '0');
enter('optionLabel1', 'Request another');
enter('optionValue1', 'false');

const source = find('#optionSource0');
const picker = source.closest('.prefillPicker');
check(picker && !picker.open, 'Expected a closed source picker on the first option');
picker.querySelector('summary').click();
await until(() => picker.open && picker.querySelector('.prefillChoice'), 'No option sources');
const row = picker.querySelector('.prefillChoice');
const apply = picker.querySelector('.prefillApply');
check(row.querySelector('code').textContent === '/card' &&
      row.querySelector('small').textContent.includes('Compose card · text'),
      'Expected the connected text output');
check(apply.disabled, 'A path was selected automatically');
row.click();
check(row.getAttribute('aria-pressed') === 'true' && !apply.disabled && source.value === '',
      'Preview changed the option or failed to select the source');
apply.click();
check(!picker.open && source.value === '/card' && !find('#optionSource1').value &&
      !find('#fieldSource').value, 'Source applied to the wrong control');
sample(0, '0');
sample(1, 'false');
press('saveForm');
await until(() => !find('dialog[open]') && find('#useApproval'), 'Form was not applied');

press('save');
await until(() => /^[a-f0-9]{64}$/.test(document.body.dataset.savedDigest), 'Graph was not saved');
const digest = document.body.dataset.savedDigest;
press('library');
await until(() => find('dialog[open] #graphSearch'), 'Missing graph library');
const saved = find('#graphFilters [data-filter="saved"]');
check(saved && !saved.disabled, 'Saved graph filter unavailable');
saved.click();
enter('graphSearch', digest);
check(find('#graphPreview .graphID code')?.textContent === digest, 'Wrong saved graph');
press('openSelected');
await until(() => !find('dialog[open]') && document.body.dataset.savedDigest === digest,
            'Saved graph did not reopen');
selectNode('human');
press('designForm');
check(find('#optionSource0').value === '/card' && !find('#optionSource1').value &&
      !find('#fieldSource').value, 'Saved option source lost or copied to another control');
check(find('#optionValue0').value === '0' && find('#optionValue1').value === 'false',
      'Saved option values changed');
check(!find('#answer0opt0').checked && !find('#answer0opt1').checked && find('#sampleResult').hidden,
      'Sample answers persisted in the saved graph');
sample(0, '0');
sample(1, 'false');
return {digest, source: find('#optionSource0').value};
