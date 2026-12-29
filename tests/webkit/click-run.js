'use strict';

// Open a completed synthetic run in Studio. Inside pinned cycle "outer",
// repeat "loop" appends "!" to "Lake" once per round. The child has
// two verified text steps, "source" and "append". Leave the canvas visible.
// Call clickRun() in the page, or pass a driver that clicks a CSS selector.
async function clickRun(clickSelector) {
  const prefix = 'outer/loop:2/';
  const get = selector => {
    const el = document.querySelector(selector);
    if (!el) throw new Error('Missing run control ' + selector);
    return el;
  };
  const click = clickSelector || (selector => get(selector).click());
  function checkStep(id, output) {
    const path = prefix + id;
    if (get('#stepPath').textContent !== path ||
        get('.executionList button[aria-current="step"]').title !== path ||
        get('#nodes .node[aria-pressed="true"]').dataset.node !== id) {
      throw new Error('Run selection lost ' + path);
    }
    if (get('.traceBody pre.traceValue').textContent !== output) {
      throw new Error('Wrong round output for ' + path);
    }
  }

  const runId = get('.runID').textContent;
  await click('.executionList button[title="' + prefix + 'source"]');
  await click('#step-output');
  checkStep('source', 'Lake!');
  await click('#step-log');
  await click('#logScope');
  await click('#nodes [data-node="append"]');
  checkStep('append', 'Lake!!');
  if (get('.runID').textContent !== runId || get('#followRun').getAttribute('aria-pressed') !== 'false') {
    throw new Error('Manual selection must keep the same run with following off');
  }
}
