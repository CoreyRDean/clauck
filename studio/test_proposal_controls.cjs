'use strict';
const assert=require('node:assert/strict'), vm=require('node:vm'), fs=require('node:fs');
const test=require('node:test');
const source=fs.readFileSync(process.argv[2]||__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,'');
function fixture(){
  const controls=new Map(), copies=[], requests=[], notices=[];
  const thread={
    set innerHTML(html){
      this.html=html;
      for(const item of controls.values()) item.isConnected=false;
      controls.clear();
      for(const [,id] of html.matchAll(/ id="([^"]+)"/g)) controls.set(id,{id,isConnected:true});
    }
  };
  const fixed={thread,send:{disabled:false},mode:{value:'codex'},intent:{value:''}};
  const get=id=>fixed[id]||controls.get(id);
  const context=vm.createContext({window:{addEventListener(){}},location:{},sessionStorage:{getItem(){}},
    document:{getElementById:get},GraphLibrary:{duplicate:(...args)=>copies.push(args)},requests,notices,
    CycleEditor:{track(){},refresh(){}}});
  const run=code=>vm.runInContext(code,context);
  run(source);
  run(`
    render=fit=queueDraftCheck=()=>{};
    notify=msg=>notices.push(msg);
    api=op=>{requests.push(op); throw Error('Unexpected request');};
    graph.name='Original';
    builderUpdate={id:'child',pin:'b'.repeat(64)};
    proposal={...copy(graph),name:'Revision'};
    thread();
  `);
  return {run,copies,requests,notices,click:item=>item.onclick({target:item,currentTarget:item}),get};
}
test('Discard drops the pending Cycle update from future requests',async()=>{
  const {run,click,get,requests,notices}=fixture();
  assert.equal(run("builderRequest('edit','codex').graph.name"),'Revision');
  assert.equal(run("builderRequest('edit','codex').update"),undefined);
  await click(get('discard'));
  assert.equal(run('proposal'),null);
  assert.equal(run("builderRequest('next','codex').update"),undefined);
  assert.equal(run("builderRequest('next','codex').graph.name"),'Original');
  assert.equal(run('builderUpdate'),null);
  assert.equal(get('apply'),undefined);
  assert.deepEqual([requests,notices],[[],[]]);
});
test('Copy dispatches the proposal without applying it. Apply creates one undo entry',async()=>{
  const {run,click,get,copies,requests,notices}=fixture();
  const original=run('graph'), revision=run('proposal');
  await click(get('copyProposal'));
  assert.deepEqual(copies,[[revision,false,true]]);
  assert.equal(run('graph'),original);
  await click(get('apply'));
  assert.equal(run('graph'),revision);
  assert.equal(run('past.length'),1);
  assert.equal(run('past[0].graph.name'),'Original');
  assert.equal(run('proposal'),null);
  assert.equal(run('builderUpdate'),null);
  assert.deepEqual([requests,notices],[[],[]]);
});
for(const id of ['apply','copyProposal','discard']){
  test('Detached '+id+' cannot act on a replacement proposal',async()=>{
    const {run,click,get,copies,requests}=fixture();
    const stale=get(id), original=run('graph');
    run("proposal={...copy(graph),name:'Replacement'};thread()");
    const next=run('proposal');
    assert.equal(stale.isConnected,false);
    await click(stale);
    assert.equal(run('graph'),original);
    assert.equal(run('proposal'),next);
    assert.deepEqual([copies,requests],[[],[]]);
    await click(get('apply'));
    assert.equal(run('graph'),next);
    assert.equal(run('past.length'),1);
    assert.deepEqual(requests,[]);
  });
}
test('A failed request keeps the earlier proposal. Busy controls cannot change it',async()=>{
  const {run,get,click,copies,requests}=fixture();
  const original=run('graph'), prior=run('proposal');
  let reject;
  const failure=new Promise((_,fail)=>{reject=fail;});
  run('api=op=>{requests.push(op);return window.failure};resetDraftCheck=()=>{}');
  run('window').failure=failure;
  get('mode').value='local';
  Object.assign(get('intent'),{value:'Revise again',style:{}});
  const sending=run('build({preventDefault(){}})');
  assert.equal(get('send').disabled,true);
  for(const id of ['apply','copyProposal','discard']){
    assert.equal(get(id).disabled,true);
    await click(get(id));
    assert.equal(run('proposal'),prior);
    assert.equal(run('graph'),original);
  }
  reject(Error('Synthetic failure'));
  await sending;
  assert.deepEqual(requests,['build']);
  assert.equal(get('send').disabled,false);
  assert.equal(get('intent').value,'Revise again');
  assert.match(get('thread').html,/Earlier proposal/i);
  assert.equal(run('proposal'),prior);
  assert.deepEqual(copies,[]);
  await click(get('apply'));
  assert.equal(run('graph'),prior);
});
test('Dismiss a pending question without including it in the next request',async()=>{
  const {run,get,click,requests}=fixture();
  run("proposal=null;messages=[['Question','Which version?','Choose a version']];thread()");
  assert.match(run("builderRequest('two','codex').intent"),/Which version/);
  assert.ok(get('dismissQuestion'),'A pending question must have a dismissal control');
  await click(get('dismissQuestion'));
  assert.equal(run("builderRequest('next','codex').intent"),'next');
  assert.equal(run("builderRequest('next','codex').update"),undefined);
  assert.equal(get('dismissQuestion'),undefined);
  assert.deepEqual(requests,[]);
});
test('Reject a changed context even if the proposal object is unchanged',async()=>{
  for(const change of ['thread()','epoch++','revision++','builderEpoch++']){
    const {run,get,click,copies,requests}=fixture();
    const before=run('proposal'), old=get('copyProposal');
    run(change);
    await click(old);
    assert.deepEqual([copies,requests],[[],[]],change);
    assert.equal(run('proposal'),before);
  }
});
test('Discard clears the pending question and attachment. Old controls cannot dismiss a new question',async()=>{
  const {run,get,click,requests}=fixture();
  run("messages=[['Question','Which field?','Prior',null,{instructions:'Choose',raw:'Synthetic attachment'},revision]];thread()");
  assert.match(run("builderRequest('name','codex').intent"),/Synthetic attachment/);
  const stale=get('dismissQuestion');
  await click(get('discard'));
  assert.equal(run("builderRequest('fresh','codex').intent"),'fresh');
  assert.equal(run("builderRequest('fresh','codex').update"),undefined);
  assert.equal(get('dismissQuestion'),undefined);
  run("messages.push(['Question','New question','New request']);thread()");
  await click(stale);
  assert.match(run("builderRequest('answer','codex').intent"),/New question/);
  assert.deepEqual(requests,[]);
});
