// Run the inspector against synthetic committed events. No browser or server.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const src=fs.readFileSync(process.argv[2]||require.resolve('./web/runs.js'),'utf8');
const run={status:'completed',states:{A:{},B:{}},events:[
  {seq:1,node:'A',time:1,event:'started',attempt:1},
  {seq:2,node:'B',time:2,event:'started',attempt:2},
  {seq:3,node:'A',time:3,event:'completed'},
  {seq:4,time:4,event:'cancelled'}
]};
let html='',focused='';
const text={textContent:''};
const details={dataset:{seq:'4'},isConnected:true,open:false,querySelector:()=>text};
const calls=[];
let resolve;
function api(op,body){
  calls.push([op,{...body}]);
  return new Promise(done=>resolve=done);
}
const controls=new Map();
function $(id){
  if(!controls.has(id)) controls.set(id,{
    id,classList:{add(){}},focus(){focused=id;},closest(){return this;},
    querySelector(selector){return selector==='.active'?null:this;},insertAdjacentHTML(){},
    addEventListener(){},querySelectorAll(){return [];},setAttribute(){}
  });
  return controls.get(id);
}
const info={ports:[]};
const ctx={api,run,runNode:'A',$,esc:String,button:(id,label)=>'<button id="'+id+'">'+label+'</button>',
  document:{querySelector:()=>$('traceBody')},click:(id,fn)=>$(id).click=fn,
  runPanel(){html=inspector.view(run.states[ctx.runNode],info);inspector.bind(info);}};
const inspector=vm.runInNewContext(src+'\nRunInspector',ctx);
$('traceBody').querySelectorAll=selector=>selector==='.operatorNote'&&html.includes('class="operatorNote"')?[details]:[];
const ids=()=>Array.from(html.matchAll(/id="logEvent(\d+)"/g),m=>Number(m[1]));
inspector.bind(info);
$('step-log').click();
assert.deepEqual(ids(),[3,1]);
$('logScope').click();
assert.equal(focused,'logScope');
assert.deepEqual(ids(),[4,3,2,1]);
ctx.runPanel();
assert.deepEqual(ids(),[4,3,2,1]); // refresh the same step
$('logScope').click();
assert.deepEqual(ids(),[3,1]);
$('logScope').click();
inspector.manual(); // same sequence as selecting a different step in studio.js
ctx.runNode='B';
ctx.runPanel();
assert.deepEqual(ids(),[2],'A manual jump to B should show only B');
assert.match(html,/This step · 1 event/);
$('logScope').click();
assert.match(html,/Whole run · 4 events/);
run.events=[];
ctx.runPanel();
assert.match(html,/No events for this run yet/);
$('logScope').click();
assert.match(html,/No events for this step yet/);
console.log('Log scope checks passed');
(async()=>{
  // A rejection belongs to the gate even when a different step is selected.
  Object.assign(run,{status:'rejected',events:[
    {seq:3,node:'B',time:3,event:'waiting'},
    {seq:4,node:'A',time:4,event:'reject',status:'rejected',hasOperatorNote:true}
  ]});
  inspector.start();
  $('step-log').click();
  assert.match(html,/Whole run · 2 events/);
  assert.match(html,/Operator note for event 4/);
  assert.equal(calls.length,0);
  $('logScope').click();
  assert.deepEqual(ids(),[3]);
  assert.doesNotMatch(html,/operatorNote/);
  Object.assign(run,{id:'synthetic',digest:'stable',status:'cancelled',events:[
    {seq:3,node:'B',time:3,event:'waiting'},
    {seq:4,time:4,event:'cancel',status:'cancelled',hasOperatorNote:true}
  ]});
  inspector.start();
  $('step-log').click();
  assert.match(html,/Whole run · 2 events/);
  assert.match(html,/Operator note for event 4/);
  assert.equal(calls.length,0);
  details.open=true;
  let pending=details.ontoggle();
  assert.deepEqual(calls,[['operator-note',{id:'synthetic',digest:'stable',seq:4}]]);
  const note='<button>Example</button>\nline two';
  resolve({note});
  await pending;
  assert.equal(text.textContent,note);
  assert.equal(text.innerHTML,undefined);
  details.open=false;
  await details.ontoggle();
  assert.equal(text.textContent,'');
  details.open=true;
  pending=details.ontoggle();
  details.open=false;
  await details.ontoggle();
  resolve({note});
  await pending;
  assert.equal(text.textContent,'');
  details.open=true;
  pending=details.ontoggle();
  resolve({});
  await pending;
  assert.match(text.textContent,/unavailable/);
  pending=details.ontoggle();
  run.id='different';
  resolve({note});
  await pending;
  assert.notEqual(text.textContent,note);
  $('logScope').click();
  assert.doesNotMatch(html,/operatorNote/);
  console.log('Operator note checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
