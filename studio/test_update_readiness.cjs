// Exercise the native update callback with the actual draft store and synthetic API replies.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const read=file=>fs.readFileSync(__dirname+'/web/'+file,'utf8');
const source=read('studio.js');
function section(start,end){
  const i=source.indexOf(start),j=source.indexOf(end,i);
  assert(i>=0&&j>i,start);
  return source.slice(i,j);
}
const pin='1'.repeat(64), graph={name:'Sample'}, past=[];
const fields={intent:{value:'Unsent'},mode:{value:'codex'},send:{disabled:false},modal:{open:false}};
let decision=false,accepted=true,busy=false,savedDraft=null,duringRead=null,writes=0;
const state={
  window:{},document:{body:{dataset:{savedDigest:pin}}},$:id=>fields[id],
  graph,past,saved:JSON.stringify(graph),parents:[],snapshot:null,locked:false,proposal:null,
  edition:null,repair:null,messages:[],epoch:1,revision:1,textRevision:1,builderEpoch:1,
  preparingBuilder:false,pendingWrites:0,saving:false,inspectorDraft:null,
  finishInspectorEdit:()=>accepted,Inbox:{dirty:()=>decision},CycleEditor:{active:()=>false},
  same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),
  async api(op,data){
    if(op==='update-readiness'){duringRead?.();return {busy};}
    if(op==='draft-load') return savedDraft||{pin,graph:null,version:null};
    assert.equal(op,'draft-save');
    writes++;
    return savedDraft={...data,version:'v1'};
  }
};
const {update,json}=vm.runInNewContext([
  read('recovery.js'),read('update-draft.js'),section('const jsonDrafts=', 'function jsonBadge('),
  section('window.studioUpdateReadiness=', 'function init('),
  '({update:UpdateDraft,json:jsonDrafts})'
].join('\n'),state);
const check=(action='')=>update.check(action,'one');
const blocked=async(action='')=>assert.doesNotMatch(await check(action),/^(ready:|resolve-draft)/);
(async()=>{
  assert.equal(await check(),'resolve-draft');
  decision=true;await blocked('discard');decision=false;
  accepted=false;await blocked();accepted=true;
  duringRead=()=>{state.inspectorDraft={};};
  await blocked();state.inspectorDraft=null;duringRead=null;
  for(const key of ['pendingWrites','preparingBuilder','saving']){
    state[key]=true;await blocked();state[key]=false;
  }
  state.window.studioSaveFailed=true;await blocked();state.window.studioSaveFailed=false;
  busy=undefined;await blocked();busy=false;
  const parent={past:[],graph,saved:state.saved,locked:false};
  state.snapshot={...parent,parents:[parent]};
  duringRead=()=>json.set(parent.past,{raw:'{'});
  assert.match(await check(),/JSON/);
  duringRead=null;json.delete(parent.past);state.snapshot=null;
  state.messages=[['Question','Clarify','Original',null,{raw:'Attachment'}]];
  await blocked();
  state.messages=[['Error','Unsent','Reply',{question:state.messages[0]}]];
  await blocked();state.messages=[];
  state.locked=true;await blocked();state.locked=false;
  state.parents=[parent];assert.match(await check(),/child graph/);state.parents=[];
  state.proposal={};await blocked();state.proposal=null;
  graph.name='Changed';
  assert.equal(await check(),'resolve-graph');
  busy=true;await blocked('discard');busy=false;
  assert.equal(await check(),'resolve-graph');
  state.edition={};await blocked('discard');state.edition=null;
  assert.equal(await check(),'resolve-graph');
  state.repair={};await blocked('discard');state.repair=null;
  assert.equal(await check(),'resolve-graph');
  state.builderEpoch++;await blocked('discard');
  graph.name='Sample';
  assert.equal(await check(),'resolve-draft');
  duringRead=()=>update.cancel();await blocked('keep');duringRead=null;
  assert.equal(writes,0);
  assert.equal(await check(),'resolve-draft');
  assert.equal(await check('keep'),'ready:'+pin);
  assert.equal(savedDraft.intent,fields.intent.value);
  assert.equal(writes,1);
  await blocked('discard');
  fields.intent.value='';
  assert.equal(await check(),'ready:'+pin);
  console.log('Update callback and draft checks passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
