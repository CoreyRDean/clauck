'use strict';
// Isolated monotonic test samples. No Studio, account, network or real timers.
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const read=n=>fs.readFileSync(__dirname+'/web/'+n,'utf8');
const attrs=new Set(),timers=new Set(),alarms=new Set();
const root={toggleAttribute(k,v){if(v) attrs.add(k);else attrs.delete(k);}};
const key='outer/round:3/agent';
const card={dataset:{stepClock:key},previousElementSibling:{},closest(){return this;},
  setAttribute(k,v){this[k]=v;},getAttribute(k){return this[k];},removeAttribute(k){delete this[k];}};
let now=1000000,strip,onHide;
const document={documentElement:root,timeline:{currentTime:5300},
  createElement(){
    const fields=new Map();
    return {setAttribute(){},querySelector(q){if(!fields.has(q)) fields.set(q,{setAttribute(k,v){this[k]=v;}});return fields.get(q);},
      remove(){strip=null;}};
  },
  getElementById(id){assert.equal(id,'panel');return {before(el){strip=el;}};},
  querySelectorAll(){return [card];}
};
const ctx=vm.createContext({
  window:{addEventListener(name,fn){assert.equal(name,'pagehide');onHide=fn;}},document,
  Date:{now:()=>now},setInterval(fn,ms){assert.equal(ms,1000);timers.add(fn);return fn;},
  clearInterval:id=>timers.delete(id),setTimeout(fn,ms){assert.equal(ms,5000);alarms.add(fn);return fn;},
  clearTimeout:id=>alarms.delete(id),qualified:id=>'outer/round:3/'+id,heldInside:()=>key,esc:String,
  CycleEditor:{},Steps:{}
});
const {RunPulse:p,renderNodeCard}=vm.runInContext(read('run_pulse.js')+'\n'+read('cards.js')+
  '\n({RunPulse,renderNodeCard})',ctx);
const run={id:'fixture',status:'running',states:{
  other:{status:'running',attempts:1},[key]:{status:'running',attempts:2}},
  trace:{other:{label:'Parallel'},[key]:{label:'Write draft'}},
  events:[{event:'started',node:key,attempt:1,time:800},{event:'started',node:'other',attempt:1,time:900},
    {event:'started',node:key,attempt:2,time:935},{event:'reference',node:key,time:990}]};
const label=()=>strip.querySelector('strong').textContent;
const detail=()=>strip.querySelector('.pulseDetail').textContent;
const elapsed=()=>strip.querySelector('.pulseElapsed').textContent;
const tick=()=>[...timers][0]();
const active=()=>attrs.has('data-pulse-active')&&!attrs.has('data-run-stale');
const stopped=()=>{assert(!strip&&!active());assert.equal(timers.size+alarms.size,0);};
p.seen(run);p.select(run,key);
assert(active());
assert.match(label(),/2 running · Write draft/);
const locate=()=>strip.querySelector('#locateActive'),moves=[];
Object.assign(ctx,{run,snapshot:{},seekRun:id=>{moves.push(id);p.select(run,id);}});
assert.match(locate()['aria-label'],/Next running step · Parallel/);
locate().onclick();
assert.equal(elapsed(),'1m 40s');
assert.match(locate()['aria-label'],/Write draft/);
locate().onclick();
assert.deepEqual(moves,['other',key]);
ctx.run={...run,id:'unrelated'};
locate().onclick();assert.equal(moves.length,2);
ctx.run=run;
assert.equal(elapsed(),'1m 05s');
assert.equal(card.textContent,elapsed());
assert.equal(p.elapsed('other'),'1m 40s');
assert.equal(p.elapsed('agent'),'');
assert.match(detail(),/Studio read 0s ago · Event 10s ago/);
const html=renderNodeCard({kind:'agent',label:'Write draft',id:'agent',out:'text',config:{}},
  {status:'running'},null,null,{run});
assert(html.includes('data-step-clock="'+key+'"'));
assert.match(html,/class="pulseDial" aria-hidden="true"/);
assert.equal(html.match(/<rect /g).length,3);
assert.match(html,/1m 05s/);
now+=2100;tick();
assert.match(detail(),/read 2s ago · Event 12s ago/);
p.seen(run);
assert.match(detail(),/read 0s ago · Event 12s ago/);
assert.equal(timers.size,1);assert.equal(alarms.size,1);
now+=5000;[...alarms][0]();
assert(!active());assert.equal(elapsed(),'');assert.equal(card.textContent,'');
assert.match(label(),/delayed/);
assert.equal(locate().hidden,true);
locate().onclick();assert.equal(moves.length,2);
assert.match(card.previousElementSibling.textContent,/Last seen/);
assert.equal(card['aria-describedby'],'runPulse');
p.seen(run);assert(active());assert.equal(card.textContent,'1m 12s');
assert.equal(card['aria-describedby'],undefined);
p.lost();assert(!active());p.seen(run);assert(active());
const alone={...run,states:{...run.states,other:{status:'completed'}}};
p.seen(alone);
assert.equal(locate().textContent,'Show');
assert.equal(locate().hidden,false);
assert.match(label(),/^Running · Write draft/);
assert.equal(moves.length,2);
ctx.run={...alone,states:{[key]:{status:'running',attempts:3}}};
locate().onclick();assert.equal(moves.length,2);
ctx.run=run;
const missing={...run,events:run.events.filter(e=>e.attempt!==2)};
p.seen(missing);assert.equal(elapsed(),'');
assert.equal(p.elapsed(key),'');
for(const patch of [{status:'paused'},{status:'completed'},{status:'ready'},{status:'failed'},
  {status:'cancelled'},{status:'waiting'},{needsRecovery:true},{needsBaseline:true},{callHold:{}},
  {workerWarning:'worker lost'},{providerHold:'busy'},{providerHold:'prior_attempt'},
  {providerHold:'trial_stopped',workerActive:true},{recoveryReview:{separateHold:true}},
  {trace:null},{states:{other:{status:'ready'}}}]){
  p.seen(run);p.seen({...run,...patch});stopped();
}
for(const providerHold of ['busy','prior_attempt']){
  p.seen({...run,workerActive:true,providerHold});assert(active());
  p.seen({...run,workerActive:true,providerHold,states:{...run.states,b:{status:'uncertain'}}});stopped();
}
p.seen(run);onHide();stopped();
const css=read('run_pulse.css')+read('motion.css');
assert.doesNotMatch(css,/forced-colors: none|mask-composite/);
assert.match(css,/prefers-reduced-motion: no-preference/);
assert.match(css,/forced-colors: active/);
assert.match(css,/data-pulse-active.*data-reduce-motion.*data-run-stale.*pulseDial/);
console.log('Nested and parallel attempts, stale contact, recovery and hold checks passed.');
