'use strict';
// node studio/test_review_wiring.cjs [path/to/studio.js] [path/to/cycles.js]
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');

const file = process.argv[2] || path.join(__dirname, 'web/studio.js');
const cycles = fs.readFileSync(process.argv[3] || path.join(path.dirname(file), 'cycles.js'), 'utf8');
const editor = fs.readFileSync(file, 'utf8').replace(/\ninit\(\);\s*$/, '');
function setup() {
  const ctx = vm.createContext({window:{addEventListener(){}}, location:{}, sessionStorage:{getItem(){}}});
  vm.runInContext(cycles, ctx);
  const graph = vm.runInContext(editor + '\ngraph', ctx);
  const add = (id, kind, config, out='object') => graph.nodes.push({id, kind, config, out});
  add('source', 'input', {}, 'text');
  add('writer', 'agent', {prompt:'Write', fields:['value']});
  add('memo', 'agent', {prompt:'Summarize', fields:['value']});
  add('judge', 'review', {criteria:['Check clarity'], target:''});
  add('tail', 'script', {op:'collect', arg:''});
  const connect = (from, to='judge') => ctx.connect(graph, from, to);
  connect('source', 'writer');
  connect('writer', 'memo');
  connect('source', 'tail');
  return {graph, connect, rewire:ctx.rewire};
}

test('coverage chooses roles by source and always returns only to the draft producer',()=>{
  for(const reverse of [true,false]){
    const {graph,connect}=setup();
    graph.nodes.push({id:'gate',kind:'human',config:{},out:'object'},
      {id:'compare',kind:'check',config:{op:'coverage_v1',arg:''},out:'text'},
      {id:'answers',kind:'human',config:{form:{}},out:'object'});
    connect('gate','writer');
    for(const id of (reverse?['gate','writer']:['writer','gate']))connect(id,'compare');
    const inputs=graph.edges.filter(e=>e.to==='compare');
    assert.equal(inputs.find(e=>e.from==='gate').port,'approved');
    assert.equal(inputs.find(e=>e.from==='writer').port,'draft');
    const check=graph.nodes.find(n=>n.id==='compare');
    assert.equal(check.out,'object');
    assert.equal(check.config.target,'writer');
    assert.throws(()=>connect('memo','compare'),/connected/);
    assert.throws(()=>connect('answers','compare'),/Person approval/);
    assert.throws(()=>connect('source','compare'),/Person approval/);
    assert.equal(graph.edges.filter(e=>e.to==='compare').length,2);
  }
});

function checkReview(graph) {
  const links = graph.edges.filter(e => e.to === 'judge');
  assert.equal(links.length, 2);
  assert.deepEqual(Object.fromEntries(links.map(e => [e.port,e.from])), {artifact:'writer',context:'memo'});
  assert.equal(graph.nodes.find(n => n.id === 'judge').config.target, 'writer');
}

for (const [first, second] of [['writer','memo'], ['memo','writer']]) {
  test('Review with ' + first + ' connected first', () => {
    const {graph, connect} = setup();
    connect(first);
    connect(second);
    checkReview(graph);
  });
  test('Move ' + second + ' wire into an existing review', () => {
    const {graph, connect, rewire} = setup();
    connect(first);
    connect(second, 'tail');
    rewire(graph.edges.length - 1, second, 'judge');
    checkReview(graph);
    assert.equal(graph.edges.filter(e => e.to === 'tail').length, 1);
  });
}

test('A third wire cannot change an existing review', () => {
  const {graph, connect, rewire} = setup();
  connect('writer');
  connect('memo');
  connect('memo', 'tail');
  const before = JSON.stringify(graph);
  assert.throws(() => connect('memo'));
  assert.equal(JSON.stringify(graph), before);
  assert.throws(() => rewire(graph.edges.length - 1, 'memo', 'judge'));
  assert.equal(JSON.stringify(graph), before);
});

test('A single review input keeps a legacy name until evidence is added', () => {
  const {graph,connect,rewire}=setup();
  connect('writer');
  const index=graph.edges.length-1;
  graph.edges[index].port='context';
  rewire(index,'writer','judge');
  assert.equal(graph.edges[index].port,'context');
  assert.equal(graph.nodes.find(n=>n.id==='judge').config.target,'writer');
  connect('memo');
  checkReview(graph);
});

test('An unrelated object cannot replace evidence or the author', () => {
  const {graph,connect,rewire}=setup();
  connect('writer');
  connect('memo');
  const before=JSON.stringify(graph);
  for(const role of ['context','artifact']){
    const i=graph.edges.findIndex(e=>e.to==='judge'&&e.port===role);
    assert.throws(()=>rewire(i,'tail','judge'));
    assert.equal(JSON.stringify(graph),before);
  }
});
