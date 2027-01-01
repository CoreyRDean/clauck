// Simulate a delayed bootstrap without a browser, disk state or network.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const read = name => fs.readFileSync(path.join(process.argv[2] || path.join(__dirname, '..'), 'studio/web', name), 'utf8');

async function check(kind, operation) {
  let resolve;
  const response = new Promise(done => {resolve = done;});
  const content = {firstElementChild: kind ? {} : null};
  const dialog = {open: Boolean(kind)};
  const calls = [];
  const ctx = vm.createContext({
    epoch: 1, revision: 2, snapshot: null, parents: [], locked: false,
    graph: {nodes:[],packages:{}}, library: [], bootstrap: () => response,
    $: id => ({content, modal: dialog})[id],
    button: () => '', icon: () => '',
    modal: title => { calls.push(title); throw Error('render boundary'); }
  });
  vm.runInContext(read('library.js') + '\nglobalThis.show = GraphLibrary.show;', ctx);
  const pending = ctx.show(kind);
  if (operation === 'replace') {
    dialog.open = true;
    content.firstElementChild = {draft:'unsaved text'};
  }
  if (operation === 'close') {
    dialog.open = false;
    content.firstElementChild = null;
  }
  if (operation === 'escape') dialog.open = false;
  if (operation === 'edit') ctx.revision++;
  resolve();
  try { await pending; } catch (err) { if (err.message !== 'render boundary') throw err; }
  assert.equal(calls.length, operation === 'normal' ? 1 : 0, (kind || 'library') + ' / ' + operation);
  // A fresh request must still open after a stale result.
  await assert.rejects(ctx.show(kind), /render boundary/);
}

(async () => {
  for (const kind of ['', 'cycle', 'repeat']) {
    for (const operation of ['normal', 'replace', 'edit', ...(kind ? ['close','escape'] : [])])
      await check(kind, operation);
  }
  console.log('13 picker cases and fresh retries passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
