'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(process.argv[2] || __dirname+'/web/cycles.js', 'utf8');

async function test(overrides={}) {
  const chain = [{pin:'b',version:'1.0.1'}, {pin:'c',version:'1.0.2'}];
  const graph = pin => ({nodes:[{id:'child',kind:'cycle',config:{pin},out:'text'},
    {id:'input',kind:'input',config:{},out:'text'}],
    edges:[{from:'input',to:'child',port:'source',type:'text',when:'always'}],
    packages:{[pin]:{name:'Child',version:chain.find(v=>v.pin===pin)?.version || '1.0.0'}}});
  const ports = {inputs:{source:'text'},outputs:{title:'text'}};
  const report = pin => ({id:'child',previous:'a',pin,graph:graph(pin),before:ports,after:ports,
    fromVersion:'1.0.0',toVersion:graph(pin).packages[pin].version,conflicts:[],changes:['Changed port'],
    effects:[],priorEffects:[]});
  const dialog = {open:false,classList:{add(){}}};
  const controls = new Map();
  const send={disabled:false};
  let rendered='',focused=false,events=0;
  const composer={intent:{value:'',focus(){focused=true;},dispatchEvent(){events++;}},mode:{value:'local'},thread:{}};
  const $ = id => id==='modal'?dialog:id==='send'?send:composer[id]||controls.get(id);
  function closeModal(){
    for(const item of controls.values()) item.isConnected=false;
    controls.clear();
    dialog.open=false;
  }
  const requests=[];
  let edits=0;
  const ctx = {
    $, closeModal, epoch:1, revision:1, locked:false, snapshot:false, saving:false,
    preparingBuilder:false, proposal:null, builderUpdate:null, messages:[], copy:structuredClone,
    graph:graph('a'), selection:'child', repair:null, node:id=>ctx.graph.nodes.find(n=>n.id===id),
    current:()=>null, pinned:n=>n?.kind==='cycle', draw(){}, same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),
    guard:fn=>fn, click:(id,fn)=>{$(id).onclick=fn;}, edit:fn=>{edits++; fn();}, focusSelection(){},
    notify(){}, esc:String, diff:()=>'', showData:()=>'',
    field:(id,label,value)=>`<select id="${id}" value="${value}"></select>`,
    button:id=>`<button id="${id}"></button>`,
    builderEpoch:0,confirm:()=>false,Event:class {},thread(){},updateComposer(){},
    modal(title,html){
      rendered=html;
      closeModal();
      dialog.open=true;
      for(const [,id,value] of html.matchAll(/ id="([^"]+)"(?: value="([^"]+)")?/g)){
        controls.set(id,{isConnected:true,value,checked:false,options:chain.map(()=>({})),focus(){}});
      }
    },
    api(method,args){
      if(method==='updates') return Promise.resolve({updates:{a:chain}});
      assert.equal(method,'update-preview');
      return new Promise((resolve,reject)=>requests.push({pin:args.pin,resolve,reject}));
    },
    ...overrides
  };
  const editor = vm.runInNewContext(source+'\nCycleEditor',ctx);
  editor.refresh();
  await Promise.resolve();
  const child=ctx.node('child'), start=()=>editor.review(child,'c');
  const rejected=start();
  $('cancelUpdate').onclick();
  requests.shift().reject(Error('Late failure'));
  await rejected;
  assert.equal(dialog.open,false);
  const cancelled=start();
  $('cancelUpdate').onclick();
  const fresh=start();
  requests.shift().resolve(report('c'));
  await cancelled;
  assert.ok(dialog.open && !$('applyUpdate'));
  ctx.revision++;
  requests.shift().resolve(report('c'));
  await assert.rejects(fresh,/changed/i);
  assert.equal(dialog.open,false);
  const wrong=start();
  requests.shift().resolve(report('b'));
  await assert.rejects(wrong,/changed/i);
  {
    const mismatch=start();
    const inconsistent=report('c');
    inconsistent.graph.nodes[0].config.pin='b';
    Object.assign(inconsistent.graph.packages,graph('b').packages);
    requests.shift().resolve(inconsistent);
    await assert.rejects(mismatch);
    assert.equal(edits,0);
  }
  const stale=start();
  ctx.graph.nodes[1].label='Unsaved edit';
  requests.shift().resolve(report('c'));
  await assert.rejects(stale,/changed/i);
  assert.equal(ctx.graph.nodes[1].label,'Unsaved edit');

  const incompatible=start();
  const problem=report('c');
  problem.error='Missing a value';
  problem.conflicts=[{index:0,message:problem.error}];
  problem.after={inputs:{source:'text',extra:'number'},outputs:{title:'text'}};
  requests.shift().resolve(problem);
  await incompatible;
  assert.match(rendered,/Related connections/);
  assert.match(rendered,/input → child.source/);
  assert.match(rendered,/Connect a value of type <code>number<.code> to <code>extra/);
  assert.equal(rendered.split(problem.error).length,2);
  ctx.proposal={name:'Keep this'};
  ctx.messages=[['Question','Unrelated question']];
  send.disabled=true;
  assert.throws(()=>$('askRepair').onclick(),/Wait/);
  send.disabled=false;
  $('askRepair').onclick();
  assert.equal(ctx.proposal.name,'Keep this');
  assert.equal(ctx.messages.length,1);
  assert.equal(dialog.open,true);
  assert.equal(events,0);
  assert.equal(composer.mode.value,'local');
  ctx.confirm=()=>true;
  $('askRepair').onclick();
  assert.equal(dialog.open,false);
  assert.equal(ctx.messages.length,0);
  assert.equal(ctx.proposal,null);
  assert.equal(ctx.builderUpdate.pin,'c');
  assert.equal(ctx.builderUpdate.id,'child');
  assert.equal(composer.mode.value,'codex');
  assert.ok(focused);
  assert.equal(events,1);
  assert.equal(ctx.node('child').config.pin,'a');
  assert.equal(edits,0);
  ctx.builderUpdate=null;
  const active=start();
  requests.shift().resolve(report('c'));
  await active;
  function consent(){
    assert.equal($('acceptPorts').checked,false);
    assert.equal($('applyUpdate').disabled,true);
    {
      assert.throws(()=>$('applyUpdate').onclick());
      assert.equal(edits,0);
    }
    $('acceptPorts').checked=true;
    $('acceptPorts').onchange({target:$('acceptPorts')});
    assert.equal($('applyUpdate').disabled,false);
  }
  consent();
  const old=$('applyUpdate');
  $('chooseVersion').value='b';
  const switching=$('chooseVersion').onchange({target:$('chooseVersion')});
  assert.equal(old.isConnected,false);
  const request=requests.shift();
  assert.equal(request.pin,'b');
  request.resolve(report('b'));
  await switching;
  consent();
  assert.throws(()=>old.onclick(),/changed/i);
  assert.equal(edits,0);
  assert.equal(ctx.node('child').config.pin,'a');
  ctx.proposal={name:'Keep this'};
  ctx.confirm=()=>false;
  $('applyUpdate').onclick();
  assert.equal(dialog.open,true);
  assert.equal(edits,0);
  ctx.confirm=()=>true;
  $('applyUpdate').onclick();
  assert.equal(ctx.graph.nodes[1].label,'Unsaved edit');
  assert.equal(edits,1);
  assert.equal(ctx.node('child').config.pin,'b');
  assert.equal(dialog.open,false);
}
test().then(()=>console.log('Cycle review passed')).catch(error=>{console.error(error);process.exitCode=1;});
