'use strict';
// In-memory Builder only. No browser, service, provider or account.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const fields={},events=[],notices=[];
const text='🦊'.repeat(6000)+'\n  Original request  ';
function control(id){
  fields[id]={value:'',checked:false,hidden:false,style:{},classList:{toggle(){}},
    setAttribute(k,v){this[k]=v;},removeAttribute(k){delete this[k];},focus(){}};
}
for(const id of 'modal intent send mode thread draftLine draftInfo locateIssue sendStatus'.split(' '))control(id);
fields.mode.value='codex';
const context=vm.createContext({window:{},location:{},sessionStorage:{getItem(){}},
  document:{getElementById:id=>fields[id]},setTimeout:()=>0,clearTimeout(){},
  CycleEditor:{refresh(){}},event:{preventDefault(){}},notices,
  dialog(title,body){
    fields.modal.open=true;
    for(const [,id] of body.matchAll(/ id="([^"]+)"/g)) control(id);
  },
  close(){fields.modal.open=false;},
  async call(op,data){
    events.push({op,data});
    if(op==='build-check') return {files:0};
    if(op==='build-preview') return {bytes:30987,packages:0,retained:[],ticket:'t',material:'m',
                                    prompt:'Exact prompt '+data.intent,schema:{}};
    if(op==='build') throw Error('Synthetic failure');
    throw Error('Unexpected request');
  }
});
const run=code=>vm.runInContext(code,context);
run(fs.readFileSync(__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,''));
run('api=call;modal=dialog;closeModal=close;notify=x=>notices.push(x);thread=render=fit=()=>{};');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const choose=()=>{fields.acceptLongRequest.checked=true;fields.acceptLongRequest.onchange();};
function type(value){
  fields.intent.value=value;
  run("builderInput({target:$('intent')})");
}
(async()=>{
  assert.equal(run("longRequestCount('🦊'.repeat(6000))"),0);
  type(text);
  await run("checkDraft(builderRequest($('intent').value,'codex'),draftSerial)");
  assert.match(fields.draftInfo.textContent,/longer request/);
  assert.equal(fields.intent['aria-invalid'],undefined);
  await run('build(event)');
  await tick();
  assert.deepEqual(events.map(r=>r.op),['build-check','build-preview']);
  assert.equal(fields.reviewedIntent.textContent,text);
  assert.equal(fields.outbound.textContent,'Exact prompt '+text);
  assert.equal(fields.confirmSend.disabled,true);
  await fields.confirmSend.onclick();
  assert.equal(events.length,2);
  await fields.dontSend.onclick();
  assert.equal(fields.intent.value,text);
  await run('build(event)');
  await tick();
  choose();
  assert.equal(fields.confirmSend.disabled,false);
  fields.shareConfig.checked=true;
  await fields.shareConfig.onchange();
  assert.equal(fields.acceptLongRequest.checked,false);
  assert.equal(fields.confirmSend.disabled,true);
  choose();
  await fields.confirmSend.onclick();
  await tick();
  const calls=events.filter(e=>e.op==='build');
  assert.equal(calls.length,1);
  assert.equal(calls[0].data.intent,text);
  assert.equal(calls[0].data.longRequest,true);
  assert.equal(calls[0].data.material,'m');
  assert.equal(fields.intent.value,text,'A failed turn restores the original text');
  type('Answer');
  await run("build(event,false,{request:'x'.repeat(6001),category:'definition'})");
  await tick();
  assert.equal(events.at(-1).data.repair,'definition');
  assert.equal(fields.confirmSend.disabled,true);
  await fields.dontSend.onclick();
  run("messages=[['Question','Which one?','x'.repeat(5999)]]");
  await run('build(event)');
  await tick();
  assert.equal(fields.confirmSend.disabled,true);
  assert.ok(fields.reviewedIntent.textContent.endsWith('Which one?\nAnswer'));
  await fields.dontSend.onclick();
  run('messages=[]');
  fields.mode.value='local';
  type(text);
  await run('build(event)');
  assert.equal(fields.reviewedIntent.textContent,text);
  assert.equal(events.filter(e=>e.op==='build').length,1);
  await fields.continueLocal.onclick();
  await tick();
  assert.equal(events.at(-1).data.mode,'local');
  assert.equal(events.at(-1).data.longRequest,true);
  assert.equal(fields.intent.value,text);
  assert.deepEqual(notices,[]);
  console.log('Long request checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
