'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const src=fs.readFileSync((process.argv[2]||__dirname+'/web')+'/studio.js','utf8');
function setup(){
  const calls=[],timers=new Set();
  const panel={contains:()=>false,querySelectorAll:()=>[]};
  const c=vm.createContext({
    run:{id:'A',status:'running',frame:'0',states:{}},snapshot:{},tab:'editor',outline:false,
    graph:{},qualified:id=>id,drag:null,StudioMotion:{stale(value){this.stopped=value;},frame(){}},
    document:{},$:()=>panel,same:()=>false,RunInspector:{next:()=>null,start(){},focus:()=>null},
    restore(){},draw(){},loadGraph(){},setTimeout(fn,delay){fn.delay=delay;timers.add(fn);return fn;},clearTimeout(fn){timers.delete(fn);},
    api:(op,args)=>new Promise((resolve,reject)=>calls.push({args,resolve,reject}))
  });
  vm.runInContext('let polling;'+src.slice(src.indexOf('let readSequence='),src.indexOf('function attemptCount(')),c);
  return {c,calls,timers,fire(){const fn=[...timers][0];timers.delete(fn);return fn();}};
}
// A summary can arrive between choosing a row and receiving the detail.
// Use a minimal list so these race checks need no live journal or browser.
async function checkList(){
  const code=fs.readFileSync((process.argv[2]||__dirname+'/web')+'/runs.js','utf8');
  for(const reason of ['newer','hold','cancelled','removed','switched','unrelated','ok']){
    const record={id:'B',digest:'v',status:'waiting',seq:3,recovery:false,baseline:false};
    const cached={...record};
    const item={dataset:{run:'B'},getBoundingClientRect:()=>({top:17}),
      setAttribute(k,v){this[k]=v;},removeAttribute(k){delete this[k];},querySelector:()=>({textContent:'Run B'})};
    const box={children:[item],querySelector:()=>item['aria-busy']?item:null};
    const nodes={runRows:box,panel:{getBoundingClientRect:()=>({top:0})},runOpening:{},modal:{}};
    let accept,accepted;
    const c=vm.createContext({$:id=>nodes[id],tab:'runs',past:[],snapshot:null,
      notify(){},runs:[cached],openRun:(id,check)=>new Promise(resolve=>{
        accept=()=>resolve(accepted=check({id,digest:'v',status:'waiting',events:[{seq:3}]}));
      })});
    const ui=vm.runInContext(code.slice(0,code.indexOf('  function filterRows()'))+
      '  owner.add(past);return {openRow,cancelOpen};})();RunInspector',c);
    const opening=ui.openRow('B');
    assert.equal(item['aria-busy'],'true');
    if(reason==='newer') cached.seq++;
    if(reason==='hold') cached.baseline=true;
    if(reason==='cancelled') ui.cancelOpen();
    if(reason==='removed') box.children=[];
    if(reason==='switched') c.past=[];
    if(reason==='unrelated') cached.digest='v2';
    accept();await opening;
    assert.equal(accepted,reason==='ok',reason);
    assert.equal(item['aria-busy'],undefined);
  }
}
(async()=>{
  await checkList();
  const {c,calls}=setup(),r1=c.refreshRun(),r2=c.refreshRun();
  calls[1].resolve({...c.run,frame:'new'});await r2;
  calls[0].resolve({...c.run,frame:'old'});await r1;
  assert.equal(c.run.frame,'new');
  const b=setup();b.c.schedule();
  const open=b.c.openRun('B');
  // A scheduled refresh of A must not supersede navigation to B.
  if(b.timers.size) b.fire();
  await b.c.refreshRun();
  assert.equal(b.calls.length,1,'A manual refresh must not cancel navigation');
  b.calls[0].resolve({...b.c.run,id:'B'});await open;
  assert.equal(b.c.run.id,'B');
  assert.equal(b.timers.size,1);

  const d=setup();d.c.schedule();const background=d.fire(),manual=d.c.refreshRun();
  d.calls[1].reject(Error('temporary'));await assert.rejects(manual);
  d.calls[0].resolve({...d.c.run,frame:'old'});await background;
  assert.equal(d.c.run.frame,'0');
  assert.equal(d.c.StudioMotion.stopped,true);
  assert.equal(d.timers.size,1);
  const retry=d.fire();
  d.calls[2].resolve({...d.c.run,status:'completed',frame:'final'});await retry;
  assert.equal(d.c.run.frame,'final');
  assert.equal(d.c.StudioMotion.stopped,false);
  const same=setup(),gone=same.c.refreshRun();
  same.calls[0].reject(Error('offline'));await assert.rejects(gone);
  assert.equal(same.c.StudioMotion.stopped,true);
  const back=same.c.refreshRun();
  same.calls[1].resolve({unchanged:true});await back;
  assert.equal(same.c.StudioMotion.stopped,false);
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
  for(const unchanged of [false,true]){
    const f=setup();f.c.schedule();
    const failed=f.fire();
    f.calls[0].reject(Error('one failed read'));
    await failed;
    assert.equal(vm.runInContext('readFailures',f.c),1);
    const user=f.c.refreshRun();
    f.calls[1].resolve(unchanged?{unchanged}:{...f.c.run,status:'waiting'});
    await user;
    assert.equal(vm.runInContext('readFailures',f.c),0);
    assert.equal(f.timers.size,unchanged?1:0);
  }
  const e=setup(),pending=e.c.openRun('B');
  e.c.exitRun();e.calls[0].resolve({id:'B'});await pending;
  assert.equal(e.c.run,null);assert.equal(e.timers.size,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
