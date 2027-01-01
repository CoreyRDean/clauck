'use strict';
const assert=require('node:assert/strict');
global.esc=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
global.button=id=>id;
require('./web/resource-plan.js');
require('./web/attempt-history.js');

const access={instructions:[{id:'studio/outline',digest:'b'.repeat(64)}],tools:['read_source'],
  mcp:[{server:'connected',tools:[{name:'list'},{name:'lookup'}]}]};
const child={nodes:[{kind:'agent',id:'author',label:'Write',config:{access}}],edges:[]};
const key='cycle:2/author';
const r={graph:{nodes:[{id:'cycle',config:{pin:'a'}}],packages:{a:child}},trace:{[key]:{usesModel:true,label:'<draft>'}},
  grants:['inference'],status:'completed',states:{[key]:{attempts:1}},callBudget:{used:1,maximum:2}};
const row={node:key,start:8,attempt:1,role:'agent',kind:'first',reader:true,selectionRecorded:true,
  calls:{read_source:1,originals:1},outcome:'reply',returns:[0,2],received:true};
const render=(overrides={},checked=true)=>AttemptHistory.box(r,{checked},{...row,...overrides},true);
assert.equal(AttemptHistory.link(r),'attemptForRun');
assert.equal(AttemptHistory.link(r,key),'attemptForStep');
assert.equal(AttemptHistory.link({...r,needsBaseline:true}),'');
assert.equal(AttemptHistory.link({...r,grants:[]},key),'');
assert.equal(AttemptHistory.link({...r,states:{[key]:{attempts:0}}},key),'');
const receipt=render();
assert.match(receipt,/connected \/ lookup<\/bdi> · 2 approved results/);
assert.match(receipt,/connected \/ list<\/bdi> · 0 approved results/);
assert.match(receipt,/Included in the request/);
assert.match(receipt,/1 original read/);
assert.match(receipt,/Read files/);
assert.match(receipt,/&lt;draft&gt;/);
assert.doesNotMatch(receipt,/<draft>|Web on/);
assert.match(render({},false),/Selection recorded with the reply/);
const stale=render({outcome:'resources',received:false,calls:{},selectionRecorded:false,returns:undefined});
assert.match(stale,/Resource check failed/);
assert.match(stale,/No result receipt/);
assert.doesNotMatch(stale,/Included in the request|record checked/);
const unconfirmed=render({outcome:'uncertain',received:false,returns:undefined});
assert.match(unconfirmed,/Result uncertain/);
assert.match(unconfirmed,/Check for other effects/);
const totals=AttemptHistory.totals({used:9,received:8,roles:{agent:3,review:6},kinds:{first:1,revision:2,check:6},
  tools:{open_task:1,list_files:5,search_web:2,searches:1,failed:1,returns:3}},10);
for(const fact of ['9 of 10 attempts','6 Review checks','2 revisions','8 model replies','7 built-in requests',
                   '5 folder listings','0 original reads','0 working file reads','1 web reply','3 approved MCP results']){
  assert.ok(totals.includes(fact),fact);
}
console.log('Attempts and tools · current grants, nested steps, pinned selections, unconfirmed work and counts passed');

// A secondary action placed above Continue pushes it below the compact panel.
const studioSource=require('node:fs').readFileSync(require.resolve('./web/studio.js'),'utf8');
const pauseMarkup=studioSource.match(/^function limitCard\(\)\{[\s\S]*?^\}/m);
assert.ok(pauseMarkup);
const paused=require('node:vm').runInNewContext(pauseMarkup[0]+'\nlimitCard()',{
  run:{...r,status:'limited'},esc,AttemptHistory,
  limitStep:()=>({label:'Check draft',summary:'4 of 7 checks saved. Next up is check 5.'}),
  commandButton:name=>'primary-'+name,
});
assert.match(paused,/Next up is check 5\.[\s\S]*primary-extend[\s\S]*attemptForRun/);
