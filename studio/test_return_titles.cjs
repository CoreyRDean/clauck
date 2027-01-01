'use strict';
// Compare the same named exit on the canvas, in the outline and in the inspector.
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const web=process.argv[2]||__dirname+'/web';
const elements={stage:{removeAttribute(){}},nodes:{},outline:{},returnPaths:{},panel:{}};
for(const id of ['label','id','out','nodeTitle','cfg-op','cfg-target','link0','remove','connect','requireResult']) elements[id]={id};
const context=vm.createContext({
  window:{addEventListener(){}},location:{},sessionStorage:{getItem(){}},
  document:{getElementById:id=>elements[id]}
});
const run=code=>vm.runInContext(code,context);
for(const name of ['cycles','steps','cards','returns','studio']){
  const file=(name==='studio'&&process.argv[3])||web+'/'+name+'.js';
  run(fs.readFileSync(file,'utf8').replace(/\ninit\(\);\s*$/,''));
}
run(`
  transform=()=>{};
  wires=()=>{};
  outline=true;
  graph.nodes=[
    {id:'source',kind:'cycle',label:'Review',out:'text',config:{pin:'p'},x:0,y:0},
    {id:'title',kind:'script',label:'Approve it',out:'text',config:{op:'identity',arg:''},x:300,y:0}
  ];
  graph.edges=[{from:'source',to:'title',port:'value',type:'text',when:'always'}];
  graph.packages.p={version:'1.0.0',nodes:[{id:'title',out:'text'}],edges:[]};
  selection='title';
`);
function inspect(){
  const before=run('JSON.stringify(graph)');
  run('draw(); inspectNode(current());');
  assert.equal(run('JSON.stringify(graph)'),before);
}
inspect();
assert.match(elements.nodes.innerHTML,/aria-label="Return title Cycle output · text"/);
assert.match(elements.outline.innerHTML,/>Return title<\/span>/);
assert.match(elements.panel.innerHTML,/id="nodeTitle">Return title<\/h2>/);
assert.match(elements.panel.innerHTML,/id="label"[^>]*value="Approve it"/);
assert.match(elements.panel.innerHTML,/Label when used as a Transform/);
assert.match(elements.panel.innerHTML,/Require this result/);
assert.equal(typeof elements.requireResult.onclick,'function');
run('render=draw');
elements.label.value='Clean text';
elements.label.oninput();
assert.equal(elements.nodeTitle.textContent,'Return title');
assert.equal(run('current().label'),'Clean text');
run("current().config.op='trim'");
inspect();
assert.match(elements.nodes.innerHTML,/aria-label="Clean text Transform · text"/);
assert.match(elements.outline.innerHTML,/>Clean text<\/span>/);
assert.match(elements.panel.innerHTML,/id="nodeTitle">Clean text<\/h2>/);
console.log('Return title consistency checks passed');
