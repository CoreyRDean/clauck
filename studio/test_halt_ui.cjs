'use strict';
// Real editor, plan, card and halt controls against a synthetic DOM and event journal.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const ids={haltHard:{},modal:{open:false},stage:{removeAttribute(){}},nodes:{},returnPaths:{}};
const calls=[],timers=new Set(),notifications=[];
const ctx=vm.createContext({
  window:{},location:{},sessionStorage:{getItem(){}},document:{getElementById:k=>ids[k]},
  confirm:()=>false,send:async(op,data)=>calls.push([op,JSON.parse(JSON.stringify(data))]),
  seen:()=>{},notifications,setTimeout(fn){timers.add(fn);return fn;},clearTimeout(fn){timers.delete(fn);}
});
const run=code=>vm.runInContext(code,ctx);
for(const file of ['steps','cycles','cards','returns','halt','runs','studio'])
  run(fs.readFileSync(__dirname+'/web/'+file+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  render=fit=transform=wires=queueDraftCheck=refreshRun=seen;
  api=send;notify=m=>notifications.push(m);
  graph.nodes=[{id:'ok',kind:'input',label:'Flag',x:0,y:0,out:'boolean',config:{}}];
  graph.nodes.push({id:'halt',kind:'halt',out:'none',x:300,y:0,label:'Stop',config:copy(kinds.halt[1])});
  selection='halt';
`);
assert.equal(run('current().config.mode'),'soft');
assert.match(run('Steps.summary(current())'),/Connect one input/);
run("connect(graph,'ok','halt');graph.edges[0].when='only-false';current().config.reason='<unsafe>';draw()");
assert.match(ids.nodes.innerHTML,/Soft Halt/);
const card=ids.nodes.innerHTML.split('data-node="halt"')[1];
assert.match(card,/only-false/);
assert.match(card,/&lt;unsafe&gt;/);
assert.doesNotMatch(card,/class="port out|<unsafe>|→/);
assert.equal(run('current().out'),'none');
assert.equal(run('sink(graph)'),undefined);
assert.throws(()=>run("connect(graph,'halt','halt')"),/has no output/);
assert.throws(()=>run("connect(graph,'ok','halt')"),/one input/);
run("graph.nodes.push({id:'result',kind:'script',out:'boolean',config:{op:'identity',arg:''}});connect(graph,'ok','result')");
assert.equal(run('sink(graph).id'),'result');
assert.equal(run('CycleEditor.outputOf(graph)'),'boolean');
assert.match(run('HaltUI.notice(graph)'),/entire parent/);
assert.equal(run("HaltUI.notice({nodes:[{kind:'repeat',config:{pin:'child',limit:0}}],packages:{child:graph}})"),'');
assert.match(run('Steps.summary(current())'),/Only on false/);
assert.doesNotMatch(run('Steps.summary(current())'),/<unsafe>/);
for(const name of ['haltMode','haltWhen','haltReason']) ids[name]={isConnected:true};
run('Steps.mount(current())');
ids.haltWhen.value='true';
ids.haltWhen.onchange();
assert.equal(run('graph.edges[0].when'),'true');
ids.haltMode.value='hard';
ids.haltMode.onchange();
assert.equal(run('current().config.mode'),'hard');
run('travel(past,future)');
assert.equal(run('current().config.mode'),'soft');
run(`
  run={id:'A',status:'halted',graph,digest:'abc',events:[{seq:18}],states:{
    'child/stop':{status:'halted'},other:{status:'uncertain'},skipped:{status:'cancelled'}},
    halt:{node:'child/stop',seq:7,mode:'soft',reason:'<unsafe>',
      active:['other'],pending:['other'],unresolved:['other'],acknowledged:[]}};
  HaltUI.bindRun(run);
  schedule();
`);
assert.equal(timers.size,1);
assert.equal(run('RunInspector.focus(run)'),'child/stop');
assert.equal(run("commands('halted').length"),0);
assert.equal(run('decisions(run.states.other).length'),0);
assert.match(run('RunInspector.progress()'),/Halted · finishing/);
const body=run('HaltUI.banner(run)');
assert.match(body,/1 step is finishing/);
assert.match(body,/1 unconfirmed outcome/);
assert.doesNotMatch(body,/<unsafe>/);
(async()=>{
  const stop=ids.haltHard.onclick;
  await stop();
  assert.equal(calls.length,0);
  ctx.confirm=()=>true;
  const first=stop();
  await stop();
  await first;
  assert.deepEqual(calls,[['action',{id:'A',command:'halt-hard',expected:7}]]);
  run("run={...run,id:'B'}");
  await stop();
  assert.equal(calls.length,1);
  run("run.halt.mode='hard';run.halt.pending=[];run.states.other.status='running';schedule()");
  assert.equal(timers.size,0);
  assert.match(run('HaltUI.banner(run)'),/Stop requested/);
  assert.match(run('HaltUI.banner(run)'),/unconfirmed/);
  assert.doesNotMatch(run('HaltUI.banner(run)'),/haltHard/);
  assert.deepEqual(notifications,[]);
  console.log('PASS Halt terminal ports, conditional wire, nesting, polling, consent and escalation');
})().catch(e=>{console.error(e);process.exitCode=1;});
