'use strict';
// Exercise the real controls with a delayed read, a stale review and a lost reply.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const nodes=new Map(),events={},writes=[];
let next,reply,focused;
const $=id=>{
  if(!nodes.has(id)) nodes.set(id,{
    dataset:{},open:false,
    focus(){focused=id;},
    setAttribute(key,text){this[key]=text;},
    showModal(){this.open=true;},
    close(){this.open=false; this.onclose();}
  });
  return nodes.get(id);
};
const first={scheduler:true,mcp:true,worker:true,connected:false,revision:'one',
  counts:{automatic:0,paused:0,total:0,busy:0,models:0,credits:0}};
const context=vm.createContext({
  $,locked:false,parents:[],snapshot:null,repair:null,CycleEditor:{active:()=>false},
  document:{addEventListener(type,fn){events[type]=fn;}},
  setTimeout(fn){events.poll=fn;},clearTimeout(){},
  requestStudio:async op=>{assert.equal(op,'services');return next;},
  api:async(op,body)=>{writes.push({op,...body});return reply();}
});
vm.runInContext(fs.readFileSync(__dirname+'/web/services.js','utf8'),context);
const {readings,detail}=vm.runInContext('LocalServices',context);
const current={...first,counts:{total:2,automatic:1,paused:1,busy:0,models:1,credits:1}};
assert.equal(readings(null).scheduler,'Unknown');
assert.equal(readings(first).scheduler,'Idle');
assert.match(detail(first).scheduler,/No schedules/);
assert.equal(readings({...first,worker:false}).scheduler,'Stopped');
assert.equal(readings({...first,counts:null}).scheduler,'Unknown');
assert.equal(readings({...first,counts:{total:1,paused:1}}).scheduler,'Paused');
assert.equal(readings(current).scheduler,'On');
assert.match(detail(current).scheduler,/Codex/);
assert.match(detail(current).scheduler,/credits/);
assert.equal(readings({...current,counts:{...current.counts,busy:1}}).scheduler,'Busy');
assert.equal(readings(first).mcp,'Idle');
assert.equal(readings({...first,connected:true}).mcp,'Live');
assert.equal(readings({...first,connected:null}).mcp,'Unknown');
assert.equal(readings({...first,connected:true,mcp:false}).mcp,'Off');
const settle=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
  next=first;
  events.DOMContentLoaded();
  await settle();
  $('services').onclick();
  await settle();
  assert.match($('services')['aria-label'],/Scheduler Idle · MCP Idle/);
  next={...first,connected:true};
  await events.poll();
  assert.equal($('mcpState').textContent,'Live');
  let resolveRead,resolveWrite;
  next=new Promise(resolve=>{resolveRead=resolve;});
  const delayed=events.poll();
  reply=()=>new Promise(resolve=>{resolveWrite=resolve;});
  const save=$('schedulerSwitch').onclick();
  await $('schedulerSwitch').onclick();
  assert.equal(writes.length,1);
  assert.deepEqual(writes[0],{op:'set-service',service:'scheduler',enabled:false,expected:'one',confirmed:true});
  resolveWrite({...current,revision:'two',scheduler:false});
  await save;
  resolveRead(first);
  await delayed;
  assert.equal($('schedulerState').textContent,'Off');
  assert.match($('schedulerDetail').textContent,/skips missed triggers/);
  assert.match($('schedulerDetail').textContent,/Paused schedules stay paused/);
  assert.equal(focused,'schedulerSwitch');
  next={...current,revision:'three',scheduler:false};
  await events.poll();
  await $('schedulerSwitch').onclick();
  assert.equal(writes.length,1);
  assert.match($('serviceNote').textContent,/changed/);
  await $('refreshServices').onclick();
  reply=()=>{throw Error('lost reply');};
  await $('schedulerSwitch').onclick();
  assert.equal(writes[1].enabled,true);
  assert.equal(writes[1].expected,'three');
  assert.equal($('schedulerState').textContent,'Unknown');
  assert.equal($('schedulerSwitch').disabled,true);
  assert.equal(focused,'refreshServices');
  await $('refreshServices').onclick();
  assert.equal($('schedulerState').textContent,'Off');
  assert.equal(writes.length,2);
  $('servicesDone').onclick();
  assert.equal(focused,'services');
  console.log('Service readings, revocation, stale reviews, focus and lost replies passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
