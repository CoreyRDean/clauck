'use strict';
// node studio/test_pin_omissions.cjs [candidate studio.js]
const assert = require('node:assert/strict');
const {test} = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const file = process.argv[2] || path.join(__dirname, 'web', 'studio.js');
const source = fs.readFileSync(file, 'utf8');
const start = source.indexOf('async function pinUses(pin)');
const end = source.indexOf('async function repin()', start);
assert.ok(start >= 0 && end > start, 'Missing pinUses or repin boundary');
const script = new vm.Script(source.slice(start, end) + '\npinUses', {filename:file});
const pin = 'a'.repeat(64), parent = 'b'.repeat(64);
const repair = {digest:'c0123456789abcdef'.padEnd(64, 'c'), version:'1.3.2'};
const privateWarning = 'PRIVATE_DIAGNOSTIC <img src="local">';
const none = {saved:0, runs:0, missing:0, repairs:[]};

async function display(report, stale=false) {
  const uses = {isConnected:true, disabled:false};
  const modal = {open:false, classList:{add(){}}};
  const graph = {name:'Open draft'};
  let calls = 0, html = '';
  const context = {
    graph, epoch:1, revision:1, $:id=>({uses,modal})[id],
    esc:value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;'),
    modal(title,body){assert.equal(modal.open,false);modal.open=true;html=title+' '+body;},
    async api(op,data){
      calls++;
      assert.equal(op,'consumers');
      assert.equal(data.pin,pin);
      assert.equal(data.graph,graph);
      assert.equal(uses.disabled,true);
      if(stale) context.revision++;
      return {current:parent, pin, instances:1, warnings:[], consumers:[
        {digest:parent,name:'Visible parent',version:'1.0.0',saved:true,runs:[],paths:[['child']]}
      ], ...report};
    }
  };
  await script.runInNewContext(context)(pin);
  assert.equal(calls,1);
  assert.equal(uses.disabled,false);
  if(stale) {assert.equal(html,'');return;}
  assert.match(html,/Visible parent/);
  assert.doesNotMatch(html,/PRIVATE_DIAGNOSTIC|Cannot open one saved Cycle\.|<img/i);
  return html.replace(/<[^>]+>/g,' ').replace(/\s+/g,' ');
}

test('count omitted records, including repairs, independently of warning categories', async()=>{
  const text = await display({warnings:[privateWarning],
    omitted:{saved:2,runs:3,missing:4,repairs:[repair]}});
  assert.match(text,/Incomplete results/i);
  assert.match(text,/\b10 records skipped\b/i);
  assert.match(text,/Make a Copy/i);
  assert.ok(text.includes(repair.digest.slice(0,12)), 'Identify the repairable snapshot');
});

test('missing journals count even without saved graph problems', async()=>{
  const text = await display({warnings:['Missing journal'],omitted:{...none,missing:2}});
  assert.match(text,/\b2 records skipped\b/i);
  assert.doesNotMatch(text,/Make a Copy/i);
});

test('legacy warnings signal partial results without inventing a count', async()=>{
  const text = await display({warnings:[privateWarning,'Cannot open one saved Cycle.']});
  assert.match(text,/Incomplete results/i);
  assert.doesNotMatch(text,/\b\d+\s+(?:unreadable|skipped|missing|(?:local )?records?\s+skipped)\b/i);
});

test('complete legacy and current reports have no omission alert', async()=>{
  for(const report of [{},{omitted:none}]){
    assert.doesNotMatch(await display(report),/Incomplete results|records? skipped|Make a Copy/i);
  }
});

test('discard a late response after an edit and restore the control', async()=>{
  await display({warnings:[privateWarning],omitted:{...none,runs:1}},true);
});

test('inspect only matched snapshots and give separate run guidance',async()=>{
  const text=await display({omitted:{...none,saved:4,missing:1},
    skippedRecords:{invalid:3,snapshots:[
      {digest:parent,version:'2.0.1',reason:'definition',name:privateWarning},
      {digest:pin,version:privateWarning,reason:'version',path:privateWarning}
    ]}});
  assert.match(text,/5 records skipped/);
  assert.match(text,/1 verified reference across 1 local graph version/);
  assert.match(text,/Inspect skipped records/);
  assert.match(text,/v2\.0\.1/);
  assert.match(text,/Version unavailable/);
  assert.match(text,/Check the version number/);
  assert.match(text,/Showing 2 of 3 invalid graphs/);
  assert.match(text,/Check Runs/);
  assert.doesNotMatch(text,/Make a Copy/);
});

test('ignore untrusted diagnostics, invalid snapshot IDs and raw version strings',async()=>{
  const text=await display({omitted:{...none,saved:1},
    skippedRecords:{invalid:1,snapshots:[{digest:privateWarning,reason:privateWarning}]}});
  assert.match(text,/Check that the files are readable/);
  assert.doesNotMatch(text,/These snapshot IDs/);
  const legacy=await display({omitted:{...none,repairs:[{...repair,version:privateWarning}]}});
  assert.match(legacy,/Version unavailable/);
  assert.match(legacy,/Make a Copy/);
});
