'use strict';
// Exercise the real dialog and library lookup without starting a browser.
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const calls=[], buttons={}, controls={begin:{},step:{},modal:{open:false},runStatus:{dataset:{}},runSheet:{addEventListener(){}},runBody:{addEventListener(){}},runFix:{}};
const context=vm.createContext({
  window:{addEventListener(){}}, location:{}, sessionStorage:{getItem(){}},
  document:{body:{dataset:{}},getElementById:id=>controls[id]},
  crypto:{randomUUID:()=> '0'.repeat(32)}, Sources:{controls:()=>''},
  calls,buttons,clearTimeout,setTimeout:()=>0
});
const run=code=>vm.runInContext(code,context);
for(const file of ['library','studio']){
  run(fs.readFileSync(__dirname+'/web/'+file+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
}
run(`
  let html='',pin='original';
  api=async(op,data)=>{
    calls.push({op,data});
    return {digest:pin,effects:[],plan:{},id:'run'};
  };
  modal=(_,text)=>{html=text;$('modal').open=true;};
  click=(id,fn)=>{buttons[id]=fn;};
  closeModal=openRun=()=>{};
  finishInspectorEdit=()=>true;
  attachInputs=inputs=>Object.assign(()=>{},{
    problem:()=>null,
    raw:()=>Object.fromEntries(inputs.map((n,i)=>[n.id,$('value'+i).value])),
    references:()=>undefined
  });
  planSummary=()=>'';
  graph.nodes=[{id:'text',kind:'input',out:'text'},{id:'flag',kind:'input',out:'boolean'}];
  const entry={pin,origin:'example',sample:{summary:'<safe>',inputs:{text:'</textarea>',flag:false}}};
  GraphLibrary.receive([entry]);
`);
(async()=>{
  await run('startDialog()');
  assert.match(run('html'),/&lt;safe&gt;/);
  assert.match(run('html'),/&lt;\/textarea&gt;/);
  assert.match(run('html'),/false<\/textarea>/);
  assert.deepEqual(calls.map(x=>x.op),['validate']);
  controls.value0={value:'A replacement'};
  controls.value1={value:'true'};
  await buttons.begin();
  assert.deepEqual({...calls.at(-1).data.rawInputs},{text:'A replacement',flag:'true'});
  controls.modal.open=false;
  await run("pin='edited';startDialog()");
  assert.doesNotMatch(run('html'),/Offline example|&lt;safe&gt;|false<\/textarea>/);
  controls.modal.open=false;
  await run("pin='original';GraphLibrary.receive([{...entry,origin:'saved'}]);startDialog()");
  assert.doesNotMatch(run('html'),/Offline example/);
  console.log('Passed sample display, escaping, manual start, replacement and graph changes.');
})().catch(err=>{console.error(err);process.exitCode=1;});
