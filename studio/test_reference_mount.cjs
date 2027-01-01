// Simulate picker callbacks and delayed previews without opening files or a browser.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(process.argv[2] || __dirname+'/web/references.js','utf8');

class Element {
  constructor(tag) {
    this.tag=tag;
    this.value=this.textContent='';
    this.checked=this.hidden=false;
    this.children=[];
  }
  get isConnected(){ return this===container || !!this.parent?.isConnected; }
  get firstChild(){ return this.children[0]; }
  get childElementCount(){ return this.children.length; }
  setAttribute(key,value){ this[key]=value; }
  append(...items){
    for(const item of items){
      if(typeof item==='string') this.textContent+=item;
      else { this.children.push(item); item.parent=this; }
    }
  }
  remove(){
    if(this.parent) this.parent.children.splice(this.parent.children.indexOf(this),1);
    this.parent=null;
  }
  replaceChildren(...items){
    for(const child of [...this.children]) child.remove();
    this.append(...items);
  }
  all(){ return [this,...this.children.flatMap(child=>child.all())]; }
}
const container=new Element('div');
const calls=[], picks=[];
let serial=0;
const window={webkit:{messageHandlers:{studioSources:{postMessage:message=>picks.push(message.id)}}}};
const api=(name,body)=>new Promise((resolve,reject)=>calls.push({name,body,resolve,reject}));
vm.runInNewContext(source,{window,api,document:{createElement:tag=>new Element(tag)},
  crypto:{getRandomValues:a=>a.fill(++serial)}});
const refs=window.SourceReferences;
const find=predicate=>container.all().find(predicate);
function button(text){
  const control=find(n=>n.tag==='button' && text.test(n.textContent));
  assert(control && !control.disabled && !control.hidden, String(text));
  return control.onclick();
}
function preview(token){
  return {token,maxSelectedBytes:12,sources:[{label:'sample',entries:[
    {name:token+'.txt',bytes:10,reason:''}
  ]}]};
}
function approve(panel,token){
  const select=find(n=>n.type==='checkbox' && n['aria-label']?.startsWith('Select all'));
  const grant=find(n=>n.type==='checkbox' && n.parent.textContent.includes('Allow agents'));
  select.checked=true;
  select.onchange();
  assert(panel.value().problem);
  assert(!grant.disabled && !grant.checked);
  grant.checked=true;
  grant.onchange();
  assert.equal(panel.value().token,token);
  assert.deepEqual(Object.keys(panel.value()).sort(),['problem','selected','token']);
  assert.deepEqual(Array.from(panel.value().selected),['S1/'+token+'.txt']);
}
function choose(){
  const before=picks.length;
  button(/Choose files/);
  assert.equal(picks.length,before+1);
  return picks.at(-1);
}
function submit(){
  const count=calls.length;
  const ticket=(count+1).toString(16).padStart(32,'0');
  const id=choose();
  const done=refs.picked(id,ticket);
  assert.equal(calls.length,count+1);
  const request=calls[count];
  assert.equal(request.name,'reference-preview');
  assert.deepEqual(Object.keys(request.body),['ticket']);
  assert.equal(request.body.ticket,ticket);
  refs.picked(id,ticket);
  assert.equal(calls.length,count+1);
  return {...request,done};
}
async function load(token,count=1){
  const request=submit();
  const result=preview(token);
  result.sources=Array.from({length:count},()=>preview(token).sources[0]);
  request.resolve(result);
  await request.done;
}
async function run(){
  const panel=refs.mount(container,()=>{});
  assert(!find(n=>n.tag==='textarea'));
  assert.equal(panel.addFiles,undefined);
  const cancelled=choose();
  refs.picked(cancelled,'');
  refs.picked(cancelled,'a'.repeat(32));
  assert.equal(calls.length,0);
  assert(panel.value().problem);

  const first=submit();
  panel.clear();
  await load('new');
  approve(panel,'new');
  first.resolve(preview('old'));
  await first.done;
  assert.equal(panel.value().token,'new');
  assert(!find(n=>n.textContent==='old.txt'));

  // Only cancellation of the active picker restores the approval.
  const picker=choose();
  assert(panel.value().problem);
  refs.picked(cancelled,'a'.repeat(32));
  assert(panel.value().problem);
  refs.picked(picker,'');
  assert.equal(panel.value().token,'new');
  assert.equal(calls.length,2);

  const replacement=submit();
  assert(panel.value().problem);
  replacement.reject(Error('private preview detail'));
  await replacement.done;
  assert(find(n=>n.textContent==='Cannot check the files. Choose them again.'));
  assert(!find(n=>n.textContent.includes('private preview detail')));
  assert(panel.value().problem);
  panel.clear();
  const stale=submit();
  panel.clear();
  stale.reject(Error('outdated'));
  await stale.done;
  assert(!find(n=>n.textContent==='Cannot check the files. Choose them again.'));
  assert(panel.value().problem);

  const pending=submit();
  panel.busy(true);
  assert(container.firstChild.inert);
  pending.resolve(preview('blocked'));
  await pending.done;
  assert(!find(n=>n.textContent==='blocked.txt'));
  panel.busy(false);
  const ignored=choose();
  panel.busy(true);
  refs.picked(ignored,'b'.repeat(32));
  assert.equal(calls.length,5);
  panel.busy(false);
  await load('accepted');
  approve(panel,'accepted');
  const grant=find(n=>n.type==='checkbox' && n.parent.textContent.includes('Allow agents'));
  grant.checked=false;
  grant.onchange();
  assert(panel.value().problem);
  grant.checked=true;
  grant.onchange();
  assert.equal(panel.value().token,'accepted');
  const oldSelect=find(n=>n['aria-label']?.startsWith('Select all'));
  oldSelect.checked=false;
  oldSelect.onchange();
  assert(!grant.checked && grant.disabled && panel.value().problem);
  approve(panel,'accepted');
  panel.busy(true);
  assert.equal(panel.value().token,'accepted');
  panel.clear();
  panel.busy(false);
  assert(panel.value().problem);

  await load('final');
  approve(panel,'final');
  oldSelect.checked=true;
  oldSelect.onchange();
  assert.equal(panel.value().token,'final');
  const late=choose();
  panel.clear();
  refs.picked(late,'c'.repeat(32));
  assert.equal(calls.length,7);
  assert(panel.value().problem);

  for(const invalid of ['error','A'.repeat(32),'a'.repeat(31),'a'.repeat(33),['/sample']]){
    await load('before');
    approve(panel,'before');
    const count=calls.length;
    refs.picked(choose(),invalid);
    assert.equal(calls.length,count);
    assert.equal(panel.value().problem,'Cannot open the selection. Choose the files again.');
  }
  for(const count of [0,9]){
    await load('outside',count);
    assert(panel.value().problem);
    assert(!find(n=>n.textContent==='outside.txt'));
  }
  await load('eight',8);
  assert.equal(container.all().filter(n=>n.textContent==='eight.txt').length,8);
  approve(panel,'eight');
  await load('single');
  assert(panel.value().problem);
  assert(!find(n=>n.textContent==='eight.txt'));
  approve(panel,'single');
  delete window.webkit;
  const unavailable=refs.mount(container,()=>{});
  assert(unavailable.value().problem);
  assert.equal(unavailable.addFiles,undefined);
  assert(!find(n=>n.tag==='textarea'||(n.tag==='button'&&/Choose files/.test(n.textContent))));
  console.log('Ticket validation, cancellation, replacement, source limits and recovery passed.');
}
run().catch(e=>{console.error(e); process.exitCode=1;});
