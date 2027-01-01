'use strict';
// In-memory sheet, selected versions and service doubles. No files, provider or network.
const assert=require('node:assert/strict');
const nodes=new Map(),calls=[];
class Element{
  constructor(id){this.children=[];this.id=id;this.isConnected=true;}
  set id(v){this.key=v;if(v)nodes.set(v,this);}
  get id(){return this.key;}
  append(el){this.children.push(el);}
  replaceChildren(){
    for(const el of this.children){
      el.isConnected=false;
      if(nodes.get(el.id)===el)nodes.delete(el.id);
      el.replaceChildren();
    }
    this.children=[];
  }
  set innerHTML(html){
    this.replaceChildren();this.html=html;
    for(const match of html.matchAll(/<\w+\b[^>]*?\bid="([^"]+)"[^>]*>/g)){
      const el=new Element(match[1]);
      el.checked=/\bchecked\b/.test(match[0]);
      this.append(el);
    }
  }
  set textContent(v){this.replaceChildren();this.html=v;}
  get textContent(){return this.html;}
  querySelector(tag){
    this.parts??=new Map();
    if(!this.parts.has(tag))this.parts.set(tag,new Element());
    return this.parts.get(tag);
  }
  querySelectorAll(){return [];}
  focus(){document.activeElement=this;}
  scrollIntoView(){}
  showModal(){this.open=true;}
  close(){this.open=false;}
}
const old={id:'studio/brief',digest:'a'.repeat(64)};
const replacement={id:old.id,digest:'b'.repeat(64)};
const access={tools:['search_sources'],instructions:[old]};
const child={nodes:[{id:'decide',label:'Decide',kind:'agent',config:{prompt:'Use excerpts.',access}}],edges:[]};
const graph={version:'1.0.0',nodes:[
  {id:'loop',kind:'repeat',config:{limit:2,pin:'A'}},
  {id:'inactive',kind:'repeat',config:{limit:0,pin:'A'}}],packages:{A:child}};
const refs={token:'selected',input:'docs',confirmed:true,selected:['S1/file.md']};
const question='  Evaluate both options.\n☂  ';
const state={definition:graph,digest:'before',plan:{turns:2},limit:7,turns:2,refs,question,policy:null};
const active=()=>true;
let review,guide;
const refresh=()=>guide?.update();
Object.assign(global,{
  $:id=>nodes.get(id),document:{createElement:()=>new Element()},click:(id,f)=>$(id).onclick=f,
  esc:s=>String(s).replaceAll('<','&lt;'),button:(id,text)=>'<button id="'+id+'">'+text+'</button>',
  api:async(op,data)=>{
    calls.push(op);
    if(op==='agent-review')throw Error('Pinned guidance changed.');
    if(op==='agent-catalog')return {instructions:[{...replacement,name:'brief'}]};
    if(op==='agent-preview'){
      assert.deepEqual(data,replacement);
      return {...replacement,text:'Check the selected brief.'};
    }
    assert.equal(op,'resource-plan');
    assert.equal(data.mode,'run');
    assert.deepEqual(data.selection,{references:refs,question,receipt:false});
    assert.deepEqual(data.changes,[{path:['loop'],node:'decide',instructions:[replacement]}]);
    const next=structuredClone(graph);
    const after=next.packages.A.nodes[0].config.access;
    after.instructions=[replacement];
    if(data.confirm!==null)assert.equal(data.confirm,'checked');
    return {comparison:'checked',applied:!!data.confirm,digest:'after',graph:next,
      plan:{turns:2,collections:{docs:''}},previousTurns:2,previousRecipients:{},recipients:{},
      changes:[{node:'loop/decide',label:'Decide',before:access,after,forks:[]}]};
  }
});
for(const id of ['modal','agentReview','agentReviewText','resourcePlan','runGuidance','runAdviceJump'])new Element(id);
$('modal').open=true;
require('./web/agent-resources.js');
require('./web/resource-plan.js');
require('./web/agent-tools.js');
require('./web/run-guidance.js');
guide=RunGuidance.mount({active,get:()=>state,refresh,revise:change=>{
  Object.assign(state,change);
  review.change(change.definition,change.digest);
}});
review=AgentResources.bindSheet(graph,'before',refresh,true,()=>guide.reviewResources());
async function builderPreview(){
  require('./web/builder-resources.js');
  const el=new Element('resBuilder');
  const log={scrollTop:37,scrollHeight:900,querySelector:id=>id==='#taskCompare'?{}:null};
  el.closest=()=>log;
  const g=structuredClone(graph);
  g.edges=[];
  const a=g.packages.A.nodes[0].config.access;
  a.tools=['read_source'];
  a.mcp=[{server:'books',registration:'1'.repeat(64),
    tools:[{name:'lookup',digest:'2'.repeat(64)},{name:'order',digest:'3'.repeat(64)}]}];
  const before=structuredClone(g);
  const events=[];
  const response={instructions:[{...replacement,name:'brief'},{id:'codex/topic',name:'topic',digest:'c'.repeat(64)},
    {id:'agents/topic',name:'topic',digest:'d'.repeat(64)}],
    servers:[{name:'books',tools:['lookup']}],warnings:['Skipped <untrusted>']};
  const apiOriginal=api,previousReview=global.SetupReview;
  const coverage={calls:3};
  let assessed;
  global.SetupReview={
    assess:(g,inventory)=>{assessed=inventory.coverage;},
    compact:()=>''
  };
  let visible=true, pending;
  global.api=async(op,data)=>{
    events.push(op);
    if(op==='resource-inventory')return {coverage,plan:{calls:[],turns:1,expanded:1},digest:'by-id',recipients:{},passages:{},
      findings:[{node:'loop/decide',code:'source_ids',message:'IDs needed.',fix:'Check inputs.'}]};
    if(op==='agent-catalog'){
      assert.deepEqual(data,{});
      if(pending)await pending;
      return response;
    }
    if(op==='resource-plan'){
      assert.deepEqual(data.changes,[{path:['loop'],node:'decide',tools:['list_sources','read_source']}]);
      assert.equal(data.mode,'proposal');
      assert.equal(data.confirm,null);
      throw Error('No confirmation in this test.');
    }
    throw Error('Unexpected '+op);
  };
  BuilderResources.remember({graph:g,resourceSuggestions:[{node:'loop/decide',kind:'skill',name:'topic',reason:'Study',data:'Public'},
    {node:'loop/decide',kind:'tool',name:'search_sources',reason:'Other',data:'Excerpts'}]});
  await BuilderResources.mount(el,g,g,()=>visible,()=>assert.fail('Applied during inspection'));
  global.SetupReview=previousReview;
  assert.deepEqual(assessed,coverage,'Builder must show the same check and correction counts as Run');
  assert.equal(log.scrollTop,37,'Late resource checks must preserve the instruction comparison');
  assert.deepEqual(events,['resource-inventory']);
  assert.ok($('builderReaders'));
  $('builderReaders').focus();
  $('builderReaders').onclick();
  assert.ok($('resStep0list_sources').checked&&$('resStep0read_source').checked);
  assert.ok(!$('resStep0search_sources').checked);
  await new Promise(done=>setImmediate(()=>setTimeout(done,0)));
  assert.match($('resStatus').textContent,/No confirmation in this test/);
  $('resCancel').onclick();
  assert.equal(document.activeElement,$('builderReaders'));
  assert.deepEqual(g,before);
  await $('builderCatalog').onclick();
  const report=$('builderAvailability');
  assert.match(report.html,/Version changed/);
  assert.match(report.html,/2 local matches/);
  assert.match(report.html,/Tools not listed · order/);
  assert.doesNotMatch(report.html,/object Object|lookup/);
  assert.match(report.html,/not listed/);
  assert.doesNotMatch(report.html,/<untrusted>|inactive|codex\/topic/);
  assert.match(report.html,/&lt;untrusted/);
  $('builderPin0').onclick();
  assert.match($('resTargets').html,/<details open><summary>Skills/);
  assert.ok(!$('resStep0search_sources').checked);
  $('resCancel').onclick();
  response.instructions=[old];
  await $('builderCatalog').onclick();
  assert.match(report.html,/Version matches/);
  assert.match(report.html,/No local match/);
  const snapshot=report.html;
  let release;
  pending=new Promise(r=>release=r);
  const checking=$('builderCatalog').onclick();
  const loading=report.html;
  visible=false;
  response.instructions=[];
  release();
  await checking;
  assert.equal(report.html,loading);
  assert.ok(snapshot.length);
  assert.deepEqual(g,before);
  assert.deepEqual(events,['resource-inventory','resource-plan','agent-catalog','agent-catalog','agent-catalog']);
  global.api=apiOriginal;
}

async function main(){
  refresh();
  await $('agentReview').onclick();
  assert.match($('agentReviewText').html,/inputs stay here/);
  $('agentRepairGuidance').onclick();
  assert.ok($('resourcePlan').open);
  assert.match($('resTargets').html,/<details open><summary>Skills/);
  assert.match($('resTargets').html,/loop\/decide/);
  assert.doesNotMatch($('resTargets').html,/inactive/);
  assert.ok($('resStep0search_sources').checked);
  assert.ok(!$('resStep0read_source').checked);
  assert.ok($('resApply').disabled);
  $('resCancel').onclick();
  assert.deepEqual(calls,['agent-review']);
  assert.equal(state.definition,graph);
  $('agentRepairGuidance').onclick();
  await $('resStep0Lookup').onclick();
  assert.match($('resStep0Pins').html,/Changed/);
  assert.equal($('resStep0Catalog').querySelector('input').value,old.id);
  await $('resStep0See0').onclick();
  assert.ok($('resApply').disabled);
  $('resStep0Pin').onclick();
  await new Promise(resolve=>setTimeout(resolve,5));
  assert.equal($('resApply').disabled,false);
  await $('resApply').onclick();
  assert.ok(!$('resourcePlan').open);
  assert.equal(state.digest,'after');
  assert.equal(state.refs,refs);
  assert.equal(state.question,question);
  assert.equal(state.limit,7);
  assert.deepEqual(state.definition.packages.A.nodes[0].config.access,{tools:['search_sources'],instructions:[replacement]});
  assert.deepEqual(access.instructions,[old]);
  assert.throws(()=>review.consent());
  $('resReviewAgain').onclick();
  assert.ok($('resourcePlan').open);
  assert.ok($('resApply').disabled);
  assert.ok(!$('resStep0read_source').checked);
  $('resStep0Remove0').onclick();
  assert.equal($('resStep0PinCount').textContent,0);
  $('resCancel').onclick();
  assert.deepEqual(state.definition.packages.A.nodes[0].config.access.instructions,[replacement]);
  await $('resetRunPrompts').onclick();
  assert.equal(state.definition,graph);
  assert.deepEqual(calls,['agent-review','agent-catalog','agent-preview','resource-plan','resource-plan']);
  // Read files needs IDs. Propose only name lookup. Cancel leaves the narrow selection intact.
  const byId=structuredClone(graph);
  const step=byId.packages.A.nodes[0];
  step.config.prompt='Read the selected originals.';
  step.config.access.tools=['read_source'];
  Object.assign(state,{definition:byId,digest:'by-id'});
  refresh();
  assert.match($('runGuidance').html,/Review file lookup/);
  $('fixReader0').focus();
  $('fixReader0').onclick();
  assert.equal($('resStep0list_sources').checked,true);
  assert.equal($('resStep0read_source').checked,true);
  assert.equal($('resStep0search_sources').checked,false);
  $('resCancel').onclick();
  assert.equal(document.activeElement,$('fixReader0'));
  assert.deepEqual(step.config.access.tools,['read_source']);
  assert.equal(state.refs,refs);
  assert.equal(state.question,question);
  await builderPreview();
  console.log('Stale guidance recovered, rechecked and undone in the same setup. No automatic catalog read.');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
