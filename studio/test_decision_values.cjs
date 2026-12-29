// node test_decision_values.cjs [Studio web directory] [candidate web directory]
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const web = process.argv[2] || __dirname + '/web';
const candidate = process.argv[3] || web;
const code = name => fs.readFileSync((name === 'values' ? web : candidate) + '/' + name + '.js', 'utf8');
const controls = new Map();
const $ = id => controls.get(id);
let focused, scrolled;

// Model the fieldset, the textarea, and the editor nodes they contain.
class Element {
  constructor(tag) {
    this.tag = tag;
    this.dataset = {};
    this.attrs = {};
    this.children = [];
    this.hidden = false;
    this.listeners = {};
  }
  append(...nodes) { for (const node of nodes) { this.children.push(node); node.parentElement = this; } }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  closest() { return null; }
  after(node) { this.parentElement.append(node); }
  setAttribute(name, value) { this.attrs[name] = value; }
  removeAttribute(name) { delete this.attrs[name]; }
  focus() { focused = this; }
  scrollIntoView() { scrolled = this; }
  addEventListener(name, handler) { this.listeners[name] = handler; }
  dispatchEvent(event) {
    this.listeners[event.type]?.(event);
    this['on' + event.type]?.(event);
    if (event.bubbles && !event.cancelBubble) this.parentElement?.dispatchEvent(event);
  }
  find(test) {
    for (const child of this.children) {
      if (test(child)) return child;
      const found = child.find(test);
      if (found) return found;
    }
  }
  querySelector(selector) {
    if (selector === 'input:checked') return this.find(c => c.tag === 'input' && c.checked);
    if (selector === 'input,textarea') return this.find(c => ['input','textarea'].includes(c.tag));
    if (selector === '[aria-invalid="true"]:not([hidden])')
      return this.find(c => !c.hidden && c.attrs['aria-invalid'] === 'true');
    if (selector === '[data-ve-action]') return this.find(c => c.dataset.veAction);
    const match = selector.match(/^\[data-ve-path="(.*?)"\]\[data-ve-action="(.*?)"\]$/);
    assert.ok(match, selector);
    return this.find(c => c.dataset.vePath === match[1] && c.dataset.veAction === match[2]);
  }
}
const document = {createElement: tag => new Element(tag)};
const inbox = code('inbox').replace('return {init,show,open,', 'return {focusAnswer,save,review,setSession:s=>active=s,init,show,open,');
let requests = 0;
const {Forms, Inbox} = Function('$','document','json','api',
  code('values') + '\n' + code('forms') + '\n' + inbox + '\nreturn {Forms, Inbox};')($,document,JSON.stringify,()=>{ requests++; throw Error('Unexpected request'); });

function setup(kind, raw, adaptive=false) {
  controls.clear();
  const fields = [{kind, id:'answer', label:'Details', options:[]}];
  const view = adaptive ? {form:{fields:[]},design:{fields,blocks:[{kind:'field',field:'answer'}]}} : {form:{fields}};
  const field = new Element('fieldset');
  const answer = new Element(['object','array'].includes(kind) ? 'textarea' : 'input');
  answer.value = (raw ?? '').replaceAll('\r\n','\n');
  field.append(answer);
  controls.set('field0', field);
  controls.set('answer0', answer);
  Forms.bindAnswers(view, {answer:raw});
  return {view, field, answer, read:() => Forms.raw(view).answer};
}
function checkFocus(target) {
  assert.ok(target);
  focused = scrolled = null;
  Inbox.focusAnswer(0);
  assert.equal(focused === target && scrolled === target, true, 'focus and scroll must reach the expected control');
  for (let node=target; node; node=node.parentElement) assert.ok(!node.hidden);
}
(async()=>{
for (const kind of ['object','array']) {
  const raw = kind === 'object' ? '{\r\n"x":2}' : '[\r\n2]';
  const {view, field, answer, read} = setup(kind,raw,kind === 'array');
  assert.equal(answer.hidden,true, 'Expected a guided ' + kind + ' editor');
  assert.equal(read(), raw, 'Opening the editor must preserve untouched bytes');
  answer.setAttribute('aria-invalid','true');
  checkFocus(field.querySelector('[data-ve-action]'));
  answer.removeAttribute('aria-invalid');
  const number = field.find(c => c.dataset.veAction === 'value');
  number.value='-';
  number.dispatchEvent(new Event('input',{bubbles:true}));
  assert.throws(read, /Details/);
  const session = {dirty:true, ticket:{}, generation:0, view:{isForm:true,candidate:view}};
  Inbox.setSession(session);
  await assert.rejects(Inbox.save(session),/Details/);
  await assert.rejects(Inbox.review(session,'respond'),/Details/);
  assert.equal(requests,0);
  assert.equal(session.dirty,true);
  checkFocus(number);
  number.value='-4';
  number.dispatchEvent(new Event('input',{bubbles:true}));
  assert.equal(read(),kind==='object'?'{"x":-4}':'[-4]');
  field.find(c=>c.textContent==='Edit JSON or paste text').onclick();
  checkFocus(answer);
  answer.value='{';
  answer.dispatchEvent(new Event('input',{bubbles:true}));
  assert.equal(read(),'{', 'The user can keep an incomplete text draft');
  const blank=setup(kind,null);
  assert.equal(blank.read(),null);
  checkFocus(blank.field.querySelector('[data-ve-action]'));
}
const normal=setup('text','sample');
checkFocus(normal.answer);
assert.equal(normal.read(),'sample');
const radio=new Element('input');
radio.checked=true;
normal.field.append(radio);
checkFocus(radio);
console.log('Passed decision value preservation, pending edit, recovery, raw draft, and focus checks.');
})().catch(error=>{console.error(error);process.exitCode=1;});
