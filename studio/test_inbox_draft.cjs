// node studio/test_inbox_draft.cjs — local promises only.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'web/inbox.js'),'utf8');
const version='a'.repeat(64), next='b'.repeat(64);
const values={z:['one','two'],a:false};
const remote={digest:'sample',draftVersion:version,draft:{note:'first',values:{a:false,z:['one','two']}}};

function setup(read,write=async()=>{throw Error('Lost reply');}){
  const ticket={id:'run',node:'form',token:'request'};
  const session={ticket,dirty:true,generation:0,view:{isForm:true,digest:'sample',draftVersion:''}};
  const controls={note:{value:'first'},modal:{setAttribute(){}},stale:{hidden:true}};
  const calls=[];
  const context={
    $:id=>controls[id]??={},
    document:{activeElement:{}},Forms:{raw:()=>values},
    same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),
    api:async(op,data)=>{
      calls.push({op,data});
      if(op==='defer') return write(data);
      assert.equal(op,'decision');
      return read();
    }
  };
  const inbox=vm.runInNewContext(source.replace('return {init,show,',
    'return {saveHere,activate:s=>active=s,init,show,')+'\nInbox',context);
  inbox.activate(session);
  return {session,controls,calls,save:()=>inbox.saveHere(session)};
}

(async()=>{
  const normal=setup(null,async()=>({draftVersion:version}));
  await normal.save();
  assert.deepEqual(normal.calls.map(x=>x.op),['defer']);
  assert.equal(normal.session.dirty,false);

  const malformed=setup(()=>null,async()=>({draftVersion:'invalid'}));
  await assert.rejects(malformed.save(),/not confirmed/);
  assert.equal(malformed.session.dirty,true);
  assert.equal(malformed.session.view.draftVersion,'');

  const recovered=setup(()=>remote);
  await recovered.save();
  assert.deepEqual(recovered.calls.map(x=>x.op),['defer','decision']);
  assert.deepEqual({...recovered.calls[1].data},recovered.session.ticket);
  assert.equal(recovered.session.view.draftVersion,version);
  assert.equal(recovered.session.dirty,false);
  assert.equal(recovered.controls.saveDraft.hidden,true);

  for(const other of [
    {...remote,draftVersion:'invalid'}, {...remote,digest:'changed'}, {...remote,draftVersion:''},
    {...remote,draft:{note:'other',values}},
    {...remote,draft:{note:'first',values:{a:false,z:['two','one']}}},
    {...remote,draft:{note:'first',values:{...values,extra:null}}},
    null
  ]){
    const conflict=setup(()=>{if(!other) throw Error('Offline');return other;});
    await assert.rejects(conflict.save(),/Lost reply/);
    assert.equal(conflict.session.view.draftVersion,'');
    assert.equal(conflict.session.dirty,true);
    assert.equal(conflict.controls.saveDraft.disabled,false);
    assert.deepEqual(conflict.calls.map(x=>x.op),['defer','decision']);
  }

  let finish;
  const pending=new Promise(resolve=>{finish=resolve;});
  const edited=setup(()=>pending,async data=>{
    if(data.draftVersion===version) return {draftVersion:next};
    throw Error('Lost reply');
  });
  const first=edited.save();
  await edited.save();
  edited.controls.note.value='second';
  finish(remote);
  await assert.rejects(first,/changed while saving/);
  assert.equal(edited.session.dirty,true);
  assert.equal(edited.session.view.draftVersion,version);
  await edited.save();
  assert.equal(edited.session.dirty,false);
  assert.equal(edited.session.view.draftVersion,next);
  assert.deepEqual(edited.calls.map(x=>x.op),['defer','decision','defer']);
  assert.equal(edited.calls[2].data.draft.note,'second');
  console.log('Inbox draft recovery passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
