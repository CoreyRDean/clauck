// The fixture opens Title workshop without a provider or permission to build.
const panel = () => find('#compose');
const toggle = () => find('#builderToggle');
const intent = () => find('#compose #intent');
const visible = el => !!el?.getClientRects().length;
check(panel() && visible(toggle()), 'Missing floating builder or its toggle');
async function expanded(open) {
  await until(() => visible(panel()) === open && visible(intent()) === open &&
              visible(toggle()) && toggle().getAttribute('aria-expanded') === String(open),
              open ? 'Builder did not reopen' : 'Builder did not minimize');
}
if (!visible(panel())) press('builderToggle');
await expanded(true);
check(find('#mode').value === 'local', 'Expected the offline builder');
check(!intent().disabled && !intent().readOnly, 'The draft is not editable');
const draft = '  Keep the title Café\nAdd a second line.  ';
let submissions = 0;
document.addEventListener('submit', event => {
  if (event.target.id === 'ask') submissions++;
}, true);
intent().focus();
intent().value = draft;
intent().dispatchEvent(new Event('input', {bubbles: true}));
intent().setSelectionRange(3,6);
press('builderToggle');
await expanded(false);
check(document.activeElement===toggle(),'Minimizing lost keyboard focus');
const bounds=toggle().getBoundingClientRect(), work=find('#work').getBoundingClientRect();
check(bounds.left>=work.right || bounds.top>=work.bottom,'Builder overlaps the manual workspace');
check(toggle().contains(document.elementFromPoint(bounds.left+bounds.width/2,bounds.top+bounds.height/2)),
      'Builder shortcut is covered');
check(visible(find('#returnToDraft')),'Missing unsent request shortcut');
check(getComputedStyle(panel()).display === 'none', 'Hidden builder still occupies the canvas');
press('builderToggle');
await expanded(true);
check(document.activeElement===intent() && intent().selectionStart===3 && intent().selectionEnd===6,
      'Reopening changed keyboard focus or selection');
press('builderToggle');
press('returnToDraft');
await expanded(true);
check(document.activeElement===intent(),'Unsent request did not focus the editor');
press('builderToggle');
await command('Go to workflow builder');
await expanded(true);
check(document.activeElement===intent(),'Command search did not focus the editor');
check(intent().value === draft, 'Reopening changed the unsent draft');
check(submissions === 0, 'Toggling submitted the draft');
check(find('#title span').textContent === 'Title workshop' && find('#undo').disabled,
      'Toggling changed the graph or undo history');
return {restored: true, submissions};
