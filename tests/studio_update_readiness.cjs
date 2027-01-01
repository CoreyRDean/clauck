// Run from the project root with node tests/studio_update_readiness.cjs.
// Exercise the editor and draft store without opening a window or an update feed.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');

const studio = path.resolve(process.argv[2] || 'studio');
const home = fs.mkdtempSync(path.resolve('update-readiness-'));
const request = '  Keep this line\n\t藍 e\u0301 🐈  \n';
const operations = [];
const python = `
import sys, json, drafts, graph, examples, retention
from pathlib import Path
root = Path(sys.argv[1])
op = sys.argv[2]
body = json.load(sys.stdin)
if op == 'sample':
    result = examples.cycle('Sample', [examples.node('data','Title','input',0)], [])
elif op == 'save':
    source = body['graph']
    graph.validate(source)
    pin = graph.digest(source)
    (root/'cycles').mkdir(mode=0o700,exist_ok=True)
    retention.atomic(root/'cycles'/(pin+'.json'),graph.encode(source))
    result = dict(digest=pin)
else:
    store = drafts.Drafts(root)
    result = {'draft-save':store.save,'draft-load':store.load,'draft-list':store.list}[op](**body)
print(json.dumps(result))
`;
function disk(op, body = {}) {
  return JSON.parse(execFileSync('/usr/bin/python3',['-B','-E','-s','-c',python,home,op],
    {cwd:studio,env:{HOME:home,PATH:'/usr/bin:/bin'},input:JSON.stringify(body)}));
}

async function main() {
  const fields = new Map();
  const element = id => {
    if (!fields.has(id)) fields.set(id, {
      value:'', disabled:false, open:false, style:{}, dataset:{},
      addEventListener(){}, insertAdjacentHTML(){}, focus(){},
      classList:{toggle(){},add(){},remove(){}}, setAttribute(){}, removeAttribute(){}
    });
    return fields.get(id);
  };
  const context = vm.createContext({
    location:{},sessionStorage:{getItem:()=>''}, window:{addEventListener(){}},
    document:{body:element('body'),getElementById:element},
    Inbox:{dirty:()=>false},CycleEditor:{active:()=>false,remember(){}},
    setTimeout:()=>1,clearTimeout(){},
    fetch:async (url,options)=>{
      const op = url.replace(/^\/api\//,'');
      operations.push(op);
      const body = JSON.parse(options.body);
      const result = op==='update-readiness'?{busy:false}:disk(op,body);
      return {ok:true,json:async()=>result};
    }
  });
  const run = source => vm.runInContext(source,context);
  const read = file => fs.readFileSync(path.join(studio,'web',file),'utf8');
  const integrated = fs.existsSync(path.join(studio,'web','update-draft.js'));
  run(read('recovery.js'));
  if (integrated) run(read('update-draft.js'));
  // Skip page layout. Use the actual save, request, readiness and recovery code.
  run(read('studio.js').replace(/\ninit\(\);\s*$/,''));
  run('renderChrome=()=>{$("save").disabled=saving}; notify=()=>{}');
  const sample = disk('sample');
  context.sample = sample;
  run('graph=copy(sample)');
  const intent = element('intent');
  const check = (choice='', attempt='first') => run(integrated
    ? 'UpdateDraft.check('+JSON.stringify(choice)+','+JSON.stringify(attempt)+')'
    : 'window.studioUpdateReadiness()');
  const snapshot = () => run('JSON.stringify([graph,saved,proposal,messages,parents,context().intent])');
  async function observe() {
    const before = snapshot(), index = operations.length;
    const result = await check();
    assert.equal(snapshot(),before,'checking for an update modified the editor');
    assert.ok(operations.slice(index).every(op=>['update-readiness','draft-load'].includes(op)),
      'checking for an update wrote data');
    return result;
  }
  async function blocked(label) {
    const reason = await observe();
    assert.ok(typeof reason==='string' && reason && !reason.startsWith('ready:') &&
      !reason.startsWith('resolve-'), label+' must block, got '+reason);
    console.log('PASS',label);
  }

  assert.equal(await observe(),'resolve-graph');
  assert.ok(!(await check('discard','changed')).startsWith('ready:'));
  assert.equal(await observe(),'resolve-graph');
  const retained=snapshot();
  assert.equal(await check('discard'),'ready:');
  assert.equal(snapshot(),retained);
  assert.ok(!(await check('discard')).startsWith('ready:'));
  console.log('PASS one-use graph decision and in-memory retention');
  await run('save()');
  const pin = element('body').dataset.savedDigest;
  assert.match(pin,/^[a-f0-9]{64}$/);
  assert.equal(await observe(),'ready:'+pin);
  console.log('PASS saved graph alone');
  run('preparingBuilder=true');
  await blocked('builder preparation');
  run('preparingBuilder=false; $("send").disabled=true; messages=[["You","Pending"]]');
  await blocked('builder in flight');
  run('$("send").disabled=false; proposal={...graph,name:"Review"}');
  await blocked('unapplied proposal');
  intent.value=request;
  await blocked('pending proposal with new text');
  run('proposal=null;messages=[];graph.name="Changed"');
  assert.equal(await observe(),'resolve-graph');
  run('revision++');
  assert.ok(!(await check('discard')).startsWith('ready:'));
  assert.equal(intent.value,request);
  run('graph.name=sample.name');
  await run('save()');
  assert.equal(intent.value,request);
  const status = await observe();
  console.log('Saved graph with pending request',status);
  assert.equal(status,'resolve-draft');
  assert.equal(disk('draft-load',{pin}).graph,null);
  assert.ok(!(await check('discard','different')).startsWith('ready:'),'stale attempt passed');
  assert.equal(await observe(),'resolve-draft');
  intent.value=request+'changed';
  assert.ok(!(await check('discard')).startsWith('ready:'),'stale discard advanced the update');
  assert.equal(intent.value,request+'changed');
  intent.value=request;
  assert.equal(await observe(),'resolve-draft');
  assert.equal(await check('keep'),'ready:'+pin);
  assert.equal(intent.value,request);
  const recovered = disk('draft-load',{pin});
  assert.equal(recovered.intent,request);
  assert.deepEqual(recovered.graph,sample);
  assert.equal(recovered.stale,false);
  assert.equal(await observe(),'resolve-draft');
  assert.equal(await check('keep'),'ready:'+pin);
  assert.equal(operations.filter(op=>op==='draft-save').length,1);
  console.log('PASS explicit keep and fresh-process recovery');
  intent.value='Another request';
  assert.equal(await observe(),'resolve-draft');
  assert.equal(await check('discard'),'ready:'+pin);
  assert.equal(intent.value,'Another request');
  assert.deepEqual(disk('draft-load',{pin}),recovered);
  console.log('PASS explicit discard preserves prior draft and visible request until restart');
}
main().catch(error=>{console.error(error);process.exitCode=1;})
  .finally(()=>fs.rmSync(home,{recursive:true,force:true}));
