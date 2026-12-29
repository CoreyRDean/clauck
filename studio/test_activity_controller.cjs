'use strict';
// Exercise the Studio run and graph loaders with delayed synthetic responses.
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const elements={},timers=new Map(),requests=[],draws=[],listeners={},notices=[];
const document={
  body:{dataset:{}},
  getElementById:id=>elements[id]??={value:''},
  addEventListener:(k,f)=>listeners[k]=f,
  removeEventListener:k=>delete listeners[k]
};
const window={Activity:{render:(host,data,actions)=>draws.push({host,data,actions})}};
const env=vm.createContext({
  document,window,location:{},sessionStorage:{getItem(){}},notices,
  setTimeout(fn,ms){timers.set(fn,ms);return fn;},clearTimeout:fn=>timers.delete(fn),
  fetch:(path,opts)=>new Promise(resolve=>requests.push({path,opts,
    reply:(body,ok=true)=>resolve({ok,json:async()=>body})})),
  CycleEditor:{active:()=>false,reset(){},refresh(){},remember(){}},
  Inbox:{dirty:()=>false},GraphLibrary:{receive(){}},
  RunInspector:{start(){},focus(){return '';}}
});
const evaluate=code=>vm.runInContext(code,env);
for(const file of ['activity-controller.js','studio.js']){
  evaluate(fs.readFileSync(__dirname+'/web/'+file,'utf8').replace(/\ninit\(\);\s*$/,''));
}
evaluate(`
  notify=message=>notices.push(message);
  updateComposer=queueDraftCheck=fit=render=()=>{};
  renderChrome=()=>{$('save').disabled=saving;};
  loadGraph(empty());
  const stop=ActivityController.start($('activity'));
`);
const pin='a'.repeat(64),id='b'.repeat(32),entry={pin,operation:'save'};
const graph={name:'Same name',version:'1',nodes:[],edges:[],packages:{}};
const catalog={graphs:[graph,{...graph,version:'2'}],savedPins:[null,pin],
  graphSources:[{origin:'example',pin},{origin:'saved',pin}]};
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function take(op){
  const req=requests.shift();
  assert.equal(req?.path,'/api/'+op);
  assert.equal(req.opts.method||'GET',['read','save'].includes(op)?'POST':'GET');
  assert.ok(Object.hasOwn(req.opts.headers,'X-Studio-Session'));
  return req;
}
(async()=>{
  take('activity').reply({events:[entry]});
  await tick();
  const {refresh,open}=draws[0].actions;
  assert.equal(draws[0].host,elements.activity);
  assert.deepEqual([...timers.values()],[3000]);
  let pending=refresh();
  await refresh();
  assert.equal(requests.length,1);
  take('activity').reply({error:'sensitive text'},false);
  await pending;
  assert.deepEqual(draws.at(-1).data.events,[entry]);
  assert.doesNotMatch(draws.at(-1).data.error,/sensitive/);
  assert.deepEqual([...timers.values()],[6000]);
  for(const data of [{events:[],error:"Activity history is unavailable."},{events:[null]},{events:[entry]},{events:[entry]}]){
    pending=refresh();
    take('activity').reply(data);
    await pending;
  }
  assert.equal(draws.length,3);
  assert.deepEqual([...timers.values()],[3000]);
  document.hidden=true;
  listeners.visibilitychange();
  await refresh();
  assert.equal(requests.length+timers.size,0);
  document.hidden=false;
  listeners.visibilitychange();
  take('activity').reply({events:[]});
  await tick();
  for(const event of [{pin:'a'}, {run_id:'../read',pin},{pin:[pin]}]) assert.equal(await open(event),false);
  for(const [change,reset] of [
    ['graph.name="edited"','graph.name="Untitled graph"'],
    ['parents.push({})','parents=[]'],['inspectorDraft={}','inspectorDraft=null'],
    ['proposal={}','proposal=null'],['$("intent").value="draft"','$("intent").value=""'],
    ['saving=true','saving=false'],['$("modal").open=true','$("modal").open=false']
  ]){
    evaluate(change);
    assert.equal(await open(entry),false,change);
    assert.equal(await open({run_id:id}),false,change);
    evaluate(reset);
  }
  assert.equal(requests.length,0);
  pending=open(entry);
  take('bootstrap').reply({...catalog,savedPins:[null,null]});
  assert.equal(await pending,false);
  pending=open(entry);
  evaluate('graph.name="in flight";revision++');
  take('bootstrap').reply(catalog);
  assert.equal(await pending,false);
  assert.equal(evaluate('graph.name'),'in flight');
  evaluate('loadGraph(empty())');
  pending=open(entry);
  take('bootstrap').reply(catalog);
  assert.equal(await pending,true);
  assert.equal(evaluate('graph.version'),'2');
  assert.equal(document.body.dataset.savedDigest,pin);
  // A save can fail even if the loaded graph still compares equal to its last snapshot.
  // Navigation must not clear the native host's failed-save signal.
  pending=open(entry);
  const delayed=take('bootstrap');
  const save=evaluate('save()');
  assert.equal(await open(entry),false);
  take('save').reply({error:'Storage unavailable'},false);
  await assert.rejects(save,/Storage unavailable/);
  assert.equal(window.studioSaveFailed,true);
  delayed.reply(catalog);
  assert.equal(await pending,false);
  assert.equal(window.studioSaveFailed,true);
  assert.equal(await open({run_id:id}),false);
  const retry=evaluate('save()');
  take('save').reply({digest:pin});
  await retry;
  assert.equal(window.studioSaveFailed,false);
  // The newest click wins even if the previous library read completes last.
  const first=open(entry),second=open(entry);
  const slow=take('bootstrap'),fast=take('bootstrap');
  fast.reply(catalog);
  assert.equal(await second,true);
  const loaded=evaluate('epoch');
  slow.reply(catalog);
  assert.equal(await first,false);
  assert.equal(evaluate('epoch'),loaded);
  const result={graph,id,status:'completed',states:{}};
  pending=open({run_id:id});
  evaluate('inspectorDraft={}');
  take('read').reply(result);
  assert.equal(await pending,false);
  assert.equal(evaluate('snapshot'),null);
  evaluate('inspectorDraft=null');
  pending=open({run_id:id});
  take('read').reply({...result,id:'c'.repeat(32)});
  assert.equal(await pending,false);
  assert.equal(evaluate('snapshot'),null);
  const old=open(entry);
  pending=open({run_id:id,pin});
  take('bootstrap').reply(catalog);
  assert.equal(await old,false);
  const req=take('read');
  assert.deepEqual(JSON.parse(req.opts.body),{id,display:true});
  req.reply(result);
  assert.equal(await pending,true);
  assert.equal(evaluate('run.id'),id);
  assert.equal(evaluate('snapshot.graph.version'),'2');
  assert.equal(await open(entry),false);
  evaluate('exitRun()');
  assert.equal(evaluate('graph.version'),'2');
  const count=draws.length;
  pending=refresh();
  evaluate('stop()');
  take('activity').reply({events:[entry]});
  await pending;
  assert.equal(draws.length,count);
  assert.equal(requests.length+timers.size+Object.keys(listeners).length,0);
  console.log('Activity polling, recovery, exact navigation and stale response checks passed.');
})().catch(err=>{console.error(err);process.exitCode=1;});
