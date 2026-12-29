'use strict';

// In a synthetic page with preview-answers stubbed, open an unanswered
// manual decision with one required choice and the two default options.
// Run await manualReview(). Leave the confirmation open for inspection.
async function manualReview() {
  const get = selector => {
    const element = document.querySelector('#modal[open] ' + selector);
    if (!element) throw Error('Missing decision control ' + selector);
    return element;
  };
  const check = (ok, message) => { if (!ok) throw Error(message); };
  async function review() {
    const button = get('#reviewAnswers');
    check(!button.disabled && button.textContent.trim() === 'Review answers', 'Review unavailable');
    button.click();
    const deadline = performance.now() + 2500;
    while (get('#answerError').hidden && get('#confirmation').hidden) {
      check(performance.now() < deadline, 'No preview or validation response');
      await new Promise(resolve => setTimeout(resolve, 10));
    }
  }

  const second = get('#answer0opt1');
  check(!get('#answer0opt0').checked && !second.checked, 'Expected a blank choice');
  check(get('#answerError').hidden && get('#confirmation').hidden, 'Expected a fresh form');
  await review();
  check(!get('#answerError').hidden && get('#answerError').textContent.includes('Check the response for'),
        'Blank review must identify the missing answer');
  check(get('#confirmation').hidden && get('#finalActions').hidden, 'Blank answer reached confirmation');

  second.click();
  check(second.checked && get('#answerError').hidden, 'Selecting Option 2 must immediately clear the error');
  await review();
  check(get('#answerError').hidden && !get('#confirmation').hidden && !get('#finalActions').hidden,
        'Valid answer did not reach review');
  check(get('#reviewDetails span.questionText').textContent.trim() === 'Option 2' &&
        get('#reviewDetails .outputKey').textContent.trim() === 'Returns "option_2"',
        'Review did not preserve the selected label and value');
  check(get('#confirmAction').textContent.trim() === 'Submit answers' && !get('#confirmAction').disabled,
        'Expected the final submission control');
}
