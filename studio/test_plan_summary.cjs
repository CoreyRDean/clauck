'use strict';
// Run with node studio/test_plan_summary.cjs. Use the summary shape from inspection.py.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const file = process.argv[2] || __dirname + '/web/studio.js';
const context = vm.createContext({
  window:{addEventListener(){}}, location:{}, sessionStorage:{getItem(){}},
  Contracts:{runtime:()=>'<p>Fixture runtime</p>'}
});
const source = fs.readFileSync(file, 'utf8').replace(/\ninit\(\);\s*$/, '');
vm.runInContext(source, context, {filename:file});
const summary = vm.runInContext('planSummary', context);
const text = html => html.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
function plan(gates, calls = []) {
  return {gates, calls, turns:calls.reduce((n, c) => n + c.turns, 0),
    expanded:gates.length, revisions:2, retries:3};
}

const guided = {node:'round:1/review', mode:'guided', prompt:'Compare <img> & "notes"'};
const adaptive = {node:'round:2/review', mode:'adaptive', prompt:'What changed?'};
const single = plan([guided], [{node:guided.node, kind:'canvas', turns:1}]);
const html = summary(single);
assert.match(text(html), /\b1 step\b/);
assert.match(text(html), /\b1 model turn\b/);
assert.match(text(html), /\b1 human decision\b/);
assert.match(html, /Compare &lt;img&gt; &amp; &quot;notes&quot;/);
assert.doesNotMatch(html, /<img/i);
assert.ok(html.includes('Fixture runtime'));

const manual = {node:'questions', mode:'manual', prompt:'Complete this form'};
const approval = {node:'decision', mode:'approval', prompt:'Approve this version?'};
const local = text(summary(plan([manual, approval])));
assert.match(local, /Your form/);
assert.match(local, /Artifact approval/);
assert.doesNotMatch(local, /Fixture runtime|Review model calls/);

// Reverse the call order to catch matching by position or by the final node ID.
const mixed = plan([guided, adaptive], [adaptive, guided].map(g => ({node:g.node, kind:'canvas', turns:1})));
const result = summary(mixed);
assert.match(text(result), /\b2 model turns\b/);
assert.doesNotMatch(text(result), /\b(?:canvas|guided|adaptive)\b/i);
const rows = [...result.matchAll(/<li\b[^>]*>([\s\S]*?)<\/li>/g)].map(m=>text(m[1]));
for (const [node, label] of [[guided.node, 'Agent layout'], [adaptive.node, 'Agent questions']]) {
  assert.equal(rows.filter(row=>row.includes(node) && row.includes(label)).length, 2, node);
}
const author = {...plan([], [{node:'author <img>', kind:'agent', turns:1}]),
  expanded:1, revisions:1, retries:1};
const authorHTML = summary(author);
assert.match(text(authorHTML), /\b1 revision\b/);
assert.match(text(authorHTML), /\b1 retry\b/);
assert.match(authorHTML, /author &lt;img&gt;/);
assert.doesNotMatch(authorHTML, /<img/i);
const unexpected = summary(plan([{node:'test', mode:'<img>', prompt:'Check'}]));
assert.doesNotMatch(unexpected, /<img|Artifact approval|Your form|Agent layout|Agent questions/i);
const missing = text(summary({...plan([], [{node:'missing', kind:'canvas', turns:1}]), expanded:1}));
assert.match(missing, /Agent form design/);
assert.doesNotMatch(missing, /Agent layout|Agent questions/);
const review = text(summary({...plan([], [{node:'check', kind:'review', turns:3}]), expanded:1}));
assert.match(review, /one turn per criterion/);
assert.match(review, /3 model turns/);
assert.doesNotMatch(review, /2 revisions/);
assert.equal(summary(single), html, 'Rendering another plan changed the first summary');

// Use the actual package recognizer. An ordinary identity step is not a packaged return.
const cycles = process.argv[3] || __dirname + '/web/cycles.js';
vm.runInContext(fs.readFileSync(cycles, 'utf8'), context, {filename:cycles});
context.fixture = {
  nodes:[
    {id:'source',label:'Format <x>',kind:'cycle',out:'text',config:{pin:'child'}},
    {id:'result',label:'Old label',kind:'script',out:'text',config:{op:'identity',arg:''}}
  ],
  edges:[{from:'source',to:'result',port:'value',when:'always',type:'text'}],
  packages:{child:{nodes:[{id:'result',kind:'input',out:'text'}],edges:[],packages:{}}}
};
vm.runInContext('graph=fixture', context);
const nested = {...plan([]),expanded:3};
assert.match(summary(nested), /Return result/);
assert.match(summary(nested), /Format &lt;x&gt;/);
assert.doesNotMatch(summary(nested), /Old label|<x>/);
context.fixture.edges[0].port='other';
assert.doesNotMatch(summary(nested), /Return result/);

context.fixture = {
  nodes:[{id:'round',label:'Refine',kind:'repeat',config:{pin:'gate',limit:2}}],
  packages:{gate:{nodes:[{id:'review',label:'Read',kind:'human'}]}}
};
vm.runInContext('graph=fixture', context);
assert.match(text(summary(mixed)), /Refine · round 2 of 2 › Read · Agent questions/);
context.fixture.nodes[0].config.limit=0;
assert.match(text(summary({...plan([]),expanded:1})), /Zero rounds .*input through unchanged/);
assert.doesNotMatch(text(summary({...plan([]),expanded:1})), /Read|Fixture runtime/);
console.log('Plan summary checks passed');
