'use strict';
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const dir=__dirname;
const controls=new Map();
function get(id){
  if(!controls.has(id))controls.set(id,{id,value:'',focus(){},setAttribute(){}});
  return controls.get(id);
}
const env=vm.createContext({document:{getElementById:get},window:{},location:{},sessionStorage:{getItem(){}},
  Contracts:{summary:()=>'',mount(){}},Steps:{label:()=>'',summary:()=>'',mount(){}},get});
const run=code=>vm.runInContext(code,env);
for(const name of ['returns','cycles','studio'])
  run(fs.readFileSync(name==='studio'?__dirname+'/web/studio.js':(process.argv[2]||dir+'/web')+'/'+name+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  render=queueDraftCheck=closeModal=fit=()=>{};
  modal=(title,html)=>{window.html=html};
  click=(id,fn)=>{get(id).onclick=fn};
  graph.nodes=['A','B','C','D','E','F'].map((id,x)=>({
    id,x:x*300,y:0,label:id,out:id==='D'?'object':'text',
    kind:id==='A'?'input':id==='D'?'agent':['B','E'].includes(id)?'check':'script',
    config:id==='A'?{}:id==='D'?{prompt:'Write',fields:['text']}:
      {op:['B','E'].includes(id)?'contains':id==='F'?'collect':'identity',arg:['B','E'].includes(id)?'ok':''}
  }));
  connect(graph,'A','B');connect(graph,'B','C');connect(graph,'C','D');
  graph.edges.reverse();
  selection='D';
`);
const state=()=>run('JSON.stringify([graph,selection,past,future,revision])');
const original=state();
for(const expr of ["wire('D','D')","wire('D','B')","wire('D','C')",
                    "edit(()=>rewire(2,'D','B'))","edit(()=>rewire(0,'C','B'))",
                    "edit(()=>rewire(0,'C','C'))"]){
  assert.throws(()=>run(expr),/create a cycle/);
  assert.equal(state(),original,expr);
}
run('inspectNode(current())');
get('connect').onclick();
const html=env.window.html;
for(const target of ['B','C'])assert.ok(html.includes('<strong>'+target+'</strong> — That wire would create a cycle.'));
assert.deepEqual(Array.from(html.matchAll(/<option [^>]*value="([A-F])"/g),m=>m[1]),['E','F']);
for(const dest of ['A','B','C','D']){
  get('dest').value=dest;
  assert.throws(()=>get('make').onclick(),/available destination/);
  assert.equal(state(),original);
}
get('dest').value='E';get('textKey').value='text';get('make').onclick();
assert.equal(run("graph.edges.some(e=>e.from==='D'&&e.to==='read_text')&&graph.edges.some(e=>e.from==='read_text'&&e.to==='E')"),true);
assert.equal(run('past.length'),1);
assert.throws(()=>get('make').onclick(),/graph changed/);
run('travel(past,future)');
assert.equal(run('graph.edges.length'),3);
run("edit(()=>rewire(0,'C','F'))");
assert.equal(run('graph.edges[0].to'),'F');
run("selection='D';inspectNode(current())");
get('connect').onclick();
get('dest').value='F';get('make').onclick();
assert.equal(run("graph.edges.some(e=>e.from==='D'&&e.to==='F')"),true);
console.log('PASS direct and indirect cycles, both rewire endpoints, reversed order, Connect filtering, refused destinations, field bridge, stale submission, undo and recovery');

// Keys are exact, even if another field differs only by case and type.
run(`
  graph=empty();selection='author';
  graph.nodes=[
    {id:'author',kind:'agent',x:0,y:0,out:'object',config:{fields:['Title','title'],contract:{schema:{
      properties:{Title:{type:'string'},title:{type:'number'}}}}}},
    {id:'test',kind:'script',out:'boolean',x:520,y:0,config:{op:'equals',arg:'OK'}}
  ];
  inspectNode(current());
`);
get('dest').value='test';
get('connect').onclick();
assert.match(env.window.html,/value="Title"/);
assert.doesNotMatch(env.window.html,/value="title"/);
get('textKey').value='title';
assert.throws(()=>get('make').onclick(),/Choose a text field/);
assert.equal(run('graph.edges.length'),0);
get('textKey').value='Title';
get('textKey').onchange();
get('make').onclick();
assert.equal(run("node('read_Title').config.arg"),'Title');
assert.equal(run("graph.edges.at(-1).type"),'text');
assert.equal(run("node('test').out"),'boolean');

// A named Cycle output binds to a compatible input. Replacing its source
// cannot silently turn a conditional wire into an unconditional one.
run(`
  graph=empty();
  const port=(id,out)=>({id,kind:'input',out,config:{}});
  graph.nodes=['start','finish'].map(id=>({id,kind:'cycle',out:'object',config:{pin:id}}));
  graph.nodes.push(port('word','text'));
  graph.packages.start={nodes:[port('title','text'),port('allow','boolean')],edges:[]};
  graph.packages.finish={nodes:[port('size','number'),port('allow','boolean'),port('title','text')],edges:[]};
  selection='start';inspectNode(current());
`);
get('dest').value='finish';
get('connect').onclick();
assert.ok(get('make').disabled);
assert.match(get('connectOutput').innerHTML,/allow · boolean/);
get('connectOutput').value='allow';
get('connectOutput').onchange();
get('make').onclick();
assert.equal(run("graph.edges[0].port"),'allow');
run("graph.edges[0].when='only-true'");
const branch=state();
assert.throws(()=>run("rewire(0,'word','finish')"),/branch/);
assert.equal(state(),branch);
run("graph.edges[0].when='always';rewire(0,'start','finish',{outlet:'title'})");
assert.equal(run("graph.edges[0].port"),'title');
assert.equal(run("graph.edges[0].type"),'text');

// ZIP names are case-insensitive. Ordinary input IDs remain case-sensitive.
for(const op of ['bundle','collect']){
  env.op=op;
  run(`
    graph=empty();
    graph.nodes=['Name','name','name_2','MaNiFeSt'].map(id=>port(id,'text'));
    graph.nodes.push({id:'pack',kind:'script',out:'object',config:{op,arg:''}});
    for(const id of ['Name','name_2','name','MaNiFeSt']) connect(graph,id,'pack');
  `);
  assert.equal(run("graph.edges.map(e=>e.port).join(',')"),
    op==='bundle'?'Name,name_2,name_3,MaNiFeSt_2':'Name,name_2,name,MaNiFeSt');
}
console.log('Typed field, named output, branch and ZIP input checks passed');
