'use strict';
// Check the run's high-level actions without a provider, real journal or DOM.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const ctx=vm.createContext({document:{body:{dataset:{}}},window:{},location:{},GraphLibrary:{},
  sessionStorage:{getItem(){}},setTimeout});
const load=file=>vm.runInContext(fs.readFileSync(__dirname+'/web/'+file+'.js','utf8').replace(/\ninit\(\);\s*$/,''),ctx);
load('studio');load('repair');load('outputs');
const {fix,outputs}=vm.runInContext('({fix:RunRepair,outputs:RunOutputs})',ctx);
const run={status:'failed',trace:{author:{editable:true,label:'Title',order:1,ports:[]},
  judge:{returnTo:'author',label:'A & B <test>',order:2,ports:[]},check:{label:'Test',ports:[],order:3}},
  states:{author:{status:'completed'},judge:{status:'failed',denied:true,reviews:[{pass:true},{pass:false},{pass:false}]},
  check:{status:'failed',retries:2}},retryLimit:2,events:[]};
const inactive={status:'completed',states:{spare:{status:'completed'},notice:{status:'skipped'}},
  graph:{nodes:[{id:'spare',kind:'input'},{id:'notice',kind:'script'}],edges:[]}};
assert.equal(outputs.skippedEnd(inactive),'notice');
assert.match(outputs.actions(inactive),/No final output/);
assert(!outputs.skippedEnd({...inactive,needsRecovery:true}));
assert(!outputs.skippedEnd({...inactive,states:{notice:{status:'completed'}}}));
assert(!outputs.skippedEnd({...inactive,graph:{nodes:[{id:'spare',kind:'input'}],edges:[]}}));
assert(!outputs.skippedEnd({...inactive,finalOutputs:[{node:'other'}]}));
const missing={...run,trace:{...run.trace,check:{...run.trace.check,missingResult:'empty',ports:[{source:'judge',use:'used'}]}}};
assert.match(fix.banner(missing),/Source returned an empty result/);
assert.match(fix.choices(missing,'check'),/Inspect A &amp; B &lt;test&gt;/);
assert.doesNotMatch(fix.choices(missing,'check'),/Retry limit/);
const message=fix.banner(run);
assert.match(message,/2 steps need attention/);
assert.match(message,/2 failed checks/);
assert.match(message,/A &amp; B &lt;test&gt;/);
assert.match(message,/Fix/);
assert.match(fix.choices(run,'author'),/Edit result/);
assert.match(fix.choices(run,'check'),/Retry limit reached/);
for(const block of [{needsRecovery:true},{needsBaseline:true},{recoveryReview:{separateHold:true}},
    {replayBlocked:['judge']},{status:'running'},{status:'limited'}]){
  assert.doesNotMatch(fix.banner({...run,...block}),/Fix/);
  assert.doesNotMatch(fix.choices({...run,...block},'author'),/Edit result/);
}
assert.equal(outputs.actions(run),'');
const done={status:'completed',graph:{name:'Example'},finalOutputs:[
  {node:'packet',name:'Crew.md',document:'Crew.md'},
  {node:'packet',name:'Title.txt',document:'Title.txt'}],trace:{packet:{label:'Final',verified:true}},
  states:{packet:{status:'completed',output:{documents:{'Crew.md':'crew <script>', 'Title.txt':'{"literal":true}'}}}}};
assert.match(outputs.actions(done),/Outputs · 2/);
assert.match(outputs.actions(done),/Private evidence/);
const view=outputs.view(done);
assert.ok(view.includes('Crew.md')&&view.includes('Title.txt'));
assert.ok(!view.includes('<script>')&&view.includes('&lt;script&gt;'));
assert.match(view,/Save &amp; show in Finder/);
assert.doesNotMatch(view,/journal\.json|Approved/);
assert.equal(outputs.view({...done,needsRecovery:true}),'');
done.trace.packet.verified=false;
assert.doesNotMatch(outputs.view(done),/literal/);
const archive={gate:'accept',node:'packet',sha256:'123'};
const files={...done,finalOutputs:[{name:'accept.json',node:'accept'}],
  reviewedFiles:[{archive,names:['One.txt','Two.md']}],
  states:{accept:{status:'completed',output:{sha256:'123'}},packet:{status:'completed',output:{sha256:'123'}}},
  trace:{accept:{verified:true,label:'Accept <file>'},packet:{verified:true}}};
assert.match(outputs.actions(files),/Outputs · 2 files/);
assert.match(outputs.view(files),/Reviewed files · 2/);
assert.match(outputs.view(files),/All final step outputs/);
assert.ok(!outputs.view(files).includes('Accept <file>'));
files.states.accept.output.sha256='other';
assert.doesNotMatch(outputs.view(files),/Reviewed files/);
files.states.accept.output.sha256='123';
files.trace.packet.verified=false;
assert.doesNotMatch(outputs.view(files),/Reviewed files/);
const resolved={status:'completed',graph:{version:'1.0.0'},finalOutputs:[{node:'notice',name:'notice.txt'}],
  resultApprovals:[{node:'ok',seq:1,output:'notice',outputVersion:'A',version:'B'}],
  events:[{event:'approve',seq:1,node:'ok',version:'B'}],
  trace:{notice:{label:'<notice>',verified:true},ok:{label:'A & B',verified:true}},
  states:{notice:{status:'completed',version:'A',output:'Room <7>'},ok:{status:'completed',version:'B'}}};
assert.match(outputs.lead(resolved),/Approved at A &amp; B · #1/);
assert.match(outputs.lead(resolved),/No delivery confirmed/);
assert.match(outputs.lead(resolved),/Room &lt;7&gt;/);
assert.doesNotMatch(outputs.lead(resolved),/<notice>|&amp;lt;/);
assert.match(outputs.lead({...resolved,deliveryIds:['note']}),/Delivery is unconfirmed/);
assert.match(outputs.lead({...resolved,deliveryWarning:'missing'}),/unconfirmed/);
assert.match(outputs.lead({...resolved,finalOutputs:[]}),/without a final output/);
for(const changes of [{resultApprovals:[]},{events:[]},{events:[{...resolved.events[0],version:'D'}]},
    {resultApprovals:[{...resolved.resultApprovals[0],outputVersion:'D'}]}]){
  assert.doesNotMatch(outputs.lead({...resolved,...changes}),/Approved at/);
}
for(const status of ['failed','partial','halted','rejected','uncertain','waiting','running']){
  assert.equal(outputs.lead({...resolved,status}),'');
}
// A collected object has its own version. Equal text in another field cannot supply an approval.
const used=(port,source,version,extra={})=>({port,source,version,use:'used',...extra});
function collected(){
  const value='Room <7>', wires=[used('note','match','m'),used('sibling','other','d')];
  const report={node:'check',sha256:'abc',bytes:8};
  const states={packet:{output:{note:value,sibling:value},version:'p'},ok:{version:'b',output:value},
    prior:{version:'a',output:value},other:{version:'d',output:value},match:{version:'m',output:value},
    receipt:{version:'r',output:report,attempts:1}};
  const trace={packet:{label:'Notes',ports:wires,collects:true},prior:{label:'Draft'},other:{label:'Twin'},
    ok:{kind:'human',label:'Owner & team',ports:[used('draft','prior','a')]},receipt:{label:'Reader',kind:'agent'},
    match:{checkRule:'text_receipt',receiptName:'Notes.txt',textSHA256:'abc',label:'Compare',
      ports:[used('text','ok','b'),used('claim','receipt','r')]}};
  for(const key in states){states[key].status='completed';trace[key].verified=true;}
  return {status:'completed',graph:{version:'1.0.0'},finalOutputs:[{node:'packet',name:'notes.json'}],
    events:[{event:'approve',seq:1,node:'ok',version:'b'},
      {event:'work-tool',seq:2,node:'receipt',attempt:1,record:{ok:true,tool:'read_file'}}],states,trace,
    collectedResult:{output:'packet',version:'p',collector:'packet',collectorVersion:'p',forwarding:[],
      items:[{gate:'ok',source:'prior',sourceVersion:'a',seq:1,version:'b',fields:[],ports:['note'],
        routes:[[{port:'note',source:'match',version:'m',collected:true},{port:'text',source:'ok',version:'b'}]],
        sha256:'abc',bytes:8,receipts:[{check:'match',checkVersion:'m',claim:'receipt',claimVersion:'r',
          name:'Notes.txt',observation:2}]}]}};
}
const confirmed=outputs.lead(collected());
assert.match(confirmed,/Approved at Owner &amp; team · #1/);
assert.match(confirmed,/Room &lt;7&gt;/);
assert.match(confirmed,/matched at read #2/);
assert.match(confirmed,/Current contents unknown/);
assert.match(confirmed,/No external delivery confirmed/);
assert.doesNotMatch(confirmed,/sibling|Room <7>|test the controls/i);
{
  const page=collected();
  page.trace.match.receiptName=page.collectedResult.items[0].receipts[0].name='Page.HTM';
  page.states.receipt.output.runtimeTested=true;
  const shown=outputs.lead(page);
  assert.match(shown,/File evidence alone cannot confirm behavior/);
  assert.doesNotMatch(shown,/reports a runtime test/);
}
for(const change of [
  (r,i)=>i.ports=['sibling'],
  (r,i)=>i.routes[0][0].port='sibling',
  (r,i)=>i.routes[0][1].source='other',
  (r,i)=>i.routes=[],
  r=>r.trace.packet.ports[0].use='inactive',
  r=>delete r.trace.packet.collects,
  r=>r.trace.match.selectedField='other',
  r=>r.states.packet.output.note='Room <8>',
  r=>r.states.prior.output='Room <6>',
  r=>r.states.ok.version='new',
  r=>r.events[0].event='respond',
  r=>r.trace.ok.kind='agent',
  r=>r.trace.match.verified=false,
  r=>r.collectedResult.collectorVersion='wrong',
  r=>r.collectedResult.output='another',
  r=>r.collectedResult.version='new',
]){
  const x=collected();change(x,x.collectedResult.items[0]);
  assert.doesNotMatch(outputs.lead(x),/Approved at|matched at read/);
}
for(const change of [
  r=>r.events.pop(), r=>r.events[1].attempt=2, r=>r.events[1].record.tool='write_file',
  r=>r.events[1].record.ok=false, r=>r.trace.receipt.kind='script', r=>r.trace.match.textSHA256='no',
  r=>r.trace.match.receiptName='Other.txt', r=>r.trace.receipt.verified=false,
  r=>r.collectedResult.items[0].receipts[0].checkVersion='old'
]){
  const x=collected();change(x);
  const html=outputs.lead(x);
  assert.match(html,/Approved at/);
  assert.doesNotMatch(html,/matched at read/);
}
{
  const x=collected();
  x.trace.match={verified:true,kind:'script',label:'Trim',ports:[used('text','ok','b')]};
  assert.doesNotMatch(outputs.lead(x),/Approved at/);
  x.trace.match.forwardPort='text';
  assert.match(outputs.lead(x),/Approved at/);
  x.trace.match.forwardPort='context';
  assert.doesNotMatch(outputs.lead(x),/Approved at/);
}
const receiptOnly=collected();
delete receiptOnly.collectedResult.items[0].receipts[0].observation;
assert.match(outputs.lead(receiptOnly),/No independent file read confirmed/);
for(const status of ['failed','partial','uncertain','rejected','waiting']){
  assert.equal(outputs.lead({...collected(),status}),'');
}
{
  const x=collected();
  x.states.group={version:'g',status:'completed',output:{unsigned:'Room <7>',accepted:'Room <7>'}};
  x.states.pick={version:'x',status:'completed',output:'Room <7>'};
  x.trace.group={verified:true,collects:true,ports:[used('accepted','ok','b'),used('unsigned','other','d')]};
  x.trace.pick={verified:true,selectedField:'accepted',ports:[used('input','group','g')]};
  x.trace.packet.ports[0]=used('note','pick','x');
  x.collectedResult.items[0].routes=[[used('note','pick','x',{collected:true}),
    used('input','group','g',{field:'accepted'}),used('accepted','ok','b',{collected:true})]];
  assert.match(outputs.lead(x),/Approved at/);
  x.trace.pick.selectedField='unsigned';
  assert.doesNotMatch(outputs.lead(x),/Approved at/);
}
console.log('PASS: corrective actions, replay holds and private output previews');
