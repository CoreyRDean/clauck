'use strict';
// Actual Inbox and generated plan handlers against synthetic journals and a DOM double.
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const ids={},calls=[],messages=[];
const add=id=>ids[id]={id,value:'',focus(){},setAttribute(){},classList:{toggle(){},add(){}}};
for(const id of ['modal','mode','intent','inbox','inboxCount','heading','content']) add(id);
let html='',invalid=false,lost=false,older=false;
const mount=(title,body)=>{
  for(const id in ids) if(id.startsWith('generated')||id==='freshFolders'||id==='dynamicReview') delete ids[id];
  ids.modal.open=true;html=body;
  for(const [,id] of html.matchAll(/ id="([^"]+)"/g)) add(id);
  if(ids.generatedConfirm) ids.generatedConfirm.hidden=true;
};
const pin='1'.repeat(64),candidate='2'.repeat(64),inputDigest='3'.repeat(64);
const config={generator:'folders',goal:'PRD <img>',guidance:'',maxSteps:34,maxIterations:0,
  allowScripts:false,allowHalt:false,allowInference:false};
const step={kind:'dynamic',id:'gen',label:'Propose',out:'array',config};
const src={id:'source',label:'PRD',kind:'input',out:'text',config:{}};
const child={name:'Folder <img>',version:'1.0.0',nodes:[src,{kind:'script',id:'folder1',label:'Brief',out:'object',
  config:{op:'program',arg:JSON.stringify({steps:[
    {op:'literal',type:'text',let:'path',args:['demo/brief']},
    {op:'literal',type:'text',let:'description',args:['<script>']} ]})}},
  {kind:'script',id:'plan',label:'Plan',out:'array',config:{}}],edges:[],packages:{}};
const plan={graph:child,steps:3,iterations:0,turns:0,versions:{value:4},pin,candidate,inputDigest,
  approved:false,effects:[],input:'source',result:'plan'};
const journal={id:'run',frame:'v1',digest:'4'.repeat(64),status:'waiting',grants:[],inputs:{source:'PRD'},
  graph:{name:'Original',nodes:[src,step],edges:[],packages:{}},events:[{seq:7}],dynamic:{gen:plan},
  states:{gen:{status:'waiting',token:'key',versions:{value:4},candidate},source:{status:'completed',version:4,output:'PRD'}},
  trace:{gen:{kind:'dynamic',ports:[{port:'value',source:'source'}]}}};
const ticket={id:'run',node:'gen',token:'key',mode:'dynamic',name:'Source',label:'Plan',prompt:'Check'};
let data;
const ctx=vm.createContext({window:{},sessionStorage:{getItem(){}},location:{},mount,clearTimeout,
  document:{getElementById:id=>ids[id]},notices:messages,ticket,RunInspector:{manual(){},start(){},receive(){}},
  send:async(op,body)=>{
    calls.push([op,JSON.parse(JSON.stringify(body))]);
    if(older&&op==='validate') throw Object.assign(Error('Check field'),{fieldProblem:{node:'read'}});
    if(op==='validate'||op==='pin') return {digest:invalid?'bad':body.graph.name==='Planner'?'7'.repeat(64):pin,effects:[]};
    if(op==='action'){if(lost)throw Error('Offline');return {};}
    if(op==='inbox') return {items:[ticket],runs:[],warnings:[]};
    if(op==='read') return {...data,replayInputs:{source:'PRD'}};
    throw Error('Unexpected operation '+op);
  }});
const js=code=>vm.runInContext(code,ctx);
for(const f of ['dynamic-review','inbox','studio'])
  js(fs.readFileSync(__dirname+'/web/'+f+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
js(`
  api=send;modal=mount;closeModal=()=>$('modal').open=false;notify=m=>notices.push(m);
  refreshRun=async()=>{};schedule=()=>{};openRun=async(id,fn)=>fn(run);
  loadGraph=(g,readOnly)=>{graph=copy(g);past=[];locked=!!readOnly;};
  render=focusSelection=()=>{};
  showRunSheet=(g,prior,through,fromCopy)=>window.sheet={g,prior,through,fromCopy};
`);
function reset(){
  calls.length=messages.length=0;invalid=lost=older=false;ids.modal.open=false;
  data=structuredClone(journal);ctx.data=data;
  js("run=data;graph=empty();saved=JSON.stringify(graph);parents=[];locked=false;snapshot=null;runNode='gen';");
}
const actions=()=>calls.filter(([op])=>op==='action');
const click=id=>ids[id].onclick();
const show=()=>js("DynamicReview.open({id:run.id,node:'gen',token:run.states.gen.token})");
(async()=>{
  reset();
  await js('Inbox.show()');
  assert.match(html,/Review generated plan/);
  await click('ticket0');
  assert.match(html,/demo\/brief/);
  assert.match(html,/creates no folders/);
  assert.match(html,/version 4/);
  assert.ok(html.includes(inputDigest)&&html.includes(pin)&&html.includes(candidate));
  assert.doesNotMatch(html,/<img>|<script>/);
  assert.deepEqual(actions(),[]);
  await click('generatedAccept');
  assert.deepEqual(actions(),[]);
  await click('generatedBack');
  await click('generatedLater');
  assert.deepEqual(actions(),[]);
  for(const status of ['paused','limited']){
    reset();data.status=status;await show();
    await click('generatedAccept');assert.match(ids.generatedQuestion.textContent,/Nothing starts now/);
    await click('generatedBack');await click('generatedDecline');await click('generatedSubmit');
    assert.equal(actions().length,1);assert.equal(actions()[0][1].command,'dynamic-reject');
  }
  for(const [button,command] of [['generatedAccept','dynamic-approve'],['generatedDecline','dynamic-reject']]){
    reset();await show();await click(button);
    await Promise.all([click('generatedSubmit'),click('generatedSubmit')]);
    assert.deepEqual(actions(),[['action',{id:'run',node:'gen',token:'key',candidate,expected:7,command}]]);
  }
  reset();await show();await click('generatedAccept');
  data.events.push({seq:8});await click('generatedSubmit');assert.deepEqual(actions(),[]);
  reset();invalid=true;await show();
  assert.ok(ids.generatedAccept.disabled&&ids.generatedCopy.disabled);
  await click('generatedAccept');await click('generatedSubmit');assert.deepEqual(actions(),[]);
  reset();older=invalid=true;await show();
  assert.ok(ids.generatedAccept.disabled&&ids.generatedCopy.disabled);
  reset();older=true;await show();
  assert.ok(ids.generatedAccept.disabled&&!ids.generatedCopy.disabled);
  assert.match(ids.generatedNotice.textContent,/editable copy/);
  await click('generatedAccept');await click('generatedSubmit');assert.deepEqual(actions(),[]);
  await click('generatedDecline');await click('generatedSubmit');
  assert.equal(actions()[0][1].command,'dynamic-reject');
  reset();data.states.gen.versions.value=5;await show();
  assert.equal(ids.generatedAccept,undefined);
  reset();lost=true;await show();await click('generatedDecline');await click('generatedSubmit');await click('generatedSubmit');
  assert.equal(actions().length,1);assert.match(ids.generatedNotice.textContent,/not confirmed/);
  reset();data.graph.nodes[1].config.generator='agent';data.dynamic.gen.effects=['scripts','inference','halt'];
  data.dynamic.gen.turns=3;data.grants=['inference','haltParent'];data.callBudget={used:2,maximum:4};
  await show();assert.match(html,/3 planned model turns/);assert.match(html,/2 of 4/);
  assert.match(html,/stop the entire parent/);assert.match(html,/separate decision/);
  assert.equal(ids.generatedAccept.disabled,true,'unapproved effects must block execution');
  reset();data.dynamic.gen.approved=true;data.status=data.states.gen.status='completed';
  delete data.states.gen.token;data.states.gen.output=['result'];await show();
  assert.match(html,/Recorded result/);assert.equal(ids.generatedAccept,undefined);
  js("graph.name='Pending edit'");await click('generatedCopy');
  assert.equal(js('graph.name'),'Pending edit');
  assert.match(messages.at(-1),/protected/);
  js("saved=JSON.stringify(graph)");await click('generatedCopy');
  assert.equal(js('graph.name'),'Folder <img> copy');assert.equal(data.dynamic.gen.graph.name,'Folder <img>');
  assert.deepEqual(actions(),[]);
  function completed(){
    reset();data.dynamic.gen.approved=true;data.status=data.states.gen.status='completed';
    delete data.states.gen.token;
    data.trace.gen.planner={node:'gen',sourcePin:pin,pin:'7'.repeat(64),
      graph:{name:'Planner',version:'1.0.0',nodes:[src,step],edges:[],packages:{}}};
  }
  completed();data.trace.gen.planner.sourcePin='8'.repeat(64);await show();
  assert.equal(ids.freshFolders,undefined);
  completed();data.trace.gen.planner.pin='9'.repeat(64);await show();
  assert.ok(ids.freshFolders.disabled);
  completed();await show();
  assert.match(html,/Use with a new brief/);assert.match(html,/keeps these exact paths/);
  assert.ok(!ids.freshFolders.disabled);
  data.events.push({seq:8});await click('freshFolders');assert.notEqual(js('graph.name'),'Planner copy');
  completed();await show();js("graph.name='Pending edit'");await click('freshFolders');
  assert.equal(js('graph.name'),'Pending edit');
  js("saved=JSON.stringify(graph)");await click('freshFolders');
  assert.equal(js('graph.name'),'Planner copy');
  assert.ok(!js('JSON.stringify(graph)').includes('demo/brief'));
  assert.equal(await js('DynamicReview.startCopy()'),false);
  assert.deepEqual(actions(),[]);
  reset();data.dynamic.gen.approved=true;
  js("snapshot={};seekRun('gen/folder1')");
  assert.equal(js('current().kind'),'script');assert.equal(js('qualified(selection)'),'gen/folder1');
  reset();data.status=data.states.gen.status='failed';delete data.states.gen.token;
  data.states.gen.rejectedPlan={graph:child};delete data.dynamic.gen;
  await show();assert.match(html,/Rejected proposal/);assert.equal(ids.generatedAccept,undefined);
  await click('generatedOriginal');assert.equal(js('graph.name'),'Original copy');
  assert.deepEqual(actions(),[]);assert.equal(ctx.window.sheet,undefined);
  await js('DynamicReview.startCopy()');assert.equal(ctx.window.sheet.prior.replayInputs.source,'PRD');
  assert.equal(ctx.window.sheet.fromCopy,true);assert.deepEqual(actions(),[]);
  console.log('Dynamic plan review, approvals, stale and lost replies, child navigation, copy and recovery passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
