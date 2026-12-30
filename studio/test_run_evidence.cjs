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

// A collected answer gets its labels only from the matching recorded form.
const fields=[{id:'pick',label:'Which draft?',kind:'choice',options:[{value:'right',label:'Second draft'}]}];
const answers={pick:'right'};
run.graph={nodes:[{id:'step',kind:'script',config:{op:'collect'}}]};
run.trace={upstream:{kind:'human',label:'Choose',verified:true}};
run.states.upstream={status:'completed',version:'v1',formEvidence:{form:{fields}},output:answers};
const input={source:'upstream',port:'answers',use:'used',version:'v1'};
const output={...state,output:{answers:{...answers}}};
const result=()=>mounts[0][2].result;
render(output,{...info,ports:[input]});
assert.equal(result().groups.get('answers').fields,fields);
assert.equal(result().groups.get('answers').label,'Choose');
for(const change of [{use:'unavailable'},{version:'v2'}]){
  render(output,{...info,ports:[{...input,...change}]});
  assert.equal(result().groups.size,0);
}
render({...state,output:{answers:{pick:'left'}}},{...info,ports:[input]});
assert.equal(result().groups.size,0);
run.trace.upstream.verified=false;
render(output,{...info,ports:[input]});
assert.equal(result().groups.size,0);
render({...state,output:answers,formEvidence:{form:{fields:[]},design:{fields}}},{...info,kind:'human'});
assert.equal(result().fields,fields);

run.trace.upstream.verified=true;
run.graph.nodes[0].config={op:'template',arg:'{answers}'};
const text=JSON.stringify(answers);
const textInfo={...info,kind:'script',ports:[input]};
render({...state,output:text},textInfo);
assert.equal(mounts[0][1],text);
assert.equal(mounts[0][2].label,'Text · Answer preview');
assert.equal(result().preview,answers);
for(const raw of ['{"pick":"left"}','{"pick":"left","pick":"right"}',text+'!', 'Not a form']){
  render({...state,output:raw},textInfo);
  assert.equal(mounts.length,0);
}
run.graph.nodes[0].config.arg=text;
render({...state,output:text},textInfo);
assert.equal(mounts.length,0);
render({...state,output:{other:'right'},formEvidence:{form:{fields}}},{...info,kind:'human'});
assert.equal(result().fields,null);

// A qualified result must resolve the recorded child, not an unrelated root
// step with the same short ID or the currently edited graph.
const child={nodes:[{id:'step',kind:'script',config:{op:'collect'}}]};
const section={nodes:[{id:'inner',kind:'cycle',config:{pin:'form'}}],packages:{form:child}};
run.graph={nodes:[{id:'repeat',kind:'repeat',config:{pin:'section',limit:2}},
  {id:'step',kind:'script',config:{op:'template',arg:text}}],packages:{section}};
env.graph={nodes:[{id:'step',kind:'script',config:{op:'template',arg:'literal'}}]};
env.runNode='repeat:2/inner/step';
const source='repeat:2/inner/upstream';
run.trace[source]={...run.trace.upstream,label:'Recorded question'};
run.states[source]={...run.states.upstream};
const nestedInfo={...info,kind:'script',ports:[{...input,source}]};
render(output,nestedInfo);
assert.equal(result().groups?.get('answers')?.fields,fields,'Nested record lost the recorded form');
assert.equal(result().groups.get('answers').label,'Recorded question');
child.nodes[0].config={op:'template',arg:'{answers}'};
render({...state,output:text},nestedInfo);
assert.equal(result().preview,answers);
child.nodes[0].config.arg=text;
render({...state,output:text},nestedInfo);
assert.equal(mounts.length,0,'Literal JSON-looking text must remain text');
child.nodes[0].config={op:'collect'};
run.states[source].formEvidence={form:{fields:[{...fields[0],id:'newQuestion'}]}};
render(output,nestedInfo);
assert.equal(result().groups.size,0,'Changed keys must not relabel recorded results');
delete run.states[source].formEvidence;
render(output,nestedInfo);
assert.equal(result().groups.size,0,'Missing form evidence must remain unlabeled');
run.states[source].formEvidence={form:{fields}};
for(const path of ['repeat:3/inner/step','repeat/inner/step','repeat:1/inner:2/step','missing/inner/step']){
  env.runNode=path;
  render(output,nestedInfo);
  assert.equal(result().groups,undefined,'Unresolved paths must not borrow metadata');
}
env.runNode='repeat:2/inner/step';
run.states[source].version='changed';
render(output,nestedInfo);
assert.equal(result().groups.size,0,'Do not borrow metadata from a later attempt');
console.log('Run evidence checks passed');
