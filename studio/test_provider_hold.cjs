// Local DOM fixture. No Studio server, account or browser required.
'use strict';
const assert=require('node:assert/strict');

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.isConnected=true;this.checked=false;}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this.children=children;}
  setAttribute(name,value){this[name]=value;}
  contains(child){return this===child||this.children.some(item=>item.contains(child));}
  find(tag){return this.tag===tag?this:this.children.map(item=>item.find(tag)).find(Boolean);}
  text(){return [this.textContent,...this.children.map(item=>item.text())].join(' ');}
}
global.window={};
global.document={createElement:tag=>new Element(tag)};
require('./web/provider-hold.js');

async function run(){
  const panel=new Element('div');
  const calls=[];
  let responses,changes=0;
  global.api=async(op,body)=>{
    calls.push([op,body]);
    const result=responses.shift();
    if(result==='failed') throw Error('PRIVATE ERROR');
    return result;
  };
  function start(...list){
    responses=list;
    calls.length=0;
    return window.ProviderHold.mount(panel,()=>changes++);
  }
  const pending={status:'pending',at:1735732800,ticket:'PRIVATE TICKET'};
  const clear={status:'clear'};
  await start(clear);
  assert.ok(panel.hidden);
  for(const state of ['failed',null,{status:'stopped'},{status:'unavailable',reason:'PRIVATE ERROR'},
    {...pending,ticket:''},{...pending,at:null},{...pending,status:'other'}]){
    await start(state);
    assert.ok(!panel.hidden);
    assert.ok(!panel.find('input')&&!panel.find('button')&&!panel.find('a'));
    assert.doesNotMatch(panel.text(),/PRIVATE/);
    assert.deepEqual(calls,[['provider-hold',{}]]);
  }
  await start({status:'unavailable',reason:'busy'});
  assert.match(panel.text(),/wait/i);
  await start({status:'unavailable',reason:'account'});
  assert.match(panel.text(),/account/i);
  const delayed=Promise.withResolvers();
  await start(pending,delayed.promise);
  assert.match(panel.text(),/2025/);
  assert.match(panel.text(),/credits/);
  assert.doesNotMatch(panel.text(),/PRIVATE/);
  const check=panel.find('input'),button=panel.find('button');
  assert.equal(check.type,'checkbox');
  assert.equal(button.type,'button');
  assert.ok(button.disabled);
  button.disabled=false;
  await button.onclick();
  assert.equal(calls.length,1);
  for(const value of [true,false,true]){
    check.checked=value;
    check.onchange();
    assert.equal(button.disabled,!value);
  }
  const submit=button.onclick();
  await button.onclick();
  assert.deepEqual(calls,[['provider-hold',{}],['provider-ack',{ticket:pending.ticket,confirmed:true}]]);
  delayed.resolve(clear);
  await submit;
  assert.equal(changes,1);
  assert.match(panel.text(),/no turn|never retried/i);
  for(const result of ['failed',{status:'stopped'},{status:'unavailable'},null,{...pending,ticket:'new'}]){
    await start(pending,result);
    const box=panel.find('input');
    box.checked=true;
    box.onchange();
    await panel.find('button').onclick();
    if(result?.status==='pending'){
      assert.ok(panel.find('button').disabled);
      assert.ok(!panel.find('input').checked);
    }else assert.ok(!panel.find('button'));
    assert.doesNotMatch(panel.text(),/PRIVATE/);
    assert.equal(calls.length,2);
    assert.equal(changes,1);
  }
  const old=Promise.withResolvers();
  const initial=start(old.promise);
  await start(clear);
  old.resolve(pending);
  await initial;
  assert.ok(panel.hidden);
  await start(pending);
  const staleButton=panel.find('button'),staleCheck=panel.find('input');
  staleCheck.checked=true;
  staleCheck.onchange();
  await start(clear);
  await staleButton.onclick();
  assert.deepEqual(calls,[['provider-hold',{}]]);
  // A later interruption is distinct from the original permanent-unknown record.
  const blocked={...pending,retiredUnknown:true,manualPhase:'sending'};
  const preview={phase:'sending',attempts:3,reference:'a'.repeat(64),ticket:'b'.repeat(64),
    expiresAt:Math.ceil(Date.now()/1000)+600,canConfirm:true,
    clients:{complete:true,workers:0,schedulers:0,apps:0}};
  const allowed={...blocked,manualPhase:'enabled'};
  const decision={phase:'enabled',reference:preview.reference,attempts:3,outcome:'unknown',usage:'unknown'};
  const allow=()=>panel.find('input')&&panel.find('input').tag==='input'&&
    panel.children[0].children.find(item=>item.className==='holdReport')?.find('button');
  const pause=()=>new Promise(resolve=>setImmediate(resolve));
  for(const clients of [{apps:1},{workers:1},{schedulers:1},{complete:false}]){
    await start(blocked,{...preview,clients:{...preview.clients,...clients}});
    await pause();
    assert.ok(!panel.find('input'));
    assert.match(panel.text(),/other|incomplete|loaded/i);
    assert.deepEqual(calls.map(([name])=>name),['provider-hold','manual-preview']);
  }
  const count=changes;
  for(const confirmation of ['failed',{...decision,usage:'verified'},decision]){
    await start(blocked,preview,confirmation,allowed);
    await pause();
    const button=allow(),box=panel.find('input');
    assert.ok(button.disabled&&!box.checked);
    await button.onclick();
    assert.equal(calls.length,2);
    box.checked=true;box.onchange();
    await Promise.all([button.onclick(),button.onclick()]);
    assert.deepEqual(calls[2],['manual-record',{ticket:preview.ticket,clientsClosed:true,
      outcomeUnknown:true,noReplay:true,futureOnly:true,zeroCredits:true}]);
    assert.equal(calls.filter(([operation])=>operation==='manual-record').length,1);
    if(confirmation!==decision){
      assert.equal(changes,count);
      assert.match(panel.text(),/did not finish/);
    }
  }
  assert.equal(changes,count+1);
  assert.match(panel.text(),/Nothing was sent or retried/);
  assert.match(panel.text(),/permanently unknown/);
  await start(blocked,{...preview,expiresAt:1});
  await pause();
  const expired=allow(),expiredBox=panel.find('input');
  expiredBox.checked=true;expiredBox.onchange();await expired.onclick();
  assert.deepEqual(calls.map(([name])=>name),['provider-hold','manual-preview']);
  console.log('PASS: simulated provider review controls and Studio operations');
}
run().catch(error=>{console.error(error);process.exitCode=1;});
