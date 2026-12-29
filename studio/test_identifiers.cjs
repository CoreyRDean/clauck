'use strict';
// Run with node studio/test_identifiers.cjs. Verify the markup without a browser.
const assert=require('node:assert/strict');
const vm=require('node:vm'), fs=require('node:fs');
const env=vm.createContext({location:{},sessionStorage:{getItem(){}},window:{}});
const run=code=>vm.runInContext(code,env);
for(const file of ['program-editor','steps','forms','studio']){
  run(fs.readFileSync(__dirname+'/web/'+file+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
}
function check(html,exact=true){
  const tag=html.match(/<(?:input|textarea)\b[^>]*>/)?.[0];
  assert.ok(tag,html);
  for(const attr of ['autocorrect="off"','autocapitalize="off"','spellcheck="false"','autocomplete="off"'])
    assert.equal(tag.includes(attr),exact,tag+' / '+attr);
}
const field=run('field');
for(const id of ['id','port','cfg-fields','fieldId','fieldSource','key12','optionSource7','sc-path','sc-glob','sc-id','source','schemaJSON','stepRaw']){
  check(field(id,id,'someCamelCase'));
}
for(const id of ['catRepoId','catUserId','sc-quiet','sc-limit','cfg-limit','cfg-expiresAfter','callLimit','extraAttempts']){
  check(field(id,id,'123'));
}
for(const id of ['label','cfg-prompt','cfg-criteria','gatePrompt','note','fieldHelp','optionLabel12']){
  check(field(id,id,'Ordinary sentence.',3),false);
}
for(const op of ['field','dependencies','contains','equals','sources','join','template','append']){
  const kind=op==='sources'?'check':op==='append'?'loop':'script';
  const markup=run('Steps.summary')({id:'A',kind,config:{op,arg:'userID'}});
  check(markup);
  assert.match(markup,/userID/);
}
for(const kind of ['object','array','paragraph']){
  check(run('Forms.render')({form:{fields:[{id:'test',options:[],kind,label:'Question'}]}}),kind!=='paragraph');
}
check(field('value0','Text','',3,false),false);
check(field('value0','JSON','',2,true));
// Inspect the actual ZIP editor output with a read-only graph and simulated controls.
const controls=new Map();
const get=id=>{
  if(!controls.has(id)) controls.set(id,{id,classList:{add(){}},replaceChildren(){},querySelectorAll:()=>[]});
  return controls.get(id);
};
env.document={getElementById:get};
run("locked=true;modal=()=>{};click=(id,fn)=>{$(id).onclick=fn;}");
env.step={id:'A',kind:'script',config:{op:'documents',
  arg:JSON.stringify({version:1,documents:{'UserID.txt':'/source/userID'}})}};
run('graph.nodes=[step];selection=step.id;Steps.mount(current());');
get('editContents').onclick();
const files=get('fileList').innerHTML;
assert.ok(files.includes('value="UserID.txt"'));
assert.ok(files.includes('value="userID"'));
for(const id of ['fileName0','fileField0']) check(files.slice(files.indexOf('<input id="'+id+'"')));
console.log('Exact input checks passed');
