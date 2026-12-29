'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const events=[
  {event:'started',attempt:2},
  {event:'reference',attempt:2,sourceCalls:[{ordinal:1,tool:'read_source',results:[{id:'S1/<note>',start:3,end:7}]}]},
  {event:'reference',attempt:2,sourceCalls:[{ordinal:2,tool:'search_sources',failed:true}]},
  {event:'interrupted',status:'uncertain',error:'raw diagnostic'}
].map((e,i)=>({...e,node:'draft',seq:i+1,time:0}));
const run={reference:'a'.repeat(64),events,states:{}};
const source=fs.readFileSync(__dirname+'/web/runs.js','utf8');
const env={run,runNode:'draft',esc:s=>String(s).replaceAll('<','&lt;'),button:()=>'',json:JSON.stringify};
const inspector=vm.runInNewContext(source.replace('return {counts,index','return {activity,counts,index')+'\nRunInspector',env);
const log=inspector.activity();
assert.match(log,/Interrupted · uncertain · attempt 2/);
assert.match(log,/S1\/&lt;note>.*4 bytes · \[3, 7\)/);
assert.match(log,/Delivery and use are unconfirmed/);
assert.match(log,/Source call 2 · Search sources · Failed/);
assert.doesNotMatch(log,/raw diagnostic|<note>/);
const info={ports:[],usesModel:true,verified:true};
const render=output=>inspector.view({status:'completed',attempts:2,retries:1,revisions:0,version:'v',output},info);
assert.match(render(''),/2 source calls.*1 failed/);
assert.notEqual(render(''),render('""'));
assert.notEqual(render('1'),render(1));
assert.match(render(1e20),/Exact digits unavailable/);
console.log('Source log and typed value checks passed');
