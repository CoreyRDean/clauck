'use strict';
// Simulate the decision controls without a browser or transport.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const nodes=new Map(),calls=[];
const ticket={mode:'api',id:'r12345678',node:'find',token:'one'};
const view={...ticket,label:'Test',graph:'g',versions:{source:1},expected:2,attempt:1,ticket:'ticket',material:'proof',
  bodyJSON:'{"value":1}',fields:{price:{type:'number',path:'/price'}},
  request:{method:'POST',url:'https://catalog.example.test/things',headers:{'X-Q':'<b>one</b>'},
    auth:'bearer',mock:false,maxBytes:2000,timeout:5,body:{value:1}}};
const get=id=>nodes.get(id);
function element(id){
  nodes.set(id,{id,disabled:false,value:'',addEventListener(){},focus(){}});
}
const run={id:ticket.id,status:'waiting',trace:{find:{kind:'api'}},events:[{seq:2}],digest:'g',
  states:{find:{status:'waiting',token:'one'}}};
let fail=false;
const ctx={URL,TextEncoder,clearTimeout,acting:false,readSequence:0,polling:0,run,runNode:'find',
  $:get,click:(id,f)=>{get(id).click=f;},button:id=>'<button id="'+id+'"></button>',modal(title,html){
    for(const [,id] of html.matchAll(/id="(\w+)"/g))element(id);
    get('modal').open=true;
  },closeModal(){get('modal').open=false;},schedule(){},notify(){},RunInspector:{start(){}},async refreshRun(){},
  async openRun(id,accept){assert.equal(id,run.id);accept(run);},
  async api(op,body){
    calls.push([op,Object.keys(body)]);
    if(op==='api-preview')return view;
    assert.equal(op,'api-run');
    assert.equal(body.secret,'fake-only');
    assert.equal(body.ticket,view.ticket);
    assert.equal(body.confirmed,true);
    if(fail) throw Error(body.secret);
  }
};
element('modal');element('heading');
const source=['api-review','script-review'].map(f=>fs.readFileSync(__dirname+'/web/'+f+'.js','utf8')).join('\n');
const {review,problem}=vm.runInNewContext(source+'\nScriptReview;',ctx);
(async()=>{
  assert.match(problem(run,{...ticket,mode:'program'}),/changed/);
  assert.match(problem({...run,status:'paused'},ticket),/Resume/);
  await review(ticket,true);
  assert.deepEqual(calls.map(x=>x[0]),['api-preview']);
  assert.equal(get('apiSend').disabled,true);
  assert.equal(get('apiHeadersReview').textContent.includes('<b>one</b>'),true);
  assert.equal(get('apiPayload').textContent,view.bodyJSON);
  assert.match(get('apiMapping').textContent,/price/);
  const type=value=>{get('apiSecret').value=value;get('apiSecret').oninput();};
  type('fake-only');
  const previous=get('apiSecret');
  await get('apiRefresh').click();
  assert.equal(previous.value,'');
  assert.equal(get('apiSend').disabled,true);
  assert.deepEqual(calls.map(x=>x[0]),['api-preview','api-preview']);
  calls.shift();
  type('bad token');
  await get('apiSend').click();
  assert.match(get('scriptNotice').textContent,/spaces/);
  type('fake-only');
  run.events.push({seq:3});
  await get('apiSend').click();
  assert.equal(calls.length,1);
  assert.equal(get('apiSend').disabled,true);
  ctx.closeModal();run.events.pop();
  await review(ticket);
  type('fake-only');
  const send=get('apiSend');
  fail=true;
  await Promise.all([send.click(),send.click()]);
  assert.equal(get('apiSecret').value,'');
  assert.equal(send.hidden,true);
  assert.doesNotMatch(get('scriptNotice').textContent,/fake-only/);
  assert.equal(calls.length,3);
  ctx.closeModal();fail=false;
  await review(ticket);
  type('fake-only');
  await get('apiSend').click();
  assert.equal(get('modal').open,false);
  assert.deepEqual(calls.map(x=>x[0]),['api-preview','api-preview','api-run','api-preview','api-run']);
  console.log('PASS API preview, Inbox, stale decision, hidden input, single send and lost acknowledgement');
})().catch(e=>{console.error(e);process.exitCode=1;});
