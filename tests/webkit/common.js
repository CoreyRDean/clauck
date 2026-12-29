// This function body runs in the page through WKWebView.callAsyncJavaScript.
const find = selector => document.querySelector(selector);
const check = (condition, message) => { if (!condition) throw Error(message); };
async function until(test, message) {
  const limit = performance.now() + 10000;
  while (!test()) {
    check(!window.smokeErrors.length, window.smokeErrors.join(' | '));
    check(performance.now() < limit, message + ' ' + (find('#toast')?.textContent || ''));
    await new Promise(resolve => setTimeout(resolve, 60));
  }
}
function press(id) {
  const el = find('#' + id);
  check(el && !el.disabled && el.getClientRects().length, 'Unavailable button ' + id);
  check(!find('dialog[open]') || el.closest('dialog[open]'), 'Modal blocks ' + id);
  el.click();
}

await until(() => find('#nodes [data-node=clean]'), 'Missing Title workshop');
if (find('#welcomeResume')?.closest('dialog[open]')) press('welcomeResume');

function keypress(target, key, metaKey = false) {
  target.dispatchEvent(new KeyboardEvent('keydown', {key, metaKey, bubbles: true, cancelable: true}));
}
async function openCommands() {
  keypress(find('#stage'), 'k', true);
  await until(() => find('dialog[open] #commandQuery'), 'Command search did not open');
  return find('#commandQuery');
}
function searchCommands(field, term) {
  field.value = term;
  field.dispatchEvent(new Event('input', {bubbles: true}));
  return find('#commandResults [aria-selected="true"]');
}
async function command(name) {
  const field = await openCommands();
  const match = searchCommands(field, name);
  check(match?.querySelector('bdi')?.textContent === name, 'Unavailable command ' + name);
  keypress(field, 'Enter');
}
