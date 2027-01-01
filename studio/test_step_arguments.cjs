// Run with node studio/test_step_arguments.cjs. No browser or Studio service.
// Exercise real graph edits with inert elements in place of the inspector DOM.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const read=name=>fs.readFileSync(__dirname+'/web/'+name+'.js','utf8');
const controls=new Map();
function panel(html){
  for(const element of controls.values())element.isConnected=false;
  controls.clear();
  for(const [,id] of html.matchAll(/ id="([^"]+)"/g))
    controls.set(id,{id,isConnected:true,setAttribute(k,v){this[k]=String(v);},
      classList:{add(){}},replaceChildren(){},scrollIntoView(){}});
}
const context=vm.createContext({
  window:{},location:{},sessionStorage:{getItem:()=>null},
  document:{getElementById:id=>controls.get(id)},panel,
  CycleEditor:{track(){},refresh(){},reset(){}}
});
const run=source=>vm.runInContext(source,context);
run(read('steps'));
run(read('studio').replace(/\ninit\(\);\s*$/,''));
run(`
  queueDraftCheck=updateUndo=()=>{};
  notify=message=>{throw Error(message)};
  render=(refresh=true)=>{
    if(!refresh)return;
    panel(Steps.summary(current()));
    Steps.mount(current());
  };
  graph.nodes=['first','second'].map(id=>({id,kind:'check',out:'text',config:{op:'nonempty',arg:''}}));
  selection='first';
  render();
`);
const arg=()=>run('current().config.arg');
const input=()=>controls.get('cfg-arg');
const select=async(op,el=controls.get('cfg-op'))=>{
  el.value=op;
  await el.onchange({target:el});
};
function type(value,el=input()){
  el.value=value;
  el.oninput({target:el});
  el.onblur({target:el});
}
(async()=>{
  await select('contains');
  type('Library');
  const old=input(),menu=controls.get('cfg-op');
  await select('nonempty');
  assert.equal(arg(),'');
  assert(!run('JSON.stringify(graph)').includes('Library'));
  await select('contains');
  assert.equal(arg(),'Library');
  const rev=run('revision');
  type('detached',old);
  await select('equals',menu);
  assert.equal(run('revision'),rev);
  assert.equal(arg(),'Library');
  await select('equals');
  assert.equal(arg(),'');
  type('  A\nB  ');
  await select('contains');
  assert.equal(arg(),'Library');
  await select('equals');
  assert.equal(arg(),'  A\nB  ');
  await select('nonempty');
  run("selection='second';render()");
  await select('contains');
  assert.equal(arg(),'');
  assert.equal(input()['aria-invalid'],'true');
  const problem=controls.get(input()['aria-describedby']);
  assert.equal(problem.hidden,false);
  type(' \n\t');
  assert.equal(problem.hidden,false);
  type(' second ');
  assert.equal(problem.hidden,true);
  assert.equal(arg(),' second ');
  run("selection='first';render()");
  await select('contains');
  assert.equal(arg(),'Library');
  await select('nonempty');
  run('epoch++;render()');
  await select('contains');
  assert.equal(arg(),'');
  type('Cycle');
  await select('nonempty');
  run('graph=copy(graph);render()');
  await select('contains');
  assert.equal(arg(),'');
  run("current().kind='script';render()");
  assert.equal(input()['aria-invalid'],'true');
  type('library');
  await select('upper');
  await select('contains');
  assert.equal(arg(),'library');
  run('travel(past,future)');
  assert.equal(run('current().config.op'),'upper');
  run('travel(future,past)');
  assert.equal(arg(),'library');
  await select('dependencies');
  assert.equal(arg(),'tasks');
  type('');
  await select('upper');
  await select('dependencies');
  assert.equal(arg(),'');
  await select('field');
  type('total');
  run("current().out='number'");
  await select('upper');
  await select('field');
  assert.equal(arg(),'total');
  assert.equal(run('current().out'),'number');
  run('locked=true');
  type('blocked');
  await select('contains');
  assert.equal(arg(),'total');
  // Simulate a delayed validation reply after a replacement configuration.
  run(`
    locked=false;
    modal=(title,html)=>{panel('<dialog id="modal">'+html+'</dialog>');$('modal').open=true;};
    closeModal=()=>{$('modal').open=false;};
    const ProgramEditor={mount:()=>true};
    let resolve;
    api=()=>new Promise(done=>resolve=done);
  `);
  await select('program');
  await controls.get('editContents').onclick();
  const pending=controls.get('applyStep').onclick();
  run("current().config={op:'contains',arg:'Keep'};resolve({out:'object'})");
  await pending;
  assert.equal(arg(),'Keep');
  assert.match(controls.get('stepIssue').textContent,/draft changed/);
  console.log('Step argument regression passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
