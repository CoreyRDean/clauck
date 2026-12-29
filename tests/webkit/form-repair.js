// Repair both errors in the same manual form. Neither suggestion may change the draft on its own.
function enter(id, value) {
  const el = find('#' + id);
  check(el?.getClientRects().length && !el.disabled, 'Unavailable field ' + id);
  el.value = value;
  check(el.value === value, 'Unexpected value for ' + id);
  el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', {bubbles:true}));
}
function selectStep(id) {
  const el = find('#outline button[data-node="' + id + '"]');
  check(el?.getClientRects().length && !el.disabled, 'Missing step ' + id);
  el.click();
}
function blocked(id, value) {
  press('editSample0');
  press('saveForm');
  const el = find('#' + id);
  check(find('#modal').open && find('#pickField').value === '1' && document.activeElement === el,
        'Apply did not return to the second question at ' + id);
  check(el.value === value && el.getAttribute('aria-invalid') === 'true' &&
        el.getAttribute('aria-describedby') === 'fieldIssueText' && find('#fieldIssueText').getClientRects().length,
        'Apply changed the draft or omitted the inline error at ' + id);
}

press('add');
press('new-human');
press('outlineTab');
selectStep('card');
press('connect');
await until(() => find('dialog[open] #dest'), 'Missing connection picker');
enter('dest', 'human');
press('make');
await until(() => !find('#modal').open && find('#port')?.value === 'card', 'Missing card wire');
selectStep('human');
press('designForm');
enter('gatePrompt', 'Review the card');
enter('fieldKind', 'text');
enter('fieldLabel', 'Title');
enter('fieldId', 'title');
press('addField');
enter('fieldLabel', 'Second title');
enter('fieldId', 'title');
const source = find('#fieldSource');
source.closest('.prefillPicker').querySelector('summary').click();
source.closest('.prefillManual').querySelector('summary').click();
enter('fieldSource', '/missing');

blocked('fieldId', 'title');
check(find('#useFieldName').textContent === 'Use title_2', 'Missing unique name suggestion');
press('useFieldName');
check(find('#fieldId').value === 'title_2' && find('#fieldSource').value === '/missing',
      'Accepting the name changed the wrong field');
blocked('fieldSource', '/missing');
check(find('#fieldIssueText').textContent.includes('/missing') && find('#useFieldName').hidden,
      'Missing wire was not identified');
const input = find('#fieldSource'), picker = input.closest('.prefillPicker');
check(picker.open && input.closest('.prefillManual').open, 'Missing path is hidden');
await until(() => picker.querySelector('.prefillChoice code'), 'No replacement wire');
const choice = picker.querySelector('.prefillChoice'), apply = picker.querySelector('.prefillApply');
check(choice.querySelector('code').textContent === '/card' && apply.disabled, 'Unexpected replacement');
choice.click();
check(input.value === '/missing' && !apply.disabled && choice.getAttribute('aria-pressed') === 'true',
      'Preview must preserve the missing path until acceptance');
apply.click();
check(input.value === '/card' && input.getAttribute('aria-invalid') === 'false' && find('#fieldIssue').hidden,
      'Path repair did not clear the issue');

press('saveForm');
await until(() => !find('#modal').open && find('#useApproval'), 'Repaired form was not applied');
press('designForm');
check(find('#fieldId').value === 'title' && find('#fieldSource').value === '', 'First question changed');
press('editSample1');
check(find('#fieldId').value === 'title_2' && find('#fieldSource').value === '/card' &&
      find('#fieldLabel').value === 'Second title', 'Repaired field did not survive reopening');
press('close');
press('validate');
await until(() => find('#modal').open && find('#heading').textContent === 'Graph is valid',
            'Repaired graph failed validation');
const digest = find('#content > pre:last-child').textContent.match(/^[a-f0-9]{64}$/)?.[0];
check(digest && !document.body.dataset.savedDigest, 'Expected an unsaved graph and validation digest');
press('close');
press('save');
await until(() => document.body.dataset.savedDigest === digest, 'Saved graph differs from repaired graph');
return {digest, field:'title_2', source:'/card'};
