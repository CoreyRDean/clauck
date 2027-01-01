// The request promise stays open until we inspect the actual busy controls.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const code=fs.readFileSync(process.argv[2]||__dirname+'/web/studio.js','utf8');
const source=code.slice(code.indexOf('async function deliveryDialog('),code.indexOf('function budgetSummary('));
const buttons=[{disabled:false},{disabled:false},{disabled:false},{disabled:true}];
const group={
  setAttribute(key,value){this[key]=value;},removeAttribute(key){delete this[key];},
  getAttribute(key){return this[key];},querySelectorAll(selector){
    return selector==='button:enabled'?buttons.filter(b=>!b.disabled):buttons;
  }
};
buttons[0].closest=selector=>selector==='.runExports'?group:null;
let finish,confirmed=true,shown='',reveal;
const calls=[],messages=[];
const run={id:'example'};
const dialog=vm.runInNewContext(source+'\ndeliveryDialog',{
  run,$:key=>key==='deliver'?buttons[0]:key==='findEvidence'&&shown.includes('Show in Finder'),esc:String,showData:JSON.stringify,
  button:(id,label)=>label,click:(id,action)=>{assert.equal(id,'findEvidence');reveal=action;},
  notify:text=>messages.push(text),modal:(title,body)=>{shown=body;messages.push(title);},refreshRun:async()=>{},
  crypto:{randomUUID:()=>'1'.repeat(32)},confirm:()=>confirmed,
  api:(op,data)=>new Promise((resolve,reject)=>{calls.push({op,...data});finish={resolve,reject};})
});
(async()=>{
  const first=dialog('receipt');
  assert.ok(buttons.every(b=>b.disabled));
  assert.equal(group['aria-busy'],'true');
  const repeat=dialog('receipt');
  assert.deepEqual(calls,[{op:'reconcile',id:'example',occurrence:'receipt',confirmPrivate:false}]);
  finish.resolve({receipt:{copies:{local:'verified'},sha256:'synthetic'},path:'fixture'});
  await Promise.all([first,repeat]);
  assert.equal(group['aria-busy'],undefined);
  assert.deepEqual(buttons.map(b=>b.disabled),[false,false,false,true]);
  assert.deepEqual(messages,['Private copy · verified']);
  const pending=dialog('other');
  finish.reject(Error('Read failed'));
  await pending;
  assert.match(messages.at(-1),/Read failed/);
  assert.deepEqual(buttons.map(b=>b.disabled),[false,false,false,true]);
  confirmed=false;
  await dialog();
  assert.equal(calls.length,2);
  confirmed=true;
  const save=dialog();
  assert.equal(calls.at(-1).op,'deliver');
  assert.equal(calls.at(-1).confirmPrivate,true);
  finish.resolve({receipt:{copies:{local:'verified'},sha256:'synthetic'},path:'fixture'});
  await save;
  const opening=reveal();
  assert.deepEqual(calls.at(-1),{op:'reveal-evidence',id:run.id,occurrence:'1'.repeat(32)});
  finish.resolve({shown:true});await opening;
  assert.deepEqual(buttons.map(b=>b.disabled),[false,false,false,true]);
  console.log('Recheck busy, duplicate, recovery and confirmation checks passed.');
})().catch(err=>{console.error(err);process.exitCode=1;});
