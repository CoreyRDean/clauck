'use strict';
// Synthetic window only. Exercise the actual DynamicReview handlers without a server.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const pin='1'.repeat(64),candidate='2'.repeat(64),stamp='3'.repeat(64),token='decision';
const step={id:'gen',kind:'dynamic',out:'text',config:{goal:'Trim a title',generator:'agent',maxSteps:6,maxIterations:0}};
const graph={name:'New title',version:'1.0.0',nodes:[step],edges:[],packages:{}};
const wire={missing:'absent',target:'clean',label:'Trim <title>',port:'title',type:'text',
  choices:[{id:'start',kind:'input',label:'Title <img>'},{id:'another',kind:'script',label:'Another'}]};
const request={id:'job',node:'gen',expected:7};
const child={...graph,nodes:[{id:'start',kind:'input',out:'text',label:'Title'}]};
const calls=[],messages=[],ids={modal:{open:false}};
const $=id=>ids[id],esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
let html,focus,reply,save,ctx;
function modal(_,body){
  for(const id in ids)if(id!=='modal')delete ids[id];
  ids.modal.open=true;
  html=body;
  for(const [,id] of html.matchAll(/ id="([^"]+)"/g)){
    ids[id]={id,value:'',setAttribute(k,v){this[k]=v;},focus(){focus=id;}};
  }
  ids.generatedConfirm.hidden=true;
}
function pending(){
  const r=ctx.run;
  r.status='waiting';
  r.trace.gen={kind:'dynamic'};
  r.states.gen={status:'waiting',token,candidate,versions:{a:1}};
  r.dynamic.gen={graph:child,steps:2,iterations:0,turns:0,versions:{a:1},pin,candidate,inputDigest:pin,approved:false,effects:[]};
}
function result(body){
  return {stamp,pin,input:'start',result:'clean',inputType:'text',outputType:'text',steps:2,
    iterations:0,turns:0,effects:[],attemptsLeft:0,trial:{status:'completed',simulated:false,output:'<img>\r\n',issues:[]},
    ...(body.source?{edit:{source:body.source,graph:child}}:{})};
}
function show(){
  return vm.runInContext("DynamicReview.open({id:run.id,node:'gen',token:run.states.gen.token})",ctx);
}
const hit=id=>$(id).onclick();
const change=(id,value)=>{$(id).value=value;$(id).oninput();};
async function reset(mode='wire'){
  calls.length=messages.length=0;
  ids.modal.open=false;focus='';
  reply=result;
  save=()=>{pending();ctx.run.events.push({seq:8});return {id:'job',node:'gen',token};};
  ctx.run={id:'job',digest:pin,graph,events:[{seq:7}],status:'failed',inputs:{},grants:['inference'],dynamic:{},
    states:{gen:{status:'failed',error:'Missing title'}},trace:{gen:{kind:'dynamic',
      planRepair:{human:mode!=='json',inputType:'text',...(mode==='wire'?{connection:wire}:{})}}}};
  if(mode==='pending')pending();
  await show();
}
ctx=vm.createContext({$,esc,modal,json:JSON.stringify,same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),
  node:(key,g)=>g.nodes.find(n=>n.id===key),acting:false,finishInspectorEdit:()=>true,replayProblem:()=>'',
  refreshRun:async()=>{},notify:m=>messages.push(m),closeModal:()=>{ids.modal.open=false;},
  click:(id,fn)=>{$(id).onclick=fn;},button:(id,label)=>'<button id="'+id+'">'+esc(label)+'</button>',
  api:async(op,payload)=>{
    calls.push([op,JSON.parse(JSON.stringify(payload))]);
    if(op==='validate')return {digest:pin};
    if(op==='dynamic-preview')return reply(payload);
    if(op==='dynamic-repair')return save(payload);
    throw Error('Unexpected action '+op);
  }});
vm.runInContext(fs.readFileSync(__dirname+'/web/dynamic-review.js','utf8'),ctx);
(async()=>{
  await reset();
  assert.match(html,/Choose a source/);
  assert.doesNotMatch(html,/<img>|<title>/);
  assert.equal($('repairSource').value,'');
  assert.ok($('repairHuman').hidden&&$('repairPlan').disabled&&$('repairSave').hidden);
  await hit('repairPlan');await hit('repairSave');assert.deepEqual(calls,[]);
  change('repairSource','start');
  await Promise.all([hit('repairPlan'),hit('repairPlan')]);
  assert.deepEqual(calls,[['dynamic-preview',{...request,source:'start'}]]);
  assert.equal(focus,'planTrial');
  assert.match($('planTrial').innerHTML,/&lt;img&gt;/);
  assert.ok(!$('repairSave').disabled&&!$('repairSave').hidden);
  change('repairSource','another');await hit('repairSave');
  assert.equal(calls.length,1);
  assert.ok($('planTrial').hidden);
  await hit('repairPlan');
  await Promise.all([hit('repairSave'),hit('repairSave')]);
  assert.deepEqual(calls.slice(1,3),[['dynamic-preview',{...request,source:'another'}],
    ['dynamic-repair',{...request,source:'another',preview:stamp}]]);
  assert.deepEqual(calls.map(c=>c[0]),['dynamic-preview','dynamic-preview','dynamic-repair','validate']);
  assert.ok(!$('generatedAccept').disabled);
  assert.equal(ctx.run.dynamic.gen.approved,false);
  await reset();
  change('repairSource','start');
  let finish;
  reply=body=>new Promise(resolve=>{finish=()=>resolve(result(body));});
  const waiting=hit('repairPlan');
  await hit('repairSimple');
  change('repairQuestions','Check the title?');
  finish();await waiting;await hit('repairSave');
  assert.ok($('planTrial').hidden&&$('repairSave').disabled);
  assert.equal(calls.length,1);
  reply=body=>({...result(body),trial:{status:'blocked',issues:[
    {id:'ask',label:'Question',status:'blocked',reason:'A person must decide.',sources:['start']}]}});
  await hit('repairPlan');
  assert.deepEqual(JSON.parse(calls.at(-1)[1].reply.graph),{review:[{label:'Review 1',prompt:'Check the title?'}]});
  assert.match($('planTrial').innerHTML,/A person must decide/);
  await hit('repairJson');await hit('repairSave');
  assert.equal(calls.length,2);
  change('repairCode','{"name":"New"}');
  await hit('repairPlan');
  assert.equal(calls.at(-1)[1].reply.graph,'{"name":"New"}');
  $('repairCode').value='{}';await hit('repairSave');
  assert.equal(calls.length,3);
  assert.ok($('repairSave').disabled);
  await reset('json');
  change('repairCode','{}');
  await hit('repairPlan');
  ctx.run.events.push({seq:8});await hit('repairSave');
  assert.equal(calls.length,1);
  await reset('human');
  change('repairQuestions','Is it ready?');
  await hit('repairPlan');
  save=()=>{throw Error('Lost connection');};
  await hit('repairSave');await hit('repairSave');await hit('repairPlan');
  assert.deepEqual(calls.map(c=>c[0]),['dynamic-preview','dynamic-repair']);
  assert.match($('generatedNotice').textContent,/not confirmed/);
  assert.ok($('repairSave').disabled&&$('repairPlan').disabled);
  await reset();
  change('repairSource','start');
  reply=body=>({...result(body),edit:{source:'another',graph:child}});
  await hit('repairPlan');await hit('repairSave');
  assert.ok($('repairSave').disabled);
  assert.equal(calls.length,1);
  await reset();
  change('repairSource','start');
  reply=body=>({...result(body),trial:{status:'failed',issues:[{id:'check',label:'Wrong title',
    status:'failed',reason:'No title',sources:['clean']}]}});
  await hit('repairPlan');await hit('repairSave');
  assert.equal(calls.length,1);
  assert.ok($('repairSave').disabled&&!$('repairPlan').disabled);
  assert.match($('planTrial').innerHTML,/No title/);
  await reset();
  change('repairSource','start');
  reply=body=>({...result(body),trial:{status:'halted',issues:[{id:'inner/verify',label:'Check',
    status:'failed',reason:'No title',sources:['inner/title']}]}});
  await hit('repairPlan');await hit('repairSave');
  assert.equal(calls.length,1);
  assert.ok($('repairSave').disabled);
  assert.match($('generatedNotice').textContent,/Cannot verify/);
  reply=()=>{throw Error('Reopen this plan');};
  await hit('repairPlan');
  assert.ok($('planTrial').hidden&&$('repairSave').disabled);
  assert.match($('generatedNotice').textContent,/Reopen this plan/);
  await reset('pending');
  reply=body=>({...result(body),pin:'4'.repeat(64)});
  await hit('generatedTry');
  assert.match($('generatedNotice').textContent,/Cannot verify/);
  assert.ok($('planTrial').hidden);
  await reset('pending');
  reply=body=>({...result(body),turns:1,trial:{status:'simulated',issues:[],simulated:true,output:false}});
  await hit('generatedTry');
  assert.match($('planTrial').innerHTML,/sample data/);
  assert.match($('planTrial').innerHTML,/false/);
  assert.match($('planTrial').innerHTML,/exceed/);
  await reset('pending');
  reply=body=>new Promise(resolve=>{finish=()=>resolve(result(body));});
  const forgotten=hit('generatedTry');
  await hit('generatedLater');
  await reset();
  finish();await forgotten;
  assert.ok($('planTrial').hidden&&$('repairSave').disabled);
  await reset('pending');
  reply=body=>({...result(body),trial:{status:'failed',issues:[{id:'valid',label:'Title <img>',status:'failed',
    reason:'Supply a title.',sources:['clean']}]}});
  await hit('generatedTry');
  assert.deepEqual(calls.slice(1),[['dynamic-preview',{...request,candidate}]]);
  assert.match($('planTrial').innerHTML,/Supply a title/);
  assert.match($('planTrial').innerHTML,/Connected steps · clean/);
  assert.doesNotMatch($('planTrial').innerHTML,/<img>/);
  assert.equal(ctx.run.dynamic.gen.approved,false);
  assert.equal($('repairSave'),undefined);
  await reset('pending');
  ctx.run.queuedWork={};
  await hit('generatedTry');
  assert.deepEqual(calls.map(c=>c[0]),['validate']);
  console.log('Local plan preview, explicit connection choice, manual and human fixes, stale responses and fresh approval passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
