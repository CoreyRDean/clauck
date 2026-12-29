'use strict';
// Run with node studio/test_compare_mount.cjs. No browser or service is required.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const web = process.argv[2] || __dirname + '/web';

// Text stays literal. Fail if a rendering path sends it to an HTML parser.
class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attributes = new Map();
    this.className = '';
    this.scrollTop = 0;
  }
  set innerHTML(_) { assert.fail('Comparison content must use text nodes'); }
  set textContent(text) { this.replaceChildren(String(text)); }
  get textContent() {
    return this.children.map(c => typeof c === 'string' ? c : c.textContent).join('');
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(name,value) { this.attributes.set(name,String(value)); }
  all() { return [this,...this.children.flatMap(c=>c instanceof Element ? c.all() : [])]; }
  byClass(name) { return this.all().filter(c=>c.className.split(/\s+/).includes(name)); }
  one(name) {
    const nodes = this.byClass(name);
    assert.equal(nodes.length,1,'Expected one '+name);
    return nodes[0];
  }
}
const document = {createElement:tag=>new Element(tag)};
const env = vm.createContext({document});
const source = file => fs.readFileSync(web+'/'+file+'.js','utf8');
const mount = vm.runInContext(source('compare')+'\nCompare.mount',env);
const host = new Element('div');
const labels = {beforeLabel:'Before <i>&</i>', afterLabel:'After "</strong>"'};
const before = 'First\n<em>old & literal</em>\nLast\n';
const after = 'First\n<b>new & literal</b>\nLast\n';
function checkLabels() {
  const head = host.one('compareHead');
  assert.equal(head.one('compareBefore').textContent,labels.beforeLabel);
  assert.equal(head.one('compareAfter').textContent,labels.afterLabel);
  assert.ok(!host.all().some(el=>['EM','I','B'].includes(el.tagName)));
}
function checkChanges() {
  checkLabels();
  const rows = host.byClass('compareRow');
  assert.equal(rows.map(row=>row.one('compareBefore').textContent).join(''),before);
  assert.equal(rows.map(row=>row.one('compareAfter').textContent).join(''),after);
  const changed = rows.find(row=>row.one('compareBefore').textContent.includes('old'));
  assert.ok(changed);
  assert.equal(changed.one('compareBefore').textContent,'<em>old & literal</em>\n');
  assert.equal(changed.one('compareAfter').textContent,'<b>new & literal</b>\n');
  for (const [side,tag] of [['compareBefore','DEL'],['compareAfter','INS']]) {
    assert.ok(changed.one(side).all().some(el=>el.tagName===tag && el.textContent));
  }
  assert.ok(host.one('compareStatus').textContent.trim());
}
function toggle(name) {
  const button = host.one('compareToggle');
  assert.equal(button.tagName,'BUTTON');
  assert.equal(button.textContent,name);
  button.onclick();
}
mount(host,before,after,labels);
checkChanges();
const scroller=host.one('compareScroll');
scroller.clientHeight=90;
const jump=host.one('compareJump');
assert.equal(jump.hidden,false);
assert.equal(jump.type,'button');
host.all().find(el=>el.tagName==='DEL').offsetTop=180;
jump.onclick();
assert.ok(scroller.scrollTop>0);
assert.match(host.one('compareStatus').textContent,/1 of 1/);
toggle('Show originals');
assert.equal(jump.hidden,true);
assert.equal(scroller.scrollTop,0);
checkLabels();
const raw = host.one('compareRow');
assert.equal(raw.one('compareBefore').textContent,before);
assert.equal(raw.one('compareAfter').textContent,after);
assert.ok(!raw.all().some(el=>['INS','DEL'].includes(el.tagName)));
toggle('Show changes');
assert.equal(jump.hidden,false);
checkChanges();

// Reuse a panel and open a second comparison. Toggles must stay local.
const other = new Element('div');
mount(other,'earlier','later',labels);
const otherView = other.textContent;
const exact = '\t<one>\r\n\n🪶e\u0301\n';
mount(host,'',exact,labels);
assert.ok(!host.textContent.includes('old & literal'));
toggle('Show originals');
assert.equal(host.one('compareRow').one('compareBefore').textContent,'');
assert.equal(host.one('compareRow').one('compareAfter').textContent,exact);
assert.equal(other.textContent,otherView);
mount(host,'same','same',labels);
assert.ok(!host.all().some(el=>['INS','DEL'].includes(el.tagName)));
assert.ok(!host.textContent.includes('<one>'));
assert.ok(host.one('compareStatus').textContent.trim());
assert.equal(host.byClass('compareToggle').length,0);
assert.equal(host.byClass('compareJump').length,0);
const original=host.textContent;
assert.throws(()=>mount(host,null,'text'),/two texts/);
assert.equal(host.textContent,original);
mount(host,'','');
assert.match(host.one('compareStatus').textContent,/empty/i);
console.log('Comparison rendering and toggle checks passed');
function verify(a,b){
  mount(host,a,b);
  const rows=host.byClass('compareRow');
  for(const [side,text] of [['compareBefore',a],['compareAfter',b]]){
    assert.equal(rows.map(row=>row.one(side).textContent).join(''),text);
  }
  const common=side=>rows.flatMap(row=>row.one(side).children).filter(el=>el.tagName==='SPAN').map(el=>el.textContent).join('');
  assert.equal(common('compareBefore'),common('compareAfter'));
}
verify('First\r\n👨‍👧 read red\nEnd','First\n👩‍👧 read blue\nEnd');
assert.deepEqual(host.all().filter(e=>e.tagName==='INS').map(e=>e.textContent),['\n','👩‍👧','blue']);
verify('A\nC','A\nB\nC');
assert.equal(host.byClass('compareRow')[1].one('compareBefore').textContent,'');
verify('','');
assert.throws(()=>mount(host,null,'x'),/two texts/);
const padding='x'.repeat(1000000);
for(const [a,b] of [['','🌌'],['small',''],['a\u0301','a\u0302'],['👨‍👧','👩‍👧']]){
  verify(padding+a+padding,padding+b+padding);
  const texts=tag=>host.all().filter(el=>el.tagName===tag).map(el=>el.textContent).join('');
  assert.equal(texts('DEL'),a);
  assert.equal(texts('INS'),b);
  toggle('Show originals');
  assert.equal(host.one('compareRow').one('compareBefore').textContent,padding+a+padding);
}
verify('a'.repeat(2000000),'b'.repeat(2000000));
assert.match(host.one('compareStatus').textContent,/whole sections/);
verify('\n'.repeat(12000),'\r'.repeat(12000));
assert.equal(host.byClass('compareRow').length,1);
verify('one word','one edit');
assert.equal(host.all().find(e=>e.tagName==='DEL').textContent,'word');
console.log('Unicode, alignment, two million characters and bounded rendering passed');
