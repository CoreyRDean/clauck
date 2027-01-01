'use strict';
// Run node studio/test_recovery_review_ui.cjs. A DOM double receives only
// the display projection, never an engine, account, transport or live journal.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {test}=require('node:test');
const source=fs.readFileSync(__dirname+'/web/runs.js','utf8');
const script=new vm.Script(source.slice(source.indexOf('  function callProblem('),
  source.indexOf('  function navigation('))+'\nrecovery();');
const summary={candidate:true,reason:'candidate',disposition:'unknown',holdBinding:'unbound',
  revision:8,attempts:2,uncertainFailures:1,guardRefusals:1};
const snapshot='a'.repeat(64),marker='b'.repeat(64);
function render(review,{hold='prior_attempt',retry=false}={}){
  const run={status:'failed',states:{label:{status:'failed',error:'trial_stopped'}},
    events:Array.from({length:8},(_,i)=>({seq:i+1})),trace:{label:{usesModel:true}},
    replayBlocked:['label'],recoveryReview:review,providerHold:hold};
  const before=JSON.stringify(run);
  const handlers={},inserted=[];
  const control={remove(){this.removed=true;}};
  const box={setAttribute(k,v){this[k]=v;},focus(){this.focused=true;},scrollIntoView(){}};
  const panel={querySelector:selector=>selector==='.runMeter'?{before(el){inserted.push(el);}}:null};
  const bar={insertAdjacentHTML(where,text){assert.equal(where,'afterbegin');assert.equal(text,'Review call');}};
  const dom={refresh:{closest:()=>bar},panel,callRecovery:box,'cmd-retry':retry?control:null};
  script.runInNewContext({run,runNode:'label',ended:()=>false,document:{createElement(tag){
    assert.equal(tag,'section');return box;
  }},$:id=>dom[id],button:(id,text)=>text,click:(id,fn)=>{handlers[id]=fn;},esc:String,
  reveal:el=>el.focus(),api(){assert.fail('The review must never call a service');}});
  assert.equal(JSON.stringify(run),before);
  assert.deepEqual(inserted,[box]);
  assert.deepEqual(Object.keys(handlers),['jumpProblem']);
  handlers.jumpProblem();
  assert.equal(box.focused,true);
  assert.equal(box.tabIndex,-1);
  assert.equal(box['aria-label'],'Original result unknown');
  if(retry) assert.ok(control.removed&&control.disabled);
  const html=box.innerHTML;
  assert.match(html,/role="status"><strong>Original result unknown · Replay blocked/);
  assert.match(html,/may have used allowance or credits/);
  assert.match(html,/<details><summary>What Studio recorded<\/summary>/);
  assert.doesNotMatch(html,/<(?:button|a\b|form|input|script|img)|granted|approved|retry|clear hold|PRIVATE/i);
  return html;
}
test('frozen review distinguishes run-wide starts and later local refusals',()=>{
  const html=render(summary);
  assert.match(html,/Local starts across this run<\/dt><dd>2/);
  assert.match(html,/Uncertain outcomes on blocked steps<\/dt><dd>1/);
  assert.match(html,/Later refusals on those steps<\/dt><dd>1/);
  assert.match(html,/cannot tell you how many requests reached Codex/);
  assert.match(html,/older hold has no run ID/);
  assert.doesNotMatch(html,/fingerprints/);
});
test('evidence remains optional and never establishes a binding',()=>{
  const html=render({...summary,evidence:{snapshotHash:snapshot,markerHash:marker,extra:'PRIVATE'}});
  assert.ok(html.includes(snapshot)&&html.includes(marker));
  assert.match(html,/time alone cannot link/);
  assert.doesNotMatch(html.split('<details>')[0],/[ab]{64}/);
  const unavailable=render({...summary,holdBinding:'unavailable',
    evidence:{snapshotHash:snapshot,markerHash:marker}},{hold:''});
  assert.ok(unavailable.includes(snapshot)&&!unavailable.includes(marker));
  assert.match(unavailable,/No link/);
  const malformed=render({...summary,evidence:{snapshotHash:'<img src="PRIVATE">',markerHash:['PRIVATE']}});
  assert.doesNotMatch(malformed,/fingerprints/);
});
test('missing, stale and contradictory summaries keep the block and withhold evidence',()=>{
  for(const review of [undefined,null,{},...[{candidate:false},{reason:'invalid_record'},
    {disposition:'granted'},{revision:7},{attempts:0},{attempts:'PRIVATE'},
    {guardRefusals:3},{uncertainFailures:false}].map(p=>({...summary,...p,evidence:{snapshotHash:snapshot}}))]){
    const html=render(review,{retry:true});
    assert.match(html,/full record is unavailable/);
    assert.doesNotMatch(html,/Local starts|fingerprints|older hold has no run ID/);
  }
});
