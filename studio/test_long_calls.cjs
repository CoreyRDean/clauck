'use strict';
// Run with node test_long_calls.cjs. Synthetic Inbox rows, no server or clock.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const script=file=>fs.readFileSync(require.resolve('./web/'+file+'.js'),'utf8');
const elements=new Map(),calls=[],opened=[],moves=[],notifications=[];
let strip,html,answer,read;
class Element {
  constructor(tag){
    this.tag=tag;
    this.children=[];
    this.classList={add(){},toggle(){}};
    this.textContent='';
    this.isConnected=true;
  }
  append(...nodes){this.children.push(...nodes);}
  contains(n){return n===this||this.children.some(c=>c.contains(n));}
  after(node){strip=node;node.parentNode=this;}
  setAttribute(k,v){this[k]=v;}
  matches(){return this.tag==='input';}
  focus(){document.activeElement=this;}
  click(){assert.ok(!this.hidden&&!this.disabled,this.textContent);this.focus();return this.onclick();}
}
function $(id){
  if(!elements.has(id)) elements.set(id,new Element('button'));
  return elements.get(id);
}
let cogOpen=false;
const cogDialog={tagName:'DIALOG',insertBefore(node,content){assert.equal(content,$('content'));node.parentNode=this;}};
const document={body:new Element('body'),createElement:tag=>new Element(tag),getElementById:$,
  querySelector:q=>['dialog[open] #cogEditor','dialog[open] #smithPanel'].includes(q)?(cogOpen?{closest:()=>cogDialog}:null):q==='body > header'?$('header'):$('modal').open?$('modal'):null};
const input=new Element('input');
const row={id:'a'.repeat(32),node:'nested/agent',label:'Check <draft>',attempt:2,nonce:'N1',
  seconds:120,quietSeconds:18,waiting:false,stopping:'',checking:false};
const data={items:[],warnings:[],runs:[],failures:[]};
const env={document,$,guard:f=>f,acting:false,drag:false,run:null,
  icon:()=>'',esc:s=>String(s).replaceAll('<','&lt;'),button:()=>'',click:(id,fn)=>$(id).onclick=fn,
  modal(title,body){$('modal').open=true;html=body;$('content').firstChild={};},
  closeModal(){$('modal').open=false;},notify:msg=>notifications.push(msg),finishInspectorEdit:()=>true,
  async openRun(id,accept){
    if(read) await read;
    const r={id,states:{[row.node]:{attempts:row.attempt}}};
    if(accept(r)){opened.push(id);env.run=r;}
  },
  RunInspector:{receive(){},manual(){},move:node=>moves.push(node),showStep(){}},
  api:async(op,arg)=>{
    if(op==='inbox')return data;
    assert.equal(op,'long-call');
    calls.push({...arg});
    if(answer)return answer(arg);
    return {call:{...row,waiting:arg.choice==='wait',stopping:arg.choice==='wait'?'':arg.choice}};
  }};
const inbox=vm.runInNewContext(script('long-calls')+'\n'+script('inbox')+'\nInbox',env);
const poll=async rows=>{
  data.waitingCalls=rows;
  inbox.follow('other');
  await new Promise(setImmediate);
};
const buttons=()=>strip.children[2].children;
function button(text){
  const b=buttons().find(b=>!b.hidden&&b.textContent===text);
  assert.ok(b,text);return b;
}
const body=()=>strip.children[1].children.filter(c=>!c.hidden).map(c=>c.textContent).join(' ');
(async()=>{
  input.focus();
  await poll();
  await poll([{...row,seconds:119}]);
  assert.equal(strip,undefined);
  $('modal').open=true;
  await poll([row]);
  assert.equal($('modal').open,true);
  assert.equal(document.activeElement,input);
  assert.equal($('inboxCount').textContent,'1');
  assert.match(body(),/Check <draft>.*2m 00s.*nested\/agent.*Attempt 2/);
  const announcement=strip.children[0];
  assert.equal(announcement.role,'status');
  const first=announcement.textContent;
  await poll([{...row,seconds:122,quietSeconds:20}]);
  assert.equal(announcement.textContent,first);
  assert.equal(document.activeElement,input);
  $('modal').open=false;
  assert.deepEqual(calls,[]);
  await button('Keep waiting').click();
  assert.deepEqual(calls,[{id:row.id,node:row.node,attempt:2,nonce:'N1',choice:'wait'}]);
  const waiting={...row,waiting:true};
  await poll([row]); // In-flight snapshot cannot revoke Keep waiting.
  button('Review');
  await poll([waiting]);
  assert.equal($('inboxCount').textContent,'0');
  button('Review').click();
  button('Abort attempt…').click();
  assert.match(body(),/cost may be unknown/i);
  assert.equal(document.activeElement,button('Back'));
  assert.equal(env.LongCalls.engaged(),true);
  env.run={id:'other'};
  data.items=[{id:'other',node:'gate',token:'choice',name:'Another run'}];
  await poll([waiting]);
  assert.equal($('modal').open,false);
  assert.equal(document.activeElement,button('Back'));
  env.run=null;
  data.items=[];
  strip.onkeydown({key:'Escape',preventDefault(){},stopPropagation(){}});
  assert.equal(document.activeElement,button('Abort attempt…'));
  assert.equal(calls.length,1);
  button('Minimize').click();
  button('Review');
  await inbox.show();
  assert.match(html,/Check &lt;draft>/);
  assert.doesNotMatch(html,/inbox is clear|<draft>|N1/);
  $('longRequest0').click();
  assert.equal($('modal').open,false);
  button('Abort attempt…').click();
  await button('Stop this attempt').click();
  assert.equal(calls.at(-1).choice,'abort');
  assert.deepEqual(opened,[]);
  assert.match(body(),/Stopping/);
  assert.deepEqual(buttons().filter(b=>!b.hidden).map(b=>b.textContent),['Open run']);
  await poll([{...row,checking:true}]);
  assert.match(body(),/Checking result/);
  assert.deepEqual(buttons().filter(b=>!b.hidden),[]);
  await poll([row]); // A delayed older status cannot re-enable stop.
  assert.deepEqual(buttons().filter(b=>!b.hidden),[]);
  await poll([]);
  assert.equal(strip.hidden,true);
  await poll([row]);
  button('Retry…').click();
  assert.match(body(),/confirm again/);
  assert.equal(calls.length,2);
  await button('Stop and review in Runs').click();
  assert.equal(calls.at(-1).choice,'retry');
  assert.deepEqual(opened,[row.id]);
  assert.deepEqual(moves,[row.node]);
  await poll([]);
  await poll([row]);
  button('Retry…').click();
  await poll([{...row,nonce:'N2'}]);
  assert.equal(buttons().some(b=>b.textContent==='Stop and review in Runs'&&!b.hidden),false);
  assert.equal(calls.length,3);
  const other={...row,id:'b'.repeat(32),nonce:'other'};
  await poll([waiting,other]);
  assert.match(body(),/bbbbbbbb/);
  button('Next · 2 of 2').click();
  assert.match(body(),/aaaaaaaa/);
  await poll([]);
  await poll([row]);
  let release;
  answer=()=>new Promise(resolve=>{release=resolve;});
  button('Retry…').click();
  const stop=button('Stop and review in Runs');
  const pending=stop.click();
  assert.equal(stop.disabled,true);
  await stop.onclick();
  assert.equal(calls.length,4);
  $('modal').open=true;
  input.focus();
  await poll([]);
  release({call:{...row,stopping:'retry'}});
  await pending;
  assert.equal(strip.hidden,true);
  assert.equal(document.activeElement,input);
  assert.equal($('modal').open,true);
  assert.equal(opened.length,1);
  $('modal').open=false;
  await poll([row]);
  answer=async()=>{throw Error('Stale attempt');};
  await button('Keep waiting').click();
  assert.match(body(),/Stale attempt/);
  button('Retry…').click();
  answer=null;
  read=new Promise(resolve=>{release=resolve;});
  const navigating=button('Stop and review in Runs').click();
  await new Promise(setImmediate);
  input.focus();
  release();
  await navigating;
  assert.equal(opened.length,1);
  assert.equal(document.activeElement,input);
  await poll();
  assert.equal(strip.hidden,true);
  // A completed run can arrive before the next Inbox poll. A late poll must
  // never resurrect an old action or remove a different active call.
  const current={id:row.id,states:{[row.node]:{status:'running',attempts:2}}};
  env.run=current;
  await poll([row]);
  assert.equal(strip.hidden,false);
  const finished={id:row.id,states:{[row.node]:{status:'completed',attempts:2}}};
  env.run=finished;
  inbox.observeRun(finished);
  assert.equal(strip.hidden,true);
  assert.equal($('inboxCount').textContent,'0');
  await poll([row]);
  assert.equal(strip.hidden,true);
  const unrelated={...row,id:'unrelated',nonce:'else'};
  const later={...row,nonce:'later',attempt:3};
  await poll([row,later,unrelated]);
  assert.equal(env.LongCalls.rows().length,2);
  assert.equal(env.LongCalls.rows()[0].nonce,'later');
  button('Abort attempt…').click();
  const retried={id:row.id,states:{[row.node]:{status:'running',attempts:4}}};
  env.run=retried;
  inbox.observeRun(retried);
  assert.equal(env.LongCalls.rows().length,1);
  assert.equal(env.LongCalls.rows()[0].nonce,'else');
  assert.equal(button('Abort attempt…').disabled,false);
  assert.equal($('inboxCount').textContent,'1');
  await poll([]);
  const draft={...row,kind:'builder',node:'repair',label:'Builder repair',id:'public',nonce:'watch'};
  // Presentation only. The Cog dialog and stop action still use original monitor rows.
  for(const [label,display] of [['Workflow Builder','Smith · Cycle'],['Cog Builder','Smith · Cog'],
                              ['Ask Smith','Ask Smith'],['Builder repair','Smith · Repair'],['Other Builder','Other Builder']]){
    const sample={...draft,label,nonce:label};
    cogOpen=true;
    await poll([sample]);
    assert.equal(strip.parentNode,['Cog Builder','Ask Smith'].includes(label)?cogDialog:$('header'));
    cogOpen=false;
    env.LongCalls.place();
    assert.equal(strip.parentNode,$('header'));
    assert.ok(body().includes(display),body());
    assert.ok(announcement.textContent.includes(display));
    assert.equal(env.LongCalls.rows()[0].label,label);
    await inbox.show();
    assert.ok(html.includes('<strong>'+display+'</strong>'));
    assert.match(html,/Smith request/);
    env.closeModal();
    await poll([]);
    await poll([{...row,label,id:'user-step',nonce:label}]);
    assert.ok(body().includes(label),body());
    await inbox.show();
    assert.ok(html.includes('<strong>'+label+'</strong>'));
    assert.doesNotMatch(html,/Smith request/);
    env.closeModal();
    await poll([]);
  }
  const stops=[],openedBefore=opened.length;
  let revealed=0;
  env.BuilderFixes={stopFor:id=>{stops.push(id);return true;}};
  env.BuilderDock={open:()=>revealed++};
  answer=async arg=>({call:{...draft,waiting:arg.choice==='wait',stopping:arg.choice==='wait'?'':arg.choice}});
  await poll([draft]);
  assert.doesNotMatch(body(),/Run |public/);
  await button('Keep waiting').click();
  assert.deepEqual(stops,[]);
  button('Review').click();
  button('Retry…').click();
  button('Back').click();
  assert.deepEqual(stops,[]);
  button('Retry…').click();
  assert.match(body(),/hold in Smith.*will not resend/);
  await button('Stop and review in Smith').click();
  assert.match(body(),/Check Smith before sending/);
  assert.deepEqual(stops,['public']);
  assert.equal(revealed,1);
  assert.equal(opened.length,openedBefore);
  assert.equal(calls.at(-1).choice,'retry');
  assert.equal(buttons().some(b=>!b.hidden&&b.textContent==='Open run'),false);
  await poll([]);
  console.log('Long requests · Inbox, timing, confirmation, settlement and focus passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
