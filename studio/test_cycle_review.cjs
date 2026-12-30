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

  // Use the actual review dialog and consent handlers for each mapping.
  const saved=structuredClone(ctx.graph);
  ctx.esc=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  child.label='Prepare the name';
  ctx.graph.nodes[1].label='Name <from form>';
  ctx.graph.edges[0].outlet='full';
  ctx.graph.edges.push({from:'input',to:'sibling',port:'source',type:'text',when:'always'});
  ctx.graph.nodes.push({...child,id:'sibling'});
  ctx.graph.packages.a.nodes=[{id:'source',label:'Original name'}];
  async function inspect(custom,verify){
    const before=structuredClone(ctx.graph);
    const request=start();
    const response=report('c');
    response.graph.nodes[0].kind=child.kind;
    response.graph.packages.c.nodes=[{id:'source_v2',label:'Display name'},{id:'caps_v2',label:'Uppercase'}];
    Object.assign(response,custom);
    requests.shift().resolve(response);
    await request;
    verify(rendered);
    $('cancelUpdate').onclick();
    assert.deepEqual(ctx.graph,before);
    assert.equal(edits,0);
  }
  const changed={...ports,inputs:{source_v2:'text'}};
  await inspect({after:changed},html=>{
    assert.match(html,/input.full → child.source/);
    assert.match(html,/Name &lt;from form&gt;/);
    assert.doesNotMatch(html,/Name <from form>|sibling\.source/);
    assert.match(html,/Original name[\s\S]*source[\s\S]*Display name[\s\S]*source_v2/);
    assert.match(html,/Cycle input/);
    assert.ok($('applyUpdate').disabled);
  });
  ctx.graph.edges[0].port='alias';
  await inspect({after:{...ports,inputs:{alias:'text',more:'text'}},changes:[],error:'Missing more'},html=>{
    assert.match(html,/input.full → child.alias/);
    assert.match(html,/different input/);
    assert.ok($('draftRepair').disabled);
    assert.throws(()=>$('draftRepair').onclick(),/Check the port changes/);
  });
  await inspect({after:{...ports,inputs:{source_v2:'number'}},error:'Type mismatch',
    changes:['The same wire will feed a renamed input. Confirm what that input means.']},html=>{
    assert.match(html,/needs number/);
    assert.doesNotMatch(html,/will feed/);
    assert.ok(!$('applyUpdate'));
  });
  ctx.graph.edges[0].port='source';
  await inspect({before:{...ports,inputs:{source:'text',other:'text'}},
    after:{...ports,inputs:{alternate:'text',other:'text'}},changes:[],error:'Missing source'},html=>{
    assert.match(html,/No matching input/);
    assert.doesNotMatch(html,/will feed/);
  });
  ctx.graph.edges.push({from:'child',outlet:'title',to:'card',port:'line',type:'text',when:'always'});
  await inspect({after:{...ports,outputs:{caption:'text'}},changes:[],error:'Missing title',
    conflicts:[{index:2,message:'Output title was removed'}]},html=>{
    assert.match(html,/child.title → card.line/);
    assert.match(html,/Source output/);
  });
  // A removed named wire needs a deliberate choice, even with one same-type addition.
  ctx.graph.nodes.push({id:'card',label:'Editor <preview>',kind:'script',config:{op:'trim'}});
  const renamed={before:{...ports,type:'object',outputs:{title:'text',count:'number'}},
    after:{...ports,type:'object',outputs:{caps_v2:'text',count:'number'}},changes:[],
    error:'Missing title',conflicts:[{index:2,message:'Output title was removed'}]};
  await inspect(renamed,html=>{
    assert.match(html,/Affected parent connections[\s\S]*Editor &lt;preview&gt;[\s\S]*child.title → card.line/);
    assert.match(html,/No matching output[\s\S]*Uppercase[\s\S]*caps_v2/);
    assert.match(html,/No replacement was selected/);
    assert.ok(!$('applyUpdate')&&$('draftRepair'));
    assert.equal(child.config.pin,'a');
  });
  const wire=ctx.graph.edges[2];
  delete wire.outlet;
  wire.type='object';
  const reader=ctx.graph.nodes.at(-1);
  reader.config={op:'field',arg:'title'};
  const fieldChange={...renamed,conflicts:[],error:'',changes:['Result fields changed']};
  await inspect(fieldChange,html=>{
    assert.match(html,/child → card.line/);
    assert.match(html,/Missing field[\s\S]*title[\s\S]*Field name/);
    assert.ok($('applyUpdate').disabled);
    assert.match(html,/a step reads a missing field/);
    assert.doesNotMatch(html,/fitNotice/);
    assert.equal(reader.config.arg,'title');
  });
  reader.config.arg='count';
  await inspect(fieldChange,html=>assert.doesNotMatch(html,/Missing field|No matching output/));
  ctx.graph.nodes.pop();
  ctx.graph.edges.pop();
  ctx.graph.packages.a.nodes.push({id:'caps',label:'Uppercase'});
  const renamedOutput={before:{inputs:{source:'text'},outputs:{caps:'text'},type:'text'},
    after:{inputs:{source:'text'},outputs:{caps_v2:'text'},type:'text'},changes:[]};
  ctx.graph.edges.push({from:'child',to:'card',port:'line',type:'text',when:'always'});
  await inspect(renamedOutput,html=>{
    assert.match(html,/child → card.line/);
    assert.match(html,/caps<\/code>[\s\S]*caps_v2<\/code>/);
    assert.match(html,/whole result[\s\S]*wire needs no change/);
    assert.ok(!$('acceptPorts'));
    assert.ok(!$('applyUpdate').disabled);
  });
  ctx.graph.edges.pop();
  await inspect(renamedOutput,html=>{
    assert.match(html,/child → parent result/);
    assert.match(html,/same step ID/);
    assert.ok(!$('acceptPorts'));
  });
  child.kind='repeat';child.config.limit=0;
  await inspect({after:{...ports,inputs:{source:'text',extra:'text'}},error:'Invalid repeat'},html=>{
    assert.match(html,/Repeat requires/);
    assert.doesNotMatch(html,/Connect a value of type/);
  });
  Object.assign(ctx.graph,saved);
  // Restore the selected object reference for the remaining guard checks.
  delete child.label;
  Object.assign(child,saved.nodes[0]);
  ctx.graph.nodes[0]=child;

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
