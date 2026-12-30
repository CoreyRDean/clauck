'use strict';
// Offline control doubles. Never open a transport or call a provider.
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const {test}=require('node:test');
const js=fs.readFileSync(__dirname+'/web/unknown.js','utf8');
const snapshotHash='a'.repeat(64),markerHash='b'.repeat(64),digest='c'.repeat(64);
const ticket='d'.repeat(64),next='e'.repeat(64);
const plan={name:'Three herbs',graphHash:'f'.repeat(64),input:'<input>',expected:'mint',attemptLimit:1,liveAvailable:false,reason:'Hold <active>'};
const pending={clients:{complete:true,apps:0,workers:0,schedulers:0},snapshotHash,markerHash,ticket,plan,expiresAt:101,status:'pending',canConfirm:true,rehearsal:'available'};
const retired={...pending,status:'retired',canConfirm:false,ticket:next};
const base={id:'run',seq:8,digest};
function fixture(replies,change={}){
  const dom={},calls=[];
  let now=100000,focus,html='';
  function inject(markup){
    for(const [id,el] of Object.entries(dom))if(!['unknownPanel','unknownReview','modal'].includes(id)){
      el.isConnected=false;delete dom[id];
    }
    html=markup;
    for(const [tag,id] of markup.matchAll(/<[^>]*?id="(\w+)"[^>]*>/g)){
      dom[id]={isConnected:true,disabled:/ disabled/.test(tag),focus(){focus=id;},scrollIntoView(){}};
    }
  }
  const run={id:'run',digest,events:[{seq:8}],replayBlocked:['a'],
    recoveryReview:{revision:8,candidate:true,holdBinding:'unbound',evidence:{snapshotHash,markerHash},...change}};
  dom.modal={open:false};
  const ctx={window:{},run,runNode:'a',Date:{now:()=>now},$:id=>dom[id],
    button:(id,label)=>'<button id="'+id+'">'+label+'</button>',
    esc:s=>s.replaceAll('<','&lt;'),
    modal(title,s){dom.modal.open=true;inject(s);Object.defineProperty(dom.unknownPanel,'innerHTML',{set:inject});},
    api:async(op,body)=>{calls.push([op,JSON.parse(JSON.stringify(body))]);const item=replies.shift();
      if(item instanceof Error)throw item;return item;}};
  vm.runInNewContext(js,ctx);
  ctx.window.UnknownHold.mount({insertAdjacentHTML:(_,markup)=>inject(markup)},run,'a');
  return {dom,calls,run,open:()=>dom.unknownReview.onclick(),focus:()=>focus,html:()=>html,
    confirm(){dom.unknownClosed.checked=true;dom.unknownClosed.onchange();return dom.unknownRecord.onclick();},
    expire(){now=101000;}};
}
test('only explicit confirmation records, only explicit offline action tries once',async()=>{
  const f=fixture([pending,retired,{mode:'offline',attempts:1,providerCalls:0,output:'<mint>'}]);
  assert.deepEqual(f.calls,[]);
  await f.open();
  assert.equal(f.focus(),'unknownStatus');
  assert.equal(f.dom.unknownClosed.checked,false);
  assert.equal(f.dom.unknownRecord.disabled,true);
  await f.dom.unknownRecord.onclick();
  assert.equal(f.calls.length,1);
  const first=f.dom.unknownRecord;
  const sent=f.confirm();first.onclick();await sent;
  assert.deepEqual(f.calls,[['unknown-preview',base],['unknown-record',{...base,ticket,clientsClosed:true,permanent:true}]]);
  assert(!f.dom.unknownLive.onclick);
  assert.match(f.html(),/aria-disabled="true"/);
  assert(!f.html().includes('<active>'));
  const offline=f.dom.unknownOffline;
  await Promise.all([offline.onclick(),offline.onclick()]);
  assert.deepEqual(f.calls.slice(2),[['unknown-rehearse',{...base,ticket:next}]]);
  assert.match(f.html(),/No provider calls/);
  assert.match(f.html(),/&lt;mint>/);
  assert(!f.dom.unknownOffline);
});
test('decline requires manual refresh, with no carried confirmation',async()=>{
  const f=fixture([pending,Error('Cancelled'),pending]);
  await f.open();await f.confirm();
  assert.equal(f.calls.length,2);assert(!f.dom.unknownOffline);
  await f.dom.unknownRefresh.onclick();
  assert.equal(f.dom.unknownClosed.checked,false);assert(f.dom.unknownRecord.disabled);
});
test('stale context, changed marker and missing permission do not write',async()=>{
  for(const change of [{evidence:null},{holdBinding:'unavailable'},{revision:9},{candidate:false}]){
    const f=fixture([],change);assert(!f.dom.unknownReview);assert(!f.calls.length);
  }
  for(const change of [{markerHash:digest},{canConfirm:false},{expiresAt:100}]){
    const f=fixture([{...pending,...change}]);await f.open();assert(!f.dom.unknownRecord);
  }
  for(const invalidate of [f=>f.expire(),f=>f.run.events.push({seq:9})]){
    const f=fixture([pending]);await f.open();invalidate(f);await f.confirm();
    assert.equal(f.calls.length,1);assert(!f.dom.unknownOffline);
  }
});
test('retired, reserved, completed and contradictory replies cannot retry',async()=>{
  for(const change of [{status:'pending'},{rehearsal:'reserved'},{rehearsal:'completed'},{plan:{...plan,liveAvailable:true}}]){
    const f=fixture([{...retired,...change}],{retired:true,holdBinding:'unavailable',evidence:null});
    await f.open();assert(!f.dom.unknownRecord&&!f.dom.unknownOffline);
  }
  const f=fixture([retired,{mode:'offline',attempts:1,providerCalls:1,output:'x'}],{retired:true});
  await f.open();await f.dom.unknownOffline.onclick();assert(!f.dom.unknownOutput);
  assert(!f.html().includes('example completed'));
});
test('a late response cannot reopen a closed dialog',async()=>{
  let release;
  const f=fixture([new Promise(resolve=>{release=resolve;})]);
  const opening=f.open();f.dom.modal.open=false;release(pending);await opening;
  assert(!f.dom.unknownRecord);assert.equal(f.calls.length,1);
});

test('activity, missing data or an incomplete scan block confirmation until a fresh review',async()=>{
  for(const clients of [undefined,null,{...pending.clients,complete:false},{...pending.clients,apps:1},
      {...pending.clients,workers:2},{...pending.clients,schedulers:1},{...pending.clients,apps:'0'}]){
    const f=fixture([{...pending,clients},{...pending,ticket:next}]);
    await f.open();
    assert(!f.dom.unknownClosed&&!f.dom.unknownRecord);
    if(clients?.schedulers)assert.match(f.html(),/start again while idle/);
    await f.dom.unknownRefresh.onclick();
    assert.equal(f.dom.unknownClosed.checked,false);assert(f.dom.unknownRecord.disabled);
    assert.deepEqual(f.calls.map(a=>a[0]),['unknown-preview','unknown-preview']);
  }
});
