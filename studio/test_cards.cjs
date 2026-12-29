'use strict';
// Run with node studio/test_cards.cjs. No browser or Studio service is required.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const web = process.argv[2] || __dirname + '/web';
const elements = {nodes:{}, returnPaths:{}, stage:{removeAttribute(){}}};
const context = vm.createContext({
  window:{addEventListener(){}}, location:{}, sessionStorage:{getItem(){}},
  document:{getElementById:id=>elements[id]},
  CycleEditor:{active:()=>false, chosen:()=>false, next:n=>n.kind==='repeat'?{version:3}:null}
});
const evaluate = code => vm.runInContext(code, context);
function load(file){
  const source = fs.readFileSync(file, 'utf8').replace(/\ninit\(\);\s*$/, '');
  vm.runInContext(source, context, {filename:file});
}
load((process.argv[3] || web) + '/steps.js');
load(web + '/cards.js');
load(web + '/returns.js');
load(web + '/studio.js');
const render = evaluate('renderNodeCard');
const text = html => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');
const input = {id:'A', kind:'input', label:'List <img> & "items"', out:'text', config:{}, x:0, y:0};
const repeat = {id:'B', kind:'repeat', label:'Polish', out:'text', config:{pin:'abcdef0123', limit:2}, x:300, y:0};
const child = {version:2, nodes:[{}]};
const card = render(input);
assert.match(text(card), /List &lt;img&gt; &amp; &quot;items&quot;/);
assert.doesNotMatch(card, /<img/i);
assert.doesNotMatch(card, /class="port\b/);

const failed = render(repeat, {status:'failed'}, child, {version:3});
assert.match(text(failed), /\bfailed\b/i);
assert.match(text(failed), /\bv2\b/);
assert.match(text(failed), /\bv3\b/);
const unknown = render({...input, kind:'future', out:'<img>', config:{op:'other'}}, {status:'<img>'});
assert.doesNotMatch(unknown, /<img|\b(?:undefined|null)\b|\[object Object\]/i);
assert.match(text(unknown), /\bUnknown\b/);
assert.doesNotMatch(text(unknown), /\b(?:completed|succeeded)\b/i);

const agent = {...input, kind:'agent', config:{prompt:'Synthetic private instruction', fields:['one','two']}};
assert.doesNotMatch(render(agent), /Synthetic private instruction/);
assert.match(text(render(agent)), /2 output fields/);
assert.match(text(render({...input, kind:'script', config:{op:'upper'}})), /Make uppercase/);

// Exercise draw with the real displayState, then return from a run to the draft.
Object.assign(context, {fixtureNodes:[input, repeat], fixtureChild:child});
evaluate(`
  transform=()=>{};
  wires=()=>{};
  graph.nodes=fixtureNodes;
  graph.packages={abcdef0123:fixtureChild};
  pending='A';
  snapshot=graph;
  run={states:{B:{status:'failed'}}};
  draw();
`);
const markup = elements.nodes.innerHTML;
assert.doesNotMatch(markup, /<img/i);
assert.match(text(markup), /\bfailed\b/i);
assert.equal(markup.match(/class="port out\b/g)?.length, 2);
assert.equal(markup.match(/class="port in\b/g)?.length, 1);
assert.match(markup, /class="port out armed"/);
function checkState(runFixture, expected, stale){
  context.runFixture = runFixture;
  evaluate("run=runFixture; draw();");
  const html = elements.nodes.innerHTML;
  assert.ok(text(html).includes(expected), expected);
  assert.ok([...html.matchAll(/aria-label="(Polish[^"]*)"/g)].some(m=>m[1].includes(expected)), expected);
  assert.doesNotMatch(text(html), stale);
}
checkState({states:{B:{status:'ready'}, 'B:1/C':{status:'waiting'}}}, 'Needs input', /Ready/);
checkState({states:{B:{status:'running'}}, needsRecovery:true}, 'Interrupted', /Running/);
checkState({states:{B:{status:'completed'}}, needsBaseline:true}, 'Unverified', /Completed/);
checkState({states:{B:{status:'completed'}}}, 'Completed', /Unverified/);
evaluate("snapshot=null; run=null; pending=''; draw();");
assert.doesNotMatch(elements.nodes.innerHTML, /\b(?:completed|failed)\b|port out armed/i);
assert.match(text(elements.nodes.innerHTML), /Polish/);

const kinds = ['input','script','check','agent','review','human','cycle','repeat','loop'];
const drawings = new Set();
for (const kind of kinds) {
  const n = {...input, kind, label:'A'.repeat(120), config:{prompt:'private content', op:'upper'}};
  const value = render(n);
  assert.ok(value.includes(n.label));
  assert.ok(!value.includes(n.config.prompt));
  drawings.add(value.match(/<path d="([^"]+)"/)[1]);
}
assert.equal(drawings.size, kinds.length);
assert.match(text(render(repeat)), /Missing Cycle/);
assert.match(render(repeat, null, child, null, {canOpen:true}), /Double-click to open/);
assert.doesNotMatch(render(repeat, null, child, null, {locked:true}), /Double-click/);
assert.match(render(repeat, null, child, null, {snapshot:true}), /inspect a round/);
assert.doesNotMatch(render({...repeat, config:{...repeat.config,limit:0}}, null, child, null, {snapshot:true}), /inspect a round/);
console.log('Studio card checks passed');
