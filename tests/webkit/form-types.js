// Keep a recorded zero, false and "0" distinct after clearing an optional default.
async function openTypedForm() {
  press('inbox');
  await until(() => find('dialog[open] #ticket0'), 'No print request');
  check(!find('#ticket1'), 'Expected one pending request');
  press('ticket0');
  await until(() => find('dialog[open] #answer3'), 'Print options did not open');
  check(find('#answer0').value === '0', 'Lost the numeric zero');
  check(find('#answer1opt1').checked && !find('#answer1opt0').checked, 'Lost the negative toggle');
  check(find('#answer2opt0').checked && !find('#answer2opt1').checked, 'Lost the string choice');
}
function setNumber(id, value) {
  const control = find('#' + id);
  check(control && !control.disabled && control.getClientRects().length, 'Unavailable number ' + id);
  control.value = value;
  control.dispatchEvent(new Event('input', {bubbles:true}));
}
await openTypedForm();
check(find('#answer3').value === '5', 'Missing optional default');
check(find('#field2').textContent.includes('Plain cover') &&
      find('#field2 .answerCard:nth-child(2) .sourceText')?.textContent === '17', 'Escaped option sources did not resolve');
setNumber('answer0', '00');
press('reviewAnswers');
await until(() => find('#field0 #answerError:not([hidden])'), 'Invalid JSON number escaped review');
check(find('#confirmation').hidden, 'Invalid number reached confirmation');
setNumber('answer0', '0');
setNumber('answer3', '');
press('later');
await until(() => !find('#modal').open, 'Could not defer the form');
await openTypedForm();
check(find('#draftState').textContent === 'Private draft restored', 'Expected the saved answers');
check(find('#answer3').value === '', 'Cleared value reverted to its original input');
press('reviewAnswers');
await until(() => find('#confirmAction')?.getClientRects().length, 'No typed review');
const questions = find('#reviewDetails').querySelectorAll('section.question');
check(questions.length === 4 && questions[2].querySelector('bdi')?.textContent === 'No extras' &&
      questions[3].textContent.includes('No answer'), 'Incorrect label or omitted answer');
const exact = find('#reviewDetails details');
check(exact.querySelector('summary').textContent === 'Exact answers', 'Expected exact answer disclosure');
exact.open = true;
const answers = JSON.parse(exact.querySelector('pre').textContent);
check(answers.count === 0 && answers.print === false && answers.extras === '0' &&
      answers.reserve === null, 'Typed answer mismatch');
press('editAnswer3');
check(find('#confirmation').hidden && find('#answer3').value === '', 'Returning to edit restored the default');
return {answers};
