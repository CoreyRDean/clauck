'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const {first,at}=vm.runInNewContext(fs.readFileSync(__dirname+'/web/form-issues.js','utf8')+'\nFormIssues');
const field=(id,source='',label=id)=>({id,label,source,options:[]});
const ports=[{port:'record',from:'source'},{port:'backup'}];
const id='x'.repeat(48);
const fields=[field(id,'','Amount'),field(id,'','Tax'),field('x'.repeat(46)+'_2')];
const before=JSON.stringify(fields);
const issue=first(fields,ports);
assert.equal(issue.index,1);
assert.equal(issue.control,'fieldId');
assert.match(issue.message,/Tax/);
assert.match(issue.message,/Amount/);
assert.equal(issue.suggestion,'x'.repeat(46)+'_3');
assert.equal(at(fields,0,ports).index,0);
assert.equal(at(fields,2,ports),null);
assert.equal(JSON.stringify(fields),before);
fields[1].id=issue.suggestion;
assert.equal(first(fields,ports),null);
for(const key of ['','1answer','answer\n','ä','a'.repeat(49),'constructor','prototype','toString','hasOwnProperty']){
  const rows=[field(key),field('answer_2')];
  const fix=first(rows,[]);
  assert.equal(fix.control,'fieldId');
  rows[0].id=fix.suggestion;
  assert.equal(first(rows,[]),null);
}
assert.equal(first([field('Name'),field('name')],[]),null);
assert.equal(first([],[]),null);
for(const path of ['', '/record','/record/','/record//A B/☀/4/~1/~0/~01/constructor',
  '/record'+'/a'.repeat(31),'/record/'+'🌿'.repeat(504)]){
  assert.equal(first([field('answer',path)],ports),null,path);
}
for(const path of ['record','/','//key','/record/~','/record/~2','/missing/key','/constructor',
  '/record'+'/a'.repeat(32),'/record/'+'🌿'.repeat(505),null]){
  const invalid=first([field('answer',path,'Total')],ports);
  assert.equal(invalid.control,'fieldSource');
  for(const text of ['Total','/record','/backup']) assert.ok(invalid.message.includes(text));
  assert.equal(invalid.suggestion,null);
}
const choice=field('pick','','Choose a card');
choice.options=[{label:'Red',source:'/record/A'},{label:'Blue',source:'/old/B'}];
const option=at([choice],0,['record']);
assert.equal(option.control,'optionSource1');
for(const text of ['Choose a card','Blue','/old','/record']) assert.ok(option.message.includes(text));
choice.options[1].source='/record/B';
assert.equal(first([choice],['record']),null);
assert.equal(first([choice],[]).control,'optionSource0');
assert.match(first([choice],[]).message,/No inputs are connected/);
assert.equal(first([choice],null),null);
const conflict=[field('shared','/missing'),field('shared')];
assert.equal(first(conflict,ports).index,1);
assert.equal(first(conflict,ports).control,'fieldId');
conflict[1].id='fixed';
assert.equal(first(conflict,ports).control,'fieldSource');
console.log('Form output names and input references passed.');
