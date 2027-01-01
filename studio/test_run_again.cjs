'use strict';
// node studio/test_run_again.cjs [candidate studio.js]
const assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const controls = new Map(), get = id => controls.get(id);
function control(id, tag='') {
  const el = {id, dataset:{}, isConnected:true, disabled:false, hidden:false,
    checked:/\bchecked\b/.test(tag), value:tag.match(/\bvalue="([^"]*)"/)?.[1] || '',
    setAttribute(name, value){ this[name]=value; }, addEventListener(){}};
  if(/^value\d+$/.test(id)&&tag.startsWith('<textarea')){
    for(const attr of ['autocorrect="off"','autocapitalize="off"','spellcheck="false"','autocomplete="off"'])
      assert.ok(tag.includes(attr),id+' lacks '+attr);
  }
  if (tag.startsWith("<textarea")) Object.defineProperty(el, "value", {
    get(){return this.text || "";}, set(value){this.text=String(value).replace(/\r\n?/g,"\n");}
  });
  controls.set(id, el);
  return el;
}
function mount(title, html) {
  for (const el of controls.values()) el.isConnected=false;
  controls.clear();
  control('modal').open=true;
  control('error');
  for (const [tag,id] of html.matchAll(/<\w+\b[^>]*?\bid="([^"]+)"[^>]*>/g)) control(id, tag);
  for (const [,id,text] of html.matchAll(/<textarea id="([^"]+)"[^>]*>\n?([\s\S]*?)<\/textarea>/g)) {
    get(id).value=text.replace(/\r\n?/g,'\n').replaceAll('&lt;','<').replaceAll('&gt;','>')
      .replaceAll('&quot;','"').replaceAll('&#39;',"'").replaceAll('&amp;','&');
  }
}
control('modal').open=false;
const calls=[], opened=[], notices=[];
const context=vm.createContext({
  window:{}, location:{}, sessionStorage:{getItem(){}}, document:{getElementById:get,body:{dataset:{}}},
  crypto:{randomUUID:()=> '12345678-1234-4000-8000-000000000001'},
  GraphLibrary:{}, Sources:{controls:()=>''}, Contracts:{runtime:()=>''}, Inbox:{follow(){}},
  mount, opened, notices
});
const evaluate = code => vm.runInContext(code,context);
const file=process.argv[2] || __dirname+'/web/studio.js';
vm.runInContext(fs.readFileSync(file,'utf8').replace(/\ninit\(\);\s*$/,''),context,{filename:file});
const frozen = {format:1,name:'Recorded',version:'1.0.0',edges:[],packages:{},
  nodes:[{id:'note',kind:'input',out:'text',label:'Note',config:{}},
         {id:'flag',kind:'input',out:'boolean',label:'Flag',config:{}}]};
const provider={credits:true,canSelect:false,configured:true};
const validation={digest:'synthetic',effects:['inference'],
  plan:{turns:1,expanded:3,collections:{},calls:[{node:'draft',kind:'agent',turns:1}],gates:[],revisions:2,retries:2}};
const prior={id:'previous',frame:3,graph:frozen,status:'completed',digest:validation.digest,
  inputs:{note:'\r\nFirst\rSecond\r\n</textarea> & text',flag:false},
  events:[],states:{},grants:['inference','usageCredits'],providerHold:''};
const replay={...prior,replayInputs:{note:prior.inputs.note,flag:'false'}};
const copy=value=>JSON.parse(JSON.stringify(value));
let onRead;
Object.assign(context,{prior, provider, send:async(op,body)=>{
  calls.push([op,copy(body)]);
  if(op==='read') return onRead ? onRead() : copy(body.replayInputs?replay:prior);
  if(op==='validate') return validation;
  if(op==='provider') return {...provider};
  if(op==='start') return {id:'fresh'};
  throw Error('Unexpected operation '+op);
}});
evaluate(`
  modal=mount; closeModal=()=>$('modal').open=false;
  notify=message=>notices.push(message);
  api=send; openRun=async id=>opened.push(id);
  providerChoice=provider; locked=true;
  graph=empty(); graph.name='Nested view';
  snapshot={graph:empty()}; run=prior;
`);
const problem=evaluate('replayProblem');
for(const status of ['failed','cancelled','rejected','completed'])
  assert.equal(problem({...prior,status}),'');
for(const status of ['waiting','ready','running','paused','uncertain','limited'])
  assert.ok(problem({...prior,status}));
for(const patch of [
  {events:[{event:'interrupted',status:'uncertain'},{event:'completed'}]},
  {states:{step:{status:'uncertain'}}}, {needsBaseline:'check'}, {needsRecovery:'recover'},
  {workerWarning:'stopped'}, {providerHold:'prior_attempt'},
  {status:'cancelled',events:[{event:'started',node:'a',attempt:1}],trace:{a:{usesModel:true}}}
]) assert.ok(problem({...prior,...patch}));
assert.equal(problem({...prior,providerHold:'busy'}),'');
assert.ok(problem({...prior,providerHold:'busy',states:{step:{status:'uncertain'}}}));
const operations=()=>calls.map(([op])=>op);
async function grant(){
  for(const id of ['grant0','grantCredits']){
    assert.equal(get(id).checked,false);
    get(id).checked=true;
    await get(id).onchange();
  }
  assert.equal(get('begin').disabled,false);
}
(async()=>{
  // A different run became active while the historical record was loading.
  onRead=()=>{evaluate("run={...prior,id:'other'}");return copy(replay);};
  await evaluate('runAgain()');
  assert.equal(get('modal').open,false);
  assert.deepEqual(operations(),['read']);
  evaluate('run=prior');
  onRead=()=>({...replay,providerHold:'prior_attempt'});
  await assert.rejects(evaluate('runAgain()'), /previous turn/i);
  assert.equal(get('modal').open,false);
  assert.deepEqual(operations(),['read','read']);
  onRead=null;
  calls.length=0;
  await evaluate('runAgain()');
  assert.deepEqual(operations(),['read','validate']);
  assert.deepEqual(calls[0][1],{id:prior.id,display:true,replayInputs:true});
  assert.deepEqual(calls[1][1].graph,frozen);
  assert.equal(get('value0').value,'\nFirst\nSecond\n</textarea> & text');
  assert.equal(get('value1').value,'false');
  assert.equal(get('begin').disabled,true);
  assert.equal(get('step').disabled,true);
  await get('begin').onclick();
  assert.deepEqual(operations(),['read','validate']);
  await grant();
  await get('begin').onclick();
  assert.deepEqual(opened,['fresh'],notices.join(' '));
  const starts=calls.filter(([op])=>op==='start');
  assert.equal(starts.length,1);
  assert.equal(operations().filter(op=>op==='read').length,2);
  const body=starts[0][1];
  assert.deepEqual(body.graph,frozen);
  assert.deepEqual(body.rawInputs,{note:prior.inputs.note,flag:'false'});
  assert.deepEqual(body.grants,['inference','usageCredits']);
  assert.equal(body.step,false);
  assert.equal(evaluate('graph.name'),'Nested view');
  assert.deepEqual(calls.filter(([op])=>op==='read')[1][1],{id:prior.id,display:true});
  calls.length=0;
  await evaluate('runAgain()');
  await grant();
  get('value0').value='Replacement';
  get('value0').oninput();
  onRead=()=>({...prior,frame:4});
  await get('step').onclick();
  assert.ok(!operations().includes('start'),'A changed source record must block submission');
  assert.equal(operations().filter(op=>op==='read').length,2);
  assert.equal(prior.inputs.note,'\r\nFirst\rSecond\r\n</textarea> & text');
  evaluate('closeModal()');
  onRead=null;
  calls.length=0;
  await evaluate('runAgain()');
  await grant();
  get('value0').value='Edited text';
  get('value0').oninput();
  await get('step').onclick();
  const submitted=calls.filter(([op])=>op==='start');
  assert.equal(submitted.length,1);
  assert.equal(submitted[0][1].step,true);
  assert.deepEqual(submitted[0][1].rawInputs,{note:'Edited text',flag:'false'});
  calls.length=0;
  await evaluate('runAgain()');
  await grant();
  onRead=()=>{ evaluate('providerChoice={...provider,revision:34}'); return copy(prior); };
  await get('begin').onclick();
  assert.ok(!operations().includes('start'),'Policy changed while checking the previous run');
  // Fresh and repeated runs share the exact-value textarea. Use the real
  // bindings and a stubbed Start boundary. No native keyboard is present.
  context.freshGraph=copy(frozen);
  evaluate('closeModal();snapshot=null;run=null;locked=false;graph=freshGraph');
  validation.effects=[];
  validation.plan.calls=[];
  validation.plan.turns=0;
  for(const required of [false,true]){
    context.freshGraph.nodes[0].config=required?{required:true}:{};
    calls.length=0;
    await evaluate('startDialog()');
    get('value0').value='before';
    get('value0').oninput();
    get('value1').value='false';
    get('value1').oninput();
    assert.equal(get('begin').disabled,false);
    await get('begin').onclick();
    assert.deepEqual(operations(),['validate','start']);
    assert.equal(calls[1][1].rawInputs.note,'before');
  }
  assert.doesNotMatch(evaluate("field('note','Notes','',3)"),/autocorrect|autocapitalize|spellcheck|autocomplete/);
  // An edited recovery copy has a new graph digest, preserved matching inputs and no inherited grants.
  calls.length=0;
  validation.digest='edited';
  onRead=null;
  evaluate("graph.name='Edited';graph.nodes[1].out='text'");
  context.priorInputs=replay;
  await evaluate('showRunSheet(graph,priorInputs,null,true)');
  assert.equal(get('value0').value,'\nFirst\nSecond\n</textarea> & text');
  assert.equal(get('value1').value,'');
  assert.deepEqual(operations(),['validate']);
  console.log('Run again and exact text input checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
