'use strict';
// node test_smith.cjs [studio directory]. Synthetic controls, deferred transport, no browser or port.
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const {webcrypto}=require('node:crypto');
const source=name=>fs.readFileSync(path.join(process.argv[2]||__dirname,'web',name+'.js'),'utf8');
const modules=['smith-local','cog-shelf','cog-proposal','builder-fixes','long-calls','smith']
  .map(name=>new vm.Script(source(name),{filename:name+'.js'}));
const copy=x=>JSON.parse(JSON.stringify(x)),esc=x=>String(x).replace(/[&<>"']/g,
  k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[k]);
const hidden='LOCAL_ONLY',markup='<img src=x onerror="unsafe()">',question='  What changed? <check> & why?\n🧭  ';
function deferred(){
  let resolve,reject;
  const promise=new Promise((ok,no)=>{resolve=ok;reject=no;});
  return {resolve,reject,promise};
}

function setup(runs=false){
  const ids=new Map(),$=id=>ids.get(id),calls=[],errors=[],actions=[],created=[];
  let clock=0;
  class Element{
    constructor(tag='div',id=''){
      this.tagName=tag.toUpperCase(); this.children=[]; this.classList={toggle(){}};
      this.textContent=this.value=this.html='';this.hidden=this.disabled=this.checked=false;
      if(id)ids.set(id,this); created.push(this);
    }
    set innerHTML(value){
      this.replaceChildren();this.html=value;
      for(const [,tag,id,tail] of value.matchAll(/<(\w+)\b[^>]*?\bid="([^"]+)"([^>]*)>/g)){
        const el=new Element(tag,id);el.hidden=/\bhidden\b/.test(tail);
        this.append(el);
      }
    }
    replaceChildren(){
      for(const child of this.children){
        child.replaceChildren();
        for(const [id,el] of ids)if(child===el)ids.delete(id);
      }
      this.children=[];this.html='';
    }
    append(...nodes){this.children.push(...nodes);for(const n of nodes)n.parentNode=this;}
    insertBefore(n){n.parentNode=this;}
    after(n){n.parentNode=this;}
    closest(){return $('modal');}
    setAttribute(k,v){this[k]=v;}
    focus(){document.activeElement=this;}
    click(){assert.ok(!this.disabled&&!this.hidden,'Unavailable control: '+this.textContent);this.focus();return this.onclick();}
  }
  for(const id of ['content','askSmith','designCog','header','builderFixLimit'])new Element('div',id);
  $('builderFixLimit').value='4';
  $('designCog').onclick=()=>actions.push('design');
  new Element('dialog','modal').open=false;
  const document={createElement:tag=>new Element(tag),getElementById:$,body:new Element('body'),
    querySelector:q=>q==='body > header'?$('header'):!$('modal').open?null:
      q==='dialog[open]'?$('modal'):q==='dialog[open] #smithPanel'?$('smithPanel'):null};
  const nodes=[{id:'seed',kind:'input',config:{required:true}},
    {id:'writer',kind:'agent',label:markup,out:'object',config:{prompt:hidden,fields:[hidden],
      needs:{working_files:'optional',search_web:'required'},
      access:{tools:[],instructions:[{id:hidden}],mcp:[{server:hidden}]}}},
    {id:'second',kind:'script',out:'text',label:'Trim',config:{op:'trim',arg:''}}];
  const graph={name:hidden,nodes,edges:[{from:'seed',to:'writer',type:'text',when:'always',port:hidden}]};
  const key='nested/assess',run={id:'a'.repeat(32),digest:'d'.repeat(64),status:'failed',events:[{seq:11}],
    inputs:{seed:hidden},states:{[key]:{attempts:2,status:'failed',token:hidden,denied:true,
      reviews:[{pass:false,evidence:hidden,feedback:markup}]},other:{attempts:1,status:'failed',error:markup}},
    trace:{[key]:{kind:'review',label:markup},other:{kind:'check',label:'Check'}}};
  const view={material:'reviewed',base:'local-binding',ticket:'one.private',bytes:122,files:0,
    prompt:'',schema:{type:'object',description:'<answer>'}};
  const result={material:view.material,base:view.base,answer:{explanation:markup,uncertainty:'Known & unknown',nextStep:'Check <source>'}};
  const row={kind:'builder',id:'one',label:'Ask Smith',node:'question',nonce:'nonce',attempt:1,
    seconds:122,quietSeconds:121,checking:false,waiting:false,stopping:''};
  const env=vm.createContext({document,$,crypto:webcrypto,TextEncoder,copy,esc,json:JSON.stringify,
    same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),graph,selection:'writer',epoch:8,revision:4,
    current:()=>env.node(env.selection),node:id=>env.graph.nodes.find(n=>n.id===id),
    tab:runs?'runs':'inspect',run:runs?run:null,runNode:key,snapshot:runs?{}:null,
    locked:false,saving:false,acting:false,finishInspectorEdit:()=>true,
    providerChoice:{label:'Codex',revision:'one',configured:true},explain:k=>'Reason '+k,
    click:(id,fn)=>$(id).onclick=fn,button:(id,label)=>'<button id="'+id+'">'+esc(label)+'</button>',
    modal(title,body){$('content').innerHTML=body;$('modal').open=true;env.LongCalls.place();},
    closeModal(){$('modal').open=false;env.LongCalls.place();$('content').replaceChildren();},
    notify:message=>errors.push(message),RunRepair:{inspect:key=>actions.push(key)},
    BuilderDock:{open:()=>actions.push('workflow')},updateComposer(){},longRequestCount:s=>[...s].length>6000?[...s].length:0,
    StudioWait:{start(){clock++;return {stop(){clock--;}};}},
    async api(op,data){
      calls.push([op,copy(data)]);
      if(op==='build-preview'){
        view.prompt=JSON.stringify({question:data.intent,facts:data.smith.facts||{kind:'review',failedCriteria:1}});
        env.previewReady?.resolve();
        return env.preview?env.preview.promise:copy(view);
      }
      if(op==='build')return env.send?env.send.promise:copy(result);
      if(op==='long-call')return {call:{...row,stopping:data.choice}};
      errors.push(op);throw Error('Unexpected request '+op);
    }});
  for(const script of modules)script.runInContext(env);
  const open=()=>{env.Smith.open();assert.ok($('smithPanel'));};
  const type=(text=question)=>{const q=$('smithQuestion');q.value=text;q.oninput();};
  const click=id=>$(id).click();
  const prepare=async()=>{open();type();await click('smithPreview');assert.ok($('smithSend'));};
  const verify=()=>{
    assert.deepEqual(errors,[]);assert.deepEqual(actions,[]);assert.equal(clock,0);
    assert.ok(calls.every(([op])=>['build-preview','build','long-call'].includes(op)));
  };
  const control=text=>created.find(x=>x.tagName==='BUTTON'&&x.textContent===text&&!x.hidden);
  return {env,calls,row,view,result,open,type,click,prepare,$,document,control,verify};
}

async function exact(){
  for(const run of [false,true]){
    const {env,calls,view,$,open,type,click,verify}=setup(run);
    const before=JSON.stringify([env.run,env.graph]);
    open();assert.ok(!$('content').html.includes(markup));assert.ok($('content').html.includes(esc(markup)));
    type();assert.deepEqual(calls,[]);
    await click('smithPreview');
    const target=calls[0][1].smith;
    const expected=run?{kind:'check',run:env.run.id,node:'nested/assess',expected:11,attempt:2}:
      {kind:'cog',base:target.base,facts:{kind:'agent',out:'object',access:'explicit',required:1,optional:1,
        startOnRun:false,inputs:[{type:'text',when:'always',required:true}]}};
    if(!run)assert.match(target.base,/^[0-9a-f]{64}$/);
    const request={mode:'codex',intent:question,smith:expected,fullPrompt:false};
    assert.deepEqual(calls,[['build-preview',request]]);
    assert.ok(!JSON.stringify(calls).includes(hidden));
    const html=$('smithReview').html;
    assert.ok(html.includes(esc(view.prompt))&&html.includes('&lt;answer&gt;'));
    assert.doesNotMatch(html,/LOCAL_ONLY|one\.private/);
    const send=$('smithSend').onclick;
    await Promise.all([send(),send()]);
    assert.deepEqual(calls[1],['build',{...request,material:view.material,ticket:view.ticket,confirmed:true,longRequest:false}]);
    assert.equal(calls.length,2);
    assert.ok($('smithAnswer'));assert.ok($('smithReply').html.includes(esc(markup)));
    assert.doesNotMatch($('smithReply').html,/<img|<source>|<button/);
    assert.equal(JSON.stringify([env.run,env.graph]),before);verify();
  }
}
async function edits(){
  const {env,calls,view,$,open,type,click,verify}=setup();
  open();type();env.preview=deferred();env.previewReady=deferred();
  const pending=click('smithPreview');
  await Promise.race([env.previewReady.promise,pending]);assert.equal(calls.length,1);
  type('Changed');type();env.preview.resolve(copy(view));await pending;
  assert.ok(!$('smithSend'));assert.equal(calls.length,1);
  env.preview=null;await click('smithPreview');const old=$('smithSend').onclick;
  type('New');await old();assert.ok(!$('smithSend'));assert.equal(calls.length,2);
  await click('smithPreview');await click('smithCancel');assert.ok(!$('smithSend'));
  type('😀'.repeat(6001));$('smithFull').checked=true;$('smithFull').onchange();
  await click('smithPreview');await click('smithSend');
  assert.equal(calls.at(-1)[1].intent,'😀'.repeat(6001));
  assert.ok(calls.at(-1)[1].longRequest&&calls.at(-1)[1].fullPrompt);
  assert.equal(calls.filter(([op])=>op==='build').length,1);verify();
}
async function stale(){
  const cog=[e=>e.revision++,e=>e.epoch++,e=>e.selection='second',e=>e.graph=copy(e.graph),
    e=>e.current().config.prompt='Different',e=>e.node('seed').config.required=false,e=>e.locked=true];
  const run=[e=>e.run.id='b'.repeat(32),e=>e.run.digest='c'.repeat(64),e=>e.runNode='other',
    e=>e.run.events.push({seq:12}),e=>e.run.states[e.runNode].attempts++,
    e=>e.run.states[e.runNode].status='completed',e=>e.run.replayBlocked=['other'],
    e=>e.run.recoveryReview={separateHold:true},e=>e.run.callHold={},e=>e.snapshot={}];
  for(const mutate of [...cog,...run,e=>e.providerChoice.revision='two',e=>e.providerChoice.hold='prior_attempt']){
    for(const sent of [false,true]){
      const {env,calls,result,$,prepare,click,verify}=setup(run.includes(mutate));
      await prepare();env.send=deferred();
      const pending=sent&&click('smithSend');
      mutate(env);
      if(sent){env.send.resolve(result);await pending;}else await click('smithSend');
      assert.equal(calls.length,sent?2:1,String(mutate));assert.ok(!$('smithAnswer'),String(mutate));verify();
    }
  }
}
async function back(){
  for(const runs of [false,true]){
    const {env,calls,result,$,open,type,prepare,click,document,verify}=setup(runs);
    await prepare();await click('smithBack');assert.equal(document.activeElement,$('askSmith'));
    assert.equal(calls.length,1);open();assert.equal($('smithQuestion').value,question);
    assert.ok(!$('smithSend'));await click('smithPreview');
    env.send=deferred();const pending=click('smithSend');
    await click('smithBack');open();type('Later question');env.send.resolve(result);await pending;
    assert.ok(!$('smithAnswer'));assert.equal($('smithQuestion').value,'Later question');
    await click('smithBack');
    if(runs)env.runNode='other';else env.selection='second';
    open();assert.equal($('smithQuestion').value,'');assert.ok(!$('smithAnswer'));
    type('Separate question');await click('smithPreview');
    if(runs)assert.deepEqual(calls.at(-1)[1].smith,{kind:'check',run:env.run.id,node:'other',expected:11,attempt:1});
    else assert.deepEqual(calls.at(-1)[1].smith.facts,{kind:'script',inputs:[],out:'text',access:'none',
      required:0,optional:0,startOnRun:false});
    assert.equal(calls.filter(([op])=>op==='build').length,1);
    await click('smithBack');
    if(runs)env.run.id='b'.repeat(32);else env.graph=copy(env.graph);
    open();assert.equal($('smithQuestion').value,'');verify();
  }
}
async function independentQuestions(){
  const {env,calls,$,open,type,click,verify}=setup(true);
  for(const step of ['nested/assess','other']){
    env.runNode=step;open();type('Draft for '+step);await click('smithBack');
  }
  for(const step of ['nested/assess','other']){
    env.runNode=step;open();
    assert.equal($('smithQuestion').value,'Draft for '+step);
    await click('smithBack');
  }
  assert.equal(calls.length,0);verify();
}
async function invalid(){
  for(const changed of [{material:'unreviewed'},{base:'another'},{answer:{nextStep:'Incomplete'}}]){
    const {prepare,click,calls,result,$,verify}=setup();
    await prepare();Object.assign(result,changed);await click('smithSend');
    assert.equal(calls.length,2);assert.ok(!$('smithAnswer'));assert.equal($('smithQuestion').value,question);verify();
  }
  for(const files of [1,undefined]){
    const {open,type,click,view,$,calls,verify}=setup();
    open();type();view.files=files;await click('smithPreview');
    assert.equal(calls.length,1);assert.ok(!$('smithSend'));verify();
  }
  const {open,type,click,env,view,$,calls,verify}=setup(true);
  open();type();env.preview=deferred();env.previewReady=deferred();
  const pending=click('smithPreview');await Promise.race([pending,env.previewReady.promise]);
  await click('smithBack');open();type('New');env.preview.resolve(view);await pending;
  assert.ok(!$('smithSend'));assert.equal($('smithQuestion').value,'New');assert.equal(calls.length,1);verify();
}
async function blocked(){
  for(const policy of [{canSelect:true,configured:false},{reason:'provider_changed'},{hold:'prior_attempt'},
      {hold:'trial_stopped'},{hold:'trial_storage'}]){
    const {env,open,type,$,calls,verify}=setup();
    Object.assign(env.providerChoice,policy);
    open();type();assert.ok($('smithPreview').disabled);assert.ok($('smithStatus').textContent);
    assert.deepEqual(calls,[]);verify();
  }
  for(const hold of [{needsBaseline:true},{needsRecovery:true},{callHold:{}},{replayBlocked:['nested/assess']}]){
    const {env,open,$,calls,verify}=setup(true);
    Object.assign(env.run,hold);open();assert.ok(!$('smithQuestion'));assert.deepEqual(calls,[]);verify();
  }
  for(const error of [{code:'builder_unconfirmed'},{providerHold:'trial_stopped'},{status:422,repair:'settings'}]){
    const {env,calls,prepare,click,$,verify}=setup();
    await prepare();env.send=deferred();const pending=click('smithSend');
    env.send.reject(Object.assign(Error(markup),error));await pending;
    assert.equal(calls.length,2);assert.equal($('smithQuestion').value,question);
    assert.ok(!$('smithAnswer')&&!$('smithSend'));assert.ok(!$('smithStatus').html.includes(markup));
    if(error.providerHold)assert.ok($('smithPreview').disabled);verify();
  }
}
async function stopping(){
  for(const choice of ['abort','retry']){
    const {env,calls,row,prepare,click,$,control,verify}=setup();
    await prepare();env.send=deferred();const pending=click('smithSend');
    if(choice==='retry')await click('smithBack');
    env.LongCalls.receive({waitingCalls:[row]});
    const button=control(choice==='abort'?'Abort attempt…':'Retry…');
    if(choice==='abort')assert.equal(button.parentNode.parentNode.parentNode,$('modal'));
    button.click();assert.equal(calls.length,2);
    await control(choice==='abort'?'Stop this attempt':'Stop and review in Smith').click();
    assert.deepEqual(calls[2],['long-call',{id:row.id,node:'question',attempt:1,nonce:row.nonce,choice}]);
    assert.ok($('modal').open);assert.equal($('smithQuestion').value,question);
    env.send.reject(Error('Stopped'));await pending;
    assert.equal(calls.length,3);assert.ok(!$('smithAnswer')&&!$('smithSend'));verify();
  }
}
async function busyReturn(){
  const {env,calls,row,view,prepare,click,$,control,verify}=setup();
  await prepare();env.send=deferred();const pending=click('smithSend');
  await click('smithBack');
  view.ticket='two.private';await prepare();await click('smithSend');
  assert.match($('smithStatus').textContent,/in progress/);
  assert.ok($('smithSend'));await click('smithBack');
  env.LongCalls.receive({waitingCalls:[row]});
  control('Retry…').click();await control('Stop and review in Smith').click();
  assert.ok($('modal').open);assert.equal($('smithQuestion').value,question);
  assert.deepEqual(calls.map(([op])=>op),['build-preview','build','build-preview','long-call']);
  assert.equal(calls.at(-1)[1].id,row.id);
  env.send.reject(Error('Stopped'));await pending;
  assert.ok(!$('smithAnswer')&&!$('smithSend'));verify();
}
async function keepAnswer(){
  const {calls,prepare,click,$,type,verify}=setup();
  await prepare();await click('smithSend');
  const answer=$('smithAnswer');assert.ok(answer);
  $('smithFull').checked=true;$('smithFull').onchange();
  assert.equal($('smithAnswer'),answer);assert.match($('smithStatus').textContent,/No new request/);
  await click('smithPreview');await click('smithCancel');
  assert.equal($('smithAnswer'),answer);assert.match($('smithStatus').textContent,/No new request/);
  type('Different');assert.ok(!$('smithAnswer'));
  assert.equal(calls.filter(([op])=>op==='build').length,1);verify();
}
async function recheckEvidence(){
  const {env,calls,open,$,verify}=setup(true);
  const state=env.run.states[env.runNode];
  delete state.denied;state.error='reserve';state.recheck={remaining:[0]};state.reviews[0].attempt=1;
  open();const html=$('content').html;
  assert.match(html,/Attempt 2 · Reason reserve[\s\S]*Earlier findings[\s\S]*LOCAL_ONLY/);
  assert.match(html,/Criterion counts/);assert.doesNotMatch(html,/revision target/);
  assert.equal(calls.length,0);verify();
}
async function checkDisclosure(){
  const {env,calls,open,$,verify}=setup(true);
  env.runNode='other';open();
  assert.match($('content').html,/Check type and whether a revision target is set/);
  assert.equal(calls.length,0);verify();
}
function writer(text='  Case 🪴. '+markup){
  const envs=setup(),{env,$,calls,result}=envs;
  const body=$('content'),button=$('askSmith'),updates=[],applied=[];
  let live=true;
  env.SmithSidecar={mount({valid,close}){
    return {notify(id,kind){assert.ok(valid());updates.push(kind);},destroy(){},close};
  }};
  const context={body,button,text,valid:()=>live,ready:()=>!$('modal').open,cancel(){live=false;},
    problem:s=>s===text||!s.trim()?'Try again.':'',
    apply:s=>{assert.ok(live);applied.push(s);return true;}};
  result.answer={replacement:markup+' in a garden.'};
  env.SmithWriting.open(context);
  const change=(id,v)=>{$(id).value=v;$(id).oninput();};
  assert.equal(env.document.activeElement,$('smithRequest'));
  assert.ok(!calls.length&&!$('smithWritingSend'));
  change('smithRequest',question);
  const review=async()=>{
    await $('smithWritingPreview').click();
    assert.ok($('smithWritingSend'),$('smithWritingMessage').textContent);
  };
  return {...envs,updates,applied,text,context,review,change,expire(){live=false;}};
}
async function writing(){
  for(const text of ['',markup]){
    const {env,$,calls,review,click,change,applied,verify,result,updates,view}=writer(text);
    if(text)assert.equal($('smithPassage').textContent,text);
    await review();
    assert.equal(calls.length,1);
    const [op,proposal]=calls[0];
    assert.equal(op,'build-preview');
    assert.match(proposal.smith.base,/^[a-f0-9]{64}$/);
    const smith={kind:'instructions',text,base:proposal.smith.base};
    assert.deepEqual(proposal,{mode:'codex',intent:question,smith,fullPrompt:false});
    assert.ok(!JSON.stringify(calls).includes(hidden));
    assert.equal($('smithWritingPrompt').textContent,view.prompt);
    const send=$('smithWritingSend').onclick;
    await send();
    await send();
    assert.deepEqual(calls[1],['build',{...proposal,ticket:view.ticket,material:view.material,confirmed:true,longRequest:false}]);
    assert.equal(calls.length,2);
    assert.deepEqual(updates,['waiting','ready']);
    assert.equal($('smithReplacement').value,result.answer.replacement);
    assert.deepEqual(applied,[]);
    change('smithReplacement','   ');
    assert.ok($('smithApply').disabled);
    change('smithReplacement',' Change. ');
    const apply=$('smithApply').onclick;
    apply();apply();
    assert.deepEqual(applied,[' Change. ']);assert.ok($('content').hidden);
    verify();
  }
}
async function writingGuard(){
  for(const reason of ['change','preview','provider','lost','closed','base','error','malformed','staleApply','hold']){
    const {env,$,calls,review,click,change,applied,verify,result,updates,expire}=writer();
    await review();
    const send=$('smithWritingSend').onclick;
    if(reason==='change')change('smithRequest','Now another edit');
    if(reason==='preview')$('smithWritingPrompt').textContent='Altered';
    if(reason==='provider')env.providerChoice.revision='two';
    const gate=env.send=deferred();
    const submitted=send();
    if(reason==='lost')expire();
    if(reason==='closed')env.SmithWriting.close();
    if(reason==='base')result.base='other';
    if(reason==='malformed')result.answer.replacement+='\r';
    if(reason==='error')gate.reject(Object.assign(Error('No repair'),{status:422,repair:'edge'}));
    else if(reason==='hold')gate.reject(Object.assign(Error('Check usage'),{providerHold:'prior_attempt'}));
    else gate.resolve(copy(result));
    await submitted;
    if(reason==='staleApply'){expire();$('smithApply').onclick();}
    else assert.ok(!$('smithSuggestion')||$('smithSuggestion').hidden,reason);
    if(reason==='closed')assert.deepEqual(updates,['waiting']);
    if(reason==='hold')assert.equal(env.providerChoice.hold,'prior_attempt');
    assert.deepEqual(applied,[]);
    assert.deepEqual(calls.map(x=>x[0]),['change','preview','provider'].includes(reason)?['build-preview']:['build-preview','build']);
    verify();
  }
}
(async()=>{
  for(const check of [writing,writingGuard,busyReturn,keepAnswer,recheckEvidence,checkDisclosure,exact,edits,stale,back,independentQuestions,invalid,blocked,stopping]){
    await check();console.log('Ask Smith · '+check.name+' passed');
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
