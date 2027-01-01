'use strict';
// Synthetic DOM plus the actual menu, keyboard handler, run sheet and submit logic.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const controls={},calls=[],trials=[],opened=[],notices=[],listeners=[];
const document={body:{append(el){controls[el.id]=el;}},getElementById:id=>controls[id],
  createElement(){return {...element(),style:{},offsetHeight:208,offsetWidth:280,
    buttons:[element(),element(),element()],querySelectorAll(){return this.buttons;},
    contains(el){return this===el||this.buttons.includes(el);},
    remove(){this.isConnected=false;delete controls[this.id];}};}};
function element(){return {isConnected:true,dataset:{},addEventListener(type,fn){this["on"+type]=fn;},setAttribute(k,v){this[k]=v;},
    focus(){document.activeElement=this;},blur(){},select(){}};}
for(const id of ['modal','stage','outline','cycleName','error']) controls[id]=element();
for(const id of ['stage','outline']) controls[id].getBoundingClientRect=()=>({left:12,top:64,right:650,bottom:650});
let region=controls.stage;
const card={...element(),dataset:{node:'middle'},matches:()=>false,
  getBoundingClientRect:()=>({left:50,top:100}),closest:q=>q==='[data-node]'?card:q==='#stage,#outline'?region:null};
function event(key){return {target:card,key,shiftKey:true,clientX:645,clientY:640,
  preventDefault(){this.prevented=true;},stopPropagation(){this.stopped=true;}};}
const step={id:'middle',kind:'script',label:'<Target>',out:'text',config:{op:'upper'}};
const source={name:'Draft',nodes:[{id:'item',kind:'input',out:'text',label:'Text',config:{}},step,
  {...step,id:'later',label:'Later'}],edges:[{from:'item',to:'middle'},{from:'middle',to:'later'}],packages:{}};
const scoped={...source,name:'Through middle',nodes:source.nodes.slice(0,2),edges:source.edges.slice(0,1)};
const receipt={target:'middle',graph:scoped,originalDigest:'a'.repeat(64),digest:'b'.repeat(64),effects:[],
  plan:{turns:0,expanded:2,collections:{},calls:[],gates:[],revisions:0,retries:2}};
let delay=null;
const env=vm.createContext({document,AbortController,innerWidth:800,innerHeight:700,window:{
  addEventListener(type,fn,opt){if(opt?.signal) listeners.push({type,fn,signal:opt.signal});}},
  crypto:{randomUUID:()=> 'test-id'},location:{},sessionStorage:{getItem(){}},source,notices,opened,
  Rehearsal:{available:()=>true,open:id=>trials.push(id)},Sources:{controls:()=>''},Contracts:{runtime:()=>''},
  mount(title,body){
    Object.assign(controls.modal,{open:true,title,body});
    for(const [,id] of body.matchAll(/ id="([^"]+)"/g)) controls[id]={...element(),value:''};
  },send:async(op,data)=>{
    calls.push([op,JSON.parse(JSON.stringify(data))]);
    if(op==='run-to-plan') return delay?delay:receipt;
    if(op==='start') return {id:'fresh'};
    throw Error('Unexpected '+op);
  }});
const run=code=>vm.runInContext(code,env);
for(const f of ['cycles','studio']) run(fs.readFileSync(__dirname+'/web/'+f+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`graph=source; selection='later'; api=send; modal=mount; closeModal=()=>$('modal').open=false;
  notify=text=>notices.push(text);openRun=async id=>opened.push(id);render=()=>{};CycleEditor.init();`);
const menu=()=>controls.nodeActions;
function open(key){
  const e=event(key);
  if(key)env.key(e);else region.oncontextmenu(e);
  assert.ok(e.prevented&&menu(),notices.join(' '));
  assert.equal(document.activeElement,menu().buttons[0]);
  return menu();
}
(async()=>{
  const first=open();
  assert.match(first.innerHTML,/Run to here.*Try this step safely.*Package a branch/);
  assert.doesNotMatch(first.innerHTML,/<Target>/);
  assert.equal(first.style.top,'438px');assert.equal(first.style.left,'366px');
  for(const [key,index] of [['ArrowUp',2],['ArrowDown',0],['End',2],['Home',0],['ArrowDown',1]]){
    first.onkeydown(event(key));assert.equal(document.activeElement,first.buttons[index]);
  }
  first.onkeydown(event('Escape'));
  assert.equal(menu(),undefined);assert.equal(document.activeElement,card);
  assert.equal(run('selection'),'later');assert.ok(listeners.every(l=>l.signal.aborted));
  await first.buttons[0].onclick();assert.deepEqual(calls,[]);
  region=controls.outline;
  await open('ContextMenu').buttons[1].onclick();
  assert.deepEqual(trials,['middle']);assert.deepEqual(calls,[]);
  const outside=open();
  listeners.find(l=>l.type==='pointerdown'&&!l.signal.aborted).fn({target:card});
  assert.equal(menu(),undefined);await outside.buttons[2].onclick();assert.ok(!run('CycleEditor.active()'));
  await open('F10').buttons[2].onclick();assert.ok(run('CycleEditor.active()'));
  run('CycleEditor.reset()');assert.deepEqual(calls,[]);
  await open('F10').buttons[0].onclick();
  assert.deepEqual(calls,[['run-to-plan',{graph:source,target:'middle'}]]);
  assert.ok(controls.modal.open);assert.match(controls.modal.body,/New run through middle/);
  assert.equal(controls.modal.title,'Run to here · <Target>');
  controls.value0.value='before';controls.value0.oninput();await controls.begin.onclick();
  assert.equal(calls.length,2);assert.equal(calls[1][0],'start');assert.deepEqual(calls[1][1].graph,scoped);
  assert.equal(calls[1][1].rawInputs.item,'before');assert.deepEqual(opened,['fresh']);
  assert.equal(run('graph.nodes.length'),3);
  let resolve;delay=new Promise(done=>{resolve=done;});
  const pending=open().buttons[0].onclick();run('revision++');resolve(receipt);await pending;
  assert.ok(!controls.modal.open);delay=null;
  await open().buttons[0].onclick();run('revision++');await controls.begin.onclick();
  assert.equal(calls.filter(([op])=>op==='start').length,1);
  run('closeModal()');receipt.effects=['inference'];await open().buttons[0].onclick();
  assert.equal(controls.begin.disabled,true);
  assert.deepEqual([...new Set(calls.map(([op])=>op))],['run-to-plan','start']);
  assert.deepEqual(notices,[]);
  console.log('Node actions, scoped preflight, stale edits, grants and selection passed');
})().catch(error=>{console.error(error,notices);process.exitCode=1;});
