'use strict';
// node studio/test_required_text.cjs
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const controls=new Map(),get=id=>controls.get(id);
const ctx=vm.createContext({
  document:{getElementById:get},window:{addEventListener(){}},location:{},
  sessionStorage:{getItem(){}},Sources:{controls:()=>''}
});
const path=process.argv[2]||__dirname+'/web/studio.js';
vm.runInContext(fs.readFileSync(path,'utf8').replace(/\ninit\(\);\s*$/,''),ctx);
const inputs=[
  {id:'extra',kind:'input',out:'text',label:'Notes',config:{}},
  {id:'topic',kind:'input',out:'text',label:'Topic',config:{required:true}},
  {id:'audience',kind:'input',out:'text',label:'Audience',config:{required:true}}
];
let focused,refreshes=0;
const sample='  Initial topic  ';
const html=ctx.inputFields(inputs,{},n=>n.config.required?sample:'');
for(const [,id] of html.matchAll(/ id="([^"]+)"/g)){
  controls.set(id,{focus(){focused=id;},setAttribute(name,value){this[name]=value;},value:''});
}
for(const [,id,text] of html.matchAll(/<textarea id="([^"]+)"[^>]*>\n([^<]*)<\/textarea>/g)){
  get(id).value=text;
}
controls.set('error',{});
const mark=ctx.attachInputs(inputs,()=>refreshes++);
const topic=get('value1');
assert.equal(mark.problem(),null);
assert.equal(mark.raw().topic,sample);
assert.equal(mark.raw().extra,'');
const audience=get('value2');
audience.value='';
audience.oninput();
for(const blank of ['',' \t\n ','\u0085\u001c\u001f']){
  topic.value=blank;
  topic.oninput();
  const issue=mark.problem();
  assert.ok(issue,'Blank required text must block submission');
  assert.match(issue.message,/Topic/);
  assert.equal(topic.required,true);
  assert.equal(topic['aria-invalid'],'true');
  assert.match(topic['aria-describedby'],/\brequiredError1\b/);
  assert.equal(get('requiredError1').hidden,false);
  assert.ok(!get('value0').required);
  assert.equal(get('requiredError2').hidden,true);
  issue.focus();
  assert.equal(focused,'value1');
  assert.throws(()=>mark(true),/Topic/);
}
// Python str.strip keeps the byte order mark.
topic.value='\ufeff';
topic.oninput();
const next=mark.problem();
assert.match(next.message,/Audience/);
next.focus();
assert.equal(focused,'value2');
assert.equal(audience['aria-invalid'],'true');
assert.equal(mark.raw().topic,topic.value);
assert.equal(topic['aria-invalid'],'false');
assert.equal(get('requiredError1').hidden,true);
audience.value='Readers';
audience.oninput();
topic.value='  Revised\n topic  ';
topic.oninput();
assert.equal(mark.problem(),null);
assert.ok(refreshes>=3);
assert.deepEqual({...mark.raw()},{extra:'',topic:topic.value,audience:'Readers'});
mark(true);
assert.equal(topic.disabled,true);
mark(false);
assert.equal(topic.disabled,false);
console.log('Required and optional text checks passed');
