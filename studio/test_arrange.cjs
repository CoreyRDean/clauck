'use strict';
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const Arrange = new Function(readFileSync(join(__dirname,'web/arrange.js'),'utf8') +
  '\nreturn Arrange;')();

function graph(ids, pairs) {
  return {
    nodes:ids.map(id => ({id, kind:'script', x:5, y:5})),
    edges:pairs.map(([from,to]) => ({from,to}))
  };
}
function verify(g, dag=true) {
  const before = JSON.stringify(g);
  const result = Arrange.layout(g);
  assert.equal(JSON.stringify(g), before);
  assert.deepEqual(Arrange.layout({...g, edges:g.edges.slice().reverse()}), result);
  assert.equal(result.size, g.nodes.length);
  for (const [id, a] of result) {
    for (const v of [a.x,a.y]) assert(Number.isInteger(v) && Math.abs(v) <= 100000);
    for (const [other,b] of result)
      if (id !== other) assert(Math.abs(a.x-b.x) >= 232 || Math.abs(a.y-b.y) >= 142);
  }
  if (dag) for (const e of g.edges)
    assert(result.get(e.to).x - result.get(e.from).x >= 232);
  const moved = g.nodes.map(n => ({...n, ...result.get(n.id)}));
  assert.deepEqual(Arrange.layout({...g, nodes:moved}), result);
  return id => result.get(id);
}

verify(graph([],[]));
verify(graph(['a','b','c'], [['a','b'],['b','a'],['c','c'],['c','missing']]), false);
const split = graph(['join','d','c','a','b','start'],
  [['start','a'],['start','b'],['b','d'],['a','c'],['d','join'],['c','join']]);
const at = verify(split);
assert.equal(at('start').y, (at('a').y + at('b').y)/2);
assert.equal(at('start').y, at('join').y);
assert.equal(at('a').y, at('c').y);
assert.equal(at('b').y, at('d').y);
assert.deepEqual(Arrange.layout(split), Arrange.layout({...split, edges:split.edges.concat(split.edges[0])}));
const separate = verify(graph(['a','b','c','d','e'],[['a','d'],['b','c']]));
assert.equal(separate('a').y, separate('d').y);
assert(separate('b').y > separate('a').y);
assert(separate('e').y > separate('b').y);
const ids = Array.from({length:256}, (_,i) => 'n'+i);
verify(graph(ids,[]));
verify(graph(ids,ids.slice(1).map((id,i) => [ids[i],id])));
const wide = verify(graph(ids, ids.slice(1,-1).flatMap(id => [[ids[0],id],[id,ids[255]]])));
assert.equal(wide(ids[0]).y, wide(ids[255]).y);
for (let seed = 1; seed <= 20; seed++) {
  let state = seed;
  const random = () => (state = state*16807 % 2147483647);
  const pairs = [];
  for (let j=1; j<ids.length; j++) {
    pairs.push([ids[random()%j],ids[j]], [ids[random()%j],ids[j]]);
  }
  verify(graph(ids,pairs));
}

const cycle = {id:'cycle',kind:'cycle',x:60,y:160};
const draft = {nodes:[cycle],edges:[]};
const first = Arrange.initial(draft,'input',cycle.id);
assert(first.x < cycle.x && first.y === cycle.y);
draft.nodes.push({...first,id:'in',kind:'input'});
const saved = JSON.stringify(draft);
const next = Arrange.initial(draft,'input','in');
assert.equal(JSON.stringify(draft), saved);
assert.equal(next.x, first.x);
assert(Math.abs(next.y - first.y) >= 142);
assert(Arrange.initial(draft,'human',cycle.id).x > cycle.x);
assert(verify(draft)('in').x < verify(draft)('cycle').x);
for (const sign of [-1,1]) {
  const border = {nodes:[{...cycle,x:100000*sign,y:100000*sign}]};
  const point = Arrange.initial(border,sign === -1 ? 'input' : 'human',cycle.id);
  assert(Math.abs(point.x) <= 100000 && Math.abs(point.y) <= 100000);
  assert(Math.abs(point.y - border.nodes[0].y) >= 142);
}
draft.nodes.push({...next,id:'in2',kind:'input'});
const loose = verify(draft);
assert(loose('in2').x < loose('cycle').x);
console.log('Arrange checks passed');
