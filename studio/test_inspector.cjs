'use strict';
// Run with node studio/test_inspector.cjs. Simulate DOM events and record API calls.
const assert=require('node:assert/strict');
const vm=require('node:vm'), fs=require('node:fs');
const elements=new Map(), calls=[], listeners={};
const document={body:{dataset:{}},getElementById:id=>elements.get(id)};
function mount(html){
  for(const [,id,value] of html.matchAll(/ id="([^"]+)"(?: value="([^"]*)")?/g)) element(id,value);
  for(const [,id,attrs,body] of html.matchAll(/<select id="([^"]+)"([^>]*)>([\s\S]*?)<\/select>/g)){
    const select=elements.get(id);
    select.disabled=/\bdisabled\b/.test(attrs);
    select.options=Array.from(body.matchAll(/<option ([^>]*)>/g),([,text])=>({
      value:text.match(/value="([^"]*)"/)[1],selected:/\bselected\b/.test(text),disabled:/\bdisabled\b/.test(text)
    }));
    select.value=(select.options.find(o=>o.selected)||select.options[0])?.value||'';
  }
}
function element(id,value=''){
  const control={id,value,isConnected:true,classList:{toggle(){}},
    setAttribute(key,v){this[key]=v;},focus(){document.activeElement=this;},
    blur(){document.activeElement=null;this.onchange?.({target:this});this.onblur?.();},
    querySelectorAll(){return [];},closest(){return this;},matches(){return true;},insertAdjacentHTML(_,html){mount(html);},
    set innerHTML(html){if(id==='panel'){for(const e of elements.values()) if(e.onchange)e.isConnected=false;
      elements.delete('cfg-target');elements.delete('revisionHelp');mount(html);}}
  };
  elements.set(id,control);
  return control;
}
const window={addEventListener(type,fn){listeners[type]=fn;}};
const env=vm.createContext({window,document,location:{},sessionStorage:{getItem(){}},calls,
  CycleEditor:{aliasSummary:()=>'',summary:()=>'',mount(){},panel(){},track(){},reset(){},refresh(){},issuesFor:()=>'',inputLabel:e=>e.port},Steps:{label:()=>'',summary:()=>'',mount(){}},
  Forms:{summary:()=>'',mount(){}},GraphLibrary:{duplicate(){calls.push('duplicate');}},clearTimeout,setTimeout:()=>0});
const run=code=>vm.runInContext(code,env);
for(const id of 'panel status inspectTab runsTab save undo redo modal toast send'.split(' ')) element(id);
run(fs.readFileSync(__dirname+'/web/returns.js','utf8'));
run(fs.readFileSync(process.argv[2]||__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  render=panel=>{if(panel!==false)renderPanel();};
  queueDraftCheck=()=>{};
  api=async op=>{calls.push(op);return {digest:'test',effects:[],plan:{}};};
  modal=title=>calls.push(title);
  planSummary=()=>'';
  graph.nodes=[{id:'A',kind:'repeat',label:'Repeat',out:'text',config:{pin:'abc',limit:2}},
    {id:'B',kind:'human',label:'Approve',out:'text',config:{prompt:'OK?'}}];
  selection='A';saved=JSON.stringify(graph);render();
`);
const get=document.getElementById;
function type(id,value){
  const field=get(id);field.focus();field.value=value;field.oninput?.();
  return field;
}
(async()=>{
  type('cfg-limit','26').blur();
  await run('validate()');
  assert.deepEqual(calls,[],'Validate must not submit the previous graph');
  assert.equal(get('cfg-limit').value,'26');
  assert.equal(get('cfg-limit')['aria-invalid'],'true');
  assert.equal(run('current().config.limit'),2);
  assert.equal(run('past.length'),0);
  const rejected=get('cfg-limit');
  run('renderPanel()');
  assert.equal(get('cfg-limit'),rejected);
  for(const type of ['pointerdown','click','submit']){
    const event={type,target:element('library'),preventDefault(){this.prevented=true;},
      stopImmediatePropagation(){this.stopped=true;}};
    run('guardInspectorAction')(event);
    assert.ok(event.prevented&&event.stopped);
  }
  await run('save()');
  await run('startDialog()');
  await run("key({key:'s',metaKey:true,shiftKey:true,target:$('cfg-limit'),preventDefault(){}})");
  assert.notEqual(await window.studioUpdateReadiness(),'ready:');
  assert.deepEqual(calls,[]);
  type('cfg-limit','25').blur();
  assert.equal(run('current().config.limit'),25);
  assert.equal(run('past.length'),1);
  await run('validate()');
  assert.deepEqual(calls.splice(0),['validate','Graph is valid']);
  type('id','B').blur();
  assert.equal(get('id').value,'B');
  await get('revertField').onclick();
  assert.equal(get('id').value,'A');
  assert.equal(run('past.length'),1);
  run("selection='B';render()");
  for(const kind of ['script','check','human']){
    run("current().kind='"+kind+"';render()");
    assert.equal(get('cfg-target'),undefined,kind+' without an upstream agent');
    assert.equal(get('revisionHelp'),undefined);
  }
  assert.equal(get('cfg-expiresAfter')['aria-describedby'],'decisionWindowHelp');
  assert.ok(get('decisionWindowHelp'));
  type('cfg-expiresAfter','604801');
  await run('validate()');
  assert.deepEqual(calls,[]);
  assert.equal(get('cfg-expiresAfter').value,'604801');
  await get('revertField').onclick();
  assert.equal(get('cfg-expiresAfter').value,'');
  assert.equal(window.studioInspectorPending,false);
  // If typing starts while Validate waits, ignore the response for the old value.
  run("api=()=>new Promise(resolve=>window.resolve=resolve)");
  const checking=run('validate()');
  type('cfg-expiresAfter','0');
  window.resolve({effects:[],plan:{},digest:'stale'});
  await checking;
  assert.deepEqual(calls,[]);
  type('cfg-expiresAfter','1').blur();
  assert.equal(run('current().config.expiresAfter'),1);
  type('cfg-expiresAfter','1.5').blur();
  assert.equal(get('cfg-expiresAfter')['aria-invalid'],'true');
  assert.equal(run('current().config.expiresAfter'),1);
  type('cfg-expiresAfter','604800').blur();
  assert.equal(run('current().config.expiresAfter'),604800);
  type('cfg-expiresAfter','').blur();
  assert.equal(run("'expiresAfter' in current().config"),false);
  // A disconnected target stays visible until the user repairs or clears it.
  run(`
    const writer=id=>({id,kind:'agent',label:id,out:'object',config:{prompt:'Draft',fields:['text']}});
    graph.nodes.push(writer('Draft'),writer('draft'),writer('Other'));
    graph.edges=[{from:'Draft',to:'draft'},{from:'draft',to:'B'}];
    current().config.target='Other';
    render();
  `);
  const target=()=>get('cfg-target');
  assert.equal(target().value,'Other');
  assert.ok(target().options.find(o=>o.value==='Other').disabled);
  assert.deepEqual(target().options.filter(o=>!o.disabled).map(o=>o.value),['','Draft','draft']);
  for(const kind of ['script','check']){
    run("current().kind='"+kind+"';render()");
    assert.equal(target().value,'Other');
    assert.deepEqual(target().options.filter(o=>!o.disabled).map(o=>o.value),['','Draft','draft']);
  }
  run("current().kind='human';render()");
  type('cfg-target','Draft').blur();
  assert.equal(run('current().config.target'),'Draft');
  run("graph.edges=[];render()");
  assert.equal(target().value,'Draft');
  assert.equal(target().disabled,false);
  type('cfg-expiresAfter','-1').blur();
  run('renderPanel()');
  assert.equal(get('cfg-expiresAfter').value,'-1');
  assert.equal(target().value,'Draft');
  await get('revertField').onclick();
  const before=run('past.length');
  type('cfg-target','').blur();
  assert.equal(run("'target' in current().config"),false);
  assert.equal(run('past.length'),before+1);
  assert.equal(get('revisionHelp'),undefined);
  assert.equal(target(),undefined,'An unrelated agent is not a revision target');
  run('travel(past,future)');
  assert.equal(target().value,'Draft');
  run(`
    graph.nodes.push({id:'judge',kind:'review',label:'Review',out:'object',config:{criteria:['Clear'],target:'Draft'}});
    graph.edges=[{from:'Draft',to:'judge',port:'artifact'},{from:'draft',to:'judge',port:'context'}];
    selection='judge';render();
  `);
  assert.equal(target().value,'Draft');
  assert.ok(target().disabled);
  assert.deepEqual(target().options.map(o=>o.value),['','Draft']);
  run("graph.edges=[];current().config.target='';render()");
  assert.ok(target().disabled);
  assert.equal(target().value,'','Review still needs an author');
  console.log('Inspector regression checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
