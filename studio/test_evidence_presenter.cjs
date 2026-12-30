'use strict';
// Run with node studio/test_evidence_presenter.cjs.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.className = '';
    this.attributes = new Map();
    this.handlers = new Map();
    this.children = [];
  }
  focus() { this.focused = true; }
  setAttribute(name, value) {
    if (name === 'class') this.className = String(value);
    this.attributes.set(name, String(value));
  }
  addEventListener(type, callback) { this.handlers.set(type, callback); }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  set textContent(value) { this.replaceChildren(String(value)); }
  get textContent() {
    return this.children.map(child => child instanceof Element ? child.textContent : child).join('');
  }
  set innerHTML(_) { assert.fail('Evidence must use text nodes'); }
  *walk() {
    yield this;
    for (const child of this.children) if (child instanceof Element) yield* child.walk();
  }
  tags(name) { return [...this.walk()].filter(el => el.tagName === name.toUpperCase()); }
}

const document = {createElement:name => new Element(name)};
const file = process.argv[2] || __dirname + '/web/evidence-presenter.js';
const presenter = vm.runInNewContext(fs.readFileSync(file, 'utf8') + '\nEvidencePresenter', {document}, {filename:file});
const target = new Element('section');
function show(value, options) {
  const expected = JSON.stringify(value, null, 2);
  presenter.mount(target, value, options);
  assert.equal(JSON.stringify(value, null, 2), expected, 'Input changed');
  const raw = [...target.walk()].filter(el => el.className.split(/\s+/).includes('evRaw'));
  assert.equal(raw.length, 1, 'Replace the previous raw evidence');
  assert.equal(raw[0].tagName, 'PRE');
  assert.equal(raw[0].textContent, expected);
  return target;
}

const stamp = '2026-02-17T12:34:56Z';
const rows = [{item:'First', count:0}, {item:'Second', count:3}];
const table = show(rows, {label:'Sample results', provenance:'Synthetic run 17'});
assert.ok(table.textContent.includes('Sample results'));
assert.ok(table.textContent.includes('Synthetic run 17'));
assert.equal(table.tags('table').length, 1);
assert.deepEqual(table.tags('th').map(el => el.textContent), ['item','count']);
assert.deepEqual(table.tags('td').map(el => el.textContent), ['First','0','Second','3']);
const record = show({timestamp:stamp, note:'See details'});
assert.ok(!record.textContent.includes('Synthetic run 17'));
assert.equal(record.tags('table').length, 0);
assert.equal(record.tags('dl').length, 1);
const timeline = show([{timestamp:stamp, event:'Begin'}, {timestamp:'2026-02-17T13:00:00Z', event:'End'}]);
assert.deepEqual(timeline.tags('time').map(el => el.attributes.get('datetime')), [stamp, '2026-02-17T13:00:00Z']);
assert.equal(show([{timestamp:'2026-02-30T12:34:56Z', event:'Impossible'}, {timestamp:stamp, event:'End'}]).tags('time').length, 0);
const list = show(['red', 'green', 'blue']);
assert.equal(list.tags('ol').length, 1);
assert.deepEqual(list.tags('li').map(el => el.textContent), ['red','green','blue']);

const literal = '<img src="x"> & </pre><script>sample</script>';
const unsafe = show({[literal]:literal}, {label:literal, provenance:literal});
assert.ok(unsafe.tags('dl')[0].textContent.includes(literal));
for (const el of unsafe.walk()) {
  assert.doesNotMatch(el.tagName, /^(IMG|SCRIPT|IFRAME|OBJECT)$/);
  for (const name of el.attributes.keys()) assert.doesNotMatch(name, /^(on|href|src)/i);
}

const long = 'Line one\n' + 'word '.repeat(500) + 'last line';
assert.equal(show(long).tags('span')[0].textContent, long);
for (const [size, tag, sample] of [
  [24, 'li', i => 'entry ' + i],
  [40, 'td', i => ({item:'entry ' + i})]
]) {
  const items = Array.from({length:size + 1}, (_, i) => sample(i));
  const page = show(items);
  assert.equal(page.tags(tag).length, size);
  const [more] = page.tags('button');
  assert.equal(more.hidden, false);
  more.handlers.get('click')();
  assert.equal(more.hidden, true);
  assert.ok(page.tags('span').some(el => el.className === 'evCount' && el.focused));
  assert.deepEqual(page.tags(tag).map(el => el.textContent), items.map((_, i) => 'entry ' + i));
  assert.equal(page.tags('pre')[0].textContent, JSON.stringify(items, null, 2));
}
assert.deepEqual(show([{'key':1,' key ':2}]).tags('th').map(el => el.textContent), ['key','" key "']);
assert.equal(show('  beginning\nend\n').tags('span')[0].textContent, '  beginning\nend\n');
const mixed = show(['false', false, '0', 0, 'null', null]);
assert.deepEqual(mixed.tags('li').map(el => el.textContent), ['"false"', 'false', '"0"', '0', '"null"', 'null']);
presenter.mount(target, undefined);
assert.equal(target.tags('pre').length, 0);
assert.match(target.textContent, /No recorded value/);
for (const value of [null, false, 0, '', [], {}]) show(value);
assert.equal(show(['fresh']).tags('li')[0].textContent, 'fresh');

// Only completed run results opt in. A field or a choice can contain arbitrary text.
const fields = [
  {id:'pick', label:'Which draft?', kind:'choice', options:[{value:'right',label:'Second draft'}]},
  {id:'feedback', label:'Any changes?', kind:'paragraph'},
  {id:'includeTitle', label:'Include title?', kind:'toggle'},
  {id:'width', label:'Line length', kind:'number'}
];
const answers = {feedback:null, includeTitle:false, width:0, pick:'right'};
const read = (tag) => target.tags(tag).map(item => item.textContent);
show(answers, {result:{fields}});
assert.deepEqual(read('dt'), fields.map(field=>field.label));
assert.deepEqual(read('dd'), ['Second draft','No answer','No','0']);
assert.deepEqual(read('summary'), ['Full JSON']);
show(answers, {result:{}});
assert.deepEqual(read('dt'), Object.keys(answers));
assert.deepEqual(read('dd'), ['null','false','0','right']);
show(answers);
assert.deepEqual(read('dt'), Object.keys(answers));
assert.deepEqual(read('dd'), ['null','false','0','right']);
show({settings:answers}, {result:{groups:new Map([['settings',{label:'Preferences',fields}]])}});
assert.deepEqual(read('dt'), ['Preferences',...fields.map(field=>field.label)]);
assert.deepEqual(read('dd').slice(1), ['Second draft','No answer','No','0']);
show({keep:['right','left']}, {result:{fields:[{id:'keep', label:literal, kind:'multiple',
  options:[{value:'left',label:literal},{value:'right',label:'Other'}]}]}});
assert.deepEqual(read('dt'), [literal]);
assert.deepEqual(read('li'), ['Other',literal]);
show({pick:'unknown'}, {result:{fields}});
assert.deepEqual(read('dt'), ['pick']);
assert.deepEqual(read('dd'), ['unknown']);
const rawText = JSON.stringify(answers);
presenter.mount(target, rawText, {result:{fields,preview:answers}});
assert.deepEqual(read('summary'), ['Original text']);
assert.deepEqual(read('pre'), [rawText]);
assert.deepEqual(read('dd'), ['Second draft','No answer','No','0']);
show({a:false,b:'No'}, {result:{fields:[{id:'a',label:'Same'},{id:'b',label:'Same'}]}});
assert.deepEqual(read('small'), ['a','b']);
assert.deepEqual(read('dd'), ['No','"No"']);

// An optional recorded choice can legitimately have the same label as the
// absence marker. Its selected state must remain distinguishable.
const optional={result:{fields:[{id:'reply',kind:'choice',label:'Status?',options:[
  {value:'none',label:'No answer'},{value:'yes',label:'Answered'}]}]}};
show({reply:null},optional);
assert.deepEqual(read('dd'),['No answer']);
show({reply:'none'},optional);
assert.deepEqual(read('dd'),['"No answer"']);
show({reply:'not-in-form'},optional);
assert.deepEqual(read('dd'),['not-in-form']);
const sameTitle=[{id:'first',kind:'text',label:'Choice'},{id:'second',kind:'text',label:'Choice'}];
const literalJson='{"pick":"yes"}';
show({first:literalJson,second:'No answer'},{result:{fields:sameTitle}});
assert.deepEqual(read('small'),['first','second']);
assert.deepEqual(read('dd'),[JSON.stringify(literalJson),'"No answer"']);
console.log('Evidence presenter checks passed');
