'use strict';
// Standalone, no loopback, no browser, no Studio workspace.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const controls=new Map(), $=id=>controls.get(id);
class Control {
  constructor(id){
    this.id=id;
    this.value='';
    this.isConnected=true;
    this.children=[];
    controls.set(id,this);
  }
  set innerHTML(html){
    this.content=html;
    this.replaceChildren();
    this.insertAdjacentHTML('',html);
  }
  insertAdjacentHTML(_,html){
    for(const m of html.matchAll(/<(\w+)\b[^>]*\bid="([^"]+)"[^>]*>/g)){
      const c=new Control(m[2]);
      this.children.push(c);
      if(m[1]==='select'){
        const opts=[...html.slice(m.index).split('</select>')[0].matchAll(/<option value="([^"]*)"([^>]*)>/g)];
        c.value=(opts.find(o=>o[2].includes('selected'))||opts[0])?.[1]||'';
      }else c.value=m[0].match(/value="(.*?)"/)?.[1]||'';
    }
  }
  replaceChildren(){for(const c of this.children)c.remove(); this.children=[];}
  remove(){this.replaceChildren();this.isConnected=false;if($(this.id)===this)controls.delete(this.id);}
  querySelectorAll(q){
    return q==='.evEdit'&&this.content.includes('class="raised evEdit"')?[new Control('edit')]:[];
  }
  closest(){return {dataset:{source:'E-a'}};}
  setAttribute(){} removeAttribute(){} focus(){} scrollIntoView(){}
  click(){return this.onclick();}
  checkValidity(){return true;}
  showModal(){this.open=true;}
  close(){this.open=false;}
}
for(const id of 'sourcePanel evBody evTitle evContext evClose evError evActions evOpen cmd-continue'.split(' '))new Control(id);
const calls=[], run={id:'mock',events:[{seq:1}],status:'ready',graph:{name:'Offline'}};
const dest={key:'author',label:'Author',reviewers:['check'],status:'ready'};
const empty={attempted:0,succeeded:0,failed:0};
const view={id:run.id,seq:1,name:'Offline',status:'ready',sources:[],exceptions:[],hidden:0,history:[],suggestions:[],
  readiness:{targets:[dest]},activity:{web:{attempted:4,succeeded:3,failed:1},files:empty,originals:empty,
    selected:0,events:[],omissions:[],coverage:{selectedKnown:true,listed:0,excerpted:0,full:0,bytes:0}}};
const impact={possible:['author'],affected:[],retained:[],reviews:[],approvals:[],effects:[],invalidates:false};
const passage={location:'dev.txt',start:0,end:20,size:40,quote:'<script>unsafe</script>',method:'text',digest:'digest',contentHash:'sha',verification:'reread'};
let spent, purpose, pick, starts=0, stale=false;
$('cmd-continue').onclick=()=>starts++;
const mock={
  $,run,TextEncoder,esc:s=>String(s??'').replaceAll('<','&lt;').replaceAll('>','&gt;'),
  SourcePlan:{readiness:()=>''},SourceReferences:{chooseOne(_,finish){pick=finish;return true;}},
  refreshRun:async()=>{run.events=[{seq:view.seq}];},
  async api(op,data){
    assert.equal(op,'source-desk');
    assert.equal(data.id,run.id);
    calls.push(data);
    const issue=t=>({ticket:spent=t});
    if(data.verb==='view')return view;
    if(data.verb==='selection')return {choice:spent='chosen',kind:'folder',name:'Local'};
    if(data.verb==='propose'){
      if(data.choice)assert.equal(data.choice,spent);
      purpose=data.purpose;
      return {...issue('proposal'),purpose,depth:'deep',title:'Test',scope:'Committed tree',impact,destination:dest};
    }
    assert(spent);assert.equal(data.ticket,spent);spent=null;
    if(data.verb==='close')return {};
    if(data.verb==='open')return {...issue('opened'),available:1,total:1,bytes:40,entries:[{name:'dev.txt',bytes:40,sha256:'sha'}],omissions:[]};
    if(data.verb==='locate')return {...issue('located'),passage,search:{hits:[],matched:1,scanned:1,eligible:1},omissions:['Clipped'],remaining:11};
    if(data.verb==='apply'){
      if(stale)throw Error('Stale preview');
      view.seq++;
      view.sources=[{...dest,node:'author',title:'<untrusted>',source:'E-a',stage:data.stage,passage,claim:data.claim,
        shared:[],decisions:[],cited:[],reviews:[],omissions:[],required:true,unresolved:data.stage==='conflict'}];
      return {source:'E-a'};
    }
    throw Error('unexpected call');
  }
};
vm.runInNewContext(fs.readFileSync(__dirname+'/web/evidence-desk.js','utf8'),mock);
async function click(id){
  assert($(id),id+' absent');
  await $(id).click();
  assert($('evError').hidden,$('evError').textContent);
}
(async()=>{
  const desk=mock.SourceDesk;
  assert.match(desk.banner({evidenceSummary:{holds:['author']}}),/on hold/);
  desk.bind(run); await click('evOpen');
  assert.match($('evBody').content,/3 \/ 4/);
  await click('evAdd');
  await $('evReview').click();assert.match($('evError').textContent,/Agent/);
  $('evTarget').value='author';$('evLocator').value='/mock/local';$('evKind').value='repo';
  $('evRef').value='dev';$('evExcluded').value='main';$('evDepth').value='deep';
  await click('evReview'); assert.equal(calls.at(-1).verb,'propose');
  assert.equal(calls.at(-1).spec.ref,'dev');assert.equal(calls.at(-1).spec.excluded[0],'main');
  await click('evBack'); assert.equal(calls.at(-1).verb,'close');
  await click('evPick');pick('native');await new Promise(r=>setImmediate(r));
  await click('evReview');assert.equal(calls.at(-1).choice,'chosen');
  await click('evApprove'); assert.equal(calls.at(-1).confirmed,true);
  assert(!$('evApply')); $('evName').value='';$('evName').onchange();$('evTerm').value='counterexample';
  await click('evFind'); assert.equal(calls.at(-1).name,'');
  assert.doesNotMatch($('evResult').content,/<script>/);assert.match($('evResult').content,/Clipped/);
  $('evStage').value='conflict';
  await $('evApply').click();assert.equal(calls.at(-1).verb,'locate');
  $('evReason').value='Prior assumption changed';$('evClaim').value='Check';
  await click('evApply');assert.equal(starts,0);assert.match($('evBody').content,/On hold/);
  await click('edit');$('evPurpose').value='resolve';$('evPurpose').onchange();
  await click('evReview');assert.equal(calls.at(-1).spec,null);
  $('evReason').value='Checked against source';await click('evApply');
  assert.equal(starts,0); assert.equal(calls.filter(c=>c.verb==='open').length,1);
  Object.assign(view.sources[0],{kind:'repo',ref:'dev',excluded:['main']});
  await click('edit');$('evLocator').value='/mock/checkout';$('evPurpose').value='declined';$('evPurpose').onchange();
  await click('evReview');await click('evBack');
  assert.equal($('evKind').value,'repo');assert.equal($('evExcluded').value,'main');
  assert.equal($('evRef').value,'dev');assert.equal($('evLocator').value,'/mock/checkout');
  await click('evReview');stale=true;await $('evApply').click();
  assert.match($('evError').textContent,/Stale preview/);assert(!$('evApply'));assert.equal(starts,0);
  view.lock='Interrupted attempt';await click('evBack');assert(!$('evAdd'));assert.doesNotMatch($('evBody').content,/raised evEdit/);
  assert.match($('evBody').content,/Interrupted attempt/);$('evClose').click();assert(!$('sourcePanel').open);
  console.log('SourceDesk isolated transitions passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
