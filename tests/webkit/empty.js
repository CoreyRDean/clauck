press('library');
await until(() => find('dialog[open] #blank'), 'Graph picker did not open');
press('blank');
await until(() => find('#firstInput') && !find('dialog[open]'), 'Missing empty graph controls');
check(!find('#nodes [data-node]'), 'Previous nodes remain on the blank canvas');
press('firstDescribe');
check(document.activeElement === find('#intent') && !find('#intent').value,
      'Describe did not focus the empty request');
press('firstInput');
const node = find('#nodes .input[data-node]');
check(node && !find('#firstStep'), 'Adding an input did not dismiss the empty state');
const id = node.dataset.node;
press('undo');
check(find('#firstInput') && !find('#nodes [data-node]'), 'Undo did not restore the empty state');
press('redo');
check(!find('#firstStep') && find('#nodes .input')?.dataset.node === id,
      'Redo did not restore the input');
press('json');
await until(() => find('dialog[open] #source'), 'Missing graph JSON');
const edited = JSON.parse(find('#source').value);
check(edited.nodes.length === 1 && edited.nodes[0].kind === 'input' && edited.nodes[0].out === 'text'
      && !edited.edges.length && !Object.keys(edited.packages).length, 'Unexpected first graph');
press('close');
return {input: id};
