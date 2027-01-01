'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function fixture() {
  const calls = [];
  const el = {modal:{open:false}, intent:{value:''}};
  const actions = new Map();
  const state = {calls, el, actions, draft:false};
  function clear(){
    for(const id of actions.keys()) el[id].isConnected=false;
    actions.clear();
  }
  const context = {
    $:id=>el[id], icon:()=>'', tile:()=>'', esc:value=>String(value).replaceAll('<','&lt;'),
    notify:text=>state.warning=text,
    modal(title, body){
      clear();
      state.body=body;
      el.modal.open=true;
      for(const [,id] of body.matchAll(/<button type="button" id="([^"]+)"/g)){
        el[id]={isConnected:true, focus:()=>state.focus=id};
        actions.set(id,null);
      }
      el.content={querySelector:()=>el[actions.keys().next().value]};
    },
    closeModal(){ clear(); el.modal.open=false; },
    click(id, fn){ assert(actions.has(id)); actions.set(id,fn); }
  };
  const welcome = vm.runInNewContext(fs.readFileSync(__dirname+'/web/welcome.js','utf8')+'\nStudioWelcome',context);
  const options={hasDraft:()=>state.draft, currentName:'<private>'};
  for(const key of ['example','blank','describe','library','importFile','resume']){
    options[key]=()=>{assert(!el.modal.open); calls.push(key);};
  }
  state.show=overrides=>welcome.show({...options,...overrides});
  return state;
}

for(const [label,key] of [['Example','example'],['Blank','blank'],['Library','library'],['Import','importFile']]){
  const f=fixture();
  assert(f.show());
  assert.equal(f.focus,'welcomeExample');
  assert.match(f.body,/Offline example/);
  assert.match(f.body,/Start run/);
  assert(!f.body.includes('<private>'));
  assert(!f.show());
  assert.deepEqual(f.calls,[]);
  const choose=f.actions.get('welcome'+label);
  assert.equal(typeof choose,'function');
  f.draft=true;
  choose();
  assert(f.warning && f.el.modal.open);
  f.draft=false;
  f.el.intent.value='unfinished';
  choose();
  assert.deepEqual(f.calls,[]);
  f.el.intent.value='';
  choose();
  assert.deepEqual(f.calls,[key]);
  assert(f.show());
  choose();
  assert.deepEqual(f.calls,[key]);
  assert(f.el.modal.open);
}
for(const hasDraft of [undefined,()=>true,()=>undefined,()=>{throw Error('unavailable');}]){
  const f=fixture();
  assert(f.show({hasDraft}));
  assert.deepEqual([...f.actions.keys()],['welcomeResume','welcomeDescribe']);
  assert.equal(f.focus,'welcomeResume');
  assert.match(f.body,/Resume draft|Studio could not check for a draft/);
  f.actions.get('welcomeResume')();
  assert.deepEqual(f.calls,['resume']);
}
{
  const f=fixture();
  assert(f.show({blank:undefined}));
  assert(!f.actions.has('welcomeBlank'));
  f.actions.get('welcomeDescribe')();
  assert.deepEqual(f.calls,['describe']);
}

{
  const f=fixture();
  assert(f.show({hasDraft:()=>undefined}));
  assert.match(f.body,/Studio could not check for a draft/);
  assert(!f.body.includes('Resume draft'));
}
{
  const f=fixture();
  f.el.intent.value='unfinished';
  assert(f.show());
  assert.match(f.body,/Resume draft/);
  assert(!f.actions.has('welcomeBlank'));
}
