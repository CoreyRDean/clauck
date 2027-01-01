'use strict';
// node studio/test_setup_correction.cjs [web directory]. Only synthetic display records enter this VM.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const root=process.argv[2]||__dirname+'/web';
const scripts=['agent-tools','studio'].map(name=>new vm.Script(
  fs.readFileSync(root+'/'+name+'.js','utf8').replace(/\ninit\(\);\s*$/,''),{filename:name+'.js'}));
const clone=v=>JSON.parse(JSON.stringify(v));
const definition={format:1,name:'Recorded setup',version:'1.0.0',packages:{},
  nodes:[{kind:'input',id:'seed',out:'text',label:'Seed',config:{}},
    {kind:'agent',id:'author',out:'object',label:'Author',config:{prompt:'Summarize',fields:['text']}}],
  edges:[{from:'seed',to:'author',port:'text',type:'text',when:'always'}]};
const validation={digest:'b'.repeat(64),effects:['inference'],plan:{turns:1,expanded:2,collections:{},
  calls:[{node:'author',kind:'agent',turns:1}],gates:[],revisions:2,retries:2}};
const prior={id:'a'.repeat(32),frame:'before',digest:validation.digest,graph:definition,setupCorrection:true,
  inputs:{seed:'Inspect /mock/brief.txt'},status:'waiting',callBudget:{used:0,maximum:0},grants:['inference'],providerHold:'',
  workTools:{files:false,web:true,calls:9,kib:48},publicTerms:['Maple trees'],workRevision:2,
  trace:Object.fromEntries(definition.nodes.map(({id,label,kind},order)=>[id,{label,kind,order}])),
  states:{seed:{status:'completed',attempts:1},author:{status:'ready',attempts:0}},
  events:[{seq:1,event:'created',occurrence:'a'.repeat(32),step:false,callLimit:0},
    {seq:2,event:'evidence-scope',node:'author',stage:'requested',required:true},
    {seq:3,event:'started',node:'seed'},{seq:4,event:'completed',node:'seed'},
    {seq:5,event:'settled',status:'waiting'}]};
function stopped(source){
  const r=clone(source);
  r.status='cancelled';r.frame='after';
  r.events[0].callLimit=r.callBudget.maximum;
  r.events.push({seq:6,event:'cancel',status:r.status,actor:'local operator'});
  r.states.author.status=r.status;
  return r;
}
function controls(){
  const panel=new Map(),dialog=new Map(),modal={open:false};
  const element=(id,tag='')=>({id,isConnected:true,dataset:{},hidden:false,disabled:false,
    checked:/\bchecked\b/.test(tag),value:tag.match(/value="([^"]*)"/)?.[1]||'',type:tag.match(/type="([^"]*)"/)?.[1],
    setAttribute(){},addEventListener(){},focus(){},contains:()=>false,querySelectorAll:()=>[]});
  function mount(map,html){
    for(const el of map.values())el.isConnected=false;
    map.clear();
    for(const [tag,id] of html.matchAll(/<\w+\b[^>]*?\bid="([^"]+)"[^>]*>/g))map.set(id,element(id,tag));
    if(map.has('workRoles')){
      const choices=Array.from(html.matchAll(/<select data-research-key="([^"]+)"[^>]*>([\s\S]*?)<\/select>/g),
        ([,researchKey,options])=>({tagName:'SELECT',dataset:{researchKey},
          value:options.match(/value="([^"]+)" selected/)?.[1]||''}));
      map.get('workRoles').querySelectorAll=()=>choices;
    }
    for(const [,id,text] of html.matchAll(/<textarea id="([^"]+)"[^>]*>\n?([\s\S]*?)<\/textarea>/g))map.get(id).value=text;
  }
  const host=element('panel'),nodes=element('nodes');
  Object.defineProperty(host,'innerHTML',{set:html=>mount(panel,html)});
  const get=id=>({modal,panel:host,nodes})[id]||dialog.get(id)||panel.get(id);
  return {get,show(title,html){mount(dialog,html);dialog.set('error',element('error'));modal.open=true;},close(){mount(dialog,'');modal.open=false;}};
}
function fixture(initial=prior){
  const ui=controls(),calls=[],notices=[],provider={credits:false,configured:true,canSelect:false};
  const state={current:clone(initial)};
  const env=vm.createContext({location:{},sessionStorage:{getItem(){}},window:{},clearTimeout(){},
    document:{getElementById:ui.get,body:{dataset:{}}},crypto:{randomUUID:()=> 'c'.repeat(32)},
    GraphLibrary:{},Sources:{controls:()=>''},Contracts:{runtime:()=>''},Inbox:{follow(){}},
    RunInspector:{bind(){},progress:()=>'',next:()=>null},provider,initial:clone(initial),ui,notices,
    async request(op,body){
      calls.push([op,clone(body)]);
      if(op==='action'){
        state.current=stopped(initial);
        state.afterStop?.(state.current);
        return {id:initial.id};
      }
      if(op==='read'){
        const reply=clone(state.current);
        if(body.replayInputs){reply.replayInputs=clone(reply.inputs);state.onReplay?.(reply);}
        return reply;
      }
      if(op==='validate')return clone(validation);
      if(op==='provider')return provider;
      if(op==='start')return {id:body.occurrence};
      throw Error('Unexpected operation '+op);
    }});
  for(const script of scripts)script.runInContext(env);
  const evaluate=code=>vm.runInContext(code,env);
  evaluate(`api=request; modal=ui.show; closeModal=ui.close; notify=text=>notices.push(text);
    draw=schedule=()=>{}; openRun=async()=>{}; providerChoice=provider;
    snapshot={graph:empty()}; locked=true; tab='runs'; run=initial; graph=run.graph; runNode=''; runPanel();`);
  return {get:ui.get,evaluate,state,notices,calls,requests:op=>calls.filter(([name])=>name===op).map(([,body])=>body)};
}
async function review(f){
  assert.ok(f.get('editSetup'),'Expected an eligible waiting setup');
  await f.get('editSetup').onclick();
  assert.ok(f.get('confirmAction'),f.notices.join(' '));
  assert.deepEqual(f.calls,[],'Review alone cannot stop the run');
  return f.get('confirmAction').onclick;
}
async function correction(){
  const f=fixture(),confirm=await review(f);
  await Promise.all([confirm(),confirm()]);
  const {get,requests}=f;
  assert.equal(requests('action').length,1);
  const action=requests('action')[0];
  assert.equal(action.command,'cancel');assert.equal(action.id,prior.id);assert.equal(action.expected,5);
  assert.ok(get('runSheet'),f.notices.join(' '));
  assert.equal(requests('start').length,0);
  assert.equal(get('value0').value,prior.inputs.seed);
  assert.equal(get('callLimit').value,'0');
  assert.equal(get('workFiles').checked,false);
  assert.equal(get('workWeb').checked,true);
  assert.equal(get('workTerms').value,'Maple trees');
  assert.equal(get('workCalls').value,'9');assert.equal(get('workKiB').value,'48');
  for(const key of ['grant0','workReviewed'])assert.equal(get(key).checked,false);
  for(const key of ['begin','backgroundStart','step'])assert.ok(get(key).disabled);
  get('value0').value='Corrected';get('value0').oninput();
  get('workReviewed').checked=true;get('workReviewed').onchange();
  assert.ok(get('begin').disabled);
  get('grant0').checked=true;get('grant0').onchange();
  assert.equal(get('begin').disabled,false,get('runStatus').textContent);
  assert.equal(requests('start').length,0);
  await Promise.all([get('begin').onclick(),get('begin').onclick()]);
  assert.equal(requests('start').length,1,f.notices.join(' '));
  const launch=requests('start')[0];
  assert.notEqual(launch.occurrence,prior.id);assert.equal(launch.callLimit,0);
  assert.deepEqual(launch.rawInputs,{seed:'Corrected'});
  assert.deepEqual(launch.workTools.policy,prior.workTools);
  assert.deepEqual(launch.workTools.terms,prior.publicTerms);
  assert.equal(f.state.current.inputs.seed,prior.inputs.seed);
}
async function otherRuns(){
  const stop=fixture();
  await stop.get('cmd-cancel').onclick();await stop.get('confirmAction').onclick();
  assert.equal(stop.requests('action').length,1);
  assert.equal(stop.evaluate('run.status'),'cancelled');
  assert.ok(!stop.get('runSheet'),'Ordinary Stop must not reopen setup');
  assert.equal(stop.requests('start').length,0);
  for(const setupCorrection of [false,undefined])assert.ok(!fixture({...prior,setupCorrection}).get('editSetup'));
  const ordinary=fixture({...stopped(prior),setupCorrection:false});
  assert.ok(!ordinary.get('editSetup'));await ordinary.get('runAgain').onclick();
  assert.equal(ordinary.get('callLimit').value,'1');
  assert.equal(ordinary.get('workTerms').value,'');
  assert.equal(ordinary.get('workFiles').checked,true);
  assert.equal(ordinary.requests('start').length,0);
}
async function reopen(){
  const publicResearch={topic:'Maple trees',limit:2,agents:{author:'studies'},approved:true};
  const source=stopped({...prior,publicResearch,publicTerms:[],callBudget:{used:0,maximum:7}});
  const {evaluate,get,requests,notices}=fixture(source);
  assert.ok(!get('editSetup'));
  for(let i=0;i<2;i++){
    await get('runAgain').onclick();
    assert.ok(get('runSheet'),notices.join(' '));
    assert.equal(get('callLimit').value,'7');
    assert.equal(get('workAuto').checked,true);
    assert.equal(get('workTopic').value,publicResearch.topic);
    assert.equal(get('workLimit').value,'2');
    assert.deepEqual(clone(evaluate('AgentTools.value().research')),{...publicResearch,approved:false});
    for(const id of ['workReviewed','grant0']){
      assert.equal(get(id).checked,false);
      get(id).checked=true;get(id).onchange();
    }
    assert.equal(get('begin').disabled,false,get('runStatus').textContent);
    evaluate('closeModal()');
  }
  assert.equal(requests('start').length,0);
}
async function stale(){
  const changed=fixture(),oldConfirm=await review(changed);
  changed.evaluate("run={...run,frame:'newer'}");
  await oldConfirm();
  assert.deepEqual(changed.calls,[],'A stale review cannot stop a changed run');
  for(const change of [r=>r.status='waiting',r=>r.setupCorrection=false,r=>r.digest='other',
    r=>r.id='other',r=>r.events.at(-1).event='paused',r=>r.events.push({seq:7,event:'later'})]){
    const f=fixture(),confirm=await review(f);
    f.state.afterStop=change;await confirm();
    assert.equal(f.requests('action').length,1);
    assert.ok(!f.requests('read').some(row=>row.replayInputs),String(change));
    assert.ok(!f.get('runSheet'));assert.equal(f.requests('start').length,0);
  }
  const lost=fixture(),send=await review(lost);
  lost.state.afterStop=()=>{throw Error('Lost stop response');};
  await send();
  assert.equal(lost.requests('action').length,1);
  assert.ok(!lost.get('runSheet'));assert.equal(lost.requests('start').length,0);
  const f=fixture(),confirm=await review(f);
  f.state.onReplay=()=>f.evaluate("run={...run,id:'different'}");
  await confirm();assert.ok(f.requests('read').some(row=>row.replayInputs));
  assert.ok(!f.get('runSheet'));assert.equal(f.requests('start').length,0);
}
(async()=>{
  for(const test of [otherRuns,correction,reopen,stale])await test();
  console.log('Waiting setup correction checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
