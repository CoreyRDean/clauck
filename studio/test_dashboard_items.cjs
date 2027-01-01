'use strict';
// Synthetic accepted Inbox frames only. No service, browser, timers or host state.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const window={};
vm.runInNewContext(fs.readFileSync(__dirname+'/web/dashboard-items.js','utf8'),{window,Date:undefined});
const {rows,current}=window.StudioDashboardItems;
const id='a'.repeat(32),pin='b'.repeat(64);
const summary={id,name:'Checklist',version:'1.2.3',digest:pin,status:'waiting',seq:12,
  total:5,active:0,done:2,recovery:false,baseline:false,when:200};
const wait={id,name:summary.name,node:'loop:2/check',label:'Inspect',mode:'manual',token:'c'.repeat(32),
  seq:7,arrival:123,expiresAt:null};
const failed={id,node:'loop:2/write',label:'Draft',seq:12,status:'failed',reason:'revision'};
const finished={id,ticket:'d'.repeat(64),unread:true};
function frame(run={},parts={}){
  return {runs:[{...summary,...run}],items:[{...wait}],finished:[],failures:[],queue:[],waitingCalls:[],warnings:[],...parts};
}
const none=x=>assert.equal(rows(x).length,0);
const only=x=>{const list=rows(x);assert.equal(list.length,1);return list[0];};
const item=only(frame());
assert.equal(item.kind,'waiting');
assert.equal(item.node,wait.node);
assert.equal(item.seq,12);
assert.equal(item.pin,pin);
assert.equal(current(frame(),item.key).key,item.key);
for(const input of [null,{},frame({},{stale:true}),frame({},{available:false}),frame({},{warnings:['partial']}),
  frame({},{items:[]}),frame({},{queue:[{id,state:'dispatching'}]}),frame({},{waitingCalls:[{id,seconds:300}]}),
  frame({},{runs:[summary,summary]}),frame({},{items:[wait,wait]}),frame({},{items:[{...wait,seq:13}]}),
  frame({},{items:[{...wait,mode:'unknown'}]}),frame({},{items:[{...wait,token:''}]}),
  ...['runs','items','failures','queue','finished','warnings'].map(k=>frame({},{[k]:null})),
  ...[{active:1},{recovery:true},{baseline:true},{seq:1.5},{seq:0},{active:undefined},{halt:{pending:['x']}},
    {status:'running'},{status:'halted'},{status:'rejected'},{status:'cancelled'},{digest:''}].map(x=>frame(x))]){
  none(input);
  assert.equal(current(input,item.key),null);
}
for(const data of [frame({seq:13}),frame({digest:'e'.repeat(64)}),frame({version:'1.2.4'}),
  ...[{token:'0'.repeat(32)},{node:'other'},{expiresAt:50},{mode:'program'},{seq:8}].map(x=>frame({},{items:[{...wait,...x}]}))])
  assert.equal(current(data,item.key),null);
const sibling={...wait,node:'parallel',seq:9,token:'9'.repeat(32)};
const pair=frame({},{items:[wait,sibling]});
assert.equal(current(pair,item.key),null);
assert.equal(only(pair).key,only(frame({},{items:[sibling,wait]})).key);
assert.equal(current(frame(),only(pair).key),null);
for(const mode of ['api','dynamic','program','approval','guided','adaptive'])
  assert.equal(only(frame({},{items:[{...wait,mode}]})).mode,mode);
const issue=(reason,status,step)=>frame({status},{items:[],failures:[{...failed,reason,status:step}]});
for(const args of [['failed','failed','failed'],['revision','failed','failed'],['proposal','failed','failed'],
  ['limited','limited','ready'],['evidence','waiting','ready'],['uncertain','uncertain','uncertain']]){
  const row=only(issue(...args));
  assert.equal(row.kind,'attention');assert.equal(row.reason,args[0]);assert.equal(row.stepStatus,args[2]);
  assert.equal(current(frame(),row.key),null);
}
for(const reason of ['checkpoint','blocked','unknown'])none(issue(reason,'failed','failed'));
none(frame({status:'failed'},{items:[],failures:[{...failed,seq:11}]}));
none(frame({status:'running'},{items:[],waitingCalls:[{id,waiting:true,seconds:180}]}));
none({mode:'rehearsal',status:'blocked',steps:[{id,status:'blocked'}]});
const complete=frame({status:'completed',done:5},{items:[],finished:[finished]});
const end=only(complete);
assert.equal(end.kind,'completed');
assert.doesNotMatch([end.title,end.detail,end.actionLabel].join(' '),/approved|delivered|artifact|file|output/i);
none({...complete,finished:[]});
none({...complete,finished:[{...finished,unread:false}]});
none({...complete,items:[wait]});
assert.equal(current({...complete,finished:[{...finished,ticket:'1'.repeat(64)}]},end.key),null);
const other=id.slice(0,8)+'1'.repeat(24);
const mixed=frame({},{runs:[{...complete.runs[0],id:other,digest:'2'.repeat(64)},summary],finished:[{...finished,id:other}]});
const ordered=rows(mixed);
assert.equal(ordered[0].id,id);assert.equal(ordered[1].id,other);
assert.ok(ordered[0].detail.includes(id));
assert.ok(ordered[1].detail.includes(other));
assert.equal(current(mixed,item.key).id,id);
none(frame({},{mode:'rehearsal'}));
none(frame({stale:true}));
none(frame({},{items:[wait,{...sibling,seq:wait.seq}]}));
assert.equal(only(frame({},{waitingCalls:[{id,kind:'builder'}]})).key,item.key);
assert.equal(only({...mixed,queue:[{id:other}]}).id,id);
assert.equal(only({...mixed,waitingCalls:[{id:other,checking:true}]}).id,id);
const guarded=frame();
for(const [obj,key] of [[guarded.items[0],'prompt'],[guarded.runs[0],'inputs'],[guarded.runs[0],'finalOutputs']])
  Object.defineProperty(obj,key,{enumerable:true,get(){assert.fail('Read private field '+key);}});
Object.freeze(guarded.runs[0]);Object.freeze(guarded.items[0]);Object.freeze(guarded.items);Object.freeze(guarded.runs);
assert.equal(only(Object.freeze(guarded)).key,item.key);
console.log('Dashboard suggestion checks passed');
