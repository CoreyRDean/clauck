// node studio/test_routing.cjs
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const read = name => fs.readFileSync(__dirname+'/web/'+name+'.js','utf8');
const source = read('studio');
const section = (start,end) => source.slice(source.indexOf('function '+start+'('),source.indexOf('function '+end+'('));
const svg = {};
const ctx = vm.createContext({
  $:()=>svg, node:id=>ctx.graph.nodes.find(n=>n.id===id), esc:String, evidence:()=>null,
  selection:0, proposal:null, builderUpdate:null, pending:"", locked:false, repair:null, past:[], future:[], revision:0,
  queueDraftCheck(){}, render(){ctx.wires();}, copy:structuredClone,
  same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),
  CycleEditor:{inputLabel:e=>e.port,issuesFor:()=>false,reset(){},refresh(){},track(){}}
});
vm.runInContext(read('routing')+'\n'+section('curve','draw')+section('mark','context'),ctx);

// Sample the actual SVG commands, including rounded corners and control points.
function check(path,a,b,nodes) {
  const parts = path.match(/[MLCQS]|-?\d+(?:\.\d+)?(?:e[+-]?\d+)?/gi);
  const pair = () => [Number(parts.shift()),Number(parts.shift())];
  assert.equal(parts.shift(),'M');
  let start = pair(), control;
  assert.deepEqual(start,[a.x+208,a.y+59]);
  while (parts.length) {
    const cmd = parts.shift();
    const points = [start];
    if (cmd==='S') points.push(start.map((v,i)=>2*v-control[i]));
    if (cmd==='C') points.push(pair());
    if ('CQS'.includes(cmd)) points.push(control=pair());
    points.push(pair());
    for (let k=1;k<=20;k++) {
      let row = points;
      while (row.length>1) row=row.slice(1).map(([x,y],i)=>
        [row[i][0]+(x-row[i][0])*k/20,row[i][1]+(y-row[i][1])*k/20]);
      const [[x,y]] = row;
      assert(Number.isFinite(x+y));
      for (const n of nodes)
        if (x>n.x+1e-6 && x<n.x+208-1e-6 && y>n.y+1e-6 && y<n.y+118-1e-6)
          assert.fail('crosses '+JSON.stringify(n)+' at '+[x,y]+' on '+path);
    }
    start=points.at(-1);
  }
  assert.deepEqual(start,[b.x,b.y+59]);
}

const child={id:'child',kind:'cycle',x:0,y:0}, input={id:'input',kind:'input',x:280,y:0};
const graph={nodes:[child,input],edges:[{from:'input',to:'child',port:'value',when:'always'}],packages:{}};
ctx.graph=graph;
assert.throws(()=>check(ctx.curve(input,0,59),input,child,graph.nodes),/crosses/);
ctx.wires();
const before = svg.innerHTML;
assert.match(before,/data-edge="0" class="selected/);
assert.match(before,/class="link direction"[^>]* d="M/);
const get = name=>svg.innerHTML.match(new RegExp('class="'+name+'" d="([^"]+)"'))[1];
assert.equal(get('link'),get('hit'));
check(get('link'),input,child,graph.nodes);
const route=ctx.wireRouter(graph.nodes);
assert.equal(route(child,input).d,ctx.curve(child,280,59));
assert.match(route(input,child).arrow,/L241 /); // leftward tip on the return run
for (const [a,b] of [[child,input],[input,child]]) {
  const paths=[-58,0,58].map(offset=>route(a,b,offset,3).d);
  assert.equal(new Set(paths).size,3);
  paths.forEach(d=>check(d,a,b,graph.nodes));
}
ctx.edit(()=>{input.x=-320;input.y=48;});
assert.notEqual(before,svg.innerHTML);
ctx.travel(ctx.past,ctx.future);
assert.equal(svg.innerHTML,before);
assert.equal(ctx.graph.nodes[1].x,280);
assert.equal(ctx.graph.nodes[1].y,0);

function stress(nodes,count) {
  const baseline = JSON.stringify(nodes), route=ctx.wireRouter(nodes);
  for (let i=0;i<count;i++) {
    const a=nodes[i%nodes.length], b=nodes[(i+1+(i*29)%(nodes.length-1))%nodes.length];
    const result=route(a,b);
    check(result.d,a,b,nodes);
    assert(result.arrow);
    assert.deepEqual(route(a,b),result);
  }
  assert.equal(JSON.stringify(nodes),baseline);
}

// The two barriers rule out a single horizontal detour.
const maze=[{x:0,y:0},{x:900,y:0},{x:280,y:-35},{x:560,y:35}];
const detour=ctx.wireRouter(maze)(maze[0],maze[1]);
check(detour.d,maze[0],maze[1],maze);
assert.match(detour.d,/Q/);
stress([{x:0,y:0},{x:600,y:0},{x:270,y:-60},{x:270,y:86},{x:550,y:-180}],20);
stress(Array.from({length:256},(_,i)=>({x:(i%16)*252+i%9-1500,y:Math.floor(i/16)*162+i%7-900})),512);
stress(Array.from({length:256},(_,i)=>({x:(i%16)*252+i,y:Math.floor(i/16)*162+i})),512);
console.log('Wire SVG, selection, undo, parallel paths, maze and 1044 obstacle checks passed.');
