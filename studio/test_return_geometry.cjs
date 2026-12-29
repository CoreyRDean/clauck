'use strict';
// Exercise the dashed path and its arrow inside the minimum space between cards.
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const ctx=vm.createContext({esc:String});
const renderer=vm.runInContext(fs.readFileSync(__dirname+'/web/returns.js','utf8')+'\nReturns',ctx);

function draw(nodes,edges){
  ctx.graph={nodes,edges};
  return renderer.paths(renderer.rows(ctx.graph),'check');
}
function trails(svg){
  return [...svg.matchAll(/class="revisionTrail" d="([^"]+)"/g)].map(match=>match[1]);
}
function verify(d,nodes){
  const points=d.slice(1).split(' L').map(pair=>pair.split(',').map(Number));
  for(let i=1;i<points.length;i++){
    const [x,y]=points[i-1],[u,v]=points[i];
    assert(Number.isFinite(x+y+u+v));
    assert(x===u||y===v);
    for(const card of nodes){
      assert(Math.max(x,u)<=card.x || Math.min(x,u)>=card.x+208 ||
             Math.max(y,v)<=card.y || Math.min(y,v)>=card.y+118,
             d+' crosses '+card.id);
    }
  }
}
assert.throws(()=>verify('M0,60 L300,60',[{x:0,y:0,id:'a'}]),/crosses/);
const check={id:'check',kind:'check',config:{target:'agent'}};
const agent={id:'agent',kind:'agent'};
const edge={from:'agent',to:'check'};
for(const dx of [320,248,232]) for(const dy of [176,152,142]){
  const grid=Array.from({length:16},(_,i)=>({id:'n'+i,x:i%4*dx,y:Math.floor(i/4)*dy,kind:'loop'}));
  for(let a=0;a<16;a++) for(let b=0;b<16;b++){
    if(a===b) continue;
    const nodes=grid.slice();
    nodes[a]={...grid[a],...check};
    nodes[b]={...grid[b],...agent};
    const svg=draw(nodes,[edge]);
    const paths=trails(svg);
    assert.equal(paths.length,1);
    verify(paths[0],nodes);
    assert.match(svg,/class="revisionTip"/);
  }
}
const nodes=[agent,{kind:'loop',id:'loop'},check,{...check,id:'other'}].map((n,i)=>({...n,x:i*320,y:0}));
const edges=[{from:'agent',to:'loop'},{from:'loop',to:'check'},{from:'check',to:'other'}];
const before=JSON.stringify({nodes,edges});
const two=draw(nodes,edges);
assert.equal(new Set(trails(two)).size,2);
assert.doesNotMatch(two,/data-edge/);
assert.equal(draw(nodes,edges.slice(1)),'');
assert.equal(draw(nodes,edges),two);
assert.equal(JSON.stringify({nodes,edges}),before);
console.log('2160 return paths and two returns through a loop passed');
