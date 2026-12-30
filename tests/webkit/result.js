// The fixture completed the form locally. The page can inspect the run, never submit it.
press('runsTab');
await until(() => find('#run0'), 'Missing completed workshop');
const id = find('#run0').dataset.run;
check(!find('#run1') && find('#run0').innerText.includes('Workshop results'), 'Unexpected run list');
press('run0');
await until(() => find('#runSteps'), 'Run did not open');

function answers(list) {
  const labels = [...list.querySelectorAll(':scope > dt')].map(term => term.textContent);
  check(labels.join('|') === 'Which activities?|Sign text|How many?|Publish now?|Extra note',
        'Question order or wording changed: ' + labels.join(', '));
  const values = [...list.querySelectorAll(':scope > dd')];
  const choices = [...values[0].querySelectorAll('ul.evList > li')].map(li => li.textContent);
  check(choices.join('|') === 'Workshop|Reading', 'Lost option labels or selection order');
  check(values[1].textContent === 'Welcome <b>readers</b> & friends!' && !values[1].querySelector('b'),
        'The sign text was changed or interpreted as markup');
  check(values.slice(2).map(v => v.textContent).join('|') === '0|No|No answer',
        'Zero, false and an empty answer must stay distinct');
  check(!/workshop_2|reading_1|selected_activities/.test(list.innerText), 'Internal IDs leaked into answers');
}

async function inspectResult(key, title) {
  const button = find('#runSteps button[title="' + key + '"]');
  check(button, 'Missing execution step ' + key);
  press(button.id);
  await until(() => find('#stepPath')?.textContent === key, 'Wrong step ' + key);
  press('step-output');
  await until(() => find('.traceBody .evView .evLabel')?.textContent === title, 'Missing ' + title);
  const view = find('.traceBody .evView');
  let list = view.querySelector('dl.evResult');
  check(list?.getClientRects().length, 'No visible result for ' + key);
  if (key === 'group') {
    check(list.querySelector(':scope > dt.evGroup')?.textContent === 'Plan an event', 'Missing form label');
    list = list.querySelector(':scope > dd > dl.evResult');
    check(list, 'Missing grouped answers');
  }
  answers(list);
  const raw = view.querySelector('pre.evRaw');
  const details = raw?.closest('details');
  check(details && !details.open, 'Raw data should start collapsed');
  const summary = details.querySelector('summary');
  check(summary.textContent === (key === 'literal' ? 'Original text' : 'Full JSON'), 'Missing exact result');
  summary.click();
  check(details.open && raw.getClientRects().length, 'Cannot reveal exact data');
  const output = key === 'literal' ? raw.textContent : JSON.parse(raw.textContent);
  summary.click();
  return output;
}

const group = await inspectResult('group', 'Results');
const literal = await inspectResult('literal', 'Text · Answer preview');
const gate = await inspectResult('gate', 'Recorded answers');
press('step-log');
await until(() => find('.traceBody .traceLog li'), 'No gate history');
const rows = [...document.querySelectorAll('.traceBody .traceLog li')];
check(rows.map(row => row.querySelector('span').textContent.split(' · ')[0]).join('|') ===
      'Respond|Completed|Waiting|Started', 'Gate history lost a decision or changed order');
const events = rows.map(row => Number(row.id.slice('logEvent'.length)));
press('step-output');
await until(() => find('.traceBody .evView dl.evResult'), 'Result did not survive log inspection');
answers(find('.traceBody .evView dl.evResult'));
find('.traceBody .evView').scrollIntoView({block:'center'});
return {id, gate, group, literal, events};
