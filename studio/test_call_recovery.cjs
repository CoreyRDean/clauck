'use strict';
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const source=fs.readFileSync(__dirname+'/web/runs.js','utf8');
const render=source.slice(source.indexOf('  function callProblem('),source.indexOf('  function navigation('));
function view(providerHold,error='prior_attempt',status='failed',retries=1,runStatus="paused"){
  const retry={setAttribute(){}};
  const box={setAttribute(){},lastElementChild:{append(button){assert.equal(button,retry);}}};
  const panel={querySelector:()=>({before(){},remove(){}})};
  const handlers={};
  let opened=0;
  const run={status:runStatus,providerHold,retryLimit:2,trace:{step:{usesModel:true}},
    states:{step:{status,error,retries,attempts:2}},
    events:error==='busy'?[]:[{node:'step',seq:3,status:'uncertain',event:'error'}]};
  vm.runInNewContext(render+'\nrecovery();',{run,runNode:'step',ended:s=>s==='cancelled',
    document:{createElement:()=>box},esc:String,explain:String,button:(id,label)=>label,click(id,handler){handlers[id]=handler;},providerSettings(){opened++;},
    $:id=>id==='cmd-retry'?retry:id==='panel'?panel:{closest:()=>({insertAdjacentHTML(where,html){if(where==="beforeend") box.innerHTML=html;}})}});
  assert.equal(opened,0);
  if(box.innerHTML?.includes('Open Codex settings')) assert.equal(typeof handlers.recoverySettings,'function');
  if(handlers.recoverySettings){
    assert.match(box.innerHTML,/Open Codex settings/);
    handlers.recoverySettings();
    assert.equal(opened,1);
  }
  if(runStatus==='cancelled'){
    assert.equal(handlers['jumpProblem'],undefined);
    return box.innerHTML||'';
  }
  assert.equal(retry.disabled,Boolean(providerHold&&error!=='busy')||error==='service_policy'||retries>=2);
  return box.innerHTML;
}
assert.match(view('busy'),/Wait.*Refresh/);
assert.match(view('busy','busy'),/queue this retry/);
assert.match(view('prior_attempt'),/leave the hold in place/);
assert.match(view('trial_storage'),/intact/);
assert.doesNotMatch(view('unknown'),/select “Review previous turn”/);
assert.match(view(''),/note is required/);
assert.match(view('','timeout','uncertain'),/stays paused/);
assert.match(view('','timeout','failed',2),/no retries left/);
assert.doesNotMatch(view('','service_policy'),/Confirming Retry/);
const first=view('','service_error','uncertain',0);
assert.match(first,/No confirmed result.*could not identify the cause.*may have used.*Open Codex settings/s);
assert.doesNotMatch(first,/No new model request sent/);
assert.doesNotMatch(view('prior_attempt','trial_stopped','uncertain'),/No new model request sent/);
for(const code of ['prior_attempt','trial_stopped']){
  const held=view('prior_attempt',code);
  assert.match(held,/No new model request sent.*Earlier call .*#3.*may have used/s);
  assert.doesNotMatch(held,/Confirming Retry/);
}
assert.match(view('prior_attempt','trial_stopped','failed',1,'cancelled'),/Open Codex settings/);
assert.equal(view('','trial_stopped','failed',1,'cancelled'),'');

const studio=fs.readFileSync(__dirname+'/web/studio.js','utf8');
const dialog=studio.slice(studio.indexOf('function actionDialog('),studio.indexOf('function incomingEvidence('));
function retryDialog(error,node='step',status='failed'){
  let confirm,label;
  const run={id:'run',states:{step:{status,error}},events:[{seq:3,node,status:'uncertain'}]};
  vm.runInNewContext(dialog+"\nactionDialog('retry',true);",{
    run,runNode:'step',acting:false,button:()=>'',showData:()=>'',modal(){},
    field(id,text){label=text;return '';},click(id,handler){confirm=handler;},$:()=>({value:' '})
  });
  return {confirm,label};
}
(async()=>{
  for(const code of ['trial_stopped','prior_attempt']){
    const dialog=retryDialog(code);
    assert.match(dialog.label,/required/);
    await assert.rejects(dialog.confirm(),/previous effects/);
    assert.match(retryDialog(code,'other').label,/optional/);
  }
  assert.match(retryDialog('size').label,/optional/);
  assert.match(retryDialog('service_error','other','uncertain').label,/required/);
  console.log('Call recovery, manual settings links and retry notes passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
