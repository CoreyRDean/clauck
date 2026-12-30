// node studio/test_run_sheet.cjs [candidate studio.js]
// Exercise the Run dialog offline. The input widgets and API are test doubles.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs'), vm=require('node:vm');
const controls=new Map(), calls=[], notices=[], opened=[];
const get=id=>controls.get(id);
const document={body:{dataset:{}},getElementById:get};
function add(id,attrs=''){
  const listeners={};
  const el={id,dataset:{},value:attrs.match(/\bvalue="([^"]*)"/)?.[1]||'',textContent:'',
    checked:/\bchecked\b/.test(attrs),hidden:/\bhidden\b/.test(attrs),
    disabled:/\bdisabled\b/.test(attrs),isConnected:true,
    classList:{add(){},toggle(){}},setAttribute(k,v){this[k]=v;},removeAttribute(k){delete this[k];},
    focus(){if(!this.hidden&&!this.disabled) document.activeElement=this;},scrollIntoView(){},
    addEventListener(type,fn){(listeners[type]??=[]).push(fn);},listeners};
  controls.set(id,el);
  return el;
}
let sheet;
function mount(_,html){
  sheet=html;
  add('modal').open=true;
  add('content');add('error');
  for(const [tag,id] of html.matchAll(/<\w+\b[^>]*?\bid="([^"]+)"[^>]*>/g)) add(id,tag);
}
async function fire(id,type){
  const el=get(id);
  assert.ok(el,'Missing '+id);
  const event={type,target:el};
  // A queued click can still reach the handler after the button is disabled.
  if(el['on'+type]) await el['on'+type](event);
  for(const fn of el.listeners[type]||[]) await fn(event);
  if((type==='input'||type==='change')&&get('runSheet'))
    for(const fn of get('runSheet').listeners[type]||[]) await fn(event);
}
function attach(inputs,refresh){
  const values=inputs.map((_,i)=>get('value'+i));
  values.forEach(el=>el.oninput=refresh);
  function busy(state){for(const el of values) el.disabled=state;}
  busy.problem=()=>{
    const i=values.findIndex(el=>el.value==='?');
    return i<0?null:{message:'Correct '+inputs[i].label,focus:()=>values[i].focus()};
  };
  busy.raw=()=>Object.fromEntries(inputs.map((n,i)=>[n.id,values[i].value]));
  busy.references=()=>undefined;
  return busy;
}
const uuid='00000000-0000-4000-8000-000000000001';
const env=vm.createContext({
  location:{},sessionStorage:{getItem(){}},document,window:{},crypto:{randomUUID:()=>uuid},
  GraphLibrary:{},Contracts:{runtime:()=>'<p>Runtime details</p>'},Sources:{controls:()=>''},Inbox:{follow(){}},
  mount,attach,opened,notices,
  send:async(op,body)=>{
    calls.push([op,JSON.parse(JSON.stringify(body))]);
    if(op==='validate') return env.validation;
    if(op==='provider') return {...env.provider};
    if(op==='status') return env.status;
    if(op==='start') return {id:'demo'};
    throw Error('Unexpected API request '+op);
  }
});
const run=code=>vm.runInContext(code,env);
run(fs.readFileSync(process.argv[2]||__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  const renderFields=inputFields;
  modal=mount; closeModal=()=>$('modal').open=false;
  notify=message=>notices.push(message);
  finishInspectorEdit=()=>true;
  openRun=async id=>opened.push(id);
  attachInputs=attach;
  inputFields=function(inputs,collections,value){
    return inputs.map((n,i)=>field('value'+i,n.label,value(n),2)).join('');
  }
`);
async function open({codex=false,credits=false,canSelect=false,inputs=[]}={}){
  for(const el of controls.values()) el.isConnected=false;
  controls.clear();calls.length=notices.length=opened.length=0;
  document.activeElement=null;
  env.validation={effects:codex?['inference']:[],digest:'synthetic',
    plan:{turns:codex?2:0,expanded:2,collections:[],calls:[],gates:[],revisions:0,retries:0}};
  env.nodes=inputs.map(n=>({...n,kind:'input',config:{}}));
  env.status={available:true,model:'synthetic',effort:'medium'};
  env.provider={credits,configured:codex&&!canSelect,canSelect};
  await run('api=send; graph=empty(); graph.nodes=nodes; providerChoice=provider; startDialog()');
  assert.ok(get('runStatus'),'Missing Run status');
  assert.ok(get('runFix'),'Missing correction action');
  for(const id of ['begin','step']) assert.equal(typeof get(id)?.onclick,'function',id);
}
async function type(id,value){
  get(id).value=value;
  await fire(id,'input');
}
async function check(id,checked=true){
  assert.ok(!get(id).disabled,id+' disabled');
  get(id).checked=checked;
  await fire(id,'change');
}
function ready(expected){
  for(const id of ['begin','step']) assert.equal(get(id).disabled,!expected,id+': '+get('runStatus').textContent);
  assert.equal(get('runFix').hidden,expected);
  assert.ok(get('runStatus').textContent);
}
async function blocked(id){
  ready(false);
  document.activeElement=null;
  await fire('runFix','click');
  assert.equal(document.activeElement?.id,id);
  await fire('begin','click');
  await fire('step','click');
  assert.ok(!calls.some(([op])=>['start','select-provider'].includes(op)),
    'Attempted to start or select a provider while blocked by '+id);
}
async function start(step,rawInputs,grants,callLimit){
  ready(true);
  await fire(step?'step':'begin','click');
  const starts=calls.filter(([op])=>op==='start');
  assert.equal(starts.length,1,notices.join(', '));
  const payload=starts[0][1];
  assert.deepEqual(payload.rawInputs,rawInputs);
  assert.deepEqual(payload.grants,grants);
  assert.equal(payload.callLimit,callLimit);
  assert.equal(payload.step,step);
  assert.equal(payload.occurrence,uuid.replaceAll('-',''));
  assert.deepEqual(payload.graph,calls[0][1].graph);
  assert.deepEqual(opened,['demo']);
}
async function checkRaces({open,get,run,fire,calls,env}){
  const starts=()=>calls.filter(([op])=>op==='start');
  async function grant(){
    get('grant0').checked=true;
    await fire('grant0','change');
  }
  // Change the graph while the account choice is pending. Neither action may start it.
  await open({codex:true,canSelect:true});
  await grant();
  const originalChoice=run('chooseProvider');
  let release, choices=0;
  const gate=new Promise(resolve=>{release=resolve;});
  env.holdChoice=()=>{choices++;return gate;};
  run('chooseProvider=holdChoice');
  const first=fire('begin','click');
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(choices,1);
  assert.ok(get('begin').disabled && get('step').disabled);
  const duplicate=fire('step','click');
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(choices,1,'A second click must not repeat provider selection');
  run('revision++');
  release();
  await Promise.all([first,duplicate]);
  env.restoreChoice=originalChoice;
  run('chooseProvider=restoreChoice');
  assert.equal(starts().length,0,'The graph changed during provider selection');

  // The saved account policy can change in another window after the user gives consent.
  await open({codex:true});
  await grant();
  env.provider={...env.provider,credits:true};
  await fire('begin','click');
  assert.ok(calls.some(([op])=>op==='provider'));
  assert.equal(starts().length,0,'A change to credit use needs a new review');

  await open({codex:true,canSelect:true});
  await grant();
  run('chooseProvider=async()=>{providerChoice={configured:true,credits:true,canSelect:false};}');
  await fire('step','click');
  run('chooseProvider=restoreChoice');
  assert.equal(starts().length,0,'Account selection must not enable unapproved credit use');

  // A failed response must not cause an automatic retry or consume the user's input.
  await open({codex:true,inputs:[{id:'title',label:'Title',out:'text'}]});
  get('value0').value='  Draft title  ';
  await fire('value0','input');
  await grant();
  let reject;
  const pending=new Promise((resolve,fail)=>{reject=fail;});
  env.failStart=(op,body)=>{
    if(op!=='start') return env.send(op,body);
    calls.push([op,body]);
    return pending;
  };
  run('api=failStart');
  const submit=fire('begin','click');
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(starts().length,1);
  assert.ok(get('begin').disabled && get('step').disabled);
  const repeat=fire('begin','click');
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(starts().length,1,'A second click must not submit another request');
  reject(Error('Synthetic start error'));
  await Promise.all([submit,repeat]);
  assert.equal(starts().length,1);
  assert.match(get('runStatus').textContent,/Synthetic start error/);
  assert.equal(get('value0').value,'  Draft title  ');
  assert.ok(!get('value0').disabled && !get('begin').disabled && !get('step').disabled);
  run('api=send');
  await fire('begin','click');
  assert.equal(starts().length,2);
  const [[,request],[,retry]]=starts();
  assert.ok(request.occurrence);
  assert.equal(retry.occurrence,request.occurrence,'A deliberate retry must reuse the same run ID');
  assert.equal(retry.rawInputs.title,'  Draft title  ');
}

async function main(){
  const labels=run(`renderFields([{label:'Items',out:'array'},{label:'Options',out:'object'}],{},()=> '')`);
  assert.match(labels,/Items · List/);
  assert.match(labels,/Options · Named fields/);
  const nested=run(`planSummary({
    expanded:2,turns:1,gates:[{node:'part/review',mode:'guided',prompt:'Read <draft>'}],
    calls:[{node:'part/review',kind:'canvas',turns:1}],retries:2
  },{nodes:[{kind:'cycle',id:'part',label:'Copy',config:{pin:'key'}}],
    packages:{key:{nodes:[{id:'review',kind:'human',label:'Check'}]}}},'Recorded graph · <key>')`);
  assert.match(nested,/2 steps · 1 human decision · 1 model turn/);
  assert.match(nested,/Review model calls[\s\S]*Human decisions[\s\S]*Read &lt;draft&gt;/);
  assert.match(nested,/The agent prepares the form. You decide./);
  const disclosure=nested.match(/<details class="runDetails">([\s\S]*?)<\/details>/)[1];
  assert.match(disclosure,/Recorded graph · &lt;key&gt;/);
  assert.match(disclosure,/Returns the Cycle output/);
  assert.doesNotMatch(disclosure,/<details|<key>|<draft>/);
  await open({inputs:[{id:'data',label:'Rows',out:'array'},{id:'name',label:'Title',out:'text'}]});
  const details=sheet.match(/<details class="runDetails">([\s\S]*?)<\/details>/)?.[1];
  assert.ok(details,'One closed disclosure for technical details');
  assert.match(details,/Current graph.*synthetic/);
  assert.match(details,/Studio does not retry/);
  assert.doesNotMatch(details,/<details|<input|<button/);
  assert.doesNotMatch(sheet,/Permissions for this run|0 human decisions|0 model turns/);
  assert.match(sheet,/No Codex requests/);
  assert.match(sheet,/2 steps/);
  assert.equal(get('grant0'),undefined);
  assert.equal(get('callLimit'),undefined);
  await type('value0','?');
  await type('value1','?');
  await blocked('value0');
  const data='[1, 2.00, "a"]';
  await type('value0',data);
  await blocked('value1');
  await type('value1','  Exact text  ');
  await start(false,{data,name:'  Exact text  '},[]);
  assert.deepEqual(calls.map(([op])=>op),['validate','start']);

  await open({codex:true,canSelect:true});
  assert.equal(get('grant0').checked,false);
  assert.equal(get('grantCredits'),undefined);
  assert.equal(get('callLimit').value,'2');
  await type('callLimit','-1');
  await blocked('callLimit');
  await type('callLimit','2.5');
  await blocked('callLimit');
  await type('callLimit','100001');
  await blocked('callLimit');
  await type('callLimit','0');
  await blocked('grant0');
  await check('grant0');
  await start(true,{},['inference'],0);
  assert.deepEqual(calls.map(([op])=>op),['validate','provider','start']);

  await open({codex:true,credits:true});
  const visible=sheet.replace(/<details[\s\S]*?<\/details>/g,'');
  for(const id of ['grant0','grantCredits','callLimit','runHold','eligibility','preflight','runStatus','runFix','begin','step'])
    assert.ok(visible.includes('id="'+id+'"'),id+' must remain outside disclosures');
  assert.match(visible,/2 model turns/);
  assert.match(visible,/Runtime details/);
  assert.match(visible,/Codex may receive/);
  assert.match(visible,/Allow Codex credit use/);
  assert.match(visible,/Retries, revisions and failed attempts count/);
  assert.equal(get('grantCredits').checked,false);
  await check('grant0');
  await blocked('grantCredits');
  await check('grantCredits');
  await check('grant0',false);
  await blocked('grant0');
  await check('grant0');
  await type('callLimit','100000');
  await start(false,{},['inference','usageCredits'],100000);

  await open({codex:true});
  await check('grant0');
  env.status={available:false,reason:'allowance'};
  await fire('preflight','click');
  await blocked('preflight');
  env.status={available:true,model:'synthetic',effort:'medium'};
  await fire('preflight','click');
  await start(false,{},['inference'],2);
  await checkRaces({open,get,run,fire,calls,env});
  console.log('Run sheet blockers, focus, grants, recovery and payload checks passed');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
