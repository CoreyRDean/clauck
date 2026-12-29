// Use the Title workshop's two text outputs as alternate initial values.
function enter(id, value) {
  const control = find('#' + id);
  check(control?.getClientRects().length && !control.disabled, 'Unavailable field ' + id);
  control.value = value;
  control.dispatchEvent(new Event(control.tagName === 'SELECT' ? 'change' : 'input', {bubbles: true}));
  check(control.value === value, 'Could not set ' + id);
}

function selectNode(id) {
  const item = find('#outline button[data-node="' + id + '"]');
  check(item?.getClientRects().length && !item.disabled, 'Unavailable step ' + id);
  item.click();
}

async function connectToGate(id) {
  selectNode(id);
  press('connect');
  await until(() => find('dialog[open] #dest'), 'Missing destination picker');
  enter('dest', 'human');
  press('make');
  await until(() => !find('dialog[open]') && find('#port')?.value === id &&
    find('#to')?.value === 'human', 'Missing connection from ' + id);
  selectNode('human');
  press('designForm');
}

async function saveForm() {
  press('saveForm');
  await until(() => !find('#modal').open && find('#useApproval'), 'Could not apply the form');
}

function current(path) {
  const input = find('#fieldSource');
  const picker = input?.closest('.prefillPicker');
  check(picker && input.value === path, 'Incorrect saved initial value');
  const summary = picker.querySelector('summary');
  check(summary.textContent.endsWith(path || 'Choose a source'), 'Stale initial value summary');
  return picker;
}

async function browse(path) {
  const box = current(path);
  check(!box.open, 'Picker should start closed');
  // Wait for the native toggle, including when a prior close event is still pending.
  let opened = false;
  box.addEventListener('toggle', () => { opened = box.open; }, {once: true});
  box.querySelector('summary').click();
  await until(() => opened && box.querySelector('.prefillChoice'), 'No connected sources');
  const apply = box.querySelector('.prefillApply');
  const clear = box.querySelector('.prefillClear');
  check(apply.disabled && clear.disabled === !path, 'Incorrect actions before selection');
  check(apply.textContent === (path ? 'Replace path' : 'Use path'), 'Wrong path action');
  return {box, apply, clear};
}

async function choose(before, after) {
  const {box, apply} = await browse(before);
  const choice = [...box.querySelectorAll('.prefillChoice')].find(button =>
    button.querySelector('code').textContent === after);
  check(choice?.getClientRects().length && !choice.disabled, 'Missing source ' + after);
  choice.click();
  check(choice.getAttribute('aria-pressed') === 'true' && !apply.disabled &&
    box.querySelector('.prefillStatus').textContent.includes(after), 'No source preview');
  current(before);
  apply.click();
  check(!box.open, 'Picker stayed open after applying');
  current(after);
}

press('add');
press('new-human');
press('outlineTab');
await connectToGate('card');
enter('gatePrompt', 'Review the proposed title.');
enter('fieldKind', 'text');
enter('fieldLabel', 'Which title should appear?');
enter('fieldId', 'caption');
await choose('', '/card');
// An approval gate accepts only one input until its form is applied.
await saveForm();
await connectToGate('headline');
await choose('/card', '/headline');
await saveForm();
press('designForm');
check(find('#fieldId').value === 'caption', 'Wrong question after reopening');
const {box, clear} = await browse('/headline');
clear.click();
check(!box.open, 'Picker stayed open after clearing');
current('');
await saveForm();
press('designForm');
current('');
check(find('#fieldId').value === 'caption', 'Clearing the source removed the question');
return {replaced: true, cleared: true, reopened: true};
