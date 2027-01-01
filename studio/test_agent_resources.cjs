// Offline control tests. All local catalogs, file bytes and grants are synthetic.
'use strict';
const assert=require('node:assert/strict');
const nodes=new Map(),calls=[];
class Element{
  constructor(id){this.id=id;this.isConnected=true;this.value='';nodes.set(id,this);}
  set innerHTML(html){
    this.html=html;
    for(const tag of html.matchAll(/<\w+\b[^>]*?\bid="([^"]+)"[^>]*>/g)){
      const e=new Element(tag[1]);
      e.checked=/\bchecked\b/.test(tag[0]);
      e.disabled=/\bdisabled\b/.test(tag[0]);
    }
  }
  focus(){}
}
const n={id:'draft',kind:'agent',label:'Brief',config:{prompt:'Draft'}};
const skill={name:'Outline',source:'Studio',id:'studio/Outline',digest:'a'.repeat(64)};
const user={name:'AGENTS.md',source:'User instructions',id:'user/AGENTS.md',digest:'b'.repeat(64)};
const entries=[user,skill];
const body='\r\n</pre><img src=x>\r\n';
let reviewed,reads=0;
new Element('modal');
Object.assign(global,{
  $:id=>nodes.get(id),current:()=>n,revision:0,locked:false,acting:false,confirm:()=>true,
  edit:fn=>{fn();revision++;},esc:s=>String(s).replaceAll('<','&lt;'),
  button:(id,label)=>'<button id="'+id+'">'+label+'</button>',
  modal:(_,html)=>{$('modal').open=true;$('modal').innerHTML=html;},
  closeModal:()=>{$('modal').open=false;},click:(id,fn)=>$(id).onclick=fn,
  refreshRun:async()=>{reads++;},
  api:async(op,data)=>{
    calls.push([op,structuredClone(data)]);
    if(op==='agent-catalog') return {instructions:entries,servers:[{name:'demo',tools:['toolA']}],warnings:[]};
    if(op==='agent-preview') return {...skill,text:body};
    if(op==='agent-add'){
      const row={name:data.name,source:'Studio',id:'studio/'+data.name,digest:'d'.repeat(64)};
      entries.push(row);
      return row;
    }
    if(op==='agent-review') return reviewed;
    if(op==='agent-reconnect') return {id:data.id,connected:true};
    throw Error('Unexpected call '+op);
  }
});
require('./web/agent-resources.js');
const ui=AgentResources;
async function main(){
  assert.match(ui.summary(n),/Run defaults/);
  const none={instructions:[],tools:[]};
  const preview=access=>ui.summary({...n,config:{...n.config,access}});
  assert.match(preview(none),/task comes from Instructions above.*No tools selected.*No skills or AGENTS.md/);
  assert.doesNotMatch(preview(none),/Run defaults|No added instructions/);
  assert.match(preview({...none,tools:['read_source']}),/Read files · No working files or Exa/);
  assert.match(preview({...none,runTools:true,instructions:[skill]}),/if approved in Run.*studio\/Outline/);
  require('./web/agent-needs.js');
  const limits=(calls,remaining,changes=[])=>AgentNeeds.readiness({correctionBudget:{calls,remaining,changes}});
  assert.match(limits(10,-1),/10 planned calls · 1 attempt short/);
  assert.equal(limits(10,0),'');
  assert.match(limits(10,1,[{target:'writer',calls:3}]),/Some corrections may need more attempts.*writer.*3 more calls/);
  assert.equal(calls.length,0);
  await ui.configure(n);
  assert.match($('modal').html,/Task instructions[\s\S]*>Draft<\/pre>[\s\S]*Extra instructions/);
  assert.deepEqual(calls,[['agent-catalog',{}]]);
  assert.match($('agentServers').html,/demo.*toolA/);
  $('agentServerSearch').value='absent';$('agentServerSearch').oninput();
  assert.equal($('agentServers').html,'No matches.');
  await $('agentSkillview0').onclick();
  assert.ok(!$('agentPreview').html.includes('<img'));
  $('agentSkill0').onchange();
  $('agentUserFile0').onchange();
  $('agentAll').onclick();
  $('agent-read_source').onchange({target:{checked:false}});
  assert.equal(n.config.access,undefined);
  $('agentApply').onclick();
  assert.deepEqual(n.config.access,{
    instructions:[{id:skill.id,digest:skill.digest},{id:user.id,digest:user.digest}],
    tools:['list_sources','search_sources']
  });
  // Two snapshots share a logical name. Resolve the exact selected digest
  // without depending on listing order or replacing a different instruction.
  const other={...skill,digest:'f'.repeat(64),source:'Studio snapshot'};
  entries.unshift(other);
  await ui.configure(n);
  assert.equal($('agentApply').disabled,false);
  assert.doesNotMatch($('agentPins').html,/Changed/);
  assert.match($('agentList').html,/id="agentSkill1" checked/);
  assert.doesNotMatch($('agentList').html,/id="agentSkill0" checked/);
  $('agentSkill0').onchange();
  assert.match($('agentList').html,/id="agentSkill0" checked/);
  assert.doesNotMatch($('agentList').html,/id="agentSkill1" checked/);
  assert.equal(n.config.access.instructions[0].digest,skill.digest);
  $('agentApply').onclick();
  assert.deepEqual(n.config.access.instructions,[{id:skill.id,digest:other.digest},{id:user.id,digest:user.digest}]);
  await ui.configure(n);
  $('agentSkill1').onchange();
  $('agentApply').onclick();
  assert.deepEqual(n.config.access.instructions,[{id:skill.id,digest:skill.digest},{id:user.id,digest:user.digest}]);
  entries.shift();
  const child={nodes:[n]};
  const repeat={kind:'repeat',config:{limit:0,pin:'x'}};
  const graph={nodes:[repeat],packages:{x:child}};
  assert.equal(ui.has(graph),false);
  repeat.config.limit=2;
  assert.equal(ui.has(graph),true);
  skill.digest='c'.repeat(64);
  await ui.configure(n);
  assert.equal($('agentApply').disabled,true);
  $('agentUpdate0').onclick();
  $('agentUserFile0').onchange();
  $('agentAll').onclick();$('agentAll').onclick();
  $('agentApply').onclick();
  assert.deepEqual(n.config.access,{instructions:[{id:skill.id,digest:skill.digest}],tools:[]});
  await ui.configure(n);
  assert.equal($('agentRunTools').checked,false);
  $('agentRunTools').checked=true;$('agentRunTools').onchange();
  assert.match($('agentScope').textContent,/Run tools if approved/);
  assert.equal(n.config.access.runTools,undefined);
  $('agentApply').onclick();
  assert.equal(n.config.access.runTools,true);
  assert.deepEqual(n.config.access.tools,[]);
  await ui.configure(n);
  assert.equal($('agentRunTools').checked,true);
  $('agentRemove0').onclick();
  assert.equal($('agentRunTools').checked,false);
  assert.equal($('agentRunChoice').hidden,true);
  assert.equal(n.config.access.runTools,true);
  $('agentName').value='Test';
  $('agentFile').files=[{size:1,arrayBuffer:async()=>Uint8Array.of(255)}];
  await $('agentSaveFile').onclick();
  assert.ok(!calls.some(([k])=>k==='agent-add'));
  $('agentFile').files=[{size:body.length,arrayBuffer:async()=>new TextEncoder().encode(body)}];
  await $('agentSaveFile').onclick();
  assert.deepEqual(calls.find(([k])=>k==='agent-add')[1],{name:'Test',text:body});
  assert.equal(n.config.access.instructions.length,1);
  $('agentDefault').onclick();
  assert.ok(!Object.hasOwn(n.config,'access'));

  reviewed={digest:'digest',ticket:'one',agents:[{node:'child/draft',instructions:[{...skill,text:body}],tools:['read_source']}]};
  modal('Run',ui.sheet());
  const start=ui.bindSheet(graph,'digest',()=>{});
  assert.throws(()=>start.consent());
  await $('agentReview').onclick();
  assert.match($('agentReviewText').html,/child\/draft/);
  assert.ok(!$('agentReviewText').html.includes('<img'));
  assert.throws(()=>start.consent());
  $('agentConsent').checked=true;
  assert.match(start.issue(null,s=>s),/Local references/);
  assert.equal(start.issue({confirmed:true},s=>s),null);
  assert.deepEqual(start.consent(),{ticket:'one',confirmed:true});
  start.reset();
  assert.throws(()=>start.consent());
  closeModal();
  global.run={id:'saved',digest:'digest',accessConnected:false,status:'paused'};
  reviewed.ticket='two';
  assert.match(ui.banner(run),/Reconnect/);
  await ui.reconnect(run);
  assert.deepEqual(calls.at(-1),['agent-review',{id:'saved'}]);
  assert.equal(reads,0);
  await $('agentConfirm').onclick();
  assert.deepEqual(calls.at(-1),['agent-reconnect',{id:'saved',accessConsent:{ticket:'two',confirmed:true}}]);
  assert.equal(reads,1);
  run.accessConnected=true;
  assert.equal(ui.banner(run),'');
  console.log('Agent configuration, pin changes, file import, start review and explicit reconnect passed.');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
