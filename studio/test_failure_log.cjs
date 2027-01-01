'use strict';
// Synthetic display timeline only. The inspector has no API or browser access.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const source=fs.readFileSync(__dirname+'/web/runs.js','utf8');
const proof={provider:'codex',family:'service_internal',phase:'turn',attempted:true,
  audit:'passed',retry:'review',httpClass:'5xx'};
function row(seq,failure=proof,extra={}){
  return {node:'draft',time:1,seq,event:'error',attempt:seq,
    status:failure.attempted?'uncertain':'failed',failure,...extra};
}
function render(events,whole=false){
  const run={events,states:{draft:{},second:{}}};
  const inspector=vm.runInNewContext(source.replace('return {counts,index',
    'return {log(whole){logStep=runNode;allEvents=whole;return activity();},counts,index')+'\nRunInspector',
    {run,runNode:'draft',esc:String,button:()=>''});
  return inspector.log(whole);
}
const events=[row(1,proof,{serviceMessage:'Codex reported a server error.'}),
  row(2,{...proof,phase:'preflight',attempted:false,audit:'not_run',retry:'wait',httpClass:undefined}),
  row(3,{...proof,phase:'stream',audit:'failed',retry:'stop',httpClass:'4xx'},{node:'second'})];
const step=render(events),whole=render(events,true);
assert.match(step,/This step · 2 events/);
assert.match(step,/preparing the request.*did not try to send.*No follow-up account check ran.*Wait and check/);
assert.match(step,/Codex reported a server error.*starting the model request.*does not confirm delivery.*<details .*id="callReceipt1".*account check passed.*cannot confirm the result or cost.*HTTP 5xx.*<\/details>/);
assert.doesNotMatch(step,/HTTP 4xx|callReceipt3/);
assert.match(whole,/Whole run · 3 events/);
assert.match(whole,/receiving the response.*account check failed.*Do not repeat.*HTTP 4xx/);
assert.match(render([row(1,{...proof,audit:'unknown',retry:'unknown'})]),/check is unconfirmed.*No retry guidance/);
const legacy=row(1);
delete legacy.failure;
assert.doesNotMatch(render([legacy]),/callReceipt|send|follow-up|unavailable/);
const marker='<private>';
const bad=[row(1,proof,{failureUnavailable:true}),row(2,proof,{status:'failed'}),
  row(3,{...proof,attempted:1}),row(4,{...proof,phase:'constructor'}),
  row(5,{...proof,audit:marker}),row(6,{...proof,retry:marker})];
const invalid=render(bad);
assert.equal(invalid.match(/Call details unavailable/g).length,bad.length);
assert.doesNotMatch(invalid,/private|send|HTTP|follow-up/);
const clean=render([row(1,{...proof,httpClass:marker,family:marker,message:marker},{error:marker})]);
assert.doesNotMatch(clean,/private|HTTP/);
assert.match(clean,/callReceipt1/);
console.log('Step and whole-run failure details passed');
