'use strict';
// Verify the run inspector's value and metadata boundary with a presenter spy.
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const mounts=[],body={addEventListener(){},querySelectorAll(){return [];}};
const controls={classList:{add(){}},insertAdjacentHTML(){}};
const run={id:'run-1',status:'completed',inputs:{step:[1,2]},states:{
  upstream:{status:'completed',version:'old',output:{value:'<literal>',provenance:'fake'}}
}};
const env=vm.createContext({run,runNode:'step',json:JSON.stringify,click(){},
  esc:s=>String(s).replaceAll('<','&lt;'),document:{querySelector:()=>body},
  $:id=>({id,closest:()=>controls,querySelector:()=>({...body,querySelector:()=>null})}),
  EvidencePresenter:{mount:(el,value,meta)=>mounts.push([el.id,value,meta])}});
vm.runInContext(fs.readFileSync(process.argv[2]||__dirname+'/web/runs.js','utf8'),env);
function render(current,info){
  mounts.length=0;
  Object.assign(env,{current,info});
  const html=vm.runInContext('RunInspector.view(current,info)',env);
  vm.runInContext('RunInspector.bind(info)',env);
  mounts.forEach(([id],i)=>{assert.equal(id,'traceEvidence'+i);assert(html.includes('id="'+id+'"'));});
  return html;
}
const state={status:'completed',attempts:3,version:'v3',output:run.states.upstream.output};
const info={ports:[],verified:true};
assert(!render(state,info).includes('literal'));
assert.equal(mounts.length,1);
assert.equal(mounts[0][1],state.output);
assert.equal(JSON.stringify(mounts[0][2].provenance),JSON.stringify({run:'run-1',step:'step',version:'v3',attempt:3}));
assert(render(state,{...info,verified:false}).includes('does not match'));
assert.equal(mounts.length,0);
for(const output of ['<literal>','',null,false,0]){
  const html=render({...state,output},info);
  assert(html.includes('class="traceValue"')&&!html.includes('<literal>'));
  assert.equal(mounts.length,0);
}
const port={port:'in',source:'upstream',condition:'always',version:'old'};
for(const use of ['prior','next','used','unavailable','inactive','waiting','unused']){
  render({status:'ready'},{supplied:true,ports:[{...port,use},{...port,use,version:'new'}]});
  assert.equal(mounts[0][1],run.inputs.step);
  assert.equal(mounts[0][2].provenance.origin,'supplied');
  assert.equal(mounts.length,['prior','next','used'].includes(use)?2:1);
  if(mounts[1])assert.equal(mounts[1][2].provenance.use,use);
}
console.log('Run evidence checks passed');
