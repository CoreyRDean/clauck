'use strict';
// Run with node studio/test_repair_history.cjs. Use deferred validation to test history races.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const controls=new Map(),get=id=>controls.get(id);
function control(id){
  const children=[];
  const item={id,isConnected:true,classList:{add(){},toggle(){}},setAttribute(){},contains(){return false;},
    set innerHTML(html){
      for(const child of children.splice(0)){child.isConnected=false;controls.delete(child.id);}
      for(const [,key] of html.matchAll(/ id="([^"]+)"/g)) children.push(control(key));
    }
  };
  controls.set(id,item);
  return item;
}
for(const id of ('modal send panel title status undo redo add save saveAs start library compose canvasTab outlineTab '+
  'stage zoom outline hint crumbs').split(' ')) control(id);
const calls=[],checks=[], notices=[];
const env=vm.createContext({window:{addEventListener(){}},location:{},sessionStorage:{getItem(){}},
  document:{getElementById:get,body:{dataset:{}}},calls,checks,notices});
const run=code=>vm.runInContext(code,env);
run(fs.readFileSync(process.argv[2]||__dirname+'/web/cycles.js','utf8'));
run(fs.readFileSync(process.argv[3]||__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  modal=(title,body)=>{$('modal').open=true;$('modal').innerHTML=body;};
  closeModal=()=>{$('modal').innerHTML='';$('modal').open=false;};
  queueDraftCheck=jsonBadge=draw=focusSelection=()=>{};
  renderPanel=()=>{
    const n=current();
    $('panel').innerHTML=n?CycleEditor.summary(n):'';
    if(n) CycleEditor.mount(n);
  };
  render=()=>{renderChrome();renderPanel();};
  notify=text=>notices.push(text);
  const oldPin='a'.repeat(64),newPin='b'.repeat(64);
  const child=type=>({...empty(),name:'Inner',version:type==='text'?'1.0.0':'2.0.0',
    nodes:[{id:'item',kind:'input',out:type,config:{}}]});
  graph.packages[oldPin]=child('text');
  graph.nodes=[{id:'raw',kind:'input',out:'text',config:{}},
    ...['one','two'].map(id=>({id,label:id,kind:'cycle',out:'text',config:{pin:oldPin}}))];
  graph.edges=['one','two'].map(to=>({from:'raw',to,port:'item',type:'text',when:'always'}));
  selection='two';saved=JSON.stringify(graph);
  api=async(op,body)=>{
    calls.push(op);
    if(op==='updates') return {updates:{}};
    if(op==='validate') return new Promise((resolve,reject)=>checks.push({resolve,reject}));
    if(op!=='update-preview') throw Error('Unexpected call '+op);
    const candidate=copy(body.graph);
    candidate.packages[newPin]=child('number');
    Object.assign(node('one',candidate),{config:{pin:newPin},out:'number'});
    const ports=type=>({inputs:{item:type},outputs:{item:type},type});
    return {graph:candidate,id:body.id,pin:body.pin,previous:oldPin,fromVersion:'1.0.0',toVersion:'2.0.0',
      before:ports('text'),after:ports('number'),changes:['Changed input'],error:'one: expected number',
      conflicts:[{index:0,message:'Expected number'}],effects:[],priorEffects:[]};
  };
`);
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const review=()=>run("CycleEditor.review(node('one'),newPin)");
function original(){
  assert.ok(run("!repair&&!dirty()&&selection==='two'&&!past.length&&node('one').config.pin===oldPin"));
}
function draft(){
  assert.ok(run("repair?.id==='one'&&dirty()&&selection==='one'&&past.length===1&&node('one').config.pin===newPin"));
  assert.ok(run("node('two').config.pin===oldPin&&past[0].graph.nodes[1].config.pin===oldPin"));
  assert.ok(get('save').disabled&&get('saveAs').disabled&&get('start').disabled);
}
(async()=>{
  const initial=run('saved');
  await review();original();
  await get('cancelUpdate').onclick();original();
  await review();
  assert.ok(get('draftRepair').disabled);
  get('acceptPorts').checked=true;get('acceptPorts').onchange({target:get('acceptPorts')});
  assert.equal(get('draftRepair').disabled,false);
  await get('draftRepair').onclick();draft();
  run('travel(past,future)');original();
  run('travel(future,past)');draft();
  assert.equal(checks.length,2);
  checks[0].resolve();await tick();
  draft(); // A validation result from before undo must not clear the newer repair.
  checks[1].reject(Error('one: still incompatible'));await tick();
  draft();
  assert.equal(run('repair.error'),'one: still incompatible','Redo must process the current validation failure');
  assert.ok(run('repair.previous===oldPin&&repair.pin===newPin'));
  assert.ok(get('restorePin'));
  const stale=get('restorePin');
  run("edit(()=>{graph.name='Later change';})");
  await stale.onclick();
  assert.ok(!get('restorePin')||get('restorePin').disabled,'Do not discard a later edit');
  assert.ok(run("repair&&graph.name==='Later change'&&past.length===2"));
  run('travel(past,future)');draft();
  await get('restorePin').onclick();original();
  checks[2].reject(Error('Delayed failure'));checks[3].resolve();await tick();
  original();
  assert.ok(!get('save').disabled&&!get('start').disabled);
  assert.equal(run('future.length'),2);
  assert.equal(run('saved'),initial);
  // The most recent retry must win, including a success after a failed request.
  run('travel(future,past)');draft();
  checks[4].reject(Error('Validation unavailable'));await tick();
  assert.equal(run('repair.error'),'Validation unavailable');
  const first=get('retryRepair').onclick();
  const second=get('retryRepair').onclick();
  checks[5].resolve();await first;
  draft();
  checks[6].reject(Error('one: expected number'));await second;
  draft();
  run("edit(()=>{graph.nodes.push({id:'number',kind:'input',out:'number',config:{}});graph.edges[0].from='number';graph.edges[0].type='number';})");
  checks[7].resolve();await tick();
  assert.ok(run("!repair&&dirty()&&node('two').config.pin===oldPin&&node('one').config.pin===newPin"));
  assert.ok(!get('save').disabled&&!get('start').disabled);
  assert.equal(run('saved'),initial);
  assert.deepEqual(calls.filter(op=>!['update-preview','updates','validate'].includes(op)),[]);
  console.log('Repair history passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
