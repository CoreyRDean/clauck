'use strict';
// Run with node studio/test_return_value.cjs. Match the parent exits from cycles.extract.
const assert=require('node:assert/strict');
const vm=require('node:vm');
const source=require('node:fs').readFileSync(process.argv[2]||__dirname+'/web/cycles.js','utf8');
const detect=vm.runInNewContext(source+'\nCycleEditor.returnValue');
assert.equal(typeof detect,'function','CycleEditor must expose returnValue');

function example(multiple){
  const pin='a'.repeat(64);
  const output={id:'title',kind:'script',out:'text',label:'Title',config:{op:'trim',arg:''}};
  const input={id:'raw',kind:'input',out:'text',config:{}};
  const child={nodes:[input,output],edges:[{from:'raw',to:'title',type:'text',port:'raw',when:'always'}]};
  const source={id:'cycle',kind:'cycle',out:multiple?'object':'text',config:{pin}};
  const n={id:'title',kind:'script',out:'text',label:'Different label',config:{op:'identity',arg:''}};
  const wire={from:'cycle',to:'title',port:'value',when:'always',type:'text'};
  if(multiple){
    child.nodes.push({...output,id:'other'});
    child.edges.push({...child.edges[0],to:'other'});
    wire.outlet='title';
  }
  const g={nodes:[source,n],edges:[wire],packages:{[pin]:child}};
  return {g,n,output,source,wire,child};
}
for(const multiple of [false,true]){
  const {n,g,source,output}=example(multiple);
  const before=JSON.stringify(g);
  const match=detect(n,g);
  assert.equal(match?.source,source);
  assert.equal(match?.output,output);
  assert.equal(JSON.stringify(g),before,'Inspection must leave the graph intact');
  const cases={
    'user transform':({n})=>n.config.op='trim',
    'configured argument':({n})=>n.config.arg='prefix',
    'revision target':({n})=>n.config.target='draft',
    'non-script':({n})=>n.kind='check',
    'ordinary upstream step':({source})=>source.kind='script',
    'unavailable child':({g})=>g.packages={},
    'nonterminal step':({g})=>g.edges.push({from:'title',to:'next'}),
    'not connected':({g})=>g.edges=[],
    'ambiguous inputs':({g,wire})=>g.edges.push({...wire,from:'also'}),
    'conditional input':({wire})=>wire.when='true',
    'custom port':({wire})=>wire.port='custom',
    'cycle type mismatch':({source})=>source.out='boolean',
    'wire type mismatch':({wire})=>wire.type='boolean',
    'output type mismatch':({output})=>output.out='number',
    'step type mismatch':({n})=>n.out='object',
    'renamed target':({n,wire})=>wire.to=n.id='renamed',
    'internal child node':({child})=>{
      child.nodes.push({id:'sink',kind:'script',out:'text',config:{op:'trim',arg:''}});
      child.edges.push({from:'title',to:'sink',port:'value',when:'always',type:'text'});
    },
    'wrong outlet':({wire})=>wire.outlet=multiple?'other':'title',
    'missing upstream':({wire})=>wire.from='absent',
  };
  if(multiple) cases['aggregate instead of named output']=({wire})=>delete wire.outlet;
  for(const [label,alter] of Object.entries(cases)){
    const fixture=example(multiple);
    alter(fixture);
    assert.equal(detect(fixture.n,fixture.g),null,label);
  }
  assert.equal(detect(n,g)?.output,output,'A failed match must not affect the next lookup');
}
console.log('Cycle return value checks passed');

const read=name=>require('node:fs').readFileSync(__dirname+'/web/'+name+'.js','utf8');
const fixture=example(true);
fixture.source.label='Inside <Review>';
fixture.n.label='Approve it';
const context=vm.createContext({graph:fixture.g,repair:null,esc:s=>String(s).replaceAll('<','&lt;').replaceAll('>','&gt;')});
const {Steps,CycleEditor,renderNodeCard}=vm.runInContext(
  source+'\n'+read('steps')+'\n'+read('cards')+'\n({Steps,CycleEditor,renderNodeCard})',context);
assert.equal(Steps.label(fixture.n),'Cycle output');
assert.equal(Steps.action(fixture.n),'Return title from Inside <Review>');
assert.match(CycleEditor.summary(fixture.n),/Inside &lt;Review&gt;/);
for(const state of [null,{status:'completed'}]){
  const html=renderNodeCard(fixture.n,state);
  assert.match(html,/Cycle output/);
  assert.match(html,/Return title/);
  assert.doesNotMatch(html,/Approve it|<Review>/);
}
fixture.n.config.op='trim';
assert.equal(Steps.label(fixture.n),'Transform');
assert.equal(Steps.action(fixture.n),'Trim whitespace');
console.log('Editor label, inspector and card checks passed');

// Exercise the package preview without saving a graph or contacting the service.
(async()=>{
  const {g,n,source:cycleSource}=example(false);
  const child=g.packages[cycleSource.config.pin];
  child.name='Review';
  const graph={name:'Parent',nodes:[{...n,kind:'human',label:'Approve'}],edges:[],packages:{}};
  const field={focus(){},select(){}},events={};
  let html='';
  Object.assign(context,{
    graph,selection:null,tab:'',pending:'',epoch:1,revision:2,locked:false,saving:false,document:{},node:()=>graph.nodes[0],
    render(){},$:()=>field,copy:structuredClone,same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),
    button:()=>'',showData:()=>'',closeModal(){},click:(id,fn)=>{events[id]=fn;},
    field:()=>'',draw(){},modal:(_,body)=>{html=body;},
    api:async op=>{
      assert.equal(op,'extract-preview');
      return {pin:cycleSource.config.pin,graph:g,steps:1,effects:[],ports:{inputs:{raw:'text'},outputs:{title:'text'}}};
    }
  });
  field.querySelectorAll=()=>[];
  CycleEditor.begin(n.id);
  CycleEditor.panel();
  await events.previewCycle();
  assert.match(html,/1 step moves/);
  assert.match(html,/named output[\s\S]*<code>title<\/code>/);
  g.nodes.pop();g.edges=[];
  await events.previewCycle();
  assert.doesNotMatch(html,/named output/);
  console.log('Package preview checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
