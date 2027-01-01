'use strict';
// Run with node studio/test_json_modal.cjs. Exercise the actual dialog handlers with a small DOM.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const controls = new Map(), calls = [];
const get = id => controls.get(id);
const dialog = {open:false, classList:{remove(){}}, removeAttribute(){},
  showModal(){ this.open=true; }, close(){ this.open=false; }};
const content = {
  replaceChildren(){ controls.clear(); },
  set innerHTML(html){
    this.replaceChildren();
    this.html=html;
    for(const [,id] of html.matchAll(/ id="([^"]+)"/g)) controls.set(id,{id,focus(){}});
    const match=html.match(/<textarea id="source"[^>]*>\n?([\s\S]*?)<\/textarea>/);
    if(match) get('source').value=match[1].replaceAll('&quot;','"').replaceAll('&#39;',"'")
      .replaceAll('&lt;','<').replaceAll('&gt;','>').replaceAll('&amp;','&');
  }
};
const file={click(){this.opened=true;}};
const fixed={file,modal:dialog,content,heading:{focus(){}},toast:{}};
const env = vm.createContext({
  window:{}, location:{}, sessionStorage:{getItem(){}},
  document:{getElementById:id=>fixed[id]||get(id)}, CycleEditor:{track(){}},
  setTimeout:()=>0, clearTimeout(){}, confirm:()=>true,
  async mockApi(op,body){
    calls.push(op);
    if(op==='parse') return JSON.parse(body.raw);
    if(op==='validate' && body.graph.format===1) return {};
    throw Error('Invalid graph');
  }
});
const run = code=>vm.runInContext(code,env);
run(fs.readFileSync(process.argv[2]||__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,''));
run("api=mockApi; render=fit=queueDraftCheck=()=>{}; graph.nodes=[{id:'title',label:'Title',kind:'input',x:60,y:160,out:'text',config:{}}];saved=JSON.stringify(graph);");
const original=run('saved');
function type(value){
  const target=get('source');
  target.value=value;
  target.oninput?.({target});
  content.oninput?.({target});
}
function reopen(expected){
  run('closeModal(); jsonModal()');
  assert.equal(get('source').value,expected,'Reopening must restore the exact text');
}
(async()=>{
  run('jsonModal()');
  for(const raw of ['{','{}']){
    type(raw);
    await get('replace').onclick();
    assert.ok(dialog.open && get('error').textContent);
    assert.equal(run('JSON.stringify(graph)'),original);
    assert.equal(run('past.length'),0);
    assert.equal(run('dirty()'),false);
    reopen(raw);
    assert.equal(run('hasJsonDraft()'),true);
  }
  assert.deepEqual(calls,['parse','parse','validate']);

  env.confirm=()=>false;
  await get('discardJson').onclick();
  reopen('{}');
  env.confirm=()=>true;
  await get('discardJson').onclick();
  reopen(run('json(graph)'));
  assert.equal(run('dirty()'),false);
  assert.equal(run('hasJsonDraft()'),false);

  const corrected=JSON.stringify({...JSON.parse(original),name:'Recovered'});
  type(corrected);
  await get('keepJson').onclick();
  assert.equal(dialog.open,false);
  run("edit(()=>{graph.name='Canvas change';}); jsonModal()");
  assert.equal(get('source').value,corrected);
  assert.match(get('jsonState').textContent,/graph changed/i);
  let prompts=0;
  env.confirm=()=>{ prompts++; return false; };
  await get('replace').onclick();
  assert.equal(prompts,1);
  assert.equal(run('graph.name'),'Canvas change');
  assert.equal(run('past.length'),1);
  reopen(corrected);
  env.confirm=()=>true;
  await get('replace').onclick();
  assert.equal(dialog.open,false);
  assert.equal(run('JSON.stringify(graph)'),corrected);
  assert.equal(run('past.length'),2);
  assert.equal(run('past[1].graph.name'),'Canvas change');
  reopen(run('json(graph)'));

  // A late validation response must leave newer edits alone.
  type(original);
  async function deferValidation(){
    let release, fail, validating=false;
    const waiting=new Promise((resolve,reject)=>{release=resolve; fail=reject;});
    env.validateLater=()=>{validating=true; return waiting;};
    run("api=(op,body)=>op==='validate'?validateLater():mockApi(op,body)");
    const pending=get('replace').onclick();
    await new Promise(resolve=>setImmediate(resolve));
    assert.ok(validating);
    run("api=mockApi");
    return {release, fail, pending};
  }
  const first=await deferValidation();
  type('newer draft');
  first.release({});
  await first.pending;
  assert.equal(dialog.open,true);
  assert.equal(run('JSON.stringify(graph)'),corrected);
  assert.equal(run('past.length'),2);
  reopen('newer draft');
  type(original);
  const second=await deferValidation();
  reopen(original);
  second.fail(Error('Stale validation error'));
  await second.pending;
  assert.ok(!get('error').textContent,'An abandoned validation error should not appear in another editor');

  // File.text() resolves after the user changes the editor or reopens it.
  async function beginImport(){
    file.opened=false;
    await get('import').onclick();
    assert.ok(file.opened);
    let resolve;
    const text=new Promise(done=>{resolve=done;});
    file.files=[{text:()=>text}];
    const done=file.onchange();
    return async raw=>{ resolve(raw); await done; };
  }
  const late=await beginImport();
  type('newer than import');
  await late(original);
  assert.equal(get('source').value,'newer than import');
  const abandoned=await beginImport();
  reopen('newer than import');
  await abandoned(original);
  assert.equal(get('source').value,'newer than import');
  const broken=await beginImport();
  reopen('newer than import');
  await broken('{');
  assert.ok(!get('error').textContent,'An abandoned import error should not appear in another editor');
  const invalid=await beginImport();
  await invalid('{');
  assert.ok(get('error').textContent,'Current import errors must remain visible');
  assert.equal(get('source').value,'newer than import');
  const accept=await beginImport();
  await accept(original);
  assert.equal(get('source').value,original);
  reopen(get('source').value);
  assert.equal(run('JSON.stringify(graph)'),corrected);
  assert.equal(run('past.length'),2);

  // Empty scratch and escaped text must survive without leaking into a different graph.
  for(const value of ['', '\n</textarea>&amp;']){
    type(value);
    reopen(value);
  }
  run('closeModal(); const firstHistory=past; past=[]; jsonModal()');
  assert.equal(get('source').value,run('json(graph)'));
  run('closeModal(); past=firstHistory; jsonModal()');
  assert.equal(get('source').value,'\n</textarea>&amp;');
  // A standalone definition can validate without being eligible for a child pin.
  const standalone=JSON.stringify({...JSON.parse(original),nodes:[
    {id:'draft',label:'Draft',kind:'agent',x:0,y:0,out:'object',config:{
      prompt:'Write a title',fields:['title'],access:{tools:[],instructions:[]},startOnRun:true}}
  ]});
  const prior=run('JSON.stringify(graph)');
  run('parents.push({})');
  type(standalone);
  await get('replace').onclick();
  assert.equal(dialog.open,true);
  assert.match(get('error').textContent,/Start on run.*top level/);
  assert.equal(run('JSON.stringify(graph)'),prior);
  reopen(standalone);
  run('parents.pop()');
  await get('replace').onclick();
  assert.equal(dialog.open,false);
  assert.equal(run('JSON.stringify(graph)'),standalone);
  assert.ok(calls.every(op=>op==='parse'||op==='validate'));
  console.log('JSON modal retention, discard, stale edit, recovery and isolation passed');
})();
