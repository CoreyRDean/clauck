'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const src=fs.readFileSync((process.argv[2]||__dirname+'/web')+'/studio.js','utf8');
function setup(){
  const calls=[],timers=new Set();
  const panel={contains:()=>false,querySelectorAll:()=>[]};
  const c=vm.createContext({
    run:{id:'A',status:'running',frame:'0',states:{}},snapshot:{},tab:'editor',outline:false,
    document:{},$:()=>panel,same:()=>false,RunInspector:{next:()=>null,start(){},focus:()=>null},
    restore(){},draw(){},loadGraph(){},setTimeout(fn,delay){fn.delay=delay;timers.add(fn);return fn;},clearTimeout(fn){timers.delete(fn);},
    api:(op,args)=>new Promise((resolve,reject)=>calls.push({args,resolve,reject}))
  });
  vm.runInContext('let polling;'+src.slice(src.indexOf('let readSequence='),src.indexOf('function attemptCount(')),c);
  return {c,calls,timers,fire(){const fn=[...timers][0];timers.delete(fn);return fn();}};
}
(async()=>{
  const {c,calls}=setup(),r1=c.refreshRun(),r2=c.refreshRun();
  calls[1].resolve({...c.run,frame:'new'});await r2;
  calls[0].resolve({...c.run,frame:'old'});await r1;
  assert.equal(c.run.frame,'new');
  const b=setup();b.c.schedule();
  const open=b.c.openRun('B');
  // A scheduled refresh of A must not supersede navigation to B.
  if(b.timers.size) b.fire();
  b.calls[0].resolve({...b.c.run,id:'B'});await open;
  assert.equal(b.c.run.id,'B');
  assert.equal(b.timers.size,1);

  const d=setup();d.c.schedule();const background=d.fire(),manual=d.c.refreshRun();
  d.calls[1].reject(Error('temporary'));await assert.rejects(manual);
  d.calls[0].resolve({...d.c.run,frame:'old'});await background;
  assert.equal(d.c.run.frame,'0');
  assert.equal(d.timers.size,1);
  const retry=d.fire();
  d.calls[2].resolve({...d.c.run,status:'completed',frame:'final'});await retry;
  assert.equal(d.c.run.frame,'final');
  assert.equal(d.timers.size,0);

  for(const failed of [false,true]){
    const a=setup();a.c.schedule();const stale=a.fire(),next=a.c.openRun('B',()=>false);
    if(failed){a.calls[1].reject(Error('temporary'));await assert.rejects(next);}
    else{a.calls[1].resolve({id:'B'});await next;}
    a.calls[0].resolve({...a.c.run,frame:'old'});await stale;
    assert.equal(a.c.run.id,'A');assert.equal(a.c.run.frame,'0');
    assert.equal(a.timers.size,1);
  }
  const reconnect=setup();reconnect.c.schedule();
  for(const [index,delay] of [850,1700,3400].entries()){
    assert.equal(reconnect.timers.size,1);
    assert.equal([...reconnect.timers][0].delay,delay);
    const pending=reconnect.fire(),request=reconnect.calls[index];
    if(index<2) request.reject(Error('offline'));
    else request.resolve({...reconnect.c.run,status:'cancelled'});
    await pending;
  }
  assert.equal(reconnect.timers.size,0);
  const e=setup(),pending=e.c.openRun('B');
  e.c.exitRun();e.calls[0].resolve({id:'B'});await pending;
  assert.equal(e.c.run,null);assert.equal(e.timers.size,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
