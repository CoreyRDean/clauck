const field = await openCommands();
const first = field.getAttribute('aria-activedescendant');
check(first && document.activeElement === field, 'Command box lacks focus or selection');
keypress(field, 'ArrowDown');
check(first !== field.getAttribute('aria-activedescendant'), 'Down did not move selection');
keypress(field, 'ArrowUp');
check(first === field.getAttribute('aria-activedescendant'), 'Up did not restore selection');
check(!searchCommands(field, 'zzzzzzzzzz') && !field.hasAttribute('aria-activedescendant'),
      'No results should clear the selected command');
keypress(field, 'Enter');
check(field.isConnected && find('#modal').open, 'Return ran a stale command');
const selected = searchCommands(field, 'headline');
check(selected && selected.id === field.getAttribute('aria-activedescendant'),
      'Search did not select the matching node');
keypress(field, 'Enter');
await until(() => !find('dialog[open]') && find('#nodes [data-node="headline"][aria-pressed="true"]'),
            'Command did not select the headline node');
check(find('#undo').disabled, 'Navigation changed graph history');
return {node: 'headline'};
