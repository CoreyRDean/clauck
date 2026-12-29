'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(__dirname+'/web/studio.js','utf8');
const cycles=fs.readFileSync(__dirname+'/web/cycles.js','utf8');
function part(text,a,b){
  const start=text.indexOf(a),end=text.indexOf(b,start);
  assert.ok(start>=0&&end>start);
  return text.slice(start,end);
}
const entry=part(source,'function replayProblem(','async function runAgain(')+
  part(source,'function forkable(','function runPanel(')+
  part(source,'function key(e)','let tutorialGraph=')+
  part(cycles,'  function init(){','  return {init,refresh')+'\ninit();';
const step={id:'card',kind:'script',config:{op:'template',arg:'{title}'},label:'Card'};
const target={matches:()=>false,closest:s=>s==='[data-node]'?{dataset:{node:'card'}}:s==='#stage,#outline'?{}:null};
function event(key='F10'){
  return {key,target,shiftKey:true,preventDefault(){this.prevented=true;}};
}
function context(){
  const run={id:'parent',frame:'frame',forkCheckpoint:'receipt',digest:'graph',status:'completed',
    grants:[],events:[],states:{card:{status:'completed'}},graph:{name:'<unsafe>',nodes:[step]}};
  const el={stage:{},outline:{},modal:{open:false},forkStep:{focus(){el.focused=true;}}};
  const ctx={run,snapshot:{},acting:false,runNode:'',locked:true,document:{body:{}},drag:null,
    window:{addEventListener(){}},refresh(){},guard:f=>f,qualified:x=>x,finishInspectorEdit:()=>true,
    node:(id,g)=>g.nodes.find(n=>n.id===id),select:id=>ctx.runNode=id,$:id=>el[id],el,
    esc:s=>s.replaceAll('<','&lt;'),button:id=>id,field:id=>id,click:(id,fn)=>el[id].click=fn,
    crypto:{randomUUID:()=>'c'.repeat(32)},openRun:async id=>{ctx.run={id};},
    closeModal:()=>el.modal.open=false,
    modal(title,body){
      el.modal={title,body,open:true};el.reviewFork={};el.createFork={};el.forkText={value:'<unsafe>'};
    },calls:[],api:async(op,data)=>{
      ctx.calls.push({op,data});
      if(op==='fork-preview') return {preview:'pin',rerun:['card'],decisions:['review'],
        recorded:[{version:'abc',source:'src',value:'<unsafe>'}]};
      if(ctx.calls.length===2) throw Error('lost reply');
      return {id:data.occurrence,created:false};
    }};
  vm.runInNewContext(entry,ctx);
  return ctx;
}
(async()=>{
  for(const open of [c=>c.el.stage.oncontextmenu, c=>c.el.outline.oncontextmenu,
      c=>e=>c.key(e), c=>e=>c.key({...e,key:'ContextMenu',preventDefault:()=>e.preventDefault()})]){
    const c=context(),e=event();
    open(c)(e);
    assert.ok(e.prevented&&c.el.focused&&c.el.modal.open);
    assert.match(c.el.modal.body,/original run and editor stay unchanged/);
    assert.equal(c.calls.length,0);
  }
  for(const deny of [c=>c.run.grants.push('inference'),c=>c.run.events.push({status:'uncertain'}),
      c=>c.run.status='failed',c=>c.run.workerWarning=true,c=>c.run.forkCheckpoint=null,
      c=>c.run.states.card.status='uncertain',c=>c.qualified=()=> 'nested/card']){
    const c=context();deny(c);c.key(event());c.el.stage.oncontextmenu(event());
    assert.ok(!c.el.modal.open&&!c.calls.length);
  }
  const c=context();
  c.key(event());
  await c.el.reviewFork.click();
  assert.doesNotMatch(c.el.modal.body,/<unsafe>/);
  assert.match(c.el.modal.body,/Continue/);
  await assert.rejects(c.el.createFork.click(),/same run ID/);
  assert.equal(c.el.createFork.disabled,false);
  await c.el.createFork.click();
  assert.equal(c.calls[1].data.occurrence,c.calls[2].data.occurrence);
  assert.equal(c.run.id,'c'.repeat(32));
  assert.ok(!c.el.modal.open);
  const stale=context();
  stale.key(event());
  await stale.el.reviewFork.click();
  stale.run={...stale.run,frame:'changed'};
  await stale.el.createFork.click();
  assert.equal(stale.calls.length,1);
  const closed=context();
  closed.key(event());
  const pending=closed.el.reviewFork.click();
  closed.closeModal();
  await pending;
  assert.ok(!closed.el.modal.open);
  console.log('PASS context menu, keyboard, holds, escaping, stale review, close and lost reply retry');
})().catch(e=>{console.error(e);process.exitCode=1;});
