// Run with node studio/test_motion.cjs. No browser, wall clock, worker or network.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const read=name=>fs.readFileSync(__dirname+'/web/motion.'+name,'utf8');
class Target{
  constructor(){this.events=new Map();}
  addEventListener(name,fn){this.events.set(name,fn);}
  removeEventListener(name,fn){assert.equal(this.events.get(name),fn);this.events.delete(name);}
  emit(name,data){this.events.get(name)(data);}
}
class Element{
  constructor(dataset={}){this.dataset=dataset;this.attrs={};this.children=[];}
  setAttribute(k,v){this.attrs[k]=v;}
  append(el){this.children.push(el);el.parent=this;}
  remove(){this.parent.children=this.parent.children.filter(el=>el!==this);}
  querySelector(q){assert.equal(q,'path.link:not(.direction)');return this.path;}
  cloneNode(deep){assert.equal(deep,false);const c=new Element();c.attrs={...this.attrs};return c;}
}
let muted=false,observer,timer,groups,nodes;
const window=new Target(),document=new Target(),media=new Target();
const allowedQuery='(prefers-reduced-motion: no-preference)',forced=new Target();
media.matches=true;
document.documentElement={
  toggleAttribute(k,value){assert.equal(k,'data-run-stale');this.stale=value;},
  hasAttribute(k){assert.equal(k,'data-reduce-motion');return muted;}};
document.querySelector=q=>{assert.equal(q,'dialog[open]');return document.modal;};
document.querySelectorAll=q=>{
  if(q==='#nodes > [data-node]') return nodes;
  assert.equal(q,'#wires > g[data-edge]:not(.brokenWire)');
  return groups;
};
document.createElement=()=>new Element();
const motion=vm.runInNewContext(read('js')+'\nStudioMotion',{
  document,window,matchMedia:q=>{if(q==='(forced-colors: active)') return forced;assert.equal(q,allowedQuery);return media;},
  MutationObserver:class{
    constructor(fn){observer=fn;}
    observe(el,options){assert.equal(el,document.documentElement);assert.equal(options.attributeFilter[0],'data-reduce-motion');}
    disconnect(){observer=null;}
  },
  clearTimeout(){timer=null;},
  setTimeout(fn,ms){assert(!timer);assert(ms<=800);timer=fn;return 1;}
});
let counter=0;
function sample(size=1){
  motion.clear();
  nodes=[];groups=[];
  const graph={nodes:[],edges:[]},before={id:String(++counter),status:'ready',states:{},events:[{seq:1}]};
  const run={id:before.id,status:'running',states:{src:{version:'pin',status:'completed'}},trace:{src:{verified:true}},events:[{seq:2}]};
  for(let i=0;i<size;i++){
    const key='target'+i;
    nodes.push(new Element({node:key}));
    const group=new Element({edge:String(i)});
    group.path=new Element();group.path.attrs.d='M0 0 C0 2 3 4 5 6';
    groups.push(group);
    graph.nodes.push({id:key,kind:'script'});
    graph.edges.push({from:'src',to:key,port:'in',when:'always'});
    before.states[key]={status:'ready'};
    run.states[key]={status:'running',attempts:1};
    run.trace[key]={kind:'script',ports:[{source:'src',port:'in',condition:'always',use:'used',version:'pin'}]};
  }
  const frame=(skip=false)=>motion.frame(before,run,graph,id=>id,skip);
  return {before,run,graph,frame};
}
function cues(kind){
  return [...nodes,...groups].flatMap(el=>el.children).filter(el=>el.attrs.class.includes(kind));
}
const quiet=()=>{assert.equal(cues('studioCue').length,0);assert(!timer);};
{
  const {frame,run}=sample(9);
  frame();
  assert.equal(cues('motionTrace').length,6);
  assert.equal(cues('motionRim').length,4);
  assert(cues('studioCue').every(el=>el.attrs['aria-hidden']==='true'));
  const stroke=cues('motionTrace')[0];
  assert.equal(stroke.attrs.d,groups[0].path.attrs.d);
  assert.equal(stroke.attrs.pathLength,'100');
  assert(!groups[0].path.attrs.pathLength);
  timer();frame();quiet();
  run.events.push({seq:3});frame();document.emit('pointerdown');quiet();
}
for(const hold of ['paused','waiting','limited','uncertain','cancelled','failed','ready']){
  const {run,frame}=sample();run.status=hold;frame();quiet();
}
for(const key of ['callHold','providerHold','workerWarning','needsRecovery','needsBaseline']){
  const {run,frame}=sample();run[key]=true;frame();quiet();
}
{
  const {frame,run}=sample();
  run.trace.src.verified=false;
  frame();assert.equal(cues('motionTrace').length,0);
  motion.stale(true);quiet();assert(document.documentElement.stale);
  motion.stale(false);assert(!document.documentElement.stale);
}
for(const mismatch of [{source:'other'},{condition:'only-yes'},{version:'old'},{port:'out'},
                       {use:'next'},{use:'prior'},{use:'inactive'},{use:'unavailable'}]){
  const {run,frame}=sample();
  Object.assign(run.trace.target0.ports[0],mismatch);
  frame();assert.equal(cues('motionTrace').length,0);
}
for(const kind of ['cycle','repeat']){
  const {before,run,graph,frame}=sample();
  const child='target0'+(kind==='cycle'?'/':':1/')+'entry';
  graph.nodes[0]={id:'target0',kind,config:{pin:'child'}};
  graph.packages={child:{nodes:[{id:'entry',kind:'input'}]}};
  graph.edges[0].outlet='exit';
  before.states[child]={status:'ready'};
  run.states['src/exit']=run.states.src;
  run.states[child]=run.states.target0;
  run.states.target0={status:'ready'};
  run.trace['src/exit']=run.trace.src;
  run.trace[child]=run.trace.target0;
  run.trace[child].ports[0].source='src/exit';
  frame();assert.equal(cues('motionTrace').length,1);
}
{
  const {before,run,frame}=sample();
  before.states.target0={status:'running',attempts:1};
  frame();quiet();
  run.states.target0.attempts=2;run.events.push({seq:3});
  frame();assert.equal(cues('motionTrace').length,1);
  run.status='paused';frame();quiet();
}
{
  const {run,frame}=sample();
  run.status=run.states.target0.status='waiting';
  run.trace.target0.kind='human';
  frame();assert.equal(cues('motionDecision').length,1);
  assert.equal(cues('motionTrace').length,0);timer();frame();quiet();
}
{
  const {before,run,frame}=sample(2);
  run.status='completed';
  for(const key of ['target1','target0']){
    run.states[key]={version:key,status:'completed'};
    run.trace[key].verified=true;
    run.events.push({node:key,event:'completed',version:key,seq:run.events.length+2});
  }
  frame();
  const fans=cues('motionFan');
  assert.equal(fans.length,1);assert.equal(fans[0].parent,nodes[0]);assert.equal(fans[0].children.length,5);
  timer();frame();quiet();
  before.status='completed';before.states=run.states;
  run.events.push({seq:5});frame();quiet();
}
for(const prior of ['ready','running']){
  const {before,run,frame}=sample();
  before.states.target0={status:prior,attempts:prior==='ready'?0:1};
  run.status='completed';
  run.states.target0={status:'completed',attempts:1,version:'v1'};
  run.trace.target0.verified=true;
  run.events.push({seq:3,event:'completed',node:'target0',version:'v1'});
  frame();
  assert.equal(cues('motionTrace').length,prior==='ready'?1:0);
}
for(const status of ['failed','rejected']){
  const {run,frame}=sample(120);
  run.states.target118.status='waiting';
  run.trace.target118.kind='human';
  run.states.target119.status=status;
  frame();
  assert.equal(cues('motionRim').length,4);
  assert.equal(cues('motionFailure')[0].parent,nodes[119]);
  assert.equal(cues('motionDecision')[0].parent,nodes[118]);
  assert.equal(cues('motionFan').length,0);
}
for(const problem of ['unverified','stale event','hidden child','pending','wrong version']){
  const {run,frame}=sample();
  run.status='completed';
  run.states.target0={status:'completed',version:'v1'};
  run.trace.target0.verified=true;
  run.events.push({seq:3,event:'completed',node:'target0',version:'v1'});
  if(problem==='unverified') run.trace.src.verified=false;
  if(problem==='stale event') run.events.at(-1).seq=1;
  if(problem==='hidden child') run.events.push({seq:4,event:'completed',node:'target0/child',version:'v2'});
  if(problem==='pending') run.states.src.status='waiting';
  if(problem==='wrong version') run.events.at(-1).version='v2';
  frame();assert.equal(cues('motionFan').length,0);
}
for(const block of ['system','forced','setting','hidden','modal','skip']){
  const {frame}=sample();
  media.matches=block!=='system';forced.matches=block==='forced';muted=block==='setting';
  document.hidden=block==='hidden';document.modal=block==='modal';
  frame(block==='skip');quiet();
  media.matches=true;forced.matches=muted=document.hidden=document.modal=false;
  frame();quiet();
}
for(const stop of [()=>observer(),()=>media.emit('change'),()=>document.emit('visibilitychange'),
                   ()=>window.emit('pagehide',{persisted:true})]){
  sample().frame();assert(timer);stop();quiet();
}
sample().frame();window.emit('pagehide',{persisted:false});quiet();
assert(!observer&&!window.events.size&&!document.events.size&&!media.events.size&&!forced.events.size);
sample().frame();quiet();
const css=read('css');
assert(css.includes('@media '+allowedQuery));
assert.match(css,/:root\[data-reduce-motion\] \.studioCue\s*\{\s*display: none/);
assert.match(css,/pointer-events: none/);
// Persistent motion is reserved for the state-bound racing border.
assert.equal(css.match(/infinite/g)?.length,1);
assert.match(css,/\.cardRacer\s*\{[^}]*studioLap[^}]*infinite/);
assert.match(css,/:root\[data-pulse-active\]:not\(\[data-reduce-motion\], \[data-run-stale\]\) \.node\.running > \.cardRacer/);
assert.match(css,/\.cardRacer \{ display: none; pointer-events: none/);
console.log('Motion checks passed.');
