'use strict';
// Exercise schedule markup and handlers in memory. No browser, timers or scheduler.
const assert=require('node:assert/strict');
const fs=require('node:fs'), vm=require('node:vm');
const source=fs.readFileSync((process.argv[2]||__dirname+'/web')+'/studio.js','utf8');
const script=fs.readFileSync(__dirname+'/web/schedules.js','utf8');
const fields=source.slice(source.indexOf('const exactAttributes='),source.indexOf('const showData ='));
const controls=new Map(),opened=[],calls=[];
let markup,focused;
function $(id){
  if(!controls.has(id)) controls.set(id,{
    insertAdjacentHTML(where,html){markup+=html;},
    isConnected:true, value:'', hidden:false, closest:()=>null,
    focus(){focused=id;}, setAttribute(k,v){this[k]=v;}, removeAttribute(k){delete this[k];},
    querySelectorAll(selector){
      return selector.includes('aria-errormessage')?[...controls.values()].filter(c=>c['aria-errormessage']):[];
    }
  });
  return controls.get(id);
}
const row={id:'AM',name:'Card',version:1,pin:'sample',revision:1,grants:[],rule:{type:'manual'},
  status:'failed',running:true,occurrence:'current',events:[{event:'skipped',reason:'busy',time:120,revision:1}]};
const graph={name:'Card',version:1,nodes:[{kind:'input',out:'number',label:'Amount',id:'amount'}]};
const context=vm.createContext({
  $,graph,window:{},clearTimeout,copy:structuredClone,esc:String,unique:x=>x,
  same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),showData:JSON.stringify,
  button:(id,text)=>`<button id="${id}">${text}</button>`,
  modal(title,html){
    for(const c of controls.values()) c.isConnected=false;
    controls.clear();
    markup=html;
    $('sc-kind').value='manual';
  },
  openRun:async(id,mayOpen)=>{if(mayOpen()) opened.push(id);}, closeModal(){},
  async api(op){
    calls.push(op);
    if(op==='schedule-list') return {schedules:[row]};
    if(op==='validate') return {effects:[],digest:'sample',plan:{expanded:1,gates:[]}};
    throw Error('Unexpected operation '+op);
  }
});
(async()=>{
  await vm.runInContext(fields+'\n'+script+'\nshowSchedules()',context);
  assert.match(markup,/Run failed/);
  assert.doesNotMatch(markup,/In progress|Run on request/);
  await $('sc-row0').onclick();
  assert.match(markup,/Inspect status to make Amend/);
  assert.match(markup,/Trigger skipped · Previous run unresolved/);
  assert.doesNotMatch(markup,/id="sc-(?:amend|fire)"/);
  await $('sc-current').onclick();
  assert.deepEqual(opened,['current']);
  row.status='uncertain';
  await $('sc-refresh').onclick();
  assert.match(markup,/possible usage before you retry/);
  row.status='ready';
  row.paused=true;
  row.events.push({event:'paused',reason:'provider_hold',occurrence:'current',time:135,revision:1});
  await $('sc-refresh').onclick();
  assert.match(markup,/The blocked start used no model attempt/);
  assert.match(markup,/Resume only enables future triggers/);
  assert.match(markup,/Open current run/);
  row.running=false;
  row.status='cancelled';
  row.paused=true;
  row.events.push({event:'paused',reason:'provider_hold',time:140,revision:1});
  await $('sc-refresh').onclick();
  assert.match(markup,/Choose Resume to allow future triggers/);
  assert.doesNotMatch(markup,/id="sc-fire"/);
  row.paused=false;
  await $('sc-refresh').onclick();
  assert.doesNotMatch(markup,/Choose Resume to allow future triggers/);
  assert.match(markup,/id="sc-amend"/);
  assert.match(markup,/id="sc-fire"/);
  assert.doesNotMatch(markup,/Open current run/);
  await $('sc-back').onclick();
  await $('sc-new').onclick();
  for(const id of ['id','zone','cron','path','glob','process','in0']){
    const tag=markup.match(new RegExp('<(?:input|textarea) id="sc-'+id+'"[^>]*>'))?.[0];
    assert.ok(tag,id);
    for(const attr of ['autocorrect="off"','autocapitalize="off"','spellcheck="false"','autocomplete="off"'])
      assert.ok(tag.includes(attr),tag);
  }
  for(const bad of ['AM','bad id','a'.repeat(65)]){
    $('sc-id').value=bad;
    await $('sc-review').onclick();
    assert.equal(focused,'sc-id');
    assert.equal($('sc-id')['aria-errormessage'],'error');
  }
  $('sc-id').value='am';
  $('sc-in0').value='true';
  await $('sc-review').onclick();
  assert.equal(focused,'sc-in0');
  assert.equal($('sc-id')['aria-invalid'],undefined);
  $('sc-in0').value='1.00';
  await $('sc-review').onclick();
  assert.equal($('sc-in0')['aria-invalid'],undefined);
  assert.match($('sc-reviewView').innerHTML,/am · Revision 1/);
  assert.match($('sc-reviewView').innerHTML,/1\.00/);
  assert.deepEqual(calls,['schedule-list','schedule-list','schedule-list','schedule-list','schedule-list','validate']);
  // Resolve a previous save while a different dialog owns the alert.
  for(const fails of [false,true]){
    const notices=[];
    let settle;
    const pending=new Promise((resolve,reject)=>{
      settle=()=>fails?reject(Error('Could not save')):resolve({});
    });
    context.api=op=>{
      assert.equal(op,'schedule-enroll');
      return pending;
    };
    context.notify=message=>notices.push(message);
    const saving=$('sc-confirm').onclick();
    const prior=$('scheduleWorkspace');
    prior.isConnected=false;
    const dialog=new EventTarget();
    dialog.open=true;
    controls.set('modal',dialog);
    $('error').textContent='Different form error';
    settle();
    await saving;
    assert.equal($('error').textContent,'Different form error');
    assert.deepEqual(notices,[]);
    dialog.open=false;
    dialog.dispatchEvent(new Event('close'));
    dialog.dispatchEvent(new Event('close'));
    assert.equal(notices.length,1);
    assert.match(notices[0],fails?/Could not save/:/completed/);
    prior.isConnected=true;
  }
  // Load the shared numeric helpers and review a synthetic schedule without saving it.
  vm.runInContext(source.slice(source.indexOf('function attemptCount('),source.indexOf('function commands(')),context);
  context.providerChoice={credits:false};
  context.api=async op=>{
    if(op==='schedule-list') return {schedules:[]};
    if(op==='validate') return {effects:['inference'],digest:'sample',plan:{expanded:2,gates:[],turns:2}};
    throw Error('Unexpected operation '+op);
  };
  await vm.runInContext('showSchedules()',context);
  await $('sc-new').onclick();
  $('sc-id').value='large';
  $('sc-in0').value='1';
  $('sc-limit').value='9007199254740992';
  await $('sc-review').onclick();
  assert.equal(focused,'sc-limit');
  assert.match($('error').textContent,/9007199254740991/);
  $('sc-limit').value='9007199254740991';
  await $('sc-review').onclick();
  assert.match($('sc-reviewView').innerHTML,/Each scheduled run.*downstream.*every trigger.*credits.*largest safe integer/);
  await $('sc-back').onclick();
  // Declaring no tools is still an explicit Agent access policy.
  vm.runInContext(fs.readFileSync(__dirname+'/web/agent-resources.js','utf8'),context);
  const author={id:'seed',kind:'agent',label:'Draft',config:{
    prompt:'Write a title',startOnRun:true,access:{tools:[],instructions:[]}}};
  const sample={id:'example',kind:'api',label:'Example',config:{mock:true,startOnRun:true}};
  const ops=[];
  context.providerChoice.credits=true;
  context.api=async op=>{
    ops.push(op);
    if(op==='schedule-list') return {schedules:[row]};
    if(op==='validate') return {effects:graph.nodes.includes(author)?['inference']:[],
      digest:'sample',plan:{expanded:1,gates:[],turns:1}};
    throw Error('Unexpected operation '+op);
  };
  graph.nodes=[sample,author];
  await vm.runInContext('showSchedules()',context);
  await $('sc-new').onclick();
  assert.match($('error').textContent,/Draft.*manual run.*Run/);
  assert.equal(focused,'error');
  assert.doesNotMatch(markup,/id="sc-(?:editor|limit|review|grant0|confirm)"/);
  await $('sc-row0').onclick();
  await $('sc-amend').onclick();
  assert.match($('error').textContent,/Draft.*manual run/);
  assert.doesNotMatch(markup,/id="sc-(?:editor|limit|review|grant0|confirm)"/);
  await $('sc-back').onclick();
  graph.packages={inner:{nodes:[{kind:'agent',config:{access:{tools:[],instructions:[]}}}]}};
  graph.nodes=[{kind:'cycle',config:{pin:'inner'}}];
  await $('sc-new').onclick();
  assert.match($('error').textContent,/Agent access.*manual run/);
  assert.doesNotMatch(markup,/id="sc-editor"/);
  graph.nodes=[sample];
  await $('sc-new').onclick();
  $('sc-id').value='local';
  await $('sc-review').onclick();
  assert.match($('sc-reviewView').innerHTML,/No inputs required.*Local steps only.*Enable schedule/s);
  assert.doesNotMatch($('sc-reviewView').innerHTML,/sc-grant/);
  assert.deepEqual(ops,['schedule-list','validate','validate','validate','validate']);
  // Review and Cancel never dispatch. Only eligible schedules inform the warning.
  const tickCalls=[];
  const paid=['inference','usageCredits'];
  for(const grants of [[],['inference'],paid]){
    const active={...row,id:'enabled',checkpoint:'v1',rule:{type:'cron',cron:'0 9 * * *'},grants,callLimit:2};
    const schedules=[active,{...active,id:'paused',paused:true,grants:paid},
      {...active,id:'retired',retired:true,grants:paid},{...row,id:'manual',grants:paid}];
    context.api=async(op,body)=>{
      if(op==='schedule-list') return {schedules};
      tickCalls.push([op,body]);
      return {schedules,admitted:[]};
    };
    await vm.runInContext('showSchedules()',context);
    assert.match(markup,/id="sc-tick">Review schedules</);
    await $('sc-tick').onclick();
    assert.match(markup,/id="sc-confirm">Check and start due runs</);
    assert.match(markup,/check every schedule listed below and may start due runs/);
    assert.equal(markup.includes('send data to Codex'),grants.includes('inference'));
    assert.equal(markup.includes('use credits'),grants.includes('usageCredits'));
    assert.doesNotMatch(markup,/Check all triggers|<strong>(paused|retired|manual)<\/strong>/);
    await $('sc-back').onclick();
    assert.equal(tickCalls.length,0);
  }
  await $('sc-tick').onclick();
  await $('sc-confirm').onclick();
  assert.deepEqual(JSON.parse(JSON.stringify(tickCalls)),[['schedule-tick',{expected:{enabled:'v1'},confirmed:true}]]);
  console.log('Schedule recovery, exact fields, review, late notice and trigger confirmation checks passed.');
})();
