'use strict';
// Run with node studio/test_builder_response.cjs. All responses are in memory.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const controls=new Map(),get=id=>controls.get(id);
function control(id){
  const children=[];
  const el={id,value:'',style:{},classList:{toggle(){}},isConnected:true,scrollHeight:24,
    setAttribute(k,v){this[k]=v;},removeAttribute(k){delete this[k];},focus(){document.activeElement=this;},
    set innerHTML(html){
      this.html=html;
      for(const key of children.splice(0)){get(key).isConnected=false;controls.delete(key);}
      for(const [,key] of html.matchAll(/ id="([^"]+)"/g)){children.push(key);control(key);}
    }};
  controls.set(id,el);
  return el;
}
const document={body:{dataset:{}},getElementById:get},requests=[],calls=[];
for(const id of 'send intent mode thread draftLine draftInfo locateIssue providerLine providerSettings reviewSend sendScope modal'.split(' '))control(id);
get('mode').value='codex';
const env=vm.createContext({document,window:{addEventListener(){}},location:{},sessionStorage:{getItem(){}},
  setTimeout:()=>0,clearTimeout(){},event:{preventDefault(){}},calls,requests,
  CycleEditor:{track(){},reset(){},refresh(){}}});
const run=code=>vm.runInContext(code,env);
run(fs.readFileSync(process.argv[2]||__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  render=fit=()=>{};
  notify=message=>{throw Error(message);};
  api=async(op,body)=>{
    calls.push(op);
    if(op==='build-check') return {};
    if(op==='build-preview') return {ticket:'demo',material:'preview'};
    if(op!=='build') throw Error('Unexpected operation '+op);
    return new Promise((resolve,reject)=>requests.push({body,resolve,reject}));
  };
  saved=JSON.stringify(graph);
`);
function type(value){get('intent').value=value;run("builderInput({target:$('intent')})");}
async function request(text){
  type(text);
  const done=run('build(event)');
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(requests.length,1,get("thread").html);
  assert.equal(get('send').disabled,true);
  assert.equal(get('intent').value,'');
  const reply=requests.shift();
  return {body:reply.body,async respond(value){
    if(value instanceof Error)reply.reject(value);else reply.resolve(value);
    await done;
    assert.equal(get('send').disabled,false);
  }};
}
const answer={graph:run("({...empty(),name:'Pending graph'})"),summary:'Proposed change'};
const question={question:'Which label?',attachment:{instructions:'Rename',raw:'synthetic attachment'}};
(async()=>{
  const intent='  Rename <item>\nexactly  ';
  const rejected=await request(intent);
  await rejected.respond(Error('Rejected <unsafe>'));
  assert.equal(get('intent').value,intent);
  assert.match(get('thread').html,/Rejected &lt;unsafe&gt;/);
  assert.ok(run('!dirty()&&!proposal'));
  const success=await request(intent);
  assert.equal(success.body.intent,intent);
  await success.respond(answer);
  assert.ok(run("!dirty()&&proposal.name==='Pending graph'"));
  for(const id of ['apply','copyProposal','discard'])assert.equal(get(id).disabled,false);
  const follow=await request('Follow up');
  assert.equal(follow.body.graph.name,'Pending graph');
  assert.equal(get('apply').disabled,true);
  type('A newer draft');
  await follow.respond(Error('Rejected follow-up'));
  assert.equal(get('intent').value,'A newer draft');
  assert.ok(run("!dirty()&&proposal.name==='Pending graph'"));
  assert.ok(get('thread').html.includes('Earlier proposal'),'Identify the proposal left after a failed follow-up');
  await (await request('Clarify')).respond(question);
  assert.ok(run("proposal?.name==='Pending graph'"));
  await get('dismissQuestion').onclick(eventStub());
  assert.ok(run("!builderRequest('next','codex').intent.includes('synthetic attachment')"));
  assert.ok(run("proposal?.name==='Pending graph'"));
  await get('apply').onclick(eventStub());
  assert.ok(run("dirty()&&!proposal&&graph.name==='Pending graph'&&past.length===1"));
  run("builderUpdate={id:'cycle',pin:'b'.repeat(64)}");
  await (await request('Check wiring')).respond(question);
  assert.equal(run('proposal'),null);
  assert.ok(run("builderRequest('answer','codex').intent.includes('synthetic attachment')"));
  const reply='  Use the long label  ';
  const failedAnswer=await request(reply);
  await failedAnswer.respond(Error('Cannot prepare answer'));
  assert.equal(get('intent').value,reply);
  const retried=await request(get('intent').value);
  const exact=['Rename','Which label?',reply,'synthetic attachment'].join('\n');
  for(const {body} of [failedAnswer,retried]){
    assert.equal(body.intent,exact,'Include the original question and attachment once');
    assert.equal(body.update.id,'cycle');
    assert.equal(body.update.pin,'b'.repeat(64));
  }
  await retried.respond(question);
  await get('dismissQuestion').onclick(eventStub());
  assert.ok(run("!builderUpdate&&builderRequest('next','codex').intent==='next'"));
  run("builderUpdate={id:'cycle',pin:'c'.repeat(64)}");
  const repair=await request('Repair');
  assert.equal(repair.body.update.pin,'c'.repeat(64));
  await repair.respond({graph:run('empty()'),summary:'Repaired'});
  assert.equal(run('builderUpdate'),null);
  await get('discard').onclick(eventStub());
  assert.ok(run("!proposal&&graph.name==='Pending graph'"));
  const lateAnswer={graph:run('empty()'),summary:'Obsolete change'};
  const changed=await request('Keep this request');
  run('revision++');
  await changed.respond(lateAnswer);
  assert.equal(get('intent').value,'Keep this request');
  assert.ok(run("!proposal&&graph.name==='Pending graph'"));
  for(const result of [lateAnswer,Error('Late error')]){
    const stale=await request('Obsolete request');
    run('builderEpoch++;messages=[];proposal=null;thread()');
    type('Current request');
    await stale.respond(result);
    assert.equal(get('intent').value,'Current request');
    assert.ok(run('!messages.length&&!proposal'));
  }
  assert.deepEqual(calls,Array(11).fill(['build-check','build-preview','build']).flat());
  const attach=()=>run(`
    builderUpdate={id:'cycle',pin:'d'.repeat(64)};
    messages=[['Question','Which field?','Request',null,{instructions:'List',raw:'old file'},revision]];
  `);
  function separate(){
    const next=run("builderRequest('Next','codex')");
    assert.equal(next.intent,'Next');
    assert.equal(next.update,undefined);
  }
  attach();type('Answer');
  assert.match(run("builderRequest('Answer','codex').intent"),/old file/);
  type('');type('Next');separate();
  attach();run("revision++;builderUpdate=null");separate();
  attach();
  get('mode').value='local';run('updateComposer()');
  get('mode').value='codex';run('updateComposer()');separate();
  attach();type('A short answer');
  await run("checkDraft(builderRequest($('intent').value,'codex'),draftSerial)");
  assert.match(get('draftInfo').textContent,/cycle/);
  assert.equal(get('locateIssue').hidden,false);
  get('locateIssue').onclick();separate();
  assert.equal(get('intent').value,'A short answer');
  attach();
  const pending=await request('An earlier request');
  type('Newer request');await pending.respond(question);
  assert.equal(get('intent').value,'Newer request');separate();
  attach();
  const failure=await request('Change the name');
  await failure.respond(Object.assign(Error('Invalid name'),{repair:'files'}));
  assert.ok(get('repairProposal'));
  const retry=get('repairProposal').onclick(eventStub());
  await new Promise(resolve=>setImmediate(resolve));
  const next=requests.shift();
  assert.equal(next.body.intent,failure.body.intent);
  assert.equal(next.body.update.pin,failure.body.update.pin);
  assert.equal(next.body.repair,'files');
  next.resolve({...answer,graph:{...answer.graph,name:'Fixed'}});
  await retry;
  await get('discard').onclick(eventStub());
  separate();
  // Return a real HTTP-shaped error to the composer. No session or network.
  run("api=requestStudio;providerChoice={configured:true,credits:false,reserve:25}");
  let sent=0;
  env.fetch=async url=>{
    if(url==='/api/build-check') return {ok:true,json:()=>({})};
    if(url==='/api/build-preview') return {ok:true,json:()=>({ticket:'demo',material:'preview'})};
    assert.equal(url,'/api/build');sent++;
    return {ok:false,json:()=>sent===1?{code:'busy',attempted:false}:
      {code:'service_error',attempted:true,providerHold:'trial_stopped'}};
  };
  type('Keep my draft');
  await run('build(event)');
  assert.equal(get('send').hidden,false);
  await run('build(event)');
  assert.equal(sent,2);
  assert.equal(get('intent').value,'Keep my draft');
  assert.match(get('thread').html,/turn may have started/i);
  assert.equal(get('send').hidden,true);
  assert.equal(get('reviewSend').hidden,true);
  assert.equal(get('providerSettings').textContent,'Review hold');
  assert.match(get('sendScope').textContent,/25% reserve/);
  get('mode').value='local';run('updateComposer(false)');
  assert.equal(get('send').hidden,false);
  assert.equal(sent,2);
  // Local preview never resends the timed-out request, even with a pending hold.
  const previews=[];
  env.GraphLibrary={show:(kind,query)=>previews.push([kind,query])};
  let interruption=null;
  env.fetch=async url=>{
    if(url==='/api/build-check') return {ok:true,json:()=>({})};
    if(url==='/api/build-preview') return {ok:true,json:()=>({ticket:'demo',material:'preview'})};
    assert.equal(url,'/api/build');sent++;
    if(!interruption) throw new TypeError('Network error');
    return {ok:false,json:()=>interruption};
  };
  run("providerChoice={configured:true};$('mode').value='codex';messages=[];updateComposer(false)");
  type('Build a detailed showcase');
  await run('build(event)');
  assert.match(get('thread').html,/lost the Smith reply.*may have started/);
  assert.equal(get('intent').value,'Build a detailed showcase');
  assert.equal(sent,3);
  interruption={code:'timeout',attempted:false};
  await run('build(event)');
  assert.match(get('thread').html,/timed out before sending.*No turn was sent/);
  assert.equal(sent,4);
  interruption={code:'timeout',attempted:true,providerHold:'prior_attempt'};
  await run('build(event)');
  assert.match(get('thread').html,/timed out.*turn may have started.*did not retry/);
  assert.equal(get('send').hidden,true);
  assert.equal(get('intent').value,'Build a detailed showcase');
  assert.ok(!get('repairProposal'));
  await get('showStressTest').onclick(eventStub());
  assert.deepEqual(previews,[['','Stress test']]);
  assert.equal(get('intent').value,'Build a detailed showcase');
  assert.equal(sent,5);
  run("providerChoice={configured:true};updateComposer(false)");
  interruption={code:'cancelled',attempted:true,providerHold:'prior_attempt'};
  await run('build(event)');
  assert.match(get('thread').html,/Smith stopped.*did not retry/);
  assert.doesNotMatch(get('thread').html,/start with the main steps/);
  assert.equal(get('intent').value,'Build a detailed showcase');
  assert.ok(!get('showStressTest'));
  assert.match(get('thread').html,/Stopped.*Review hold/);
  assert.equal(sent,6);
  assert.equal(get('send').hidden,true);
  console.log('Builder response checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
function eventStub(){return {preventDefault(){}};}
