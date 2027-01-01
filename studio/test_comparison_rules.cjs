// Exercise the actual inspector, connection planner and undo history with inert controls.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const controls=new Map();
let markup='';
function panel(html){
  markup=html;
  controls.clear();
  for(const [,id] of html.matchAll(/ id="([^"]+)"/g))
    controls.set(id,{id,isConnected:true,setAttribute(k,v){this[k]=v;},classList:{add(){}},scrollIntoView(){}});
}
const context=vm.createContext({window:{},location:{},sessionStorage:{getItem(){}},panel,
  document:{getElementById:id=>controls.get(id)},CycleEditor:{track(){},refresh(){},reset(){}}});
const run=source=>vm.runInContext(source,context);
for(const file of ['steps','studio'])
  run(fs.readFileSync(__dirname+'/web/'+file+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  queueDraftCheck=updateUndo=()=>{};
  notify=message=>{throw Error(message)};
  render=()=>{panel(Steps.summary(current()));Steps.mount(current());};
  graph.nodes=['z','a','extra','number'].map(id=>({id,kind:'input',out:id==='number'?'number':'text',config:{}}));
  graph.nodes.push({id:'test',kind:'check',out:'text',config:{op:'nonempty',arg:''}});
  selection='test';render();
`);
async function select(value){
  const el=controls.get('cfg-op');
  el.value=value;
  await el.onchange({target:el});
}
(async()=>{
  for(const label of ['Does not have a value','Does not equal text','Does not contain text',
      'Inputs are equal','Inputs are different','First input contains second','First input does not contain second'])
    assert.ok(markup.includes(label),label);
  await select('not_contains');
  assert.equal(controls.get('cfg-arg')['aria-invalid'],'true');
  await select('not_contains_input');
  assert.ok(!controls.has('cfg-arg'));
  assert.match(markup,/choose Connect/);
  run("connect(graph,'z','test');render()");
  assert.throws(()=>run("connect(graph,'z','test')"),/different outputs/);
  assert.throws(()=>run("connect(graph,'number','test')"),/same type/);
  run("connect(graph,'a','test');render()");
  assert.match(markup,/First · z.*Second · a/);
  assert.throws(()=>run("connect(graph,'extra','test')"),/two inputs/);
  const swap=controls.get('swapInputs');
  await swap.onclick();
  assert.match(markup,/First · a.*Second · z/);
  await swap.onclick();
  assert.match(markup,/First · a.*Second · z/);
  run('travel(past,future)');
  assert.match(markup,/First · z.*Second · a/);
  run("graph.edges.pop();render()");
  await select('empty');
  assert.throws(()=>run("connect(graph,'a','test')"),/one input/);
  run("current().kind='script';render()");
  await select('equals_input');
  run("connect(graph,'a','test');render()");
  assert.equal(run('current().out'),'boolean');
  assert.match(markup,/true or false/);
  run('locked=true;render()');
  assert.ok(!controls.has('swapInputs'));
  console.log('Comparison inspector, connections, order, undo and locked view passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
