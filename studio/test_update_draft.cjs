// node studio/test_update_draft.cjs — synthetic editor and local draft calls.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');

const text='  Move the check\nnext to Café 🐈  ';
const pin='a'.repeat(64);
const field={value:text,focus(){this.focused=true;},scrollIntoView(){}};
const graph={name:'Sample'};
let busy=false, saves=0;
const editor={
  document:{body:{dataset:{savedDigest:pin}}},window:{},$:()=>field,
  graph,saved:JSON.stringify(graph),snapshot:null,parents:[],locked:false,
  proposal:null,edition:null,repair:null,epoch:1,revision:1,builderEpoch:1,textRevision:1,
  Recovery:{keep:async()=>{saves++;return true;}}
};
const draft=vm.runInNewContext(
  fs.readFileSync(path.join(__dirname,'web/update-draft.js'),'utf8')+'\nUpdateDraft',editor);
editor.window.studioUpdateReadiness=async()=>busy?'busy':draft.readiness();
const check=(action='',attempt='a')=>draft.check(action,attempt);
const offer=async()=>assert.equal(await check(),'resolve-draft');
const blocked=async action=>assert.doesNotMatch(await check(action),/^ready:/);

(async()=>{
  await blocked('discard');
  await offer();
  draft.cancel();
  await blocked('keep');
  await offer();
  draft.focus();
  assert.equal(field.focused,true);
  assert.equal(field.value,text);
  await blocked('discard');
  await offer();
  assert.doesNotMatch(await check('discard','b'),/^ready:/);
  await offer();
  editor.textRevision++;
  await blocked('keep');
  await offer();
  busy=true;
  assert.equal(await check('discard'),'busy');
  busy=false;
  await offer();
  graph.name='edited';
  assert.match(await check('keep'),/Save Graph/);
  graph.name='Sample';
  editor.proposal={name:'proposal'};
  assert.match(await check(),/pending proposal/);
  editor.proposal=null;
  editor.snapshot={graph,saved:editor.saved,parents:[],locked:false,intent:text};
  assert.match(await check(),/main graph/);
  editor.snapshot=null;
  await offer();
  assert.equal(await check('discard'),'ready:'+pin);
  assert.equal(saves,0);
  await offer();
  assert.equal(await check('keep'),'ready:'+pin);
  assert.equal(saves,1);
  await blocked('keep');
  assert.equal(saves,1);
  for(const fail of [
    async()=>false,
    async()=>{throw Error('Conflict');},
    async()=>{busy=true;return true;},
    async()=>{editor.epoch++;return true;}
  ]){
    editor.Recovery.keep=fail;
    await offer();
    await blocked('keep');
    busy=false;
  }
  assert.equal(field.value,text);
  field.value='  ';
  await offer();
  field.value='';
  await blocked('discard');
  assert.equal(await check(),'ready:'+pin);
  console.log('Update draft checks passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
