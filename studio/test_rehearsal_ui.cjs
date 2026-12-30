'use strict';
// Standalone DOM double. Exercise actual modal handlers and the exact rehearsal transport.
const assert = require('node:assert/strict');
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname,'web/rehearsal.js'),'utf8');
const graph = {name:'<Garden>',nodes:[
  {id:'topic',label:'<Topic>',kind:'input',out:'text',config:{}},
  {id:'other',label:'Unrelated',kind:'input',out:'number',config:{}},
  {id:'enabled',label:'Enabled',kind:'input',out:'boolean',config:{}},
  {id:'judge',label:'Classify',kind:'agent',out:'object',config:{fields:['ready'],
    contract:{schema:{type:'object',required:['ready'],properties:{ready:{type:'boolean'}}}}}},
  {id:'gate',label:'Approve',kind:'human',out:'object',config:{}}
], edges:[{from:'topic',to:'judge'},{from:'judge',to:'gate'}]};
const clone = x=>JSON.parse(JSON.stringify(x));
const esc = x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const elements = {modal:{open:false}}, $ = id=>elements[id];
const calls = [];
let handler, html = '', problem = '';
const context = vm.createContext({
  graph,copy:clone,same:(x,y)=>JSON.stringify(x)===JSON.stringify(y),esc,json:JSON.stringify,
  epoch:1,revision:0,locked:false,snapshot:null,repair:null,parents:[],CycleEditor:{active:()=>false},
  finishInspectorEdit:()=>true,$,
  field:(id,label)=>'<textarea id="'+id+'">'+esc(label)+'</textarea>',
  button:(id,label)=>'<button id="'+id+'">'+label+'</button>',
  modal(title,body) {
    assert.equal(title,'Try safely');
    $('modal').open=true;
    html=body;
    for (const [,id] of body.matchAll(/ id="([^"]+)"/g)) elements[id]={
      value:'',innerHTML:'',hidden:false,focus(){},scrollIntoView(){},
      replaceChildren(){this.innerHTML='';},addEventListener(name,fn){this[name]=fn;}
    };
  },
  ValueEditor:{mount(input){input.hidden=true;return {problem:()=>problem,sync(){},destroy(){input.hidden=false;}};}},
  api(op,payload) {
    assert.equal(op,'rehearse');
    assert.deepEqual(Object.keys(payload).sort(),['graph','rawInputs','rawSamples','target']);
    calls.push(clone(payload));
    return handler(payload);
  }
});
vm.runInContext(source,context);
const open = target=>context.Rehearsal.open(target);
const submit = ()=>$('trySubmit').onclick();
const output = ()=>$('tryResults').innerHTML;
const badges = ()=>[...output().matchAll(/class="tryBadge">([^<]+)</g)].map(m=>m[1]);
const reply = ({target})=>({target,mode:'rehearsal',status:'blocked',simulated:true,steps:[
  {id:'topic',kind:'input',label:'<Topic>',status:'completed',output:'<danger>'},
  {id:'judge',kind:'agent',label:'Classify',status:'simulated',simulated:true,output:{ready:false}},
  {id:'gate',kind:'human',label:'Approve',status:'blocked',simulated:true,reason:'<Human needed>'}
]});
async function main() {
  const original = clone(graph);
  for (const key of ['locked','repair','snapshot']) {
    context[key]=true;open();assert.equal($('modal').open,false);context[key]=false;
  }
  open('missing');assert.equal($('modal').open,false);
  open('gate');
  assert.doesNotMatch(html,/Unrelated|<Topic>|Start run/);
  $('tryValue0').value='  A B  ';
  $('tryValue1Example').onclick();
  handler=reply;
  await submit();
  assert.deepEqual(calls[0],{graph:original,target:'gate',rawInputs:{topic:'  A B  '},rawSamples:{judge:'{"ready":false}'}});
  assert.match(output(),/3 steps · 1 input · 1 sample reply · 1 blocked/);
  assert.deepEqual(badges(),['Input','Sample reply','Blocked']);
  assert.match(output(),/&lt;Human needed&gt;/);
  assert.doesNotMatch(output(),/<danger>|<Topic>/);
  $('tryFields').input();
  assert.equal(output(),'');
  problem='Invalid nested number';await submit();
  assert.equal(calls.length,1);assert.match($('tryStatus').textContent,/Invalid nested/);
  problem='';$('tryReset').onclick();
  assert.equal($('tryValue0').value,'');assert.equal($('tryValue1').value,'');
  $('modal').open=false;open();
  assert.match(html,/Unrelated/);
  $('tryValue1').value='bad';await submit();assert.equal(calls.length,1);
  $('tryValue1').value='9007199254740993';$('tryValue2').value='false';
  handler=()=>{throw Error('Check number');};await submit();
  assert.equal($('tryStatus').textContent,'Check number');
  assert.deepEqual(calls[1].rawInputs,{topic:'',other:'9007199254740993',enabled:'false'});
  assert.deepEqual(calls[1].rawSamples,{});
  assert.equal(calls[1].target,null);
  handler=payload=>({...reply(payload),mode:'run'});await submit();assert.equal(output(),'');
  handler=payload=>({...reply(payload),steps:[
    {id:'a',kind:'script',label:'Zero',status:'completed',output:0},
    {id:'b',kind:'script',label:'Skipped',status:'skipped',reason:'Inactive'},
    {id:'c',kind:'script',label:'Failed',status:'failed',reason:'Bad data'}
  ]});
  await submit();
  assert.match(output(),/<pre>0<\/pre>/);assert.match(output(),/3 steps · 1 local result · 1 failed · 1 skipped/);assert.match(output(),/Bad data/);
  // Field notes with both supplied agent replies. The review and approval inherit
  // sample ancestry but neither produces a result.
  handler=payload=>({...reply(payload),steps:[
    ['input','completed'], ['agent','simulated'], ['check','simulated'], ['script','simulated'],
    ['script','simulated'], ['check','simulated'], ['agent','simulated'], ['review','blocked'], ['human','blocked']
  ].map(([kind,status],i)=>({id:'s'+i,label:'Step '+i,kind,status,simulated:i!==0}))});
  await submit();
  assert.match(output(),/9 steps · 1 input · 2 sample replies · 4 results based on samples · 2 blocked/);
  assert.deepEqual(badges(),['Input','Sample reply',...Array(4).fill('Based on sample'),'Sample reply','Blocked','Blocked']);
  handler=payload=>({...reply(payload),status:'failed',steps:[
    {id:'raw',label:'False',kind:'input',status:'completed',output:false},
    {id:'copy',label:'Copy',kind:'script',status:'simulated',outputOmitted:true},
    {id:'unused',label:'Unused',kind:'agent',status:'skipped',simulated:true},
    {id:'bad',label:'Bad',kind:'check',status:'failed',simulated:true},
    {id:'missing',label:'Missing',kind:'input',status:'blocked'}
  ]});
  await submit();
  assert.match(output(),/5 steps · 1 input · 1 result based on samples · 1 blocked · 1 failed · 1 skipped/);
  assert.match(output(),/<pre>false<\/pre>/);
  assert.deepEqual(badges(),['Input','Based on sample','Skipped','Failed','Blocked']);
  // File order can place a blocked agent before the step that needs fixing.
  const blocked = {id:'judge',kind:'agent',label:'Classify',status:'blocked',reason:'Topic failed'};
  const failed = {id:'topic',kind:'input',label:'Topic',status:'failed',reason:'Enter text'};
  handler=payload=>({...reply(payload),simulated:false,status:'failed',steps:[blocked,failed]});
  await submit();
  assert.match(output(),/class="tryStep failed" open/);
  assert.doesNotMatch(output(),/Add a sample reply/);
  handler=payload=>({...reply(payload),simulated:false,steps:[blocked,{...failed,status:'blocked'}]});
  await submit();
  assert.match(output(),/<h3>Stopped at Topic<\/h3>/);
  let resolve;
  handler=payload=>new Promise(done=>{resolve=()=>done(reply(payload));});
  const pending=submit(), length=calls.length;
  await submit();assert.equal(calls.length,length);
  $('tryFields').input();resolve();await pending;assert.equal(output(),'');
  const stale=submit();context.revision++;resolve();await stale;
  assert.equal(output(),'');assert.match($('tryStatus').textContent,/graph changed/);
  $('modal').open=false;open();
  const closed=submit();$('modal').open=false;open();resolve();await closed;
  assert.equal(output(),'');assert.deepEqual(graph,original);
  const step = (id,kind,status='completed')=>({id,label:id,kind,status,config:{}});
  const show = async (nodes,packages={},target=null)=>{
    $('modal').open=false;
    context.graph={name:'Example',nodes,packages,edges:[]};
    const status=target && nodes.find(n=>n.id===target).status==='skipped' ? 'skipped' : 'completed';
    handler=()=>({target,mode:'rehearsal',status,simulated:false,
      steps:target ? nodes.filter(n=>n.id===target) : nodes});
    open(target);await submit();
    return output();
  };
  const route=[step('ready','input'),step('gate','human','skipped'),step('defer','script'),step('decision','script')];
  const routed=await show(route);
  assert.match(routed,/Local preview complete<\/h3><p>3 of 4 done · 1 skipped · 1 input · 2 local results<\/p>/);
  assert.doesNotMatch(routed,/Runs also count/);
  assert.match(await show(route,{},'gate'),/Selected step skipped/);
  const child={nodes:[step('source','input'),step('trim','script'),step('valid','check')]};
  const clean={...step('clean','cycle'),config:{pin:'child'}};
  const title=[step('title','input'),clean,step('headline','script'),step('length','script'),step('card','script')];
  assert.match(await show(title,{child}),/5 of 5 done.*3 steps inside, for 8 total/);
  assert.doesNotMatch(await show(title,{child},'clean'),/8 total|Runs also count/);
  const twice={...step('twice','repeat'),config:{pin:'outer',limit:2}};
  assert.match(await show([twice],{outer:{nodes:[clean],packages:{child}}}),/1 of 1 done.*8 steps inside, for 9 total/);
  twice.config.limit=0;
  assert.doesNotMatch(await show([twice],{outer:{nodes:[clean],packages:{child}}}),/Runs also count/);
  console.log('Rehearsal UI handlers passed');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
