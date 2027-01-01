'use strict';
// Synthetic accepted snapshots only. No browser, worker, or model.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const elements={nodes:{},returnPaths:{},stage:{removeAttribute(){}}};
const env=vm.createContext({
  window:{addEventListener(){}},location:{},sessionStorage:{getItem(){}},
  document:{getElementById:id=>elements[id]},
  CycleEditor:{active:()=>false,chosen:()=>false,next:()=>null}
});
const evaluate=s=>vm.runInContext(s,env);
for(const name of ['steps','cards','returns','studio'])
  evaluate(fs.readFileSync(__dirname+'/web/'+name+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
evaluate(`
  transform=wires=()=>{};
  graph.nodes=[{id:'join',kind:'script',label:'Join',out:'text',config:{op:'append'},x:0,y:0}];
  snapshot=graph;
  runNode=selection='join';
`);
const port=source=>({port:source,source,use:'waiting',condition:'always'});
function fixture(status='running'){
  return {id:'test',status:'running',states:{
    fast:{status:'completed',output:'retained',version:'v1'},slow:{status},join:{status:'ready'},
    unrelated:{status:'running'}
  },trace:{fast:{label:'Accepted',verified:true},slow:{label:'Slow branch'},
    join:{label:'Join',eligible:'blocked',ports:[port('fast'),port('slow')]},
    unrelated:{label:'Other work'}}};
}
function expect(data,label){
  env.sample=data;
  const before=JSON.stringify(data);
  evaluate('run=sample;draw()');
  const html=elements.nodes.innerHTML;
  assert.ok(html.includes(' · '+label+'" data-node="join"'),html);
  assert.ok(html.match(/class="cardStatus cut"[^>]*>(.*?)<\/span>/s)?.[1].includes(label),html);
  assert.doesNotMatch(html,/Blocked|cardRacer|data-continue-run|role="alert"|<img/);
  assert.equal(evaluate('selection===runNode&&runNode==="join"'),true);
  assert.equal(JSON.stringify(data),before);
}
const slow=fixture();
expect(slow,'Waiting for Slow branch');
for(const [status,label] of [['waiting','Needs input'],['failed','Upstream failed'],
                             ['uncertain','Unknown result'],['rejected','Rejected']]){
  const r=fixture(status);
  r.status=status;
  expect(r,label+' · Slow branch');
}
const stopped=fixture();
stopped.needsRecovery=true;
expect(stopped,'Interrupted · Slow branch');
const off=fixture('skipped');
off.trace.join.eligible='inactive';
expect(off,'Inactive');
const late=fixture('completed');
late.trace.slow.verified=true;
late.trace.join.eligible='ready';
expect(late,'Ready');
const missing=fixture();
delete missing.trace.slow;
expect(missing,'Waiting for inputs');
missing.states.fast.status='failed';
expect(missing,'Upstream failed · Accepted');
const baseline=fixture();
baseline.needsBaseline=true;
expect(baseline,'Unverified');
const unchecked=fixture();
unchecked.trace.fast.verified=false;
expect(unchecked,'Unverified · Accepted');
const both=fixture();
both.states.fast={status:'running'};
expect(both,'Waiting for inputs');
both.states.fast.status='failed';
expect(both,'Upstream failed · Accepted');
both.states.slow.status='uncertain';
expect(both,'Unknown result · Slow branch');
const guard=fixture();
guard.trace.join.guard='unrelated';
expect(guard,'Waiting for Other work');
const previous=fixture();
previous.trace.join.ports[1].use='prior';
expect(previous,'Waiting for inputs');
const repeated=fixture();
repeated.trace.join.ports.push(port('slow'));
repeated.trace.slow.label='<img>';
expect(repeated,'Waiting for &lt;img&gt;');
const held=fixture();
held.trace.join.ports[1].source='round:2/slow';
held.states['round:2/slow']={status:'uncertain'};
held.trace['round:2/slow']={label:'External write'};
expect(held,'Unknown result · External write');
console.log('Pending cards preserve selection, accepted siblings and snapshot states.');
