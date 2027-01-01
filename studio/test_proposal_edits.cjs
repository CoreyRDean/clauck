'use strict';
// Delayed proposals must never silently win over a newer draft or combine
// two executable changes. No DOM, providers, persistent data or permissions.
const assert=require('node:assert/strict');
require('./web/proposal-edits.js');
const {preview,decisions,checked,equal}=ProposalEdits;
const clone=value=>JSON.parse(JSON.stringify(value));
const base={format:1,version:'1.0.0',name:'Workshop',packages:{},
  nodes:[{id:'idea',kind:'input',label:'Design',out:'text',config:{},x:0,y:0},
    {id:'draft',kind:'script',label:'Plan',out:'text',config:{op:'trim',arg:''},x:270,y:0}],
  edges:[{from:'idea',to:'draft',when:'always',port:'value',type:'text'}]};
const current=clone(base),reply=clone(base);
current.name='Garden';
current.nodes[0].x=40;
current.nodes.push({id:'gate',kind:'human',label:'Review',out:'text',config:{prompt:'Approve?'},x:540,y:0});
current.edges.push({from:'draft',to:'gate',when:'always',port:'value',type:'text'});
reply.nodes[1].label='Plan the encounter';
const snapshot=JSON.stringify([base,current,reply]);
const plan=preview(base,current,reply);
assert.equal(plan.source,current);
assert.equal(plan.target.name,'Garden');
assert.equal(plan.target.nodes[0].x,40);
assert.equal(plan.target.nodes[2].kind,'human');
assert.deepEqual(plan.changes,[{op:'update',id:'draft',fields:{label:'Plan the encounter'}}]);
assert.deepEqual(decisions(current,plan.target),[]);
assert.ok(decisions(current,reply).some(s=>s.includes('removed')));
assert.ok(decisions(current,{...current,edges:base.edges}).some(s=>s.includes('Connections')));
assert.deepEqual(decisions(current,{...current,edges:[...current.edges].reverse()}),[]);
const nested={...base,packages:{p:current},nodes:[{...base.nodes[1],kind:'cycle',config:{pin:'p'}}]};
assert.ok(decisions(nested,base).length);
assert.equal(JSON.stringify([base,current,reply]),snapshot);
assert.equal(preview(base,plan.target,reply).unchanged,true);

const changed=clone(current);
changed.nodes[1].config.arg='different';
assert.match(preview(base,changed,reply).reason,/draft/);
assert.match(preview(base,reply,changed).reason,/draft/);
assert.match(preview(base,current,changed).reason,/Both/);
const renamed=clone(current);
renamed.nodes[1].id='recipient';
assert.match(preview(base,renamed,reply).reason,/draft/);
for(const gate of ['canvas','reply','neither']){
  const left=clone(gate==='canvas'?current:base);
  const right=clone(gate==='reply'?current:base);
  left.name='A';
  right.name='B';
  left.nodes[0].x=10;
  right.nodes[0].x=20;
  left.nodes[1].label='My words';
  right.nodes[1].label='Builder';
  for(const prefer of [false,true]){
    const x=preview(base,left,right,prefer);
    assert.equal(x.conflicts.length,3);
    assert.equal(x.conflicts[2].canvas,'My words');
    assert.equal(x.conflicts[2].reply,'Builder');
    assert.equal(x.target.name,prefer?'B':'A');
    assert.equal(x.target.nodes[0].x,prefer?20:10);
    assert.equal(x.target.nodes[1].label,prefer?'Builder':'My words');
    assert.equal(x.target.nodes.length,gate==='neither'?2:3);
  }
}
(async()=>{
  const calls=[];
  async function api(op,input){
    calls.push(op);
    assert.ok(equal(input.graph,current));
    if(op==='validate')return {digest:'p'};
    assert.equal(input.expected,'p');
    assert.deepEqual(input.changes,plan.changes);
    return {previous:'p',graph:clone(plan.target)};
  }
  assert.deepEqual(await checked(plan,api,()=>true),plan.target);
  assert.deepEqual(calls,['validate','graph-edit']);
  await assert.rejects(checked(plan,api,()=>false),/current/);
  assert.equal(calls.length,2);
  let active=true;
  await assert.rejects(checked(plan,async(op,data)=>{
    active=false;
    return api(op,data);
  },()=>active),/changed/);
  assert.equal(calls.length,3);
  for(const change of [{graph:current},{previous:'older'}]){
    await assert.rejects(checked(plan,async(op,data)=>{
      const result=await api(op,data);
      return op==='graph-edit'?{...result,...change}:result;
    },()=>true),/match/);
  }
  assert.equal(JSON.stringify([base,current,reply]),snapshot);
  console.log('Delayed Builder comparisons passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
