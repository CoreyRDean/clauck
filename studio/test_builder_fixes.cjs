'use strict';
// Exercise automatic repair at the same boundary as the composer. No provider or network.
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const el={};
for(const id of ['builderFixPolicy','builderFixHint','builderFixLimit','stopBuilderFixes','builderFixCost','send'])
  el[id]={value:'',setAttribute(k,v){this[k]=v;}};
const ctx=vm.createContext({$:id=>el[id]});
vm.runInContext(fs.readFileSync(__dirname+'/web/builder-fixes.js','utf8'),ctx);
const {sync,submit,budget,large}=ctx.BuilderFixes;
const original={
  mode:'codex',intent:'Group the inputs',graph:{name:'A'},
  path:['a','b'],reuse:'one',keep:true,share:true,shareLarge:true,fullPrompt:true,longRequest:true,
  ticket:'initial',material:'reviewed',confirmed:true
};
const error=(category='wiring',extra={})=>Object.assign(Error('Never send this untrusted text'),
  {status:422,repair:category,...extra});
const still=()=>true;
(async()=>{
  sync(true,false,{credits:false});
  assert.equal(budget(),2);
  assert.match(el.send['aria-label'],/2 extra turns/);
  assert.equal(large({bytes:65530,repairMargin:300}),true);
  assert.equal(large({bytes:65530,repairMargin:300},0),false);
  assert.equal(large({bytes:65530,repairMargins:[6,8]},1),false);
  assert.equal(large({bytes:65530,repairMargins:[6,8]},2),true);
  assert.equal(large({bytes:65530,repairMargins:[6,8]},99),true);
  for(const n of ['','bad','-1','1.5','1e25']){
    el.builderFixLimit.value=n;
    assert.equal(budget(),0);
  }
  el.builderFixLimit.value='15';
  sync(true,false,{credits:false});
  assert.equal(budget(),15);
  sync(true,false,{credits:true});
  assert.equal(budget(),0);
  sync(true,true,{credits:false});
  assert.ok(el.builderFixPolicy.hidden&&el.builderFixHint.hidden);
  sync(true,false,{credits:false});
  for(const where of ['build','build-preview']){
    const items=[];
    await assert.rejects(submit({...original,ticket:'request.secret'},2,still,async op=>{
      items.push(op);
      assert.equal(ctx.BuilderFixes.stopFor('different'),false);
      if(op===where) assert.equal(ctx.BuilderFixes.stopFor('request'),true);
      if(op==='build') throw error('fields');
      return {ticket:'other.secret',material:'new'};
    }),e=>e.repair==='fields');
    assert.deepEqual(items,where==='build'?['build']:['build','build-preview']);
    assert.equal(ctx.BuilderFixes.stopFor('request'),false);
  }
  const log=[],progress=[];
  const api=async(op,data)=>{
    log.push([op,data]);
    assert.ok(el.builderFixLimit.disabled);
    assert.doesNotMatch(JSON.stringify(data),/Never send/);
    for(const [key,v] of Object.entries(original)){
      if(!['ticket','material','confirmed'].includes(key)) assert.deepEqual(data[key],v);
    }
    if(op==='build-preview'){
      assert.ok(!('ticket' in data)&&!('confirmed' in data)&&!('material' in data));
      return {ticket:'ticket'+log.length,material:'scope'+log.length};
    }
    if(log.length===1) throw error('settings');
    if(log.length===3) throw error('wiring');
    return {graph:{name:'Valid'}};
  };
  const result=await submit(original,budget(),still,api,{stage:t=>progress.push(t)});
  assert.equal(result.fixTurns,2);
  assert.deepEqual(log.map(([op,data])=>[op,Array.isArray(data.repair)?Array.from(data.repair):data.repair,data.ticket,data.material]),[
    ['build',undefined,'initial','reviewed'],['build-preview','settings',undefined,undefined],
    ['build','settings','ticket2','scope2'],['build-preview',['settings','wiring'],undefined,undefined],
    ['build',['settings','wiring'],'ticket4','scope4']]);
  assert.equal(progress.length,2);
  assert.ok(el.stopBuilderFixes.hidden&&!el.builderFixLimit.disabled);
  assert.equal(original.ticket,'initial');
  assert.ok(!original.repair);
  const stdout=await submit(original,1,still,async (op,data)=>{
    if(!data.repair) throw error('stdout');
    assert.equal(data.repair,'stdout');
    if(op==='build-preview') return {ticket:'fresh',material:'clean'};
    return {graph:{name:'Fixed'}};
  });
  assert.equal(stdout.fixTurns,1);
  const evidence=[];
  const repaired=await submit(original,1,still,async (op,data)=>{
    evidence.push(op);
    if(evidence.length===1) throw error('evidence');
    assert.equal(data.repair,'evidence');
    assert.doesNotMatch(JSON.stringify(data),/Never send/);
    if(op==='build-preview') return {ticket:'fresh',material:'clean'};
    assert.equal(data.ticket,'fresh');
    assert.equal(data.material,'clean');
    return {question:'Which originals should the run use?'};
  });
  assert.equal(repaired.fixTurns,1);
  assert.deepEqual(evidence,['build','build-preview','build']);
  for(const trouble of [error('other'),error('definition',{code:'prior_attempt'}),error('definition',{providerHold:'held'}),
       error('settings',{attempted:true}),error('settings',{status:400}),Error('Network outcome unknown')]){
    let n=0;
    await assert.rejects(submit(original,10,still,async()=>{n++;throw trouble;}),e=>e===trouble);
    assert.equal(n,1);
  }
  for(const reason of ['stop','stale','changed-during-preview','zero','exhausted','repeat','stop-during-preview','preview-lost']){
    let current=true,builds=0,previews=0;
    const limit=reason==='zero'?0:3;
    await assert.rejects(submit(original,limit,()=>current,async op=>{
      if(op==='build'){
        builds++;
        if(reason==='stop') el.stopBuilderFixes.onclick();
        if(reason==='stale') current=false;
        if(reason==='exhausted') throw error(['wiring','fields','settings','definition'][builds-1]);
        throw error();
      }
      previews++;
      if(reason==='stop-during-preview') el.stopBuilderFixes.onclick();
      if(reason==='changed-during-preview') current=false;
      if(reason==='preview-lost') return {};
      return {ticket:'t'+previews,material:'m'};
    }),e=>reason==='preview-lost'?/could not verify/.test(e.message)&&e.previewFailed&&e.settings.share&&e.settings.path[1]==='b':
      e.repair===(reason==='exhausted'?'definition':'wiring')&&
      (reason!=='repeat'||e.message.includes('identical'))&&e.fixTurns===builds-1&&e.settings.path[1]==='b');
    assert.equal(builds,reason==='exhausted'?4:reason==='repeat'?2:1);
    assert.equal(previews,reason==='exhausted'?3:reason==='repeat'?1:reason.includes('preview')?1:0);
    assert.ok(el.stopBuilderFixes.hidden&&!el.builderFixLimit.disabled);
  }
  let n=0;
  const answer=await submit(original,9,still,async()=>{n++;return {question:'Which one?'};});
  assert.equal(n,1);
  assert.equal(answer.question,'Which one?');
  console.log('Builder automatic fixes passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
