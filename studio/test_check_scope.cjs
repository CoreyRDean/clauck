'use strict';
// Exercise the same plan summaries used by the Run sheet and step inspector.
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const ctx=vm.createContext({window:{addEventListener(){}},location:{},sessionStorage:{getItem(){}}});
for(const name of ['setup-review','steps','studio']){
  const path=__dirname+'/web/'+name+'.js';
  vm.runInContext(fs.readFileSync(path,'utf8').replace(/\ninit\(\);\s*$/,''),ctx,{filename:path});
}
const {checkDetail,proofList}=vm.runInContext('Steps',ctx);
const info={kind:'check',verified:true,checkRule:'text_receipt',receiptName:'<note>.txt',
  ports:[{use:'used'},{use:'used'}],textSHA256:'d'.repeat(64)};
const state={status:'completed',version:'e'.repeat(64)};
const detail=checkDetail(info,state);
assert.ok(detail.includes('Text SHA-256')&&detail.includes(info.textSHA256));
assert.ok(!detail.includes('<note>')&&detail.includes('behavior remain unverified'));
for(const change of [{verified:false},{ports:[{use:'used'}]},{ports:[{use:'used'},{use:'waiting'}]},
    {textSHA256:'bad'},{textSHA256:undefined}]){
  const text=checkDetail({...info,...change},state);
  assert.ok(!text.includes('Text SHA-256')&&text.includes('No confirmed match'));
}
assert.ok(!checkDetail(info,{...state,status:'failed'}).includes('Text SHA-256'));
assert.equal(checkDetail({kind:'check'},state),'');
const pair={kind:'check',verified:true,checkRule:'coverage_v1',
  ports:[{port:'draft',source:'a',use:'used',version:'d'.repeat(64)},
         {port:'approved',source:'<owner>',use:'used',version:'f'.repeat(64)}],
  coverage:{requirements:20,tests:26,manual:5,evidence:1}};
const summaryText=checkDetail(pair,state);
assert.ok(summaryText.includes('Requirements · 20')&&summaryText.includes('Tests · 26')&&summaryText.includes('Manual · 5'));
assert.ok(summaryText.includes('f'.repeat(12))&&!summaryText.includes('<owner>'));
assert.ok(checkDetail({...pair,coverage:{terms:2}},state).includes('Approved lines · 2'));
for(const change of [{verified:false},{ports:pair.ports.slice(1)},{coverage:null},
    {coverage:{terms:-1}},{ports:pair.ports.map(w=>({...w,version:'bad'}))},
    {ports:pair.ports.map(w=>({...w,use:'inactive'}))}]){
  const text=checkDetail({...pair,...change},state);
  assert.ok(text.includes('No confirmed match')&&!text.includes('Requirements · 20'));
}
const rows=['contains','contains','result','text_receipt'].map((op,i)=>({key:'r'+i,
  step:{kind:'check',label:'<item>',config:{op}}}));
const list=proofList({definitions:rows});
assert.equal(list.split('Text only. Matching tags').length,2);
assert.ok(list.includes('Presence only')&&list.includes('4')&&!list.includes('<item>'));

const g={version:'1.2.3',nodes:[{id:'example',kind:'api',config:{mock:true}}]};
const summary=(plan,effects=[],cap=null)=>ctx.runScopeSummary(plan,g,effects,'a'.repeat(64),'Through view',cap,false);
const plain=summary({});
assert.ok(plain.label.includes('sample API')&&!plain.label.includes('live API'));
assert.ok(plain.detail.includes('v1.2.3')&&plain.detail.includes('a'.repeat(12)));
const model={turns:2,gates:[{}],programs:['temp'],apis:['send']};
const all=summary(model,['inference','haltParent'],7);
for(const bit of ['Through view','2 planned calls','limit 7','credits off','sample API','live API','local Script','parent can stop']){
  assert.ok(all.label.includes(bit),bit);
}
assert.match(all.detail,/No price estimate/);
assert.match(all.detail,/Step once/);
assert.match(summary(model,['inference'],0).detail,/At limit 0/);
assert.match(summary({turns:0},['inference']).label,/calls possible · check limit/);
console.log('Proof labels, incomplete bindings and Run scope boundaries passed.');
