// Standalone callAsyncJavaScript body. Also works after common.js.
{
  const one = selector => document.querySelector(selector);
  const all = selector => [...document.querySelectorAll(selector)];
  const assert = (ok, reason) => { if (!ok) throw Error(reason); };
  const visible = el => el && el.getClientRects().length && getComputedStyle(el).visibility === 'visible';
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  async function waitFor(selector) {
    const end = performance.now() + 6000;
    while (!visible(one(selector))) {
      assert(!window.smokeErrors.length, window.smokeErrors.join(' | '));
      assert(performance.now() < end, 'Missing ' + selector + ' · ' + (one('#toast')?.textContent || ''));
      await pause(50);
    }
    return one(selector);
  }
  function tap(selector) {
    const el = one(selector);
    assert(visible(el) && !el.disabled && el.closest('dialog[open]'), 'Unavailable ' + selector);
    el.scrollIntoView({block:'center'});
    el.click();
  }
  function type(el, text) {
    assert(visible(el) && !el.disabled, 'Unavailable input');
    el.value = text;
    el.dispatchEvent(new Event('input', {bubbles:true}));
  }
  function key(el, key, metaKey = false) {
    el.dispatchEvent(new KeyboardEvent('keydown', {key, metaKey, bubbles:true, cancelable:true}));
  }
  const focused = id => assert(document.activeElement?.id === id, 'Expected focus on ' + id);
  async function openTour() {
    key(one('#stage'), 'k', true);
    const box = await waitFor('dialog[open] #commandQuery');
    focused('commandQuery');
    const first = box.getAttribute('aria-activedescendant');
    key(box, 'ArrowDown');
    assert(first && first !== box.getAttribute('aria-activedescendant'), 'ArrowDown did not change command');
    key(box, 'ArrowUp');
    assert(first === box.getAttribute('aria-activedescendant'), 'ArrowUp did not restore command');
    type(box, 'Try an Agent layout');
    const selected = one('#commandResults [aria-selected=true]');
    assert(selected?.id === box.getAttribute('aria-activedescendant') &&
      selected?.querySelector('bdi')?.textContent === 'Try an Agent layout', 'Tour command unavailable');
    key(box, 'Enter');
    await waitFor('dialog[open] #tourForm');
    assert(/offline/i.test(one('.tourTag').textContent), 'Offline label missing');
    await pause(180);
  }
  const metrics = [];
  function measure(name) {
    const modal = one('#modal');
    const buttons = all('#modal button').filter(visible);
    const boxes = buttons.map(b => b.getBoundingClientRect());
    const overflow = modal.scrollWidth - modal.clientWidth;
    const clipped = buttons.filter(b => b.scrollWidth > b.clientWidth + 1 || b.scrollHeight > b.clientHeight + 1);
    const smallest = Math.floor(Math.min(...boxes.map(r => Math.min(r.width, r.height))));
    metrics.push({name, width:modal.clientWidth, overflow, buttons:buttons.length, smallest});
    assert(overflow <= 1, name + ' dialog overflows by ' + overflow + 'px');
    assert(!clipped.length, name + ' clipped buttons ' + clipped.map(b=>b.id||b.className).join(', '));
    assert(buttons.length && smallest >= 24, name + ' smallest button ' + smallest + 'px');
  }
  await waitFor('#nodes [data-node=clean]');
  if (visible(one('#welcomeResume'))) tap('#welcomeResume');
  const undo = one('#undo').disabled;
  await openTour();
  measure('form');
  const texts = () => ['Before', 'After'].map(side =>
    all('#tourForm .compareRow .compare' + side).map(el => el.textContent).join(''));
  const originals = texts();
  const marked = () => all('#tourForm .compareRow :is(ins,del)').filter(visible).length;
  const changes = marked();
  assert(changes > 0 && originals[0].includes('hour to spare') && originals[1].includes('first tomato'),
    'Expected two highlighted invitations');
  tap('#tourForm .compareToggle');
  assert(!marked() && texts().every((s,i) => s === originals[i]), 'Original texts changed');
  tap('#tourForm .compareToggle');
  assert(marked() === changes, 'Highlight reset failed');
  const rows = all('#tourForm .evTable tbody tr').filter(visible).length;
  const dates = all('#tourForm .evTimeline time[datetime]').filter(visible).length;
  assert(rows === 3 && dates === 4, 'Expected three shifts and four dates');
  tap('#tourSkip');
  focused('answer0opt0');
  assert(!one('#field0 input:checked'), 'Jump selected an answer');
  tap('#tourCheck');
  assert(one('#tourReview').hidden && one('#tourProblem').textContent.trim(), 'Missing answer accepted');
  focused('answer0opt0');
  const detail = one('#field0 details.answerDetails');
  // Closed WebKit details may still lay out their contents offscreen.
  assert(!detail.open && detail.innerText.trim() === 'Details', 'Exact values visible by default');
  tap('#field0 details.answerDetails summary');
  assert(detail.open && detail.innerText.includes('neither'), 'Missing exact value');
  measure('details');
  tap('#field0 details.answerDetails summary');
  tap('#answer0opt1');
  tap('#clear0');
  assert(!one('#field0 input:checked'), 'Clear retained selection');
  tap('#answer0opt2');
  const comment = 'Keep <both> examples.\nAdd a shift.';
  type(one('#answer1'), comment);
  tap('#tourCheck');
  focused('tourReview');
  tap('#tourSummary summary');
  const answer = JSON.parse(one('#tourSummary pre').textContent);
  assert(answer.pick === 'neither' && answer.feedback === comment, 'Answer changed');
  measure('review');
  tap('#tourBack');
  focused('answer0opt2');
  tap('#tourRevise');
  focused('tourNote');
  tap('#tourPreviewNote');
  assert(one('#tourExample').hidden && one('#tourNoteProblem').textContent.trim(), 'Empty revision accepted');
  const note = 'Mention the shift times.';
  type(one('#tourNote'), note);
  tap('#tourPreviewNote');
  assert(visible(one('#tourExample')) && one('#tourNotePreview').textContent === note, 'Revision lost');
  measure('revision');
  tap('#tourReturn');
  assert(one('#answer0opt2').checked && one('#answer1').value === comment, 'Revision replaced answers');
  tap('#tourCheck');
  assert(!one('#tourSummary').textContent.includes(note), 'Revision leaked into answers');
  tap('#tourDone');
  assert(!one('#modal').open && one('#undo').disabled === undo, 'Preview altered editor state');
  await openTour();
  assert(!one('#field0 input:checked') && !one('#answer1').value && !one('#tourNote').value &&
    !one('#field0 details').open && one('#tourReview').hidden, 'Reopened tour retained edits');
  one('#modal').scrollTop = 0;
  return {width:innerWidth, height:innerHeight, changes, rows, dates, answer:answer.pick, reset:true, metrics};
}
