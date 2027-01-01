'use strict';
// Run actual preview handlers against a temporary in-memory DOM and a stub validator.
const assert=require('node:assert/strict'), vm=require('node:vm'), fs=require('node:fs');
const controls=new Map(), get=id=>controls.get(id);
const log=[], notices=[];
let markup='', validate;
const env=vm.createContext({
  window:{},location:{},sessionStorage:{getItem(){}},document:{getElementById:get},
  CycleEditor:{track(){},refresh(){},reset(){}},
  display(title,html){
    markup=html;
    controls.clear();
    controls.set('modal',{open:true});
    for(const [,id,value] of html.matchAll(/ id="([^"]+)"(?: value="([^"]*)")?/g)){
      controls.set(id,{value:value??'',disabled:false,textContent:''});
    }
  },
  send(op,payload){log.push(op);assert.equal(op,'validate');return validate(payload.graph);},
  message(text){notices.push(text);}
});
const js=code=>vm.runInContext(code,env);
js(fs.readFileSync(__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,''));
js(`
  modal=display;closeModal=()=>$('modal').open=false;
  api=send;notify=message;queueDraftCheck=()=>{};render=()=>{};
  const op=(id,kind,config={})=>({id,label:id,kind,config});
  graph.nodes=[op('source','input'),op('outer','repeat',{limit:2,pin:'one'}),
               op('text','loop',{limit:1}),op('fixed','cycle',{pin:'one'})];
  graph.packages.one={nodes:[op('in','input'),op('h','human',{form:{mode:'guided'}}),
    op('review','review',{criteria:['one','two']}),op('inside','loop',{limit:2})],packages:{}};
  const original=copy(graph);
`);
function input(id,value){
  const field=get(id);
  field.value=String(value);
  field.oninput?.();
}
(async()=>{
  assert.throws(()=>js("passNumber('26.5')"),/whole number/);
  assert.throws(()=>js("passNumber('257')"),/256/);
  assert.equal(js("passNumber('256')"),256);
  js('reviewLoops()');
  assert.match(get('loopTotal').textContent,/16 \/ 256 expanded steps.*9 \/ 256 iterations.*9 planned model turns/);
  assert.match(get('passCost0').textContent,/Up to 62 passes/);
  assert.equal(get('passes2'),undefined);
  assert.match(markup,/Fork to edit/);
  assert.ok(get('applyPasses').disabled);
  input('sharedPasses',30);
  await get('fillPasses').onclick();
  assert.match(get('passCost0').textContent,/Long loop.*120 added steps/);
  assert.equal(get('passes1').value,'30');
  input('passes0',63);
  assert.match(get('loopTotal').textContent,/260 \/ 256 expanded steps \(4 over\)/);
  await get('applyPasses').onclick();
  input('passes0',62);
  input('passes1',69);
  assert.match(get('loopTotal').textContent,/257 \/ 256 iterations \(1 over\)/);
  await get('applyPasses').onclick();
  input('passes1','');
  await get('applyPasses').onclick();
  assert.deepEqual(log,[]);
  input('passes1',68);
  assert.match(get('loopTotal').textContent,/256 \/ 256 expanded steps.*256 \/ 256 iterations/);
  assert.ok(js('same(graph,original)'));
  validate=()=>{throw Error('Incompatible ports');};
  await get('applyPasses').onclick();
  assert.match(notices.at(-1),/Incompatible ports/);
  assert.equal(js('past.length'),0);
  let resolve;
  validate=()=>new Promise(done=>{resolve=done;});
  const waiting=get('applyPasses').onclick();
  input('passes1',0);
  resolve({plan:{expanded:256,turns:189}});
  await waiting;
  assert.ok(js('same(graph,original)'));
  assert.equal(js('past.length'),0);
  validate=()=>({plan:{expanded:256,turns:189}});
  await get('applyPasses').onclick();
  assert.equal(js('past.length'),1);
  assert.equal(js('graph.nodes[1].config.limit'),62);
  assert.equal(js('graph.nodes[2].config.limit'),0);
  assert.ok(js('same(original.packages,graph.packages)'));
  js('travel(past,future)');
  assert.ok(js('same(graph,original)'));
  js('reviewLoops()');
  input('passes0',10);
  js('revision++');
  await get('applyPasses').onclick();
  assert.ok(js('same(graph,original)'));
  await get('closePasses').onclick();
  js('locked=true;reviewLoops()');
  assert.equal(get('applyPasses'),undefined);
  assert.equal(get('passes0'),undefined);
  assert.ok(js('same(graph,original)'));
  assert.deepEqual(log,['validate','validate','validate']);
  console.log('Loop preview, upper bounds, protected pins, stale replies, validation and one-step undo passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
