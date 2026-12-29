'use strict';
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const source=fs.readFileSync(__dirname+'/web/runs.js','utf8');
const render=source.slice(source.indexOf('  function callProblem('),source.indexOf('  function navigation('));
function view(providerHold,error='prior_attempt',status='failed',retries=1){
  const retry={setAttribute(){}};
  const box={setAttribute(){},lastElementChild:{append(button){assert.equal(button,retry);}}};
  const panel={querySelector:()=>({before(){},remove(){}})};
  const run={status:'paused',providerHold,retryLimit:2,trace:{step:{usesModel:true}},
    states:{step:{status,error,retries,attempts:2}},
    events:[{node:'step',seq:3,status:'uncertain',event:'error'}]};
  vm.runInNewContext(render+'\nrecovery();',{run,runNode:'step',ended:()=>false,
    document:{createElement:()=>box},esc:String,explain:String,button:()=>'',click(){},providerSettings(){},
    $:id=>id==='cmd-retry'?retry:id==='panel'?panel:{closest:()=>({insertAdjacentHTML(){}})}});
  assert.equal(retry.disabled,Boolean(providerHold)||error==='service_policy'||retries>=2);
  return box.innerHTML;
}
assert.match(view('busy'),/Wait.*Refresh/);
assert.match(view('prior_attempt'),/leave the hold in place/);
assert.match(view('trial_storage'),/intact/);
assert.doesNotMatch(view('unknown'),/select “Review previous turn”/);
assert.match(view(''),/note is required/);
assert.match(view('','timeout','uncertain'),/stays paused/);
assert.match(view('','timeout','failed',2),/no retries left/);
assert.doesNotMatch(view('','service_policy'),/Confirming Retry/);
console.log('8 recovery states passed');
