// Exercise the Inbox navigation boundary without opening a real workspace.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require.resolve('./web/inbox.js'),'utf8');
const document={body:{}},elements=new Map(),opened=[],calls=[];
function $(id){
  if(!elements.has(id)) elements.set(id,{classList:{add(){},toggle(){},contains(){return true;}},
    focus(){document.activeElement=this;},matches(){return false;},setAttribute(k,v){this[k]=v;}});
  return elements.get(id);
}
const runs=['latest','older','held'].map((id,i)=>({id,seq:5,when:500-i,name:'Cycle <A>',digest:i<2?'a':'b'}));
const failure=(id,node,reason)=>({id,node,seq:5,reason,status:'failed',label:'Check <title>'});
const failures=[failure('latest','left/round:1/check','revision'),failure('latest','right/check','failed'),
  failure('older','check','revision'),failure('held','agent','blocked')];
const data={runs,failures,items:[{id:'latest',node:'human',token:'decision',label:'Approve',name:'Question',prompt:'Ready?'}],warnings:[]};
let html,delay;
const env={document,$,run:null,acting:false,drag:false,guard:f=>f,
  esc:s=>String(s).replaceAll('<','&lt;'),icon:()=>'',button:()=>'',click:(id,fn)=>$(id).onclick=fn,
  RunInspector:{receive(){},openFailure:async t=>opened.push(t)},
  modal(title,body){$('modal').open=true;html=body;$('content').firstChild={};},
  closeModal(){$('modal').open=false;$('content').firstChild=null;},
  api:async op=>{calls.push(op);assert.equal(op,'inbox');if(delay) await delay;return data;}};
const inbox=vm.runInNewContext(source+'\nInbox',env);
(async()=>{
  // A sibling approval must not cover the failed step on a followed run.
  env.run={id:'latest'};
  inbox.follow('latest');
  await new Promise(setImmediate);
  assert.equal(opened.length,0);
  assert.equal($('modal').open,undefined);
  await inbox.show();
  // Each unresolved run counts independently, even with the same graph digest.
  assert.equal($('inboxCount').textContent,'4');
  assert.match($('inbox')['aria-label'],/3.*1/);
  assert.ok(html.indexOf('left/round:1/check')>=0&&html.indexOf('left/round:1/check')<html.indexOf('Approve'));
  assert.match(html,/Check &lt;title>/);
  assert.doesNotMatch(html,/<title>|<A>/);
  assert.match(html,/older[\s\S]*<details[\s\S]*Replay blocked/i);
  await $('failure1').onclick();
  assert.deepEqual(opened.map(t=>[t.id,t.node,t.seq]),[['latest','right/check',5]]);
  assert.equal($('modal').open,false);
  await inbox.show();
  failures[0]={...failures[0],seq:6};
  runs[0].seq=6;
  failures[1]={...failures[1],seq:6};
  // A background refresh warns without replacing the focused row.
  const old=$('failure0').onclick;
  $('inboxUpdate').hidden=true;
  inbox.follow('latest');
  await new Promise(setImmediate);
  assert.equal($('inboxUpdate').hidden,false);
  assert.equal($('failure0').onclick,old);
  await $('failure0').onclick();
  assert.equal(opened.length,1);
  assert.equal($('modal').open,true);
  assert.match(html,/This run changed/i);
  await $('failure0').onclick();
  assert.equal(opened.at(-1).seq,6);
  await inbox.show();
  let release;
  delay=new Promise(resolve=>release=resolve);
  const pending=$('failure1').onclick();
  await inbox.dismiss();
  release();
  await pending;
  assert.equal(opened.length,2);
  assert.equal($('modal').open,false);
  env.run={id:'older'};
  await inbox.show();
  assert.equal($('inboxCount').textContent,'4');
  assert.ok(html.indexOf('older</small>')<html.indexOf('latest</small>'));
  env.run=null;
  failures.splice(0,2);
  data.items=[];
  await inbox.show();
  assert.equal($('inboxCount').textContent,'1');
  assert.match(html,/blocked/i);
  assert.doesNotMatch(html,/inbox is clear/i);
  await $('failure1').onclick();
  assert.equal(opened.at(-1).reason,'blocked');
  failures.length=0;
  await inbox.show();
  assert.match(html,/inbox is clear/i);
  assert.deepEqual([...new Set(calls)],['inbox']);
  const posted=[];
  env.webkit={messageHandlers:{studioCount:{postMessage:n=>posted.push(n)}}};
  runs.push({id:'complete',seq:7,digest:'seal',name:'Same name',version:'2.0.1',status:'completed',when:99});
  data.finished=[{id:'complete',ticket:'current',unread:true}];
  await inbox.show();
  assert.equal(posted.at(-1),0);
  assert.equal($('inboxFinished').textContent,'1 finished');
  assert.equal($('inboxReview').hidden,true);
  assert.doesNotMatch($('inbox')['aria-label'],/decisions?|review/);
  assert.match(html,/v2\.0\.1/);
  data.items=Array.from({length:13},(_,i)=>({id:'latest',node:'step'+i,label:'Review',token:String(i),
    name:'Review',prompt:'Use the draft.',mode:'approval'}));
  await inbox.show();
  assert.equal(posted.at(-1),13);
  assert.equal($('inboxCount').textContent,'13');
  assert.match($('inbox')['aria-label'],/13 to review.*1 finished/);
  let answer={id:'complete',digest:'seal',events:[{seq:7}],status:'completed'};
  env.openRun=async(id,accept)=>{assert.equal(id,'complete');if(accept(answer))env.run=answer;};
  for(const changes of [{id:'new'},{digest:'old'},{events:[{seq:8}]},{status:'halted'},
      {needsRecovery:true},{needsBaseline:'unknown'},{workerSettling:true}]){
    const original=answer;answer={...original,...changes};
    await $('finished0').onclick();
    assert.equal(env.run,null);
    assert.equal($('modal').open,true);
    assert.match(html,/result changed/);
    answer=original;
  }
  data.warnings=['Missing journal'];
  await inbox.show();
  assert.match($('inbox')['aria-label'],/Partial/);
  const read=[];
  env.api=async(op,t)=>{
    if(op==='inbox')return data;
    assert.equal(op,'notice-read');
    assert.equal(t.ticket,'current');
    read.push(t.id);data.finished[0].unread=false;
  };
  await $('markFinished').onclick();
  assert.deepEqual(read,['complete']);
  assert.equal(posted.at(-1),13);
  assert.equal($('inboxFinished').hidden,true);
  assert.match(html,/ticket12/);
  // When a plan becomes a human decision, a concurrent poll owns the newest
  // ticket. Neither response order may reveal the old plan in a fresh list.
  const frame=(label,mode)=>({runs,failures:[],warnings:[],items:[{
    id:'latest',node:mode==='dynamic'?'build':'accept',token:mode,
    label,name:'Example',mode,prompt:'Ready?'
  }]});
  const oldPlan=frame('Old plan','dynamic'),result=frame('New result','approval');
  const tick=()=>new Promise(setImmediate),reads=[];
  env.api=op=>{
    assert.equal(op,'inbox');
    return new Promise(resolve=>reads.push(resolve));
  };
  for(const newerFirst of [false,true]){
    inbox.follow('other');
    reads.shift()(oldPlan);
    await tick();
    env.closeModal();html='';
    const show=inbox.show(),manual=reads.shift();
    inbox.follow('other');
    const background=reads.shift();
    if(newerFirst) background(result);
    else manual(result);
    await tick();
    assert.doesNotMatch(html,/Old plan/);
    if(newerFirst) manual(oldPlan);
    else background(result);
    await show;
    assert.match(html,/New result/);
    assert.doesNotMatch(html,/Old plan/);
    assert.equal(reads.length,0);
  }
  // Do not replace a different dialog that opened during the newer request.
  env.closeModal();
  const interrupted=inbox.show();
  inbox.follow('other');
  reads.shift()(oldPlan);
  await tick();
  env.modal('Elsewhere','Unsaved text');
  reads.shift()(result);
  await interrupted;
  assert.equal(html,'Unsaved text');
  console.log('Inbox failure navigation passed');
})();
