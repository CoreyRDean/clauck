'use strict';
// Lightweight DOM contract fixture. It does not test layout or browser accessibility.
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const {join} = require('node:path');
class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.attrs = {};
    this.events = new Map();
    this.value = '';
    this.hidden = false;
  }
  setAttribute(k, v) { this.attrs[k] = v; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(name, fn) { this.events.set(name, fn); }
  removeEventListener(name) { this.events.delete(name); }
  dispatchEvent(event) {
    this.events.get(event.type)?.(event);
    if (event.bubbles) this.onBubble?.(event);
  }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  closest() { return null; }
  after(panel) { this.panel = panel; }
  remove() { this.removed = true; }
  focus() { this.focused = true; }
  all() { return [this, ...this.children.flatMap(el => el.all())]; }
  querySelector(selector) {
    const [, path, action] = selector.match(/path="([.0-9]*)".*action="([a-z]+)"/);
    return this.all().find(el => el.dataset.vePath === path && el.dataset.veAction === action);
  }
}
const context = {document:{createElement:tag => new Element(tag)}, Event};
vm.runInNewContext(readFileSync(join(__dirname, '../studio/web/values.js'), 'utf8'), context);
const source = new Element('textarea');
const original = '{ "a": 9007199254740993, "b": ["<img onerror=x>"] }';
source.value = original;
const changes = [];
source.onBubble = event => changes.push([event.type, source.value]);
const editor = context.ValueEditor.mount(source, {type:'object', label:'Answer'});
const find = (action, path = '') => source.panel.querySelector('[data-ve-path="' + path + '"][data-ve-action="' + action + '"]');
function click(text) {
  const btn = source.panel.all().find(el => el.textContent === text && el.tag === 'button');
  assert.ok(btn && !btn.disabled && !btn.hidden, text);
  btn.onclick();
}
function enter(el, value) {
  el.value = value;
  (el.oninput || el.onchange)();
}
function raw(value) {
  source.value = value;
  source.dispatchEvent(new Event('input', {bubbles:true}));
}
assert.equal(source.hidden, true);
assert.equal(find('value', '1.0').value, '<img onerror=x>');
click('Edit JSON or paste text');
assert.equal(source.hidden, false);
click('Edit fields');
assert.equal(source.value, original);
assert.equal(changes.length, 0);
enter(find('key', '1'), 'a');
assert.ok(editor.problem());
assert.equal(source.value, original);
click('Revert incomplete edit');
assert.equal(editor.problem(), '');
enter(find('value', '0'), '-');
assert.ok(editor.problem());
enter(find('value', '0'), '-1');
assert.equal(editor.problem(), '');
assert.deepEqual(changes.at(-1), ['input', '{"a":-1,"b":["<img onerror=x>"]}']);
click('Undo');
assert.equal(source.value, original);
find('add', '1').onclick();
enter(find('value', '1.1'), 'safe');
find('up', '1.1').onclick();
assert.equal(source.value, '{"a":9007199254740993,"b":["safe","<img onerror=x>"]}');
find('remove', '1.1').onclick();
enter(find('type', '1.0'), 'boolean');
enter(find('value', '1.0'), 'true');
assert.equal(source.value, '{"a":9007199254740993,"b":[true]}');
click('Edit JSON or paste text');
raw('size=001\ncolor: green');
click('Preview conversion');
assert.equal(source.value, 'size=001\ncolor: green');
click('Cancel');
assert.ok(editor.problem());
click('Preview conversion');
click('Use this object');
assert.equal(source.value, '{"size":"001","color":"green"}');
click('Undo');
assert.equal(source.value, 'size=001\ncolor: green');
raw('{"a":1,"a":2}');
assert.ok(editor.problem());
raw('{}');
click('Edit fields');
source.value = '{"x":true}';
editor.sync();
assert.equal(find('value', '0').value, 'true');
source.disabled = true;
editor.sync();
assert.ok(source.panel.hidden);
find('add').onclick();
assert.equal(source.value, '{"x":true}');
source.disabled = false;
editor.destroy();
assert.ok(source.panel.removed && !source.hidden);
source.value = '';
const array = context.ValueEditor.mount(source, {type:'array'});
assert.equal(source.value, '');
click('Use an empty list');
assert.equal(source.value, '[]');
click('Undo');
assert.equal(source.value, '');
find('add').onclick();
enter(find('type', '0'), 'object');
find('add', '0').onclick();
enter(find('key', '0.0'), '__proto__');
assert.equal(source.value, '[{"__proto__":""}]');
array.destroy();

// A stale guided control cannot write through a newly locked raw field.
const packaged = '{"name":"Parent","packages":{"p":{"value":9007199254740993}}}';
source.value = packaged;
const graphEditor = context.ValueEditor.mount(source, {type:'object', label:'Graph'});
for (const lock of ['readOnly', 'disabled']) {
  const before = changes.length;
  const staleRemove = find('remove', '1');
  source[lock] = true;
  staleRemove.onclick();
  assert.equal(source.value, packaged);
  assert.equal(changes.length, before);
  assert.ok(!source.hidden && source.panel.hidden);
  source[lock] = false;
  graphEditor.sync();
  assert.ok(source.hidden && !source.panel.hidden);
}
click('Edit JSON or paste text');
click('Edit fields');
assert.equal(source.value, packaged);
enter(find('value', '0'), 'Edited');
assert.equal(source.value, packaged.replace('Parent', 'Edited'));

// A programmatic replacement invalidates Undo. A deep child uses the raw field.
const nested = n => '{"packages":' + '['.repeat(n) + '0' + ']'.repeat(n) + '}';
source.value = nested(15);
graphEditor.sync();
assert.equal(graphEditor.problem(), '');
assert.ok(source.hidden);
assert.ok(source.panel.all().find(el => el.textContent === 'Undo').hidden);
source.value = nested(16);
graphEditor.sync();
assert.ok(graphEditor.problem());
assert.equal(source.hidden, false);
assert.equal(source.value, nested(16));
raw(packaged);
click('Edit fields');
assert.equal(find('value', '1.0.0').value, '9007199254740993');
const detached = find('remove', '1');
graphEditor.destroy();
detached.onclick();
assert.equal(source.value, packaged);
console.log('ValueEditor interaction checks passed');
