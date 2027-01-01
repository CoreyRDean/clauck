'use strict';
const assert=require('node:assert/strict');
globalThis.esc=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;');
globalThis.button=()=>'<button></button>';
require('./web/agent-tools.js');
const graph={nodes:[{kind:'agent',config:{prompt:'Private words from prompt',terms:['hidden']}}]};
const html=AgentTools.sheet(graph);
assert.match(html,/id="workWeb" checked/);
assert.match(html,/No terms means no searches/);
assert.doesNotMatch(html,/Private words|hidden<\/textarea>/);
assert.match(html,/<textarea[^>]*><\/textarea>/);
assert.doesNotMatch(AgentTools.sheet(graph,undefined,['</textarea><script>']),/<script>/);

// Advisory only. A prompt or a label cannot authorize web search.
const suggestedSheet=(prompt,saved=null)=>AgentTools.sheet({nodes:[
 {kind:'agent',id:'study',label:'Academic scout',config:{prompt}},
 {kind:'agent',id:'public',label:'Primary scout',config:{prompt:'Find scientific studies.'}}]},undefined,[],saved);
for(const prompt of ['TeamMemo remains private.','Search the web. This remains private.',
    'Search the web. Notes stay private. Local only.','Confidential.','Local only.','Offline.','Keep this private.','Use only the supplied files.',
    'Attached materials only.','Rely on upstream evidence only.','Never use the web.','Do not search.',
    'Do not use any external tools.','Do not use web search.','No internet.','Do not gather studies.']){
 const rendered=suggestedSheet(prompt);
 assert.doesNotMatch(rendered,/value="studies" selected/,prompt);
 assert.match(rendered,/value="primary" selected/);
 assert.match(rendered,/data-limited/);
 assert.match(rendered,/id="workExclude"/);
}
for(const prompt of ['Find current literature.','Search the web. TeamMemo remains private.',
    'Do not send private data. Search the web.', 'Omit private details.']){
 assert.match(suggestedSheet(prompt),/value="studies" selected/);
}
const declared=(prompt,mode)=>AgentTools.sheet({nodes:[
 {kind:'agent',id:'one',label:'Topic',config:{prompt,needs:{choose_searches:mode}}},
 {kind:'agent',id:'two',label:'Writer',config:{prompt:'Draft a paragraph.'}}]});
const proposed=declared('Find studies.','required');
assert.match(proposed,/value="general" selected/);
assert.doesNotMatch(proposed,/id="work(Auto|Reviewed)" checked/);
assert.doesNotMatch(declared('Find studies.','optional'),/value="general" selected/);
assert.doesNotMatch(declared('Use supplied material only. Offline.','required'),/value="general" selected/);
const priorFocus=suggestedSheet('Offline.',{topic:'Maple leaf',limit:3,agents:{study:'challenge'}});
assert.match(priorFocus,/value="challenge" selected/);
assert.doesNotMatch(priorFocus,/value="primary" selected/);
const scopes=AgentTools.sheet({packages:{a:{nodes:[{kind:'agent',id:'helper',config:{}}]}},
  nodes:[{kind:'repeat',id:'left',config:{limit:2,pin:'a'}},{kind:'cycle',id:'right',config:{pin:'a'}}]});
assert.match(scopes,/left \(all passes\)\/helper/);
assert.match(scopes,/right\/helper/);
const fields={};
for(const id of ['workFiles','workWeb','workTerms','workReviewed','workCalls','workKiB','workPublic','workConfirm']){
  fields[id]={id,type:['workFiles','workWeb','workReviewed'].includes(id)?'checkbox':'text',
    checked:['workFiles','workWeb'].includes(id),value:''};
}
globalThis.$=id=>fields[id];
$('workCalls').value='64';
$('workKiB').value='128';
let changes=0;
AgentTools.changed(()=>changes++);
const issue=()=>AgentTools.problem((message,el)=>el.id);
const enter=value=>{$('workTerms').value=value;$('workTerms').oninput();};
const tick=(id,on)=>{$(id).checked=on;$(id).onchange();};
assert.equal(issue(),null);
assert.equal($('workConfirm').hidden,true);
assert.deepEqual(AgentTools.value(),{confirmed:true,policy:{files:true,web:true,calls:64,kib:128},terms:[]});
for(const text of ['host.test','https://host.test','Cat\nCat','/private/path',' spaced ','a'.repeat(257)]){
  enter(text);assert.equal(issue(),'workTerms');
}
enter('Oak tree\nMaple leaf\n');
assert.equal($('workConfirm').hidden,false);
assert.equal(issue(),'workReviewed');
assert.equal(AgentTools.value().confirmed,false);
assert.equal(AgentTools.reviewedCount(),0);
tick('workReviewed',true);
assert.equal(AgentTools.reviewedCount(),2);
assert.equal(issue(),null);
assert.deepEqual(AgentTools.value().terms,['Oak tree','Maple leaf']);
$('workTerms').value='Unreviewed substitution';
assert.equal(AgentTools.value().confirmed,false);
assert.equal(AgentTools.reviewedCount(),0);
enter('/private/unusable');
tick('workReviewed',true);
assert.equal(AgentTools.reviewedCount(),0);
enter('Oak tree');
assert.equal($('workReviewed').checked,false);
tick('workReviewed',true);
tick('workWeb',false);
assert.equal($('workPublic').hidden,true);
assert.deepEqual(AgentTools.value().terms,[]);
assert.equal(AgentTools.value().policy.web,false);
assert.equal(issue(),null);
tick('workWeb',true);
assert.equal(issue(),'workReviewed');
assert.ok(changes>5);
const run={graph,grants:['inference'],status:'paused',workTools:{web:true},events:[]};
assert.match(AgentTools.banner(run),/no searches approved/);
run.events=[['search_web',false,20],['read_file',true,10],['search_web',true,0],
            ['search_web',true,10],['read_file',false,20]].map(([tool,ok,bytes])=>
  ({event:'work-tool',record:{tool,ok,bytes}}));
const stats=AgentTools.banner(run);
assert.match(stats,/Working files · 2 attempted, 1 succeeded, 1 failed/);
assert.match(stats,/Web tool · 3 attempted, 1 succeeded, 2 failed/);
const first={node:'author',attempt:1,event:'started',webEnabled:true};
const second={...first,attempt:2,publicSearchCount:0};
const folder={...second,event:'work-tool',record:{tool:'list_files',ok:true,bytes:10}};
const current={...run,publicTerms:['Secret phrase'],states:{author:{attempts:2}},
  events:[first,{...folder,attempt:1,record:{tool:'read_file',ok:true,bytes:20}},second,folder]};
const overview=AgentTools.attempts(current);
assert.match(overview,/Tool history by step · 2/);
assert.match(overview,/Attempt 1.*approved count unknown.*1 working file read.*Attempt 2.*0 exact searches approved.*1 folder listing/);
assert.doesNotMatch(overview,/Secret phrase/);
const summary=AgentTools.attempt(current,'author');
assert.match(summary,/0 exact searches approved/);
assert.match(summary,/1 folder listing · 0 working file reads · 0 original reads · 0 web searches/);
assert.match(AgentTools.atStart(first),/count unknown/);
assert.match(AgentTools.banner(current),/1 public search approved/);
assert.match(AgentTools.banner(current),/1 working file read/);
assert.doesNotMatch(AgentTools.banner(current)+summary,/Secret phrase/);
// Run defaults still require explicit consent, even with a suggested focus.
// Editing the scope must also invalidate a confirmation made without seed terms.
const role={tagName:'SELECT',dataset:{researchKey:'scout'},value:'studies'};
for(const id of ['workAuto','workTopic','workUseTopic','workFrom','workCopyStatus','workLimit','workResearch',
  'workTermsLabel','workTermsHint','workConsent','workScope','workSelected','workNames','workRoles','workDefaults']){
  fields[id]={id,tagName:'INPUT',type:id==='workAuto'?'checkbox':'text',checked:false,value:'',focus(){}};
}
$('workRoles').querySelectorAll=()=>[role];
$('workFrom').value='0';
$('workLimit').value='4';
const topic='Do shade trees reduce city heat?';
AgentTools.changed(()=>changes++,{graph:{nodes:[{id:'q',kind:'input',out:'text'}]},inputs:{q:topic}});
enter('');
assert.equal(AgentTools.runChoices().mode,'empty');
assert.equal(AgentTools.searchControl('scout'),$('workAuto'));
tick('workAuto',true);
assert.equal(issue(),'workTopic');
assert.equal(AgentTools.searchControl('scout'),$('workTopic'));
$('workUseTopic').onclick();
assert.equal($('workTopic').value,topic);
assert.equal(issue(),'workReviewed');
tick('workReviewed',true);
assert.equal(issue(),null);
assert.deepEqual(AgentTools.value().research,{topic,limit:4,agents:{scout:'studies'},approved:true});
assert.deepEqual(AgentTools.value().terms,[]);
assert.match(AgentTools.atStart({...first,agentSearchLimit:4}),/choose up to 4/);
assert.match($('workScope').textContent,/Up to 4/);
const topicSettings=AgentTools.runChoices();
assert.equal(topicSettings.mode,'topic');
assert(topicSettings.reviewed);
assert(!JSON.stringify(topicSettings).includes(topic));
assert.equal(topicSettings.agents.get('scout'),'Academic studies');
assert.equal(AgentTools.searchControl('scout'),role);
role.value='challenge';
assert.equal(AgentTools.value().confirmed,false);
assert(!AgentTools.runChoices().reviewed);
role.onchange();
assert.equal($('workReviewed').checked,false);
tick('workReviewed',true);
enter('Tree canopy');
assert.equal(issue(),'workReviewed');
tick('workReviewed',true);
$('workLimit').value='7';
$('workLimit').oninput();
assert.equal(issue(),'workReviewed');
tick('workReviewed',true);
assert.equal(AgentTools.value().research.limit,7);
assert.deepEqual(AgentTools.value().terms,['Tree canopy']);
$('workLimit').value='64';
assert.equal(issue(),'workLimit');
assert.equal(AgentTools.searchControl('scout'),$('workLimit'));
$('workTopic').value='Someone@example.org';
assert.equal(issue(),'workTopic');
tick('workAuto',false);
assert.equal(AgentTools.value().research,undefined);
assert.equal(issue(),'workReviewed');
console.log('Agent tools: exact and adaptive searches, opt-out, consent invalidation and activity passed');

// The next search group is scoped to one authored path, never a matching
// label, another consumer of a pin, a previous attempt or a keyword in a review.
require('./web/resource-plan.js');
const sameLabel={id:'scout',kind:'agent',label:'Duplicate',config:{prompt:'Look for leads.'}};
const child={nodes:[sameLabel],edges:[]};
const parents={packages:{pin:child},nodes:['east','west'].map(id=>({id,kind:'repeat',config:{pin:'pin',limit:3}}))};
const state={...run,graph:parents,publicTerms:[],workTools:{web:true,files:true},
  publicResearch:{limit:4,topic:'Hidden public topic',agents:{'west/scout':'studies'}}};
const target='east:2/scout';
const failed={target,author:'Duplicate',denied:true,reviews:[{criterion:'DOIs',feedback:'Missing.',pass:false}]};
const offline=AgentTools.review(state,failed);
const online=AgentTools.review(state,{...failed,target:'west:1/scout'});
assert.match(offline,/outside the approved search group/);
assert.match(offline,/all passes/);
assert.match(offline,/id="fixSearchSetup">/);
assert.match(online,/up to 4 searches per attempt · Academic studies/);
assert.match(online,/id="fixSearchSetup" hidden/);
assert.doesNotMatch(offline+online,/Hidden public topic|Look for leads/);
assert.match(AgentTools.review(state,{...failed,reviews:[{criterion:'Orden',feedback:'Faltan datos.',pass:false}]}),
  /id="fixToolReview"><summary>/);
assert.equal(AgentTools.review(state,{...failed,reviews:[{pass:true}]}),'');
assert.equal(AgentTools.review(state,{...failed,checkDetail:{}}),'');
assert.equal(AgentTools.review({...state,grants:[]},failed),'');
assert.equal(AgentTools.review(state,{...failed,target:'deleted'}),'');
assert.doesNotMatch(AgentTools.review({...state,status:'running'},failed),/fixToolsOpen/);
const exact=AgentTools.review({...state,publicResearch:null,publicTerms:['Hidden phrase']},failed);
assert.match(exact,/1 public search approved · exact terms only/);
assert.match(exact,/id="fixSearchSetup" hidden/);
assert.doesNotMatch(exact,/Hidden phrase/);
const priorMessage=AgentTools.atStart({...first,publicSearchCount:0,folderEnabled:false});
assert.match(priorMessage,/0 exact searches approved · Working folder off/);
assert.doesNotMatch(AgentTools.atStart(first),/Working folder/);
const privateStep=prompt=>AgentTools.review({...state,graph:{nodes:[{...sameLabel,config:{prompt}}],edges:[]}},
  {...failed,target:'scout'});
for(const prompt of ['Private only.','No web search.','Do not search.','No tools.'])
  assert.match(privateStep(prompt),/id="fixSearchSetup" hidden/);
const scoped=tools=>AgentTools.review({...state,reference:{},accessConnected:false,graph:{nodes:[{...sameLabel,
  config:{prompt:'Hidden task',access:{tools,instructions:[{id:'hidden/guide'}]}}}],edges:[]}},
  {...failed,target:'scout'});
assert.match(scoped([]),/No direct reader/);
assert.match(scoped(['read_source']),/exact file ID/);
assert.match(scoped(['search_sources']),/excerpts only/);
assert.match(scoped(['list_sources','read_source']),/Originals selected/);
assert.match(scoped([]),/reconnect Agent resources/);
assert.match(scoped([]),/pinned instruction set/);
assert.doesNotMatch(scoped([]),/fixSearchSetup|fixToolsOpen|hidden\/guide|Hidden task/);
const combined={...sameLabel,config:{...sameLabel.config,access:{instructions:[{id:'private/guide'}],tools:[],runTools:true}}};
const chosen={...state,graph:{nodes:[combined],edges:[]},accessConnected:true};
const mixed=AgentTools.review(chosen,{...failed,target:'scout'});
assert.match(mixed,/Working folder on/);
assert.match(mixed,/outside the approved search group/);
assert.match(mixed,/No direct reader/);
assert.match(mixed,/id="fixSearchSetup">/);
assert.doesNotMatch(mixed,/private\/guide/);
assert.match(AgentTools.sheet(chosen.graph),/With pinned guidance/);
assert.doesNotMatch(AgentTools.sheet(chosen.graph),/private\/guide/);
console.log('Agent review: exact author path, prior grants, explicit tools, private roles and saved instructions passed');
