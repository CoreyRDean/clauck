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
run(fs.readFileSync(__dirname+'/web/halt.js','utf8'));
run(fs.readFileSync(process.argv[2]||__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  const renderFields=inputFields;
  modal=mount; closeModal=()=>$('modal').open=false;
  notify=message=>notices.push(message);
  finishInspectorEdit=()=>true;
  updateComposer=()=>{};
  openRun=async id=>opened.push(id);
  attachInputs=attach;
  inputFields=function(inputs,collections,value){
    return inputs.map((n,i)=>field('value'+i,n.label,value(n),2)).join('');
  }
`);
async function open({halt=false,codex=false,credits=false,canSelect=false,inputs=[],steps=[],hold=''}={}){
  for(const el of controls.values()) el.isConnected=false;
  controls.clear();calls.length=notices.length=opened.length=0;
  document.activeElement=null;
  env.validation={effects:codex?['inference']:[],digest:'synthetic',
    plan:{turns:codex?2:0,expanded:2,collections:[],calls:[],gates:[],revisions:0,retries:0}};
  if(halt){
    env.validation.effects.unshift('haltParent');
    env.validation.plan.halts=[{node:'loop:1/stop',mode:'soft',reason:'<script>test'}];
  }
  env.nodes=inputs.map(n=>({...n,kind:'input',config:{}})).concat(steps);
  env.status={available:true,model:'synthetic',effort:'medium'};
  env.provider={credits,configured:codex&&!canSelect,canSelect,hold};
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

async function savedReviewLimit(){
  const held={id:'fixture',digest:'draft',frame:'held',status:'limited',grants:['inference'],
    callHold:{node:'judge',token:'original'},callBudget:{maximum:4,used:4},
    states:{judge:{status:'ready'},extra:{status:'ready'}},
    trace:{judge:{kind:'review',criteria:2,label:'Policy',returnTo:'draft'},extra:{kind:'review',criteria:1}},
    events:[{seq:12,event:'amend',node:'draft'},{seq:13,event:'limited',node:'judge',maximum:4}]};
  function show(changes={},immediate){
    controls.clear();notices.length=0;
    env.held={...held,...changes};
    env.immediate=immediate;
    run("run=held;actionDialog('extend',false,immediate)");
    return get('extraAttempts')?.value;
  }
  calls.length=0;
  assert.equal(show({},3),'3','Fresh edit can supply the exact count');
  await fire('keepLimited','click');
  assert.equal(get('modal').open,false);
  assert.equal(show({savedReviewChecks:3}),'3','Reopening must include both direct reviews');
  assert.match(sheet,/3 checks across the affected reviews/);
  assert.match(sheet,/shared across the run.*does not enable credits/);
  assert.match(get('newTotal').textContent,/4 → 7/);
  await type('extraAttempts','2');
  assert.match(get('newTotal').textContent,/affected reviews need more/);
  await fire('keepLimited','click');
  assert.equal(show({savedReviewChecks:3,grants:['inference','usageCredits']}),'2');
  assert.match(sheet,/existing credit permission/);
  assert.equal(show({savedReviewChecks:3},9),'3','Current display count takes precedence');
  assert.equal(show({savedReviewChecks:3,callBudget:{maximum:4,used:3}}),'2');
  assert.equal(show({providerHold:'prior_attempt'},3),'2');
  assert.equal(show({queuedWork:{}},3),'2');
  for(const savedReviewChecks of [undefined,null,true,'3',0,1,-1,2.5,Number.MAX_SAFE_INTEGER,Number.MAX_SAFE_INTEGER+1])
    assert.equal(show({savedReviewChecks}),'2',String(savedReviewChecks));
  assert.equal(show({savedReviewChecks:3,trace:{judge:{kind:'agent'}}}),'1');
  assert.equal(show({savedReviewChecks:3,states:{judge:{status:'ready',reviews:[{}]}}}),'1');
  assert.equal(show({savedReviewChecks:3,states:{judge:{status:'ready',recheck:{remaining:[1]}}}}),'1');
  assert.equal(show({savedReviewChecks:3,events:[...held.events,{seq:14,event:'settled'}]}),'2');
  for(const extra of [{needsRecovery:true},{needsBaseline:true},{recoveryReview:{separateHold:true}},
      {blockedReady:true},{callBudget:{maximum:Number.MAX_SAFE_INTEGER,used:Number.MAX_SAFE_INTEGER}}])
    assert.equal(show({...extra,savedReviewChecks:3}),undefined);
  for(const change of ["frame:'updated'","callHold:{node:'judge',token:'other'}","needsRecovery:true"]){
    show({savedReviewChecks:3});
    run('run={...run,'+change+'}');
    await fire('confirmAction','click');
    assert.match(notices.at(-1)||'',/changed|refresh/i);
  }
  assert.deepEqual(calls,[],'Reviewing or dismissing a suggestion never adds attempts');
  run('run=null');
}

async function main(){
  const agent={id:'author',kind:'agent',label:'Draft <notes>',out:'text',
    config:{prompt:'Private prompt',access:{tools:[],instructions:[]},startOnRun:true}};
  const offline={id:'sample',kind:'api',label:'Fixture',out:'object',
    config:{mock:true,auth:'',body:'',url:'https://example.invalid/',headers:{},startOnRun:true}};
  await open({steps:[offline]});
  assert.match(sheet,/No Input required/);
  assert.match(sheet,/Offline API sample[\s\S]*Fixture/);
  assert.doesNotMatch(sheet,/example\.invalid|id="value0"/);
  assert.deepEqual(calls.map(([op])=>op),['validate']);
  await start(false,{},[]);
  await open({steps:[agent],codex:true,credits:true});
  assert.match(sheet,/No Input required/);
  assert.match(sheet,/Agent[\s\S]*Draft &lt;notes&gt;/);
  assert.doesNotMatch(sheet,/Private prompt|<notes>/);
  assert.equal(get('grantCredits').checked,false);
  assert.match(get('runScopeLabel').textContent,/Real run.*credits possible/);
  assert.match(get('runScopeDetail').textContent,/No price estimate/);
  await type('callLimit','0');
  assert.match(get('runScopeLabel').textContent,/attempt limit 0/);
  assert.match(get('runScopeDetail').textContent,/At limit 0/);
  await type('callLimit','2');
  await blocked('grant0');
  await check('grant0');
  await blocked('grantCredits');
  await check('grantCredits');
  await start(false,{},['inference','usageCredits'],2);

  await open({inputs:[{id:'title',out:'text',label:'Headline'}],steps:[agent,offline],codex:true});
  assert.match(sheet,/Supplied Input[\s\S]*Headline/);
  assert.match(sheet,/Agent[\s\S]*Draft &lt;notes&gt;/);
  assert.match(sheet,/Offline API sample[\s\S]*Fixture/);
  assert.ok(sheet.indexOf('id="runStarts"')<sheet.indexOf('id="runInputs"'));
  assert.match(get('runScopeLabel').textContent,/3 starting steps/);
  assert.ok(!calls.some(([op])=>op==='start'));
  await type('value0','Only here');
  await check('grant0');
  await start(true,{title:'Only here'},['inference'],2);
  env.invalid={nodes:[agent,{...offline,config:{...offline.config,mock:false}},
    {...agent,id:'missing',config:{startOnRun:1}}],edges:[{from:'title',to:'author'}]};
  assert.equal(run('runStarts(invalid).length'),0);
  await open({halt:true});
  assert.match(sheet,/Allow nested Halts to stop the entire parent run/);
  assert.match(sheet,/loop:1\/stop/);
  assert.match(sheet,/&lt;script&gt;test/);
  assert.equal(get('callLimit'),undefined);
  await blocked('grant0');
  await check('grant0');
  await start(false,{},['haltParent']);
  await open({halt:true,codex:true});
  await check('grant1');
  await blocked('grant0');
  await check('grant0');
  await start(true,{},['haltParent','inference'],2);
  const labels=run(`renderFields([{label:'Items',out:'array'},{label:'Options',out:'object'}],{},()=> '')`);
  assert.match(labels,/Items · List/);
  assert.match(labels,/Options · Named fields/);
  const nested=run(`planSummary({
    expanded:2,turns:1,gates:[{node:'part/review',mode:'guided',prompt:'Read <draft>'}],
    calls:[{node:'part/review',kind:'canvas',turns:1}],retries:2
  },{nodes:[{kind:'cycle',id:'part',label:'Copy',config:{pin:'key'}}],
    packages:{key:{nodes:[{id:'review',kind:'human',label:'Check'}]}}},'Recorded Cycle · <key>')`);
  assert.match(nested,/2 steps · 1 human decision · 1 model turn/);
  assert.match(nested,/Review model calls[\s\S]*Human decisions[\s\S]*Read &lt;draft&gt;/);
  assert.match(nested,/The agent prepares the form. You decide./);
  const disclosure=nested.match(/<details class="runDetails">([\s\S]*?)<\/details>/)[1];
  assert.match(disclosure,/Recorded Cycle · &lt;key&gt;/);
  assert.match(disclosure,/Returns the Cycle output/);
  assert.doesNotMatch(disclosure,/<details|<key>|<draft>/);
  await open({inputs:[{id:'data',label:'Rows',out:'array'},{id:'name',label:'Title',out:'text'}]});
  const details=sheet.match(/<details class="runDetails">([\s\S]*?)<\/details>/)?.[1];
  assert.ok(details,'One closed disclosure for technical details');
  assert.match(details,/Current Cycle.*synthetic/);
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
  for(const invalid of ['9007199254740992','9007199254740993','1e6','01','100001.0']){
    await type('callLimit',invalid);
    await blocked('callLimit');
  }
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
  assert.equal(get('attemptReview').hidden,true);
  await start(false,{},['inference','usageCredits'],100000);

  await open({codex:true});
  await check('grant0');
  await type('callLimit','100001');
  assert.equal(get('attemptReview').hidden,false);
  assert.match(get('attemptMessage').textContent,/downstream.*credits/);
  await blocked('acceptAttempts');
  await check('acceptAttempts');
  ready(true);
  await type('callLimit',String(Number.MAX_SAFE_INTEGER));
  await blocked('acceptAttempts');
  assert.match(get('attemptMessage').textContent,/largest safe integer/);
  await check('acceptAttempts');
  await start(false,{},['inference'],Number.MAX_SAFE_INTEGER);

  run("run={id:'fixture',states:{},events:[{seq:1}],status:'limited',callHold:{token:'token',node:'A'},callBudget:{maximum:100000,used:100000}}");
  assert.ok(run("commands('limited').includes('extend')"));
  run("actionDialog('extend')");
  assert.match(get('newTotal').textContent,/100001.*downstream.*credits/);
  await type('extraAttempts',String(Number.MAX_SAFE_INTEGER-100000));
  assert.match(get('newTotal').textContent,/9007199254740991.*largest safe integer/);
  assert.equal(get('confirmAction').disabled,false);
  await type('extraAttempts',String(Number.MAX_SAFE_INTEGER-99999));
  assert.equal(get('confirmAction').disabled,true);
  run('run.callBudget.maximum=Number.MAX_SAFE_INTEGER');
  assert.equal(run("commands('limited').includes('extend')"),false);
  assert.match(run('budgetSummary()'),/largest safe integer/);
  run('run=null');
  await savedReviewLimit();

  for(const hold of ['prior_attempt','trial_stopped','trial_storage']){
    await open({codex:true,hold});
    assert.match(get('eligibility').textContent,/Codex on hold/);
    await check('grant0');
    await blocked('preflight');
    assert.equal(calls.filter(([op])=>op==='status').length,0);
    env.status={available:false,reason:'busy'};
    await fire('preflight','click');
    await blocked('preflight');
    await type('callLimit','0');
    await start(false,{},['inference'],0);
  }
  await open({hold:'prior_attempt'});
  await start(false,{},[],undefined);
  await open({codex:true,hold:'prior_attempt'});
  await check('grant0');
  await fire('preflight','click');
  await start(false,{},['inference'],2);

  await open({codex:true});
  await check('grant0');
  env.status={available:false,reason:'allowance'};
  await fire('preflight','click');
  await blocked('preflight');
  env.status={available:true,model:'synthetic',effort:'medium'};
  await fire('preflight','click');
  await start(false,{},['inference'],2);
  await checkRaces({open,get,run,fire,calls,env});
  // A failed start can consume the access ticket. Require a new, explicit approval.
  run(fs.readFileSync(__dirname+'/web/agent-resources.js','utf8'));
  await open({codex:true,inputs:[{id:'title',label:'Title',out:'text'}]});
  run("graph.nodes.push({kind:'agent',id:'draft',label:'Draft',config:{access:{instructions:[],tools:[]}}});closeModal()");
  let issued=0,starts=0;
  env.scopedApi=async(op,data)=>{
    if(op==='agent-review') return {digest:'synthetic',ticket:'review'+(++issued),agents:[{node:'draft',instructions:[],tools:[]}]};
    if(op==='start'){
      starts++;
      assert.equal(data.accessConsent.ticket,'review'+starts);
      assert.equal(data.accessConsent.confirmed,true);
      assert.equal(data.rawInputs.title,'Keep this');
      if(starts===1) throw Error('Synthetic failed start');
    }
    return env.send(op,data);
  };
  await run('api=scopedApi;startDialog()');
  Object.defineProperty(get('agentReviewText'),'innerHTML',{set:()=>add('agentConsent')});
  await type('value0','Keep this');
  await check('grant0');
  assert.equal(issued,0);
  await blocked('agentReview');
  await fire('agentReview','click');
  await blocked('agentConsent');
  await check('agentConsent');
  await fire('step','click');
  assert.equal(starts,1);
  assert.equal(get('value0').value,'Keep this');
  await blocked('agentReview');
  await fire('agentReview','click');
  await blocked('agentConsent');
  await check('agentConsent');
  await fire('begin','click');
  assert.equal(starts,2);
  assert.deepEqual(opened,['demo']);
  console.log('Run sheet blockers, focus, grants, recovery and payload checks passed');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
