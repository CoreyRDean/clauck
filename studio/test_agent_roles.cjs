'use strict';
// Static examples only. No provider, catalog, permission checks or private inputs.
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const ctx=vm.createContext({
  esc:s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;'),
  guard:f=>f,
});
for(const name of ['agent-tools','agent-roles','setup-review'])
  vm.runInContext(fs.readFileSync(__dirname+'/web/'+name+'.js','utf8'),ctx,{filename:name});
const {SetupReview:setup,AgentRoles:roles}=ctx;
const no={tools:[],instructions:[]},all=['list_sources','search_sources','read_source'];
const wire=(from,to,port,when='always')=>({from,to,port,when,type:'object'});
const task=(id,prompt,access)=>({id,kind:'agent',label:'Name <'+id+'>',config:{prompt,fields:['answer'],access}});
const g={nodes:[
  task('plan','Propose terms. Do not search the web.',no),
  task('find','Find original studies.'),
  task('draft','Use only supplied excerpts.',no),
  {kind:'review',id:'test',label:'Review & compare',config:{target:'draft',criteria:['<untrusted criterion>','Check fidelity']}}
],edges:[wire('plan','find','terms'),wire('find','draft','passage'),wire('draft','test','draft')]};
const input={plan:{collections:{},calls:g.nodes.map(n=>({node:n.id,turns:n.kind==='review'?2:1}))},
  findings:[{code:'research_setup',node:'find'},{code:'supplied_only',node:'plan'}],
  recipients:{find:all,test:all},passages:{}};
const before=JSON.stringify([g,input]);
const work=setup.assess(g,input);
const view=setup.overview(work,true),run=setup.compact(work,true),proposal=setup.compact(work);
assert.equal(work.gaps,0);
assert.match(view,/3 Agents · 1 Review/);
assert.match(view,/Name &lt;plan&gt;/);
assert.match(view,/Review &amp; compare/);
assert.doesNotMatch(view,/<plan>|untrusted criterion|Propose terms|<script>/);
assert.equal((view.match(/No tools<\/span>/g)||[]).length,2);
assert.match(view,/2 planned model calls/);
assert.match(view,/2 checks/);
assert.equal((view.match(/Prompt set in the Agent/g)||[]).length,3);
assert.equal((view.match(/Run defaults off/g)||[]).length,2);
assert.equal((view.match(/No skills or AGENTS.md selected/g)||[]).length,3);
assert.match(proposal,/Task instructions/);
assert.doesNotMatch(run,/Propose terms|untrusted criterion/);
assert.match(view,/Check this Review separately/);
assert.match(view,/No working files or Exa/);
assert.match(view,/find → passage · object/);
assert.match(view,/no selectable Local references input/);
assert.match(view,/approve a topic/);
assert.equal((view.match(/data-inspect-role/g)||[]).length,4);
assert.equal((proposal.match(/data-inspect-role/g)||[]).length,3);
assert.match(proposal,/Compare tools/);
assert.match(run,/Check permissions in Run/);
assert.doesNotMatch(run,/<button|data-inspect-role/);
assert.equal(before,JSON.stringify([g,input]));
const empty=setup.assess({nodes:[],edges:[]},{plan:{}});
assert.equal(setup.overview(empty,true),'');
assert.equal(setup.compact(empty),'');

const pin={id:'local/Hidden & skill',digest:'a'.repeat(64)};
const p={nodes:[
  task('list','Identify candidates.',{tools:['list_sources'],instructions:[]}),
  task('read','Read the supplied file.',{tools:['read_source'],instructions:[pin]}),
  task('writer','Private brief only.',{...no,runTools:true,instructions:[pin]}),
  task('connected','Summarize evidence.',{...no,mcp:[{server:'Lab & Tools',tools:[{name:'<tool>'}]}]})
],edges:[wire('list','read','ids','only-true'),wire('read','writer','message'),wire('writer','connected','draft')]};
p.nodes[3].config.contract={schema:{properties:{answer:{type:'boolean'}}}};
const child={nodes:[{kind:'repeat',label:'Loop',id:'loop',config:{limit:2,pin:'x'}}],edges:[],packages:{x:p}};
const info={plan:{calls:[{node:'loop:1/read',turns:1},{node:'loop:2/read',turns:1}],collections:{folder:''}},
  recipients:{'loop:1/list':['list_sources'],'loop:1/read':['read_source'],'loop:2/read':['read_source'],other:all},
  passages:{'loop/writer':{routes:[{source:'loop:1/read',port:'message',conditional:true}]}}};
const review=setup.overview(setup.assess(child,info),true);
for(const s of ['Names only','Read by ID','needs an exact ID','local/Hidden &amp; skill','aaaaaaaaaa',
    'No working files or Exa','Check private scope','loop/list → ids · object · only-true',
    'Other step types','2 planned model calls','Inspect parent Cycle','answer · boolean',
    'loop:1/read through message','on a conditional route','Lab &amp; Tools · &lt;tool&gt;'])
  assert(review.includes(s),s);
assert.doesNotMatch(review,/<tool>|aaaaaaaaaaa|No originals input/);
const fixed=setup.compact(setup.assess(child,{...info,plan:{collections:{folder:'fixed'}}}));
assert.match(fixed,/no selectable Local references input/);
const dynamic={...child,nodes:[...child.nodes,{kind:'dynamic',id:'generate',config:{}}]};
assert.doesNotMatch(setup.compact(setup.assess(dynamic,info)),/select in Run via/);
const skipped=structuredClone(child);
skipped.nodes[0].config.limit=0;
assert.equal(setup.compact(setup.assess(skipped,info)),'');
const controls=[0,2,999].map(i=>({dataset:{inspectRole:''+i},isConnected:true}));
const selected=[];
roles.bind({querySelectorAll:()=>controls},work,row=>selected.push(row.key));
controls[1].onclick();
controls[0].isConnected=false;
controls[0].onclick();
assert.equal(controls[2].onclick,undefined);
assert.deepEqual(selected,['draft']);

// The Run sheet projects selected scope. No query, private input or grant lives here.
const form={files:true,count:1,web:{files:true,mode:'empty',agents:new Map(),terms:0,reviewed:false}};
const status=(key,tools=[],patch={})=>roles.choice({...work.definitions.get(key),...patch},tools,form);
assert.equal(status('find').summary,'No searches set');
assert.equal(status('plan').search,false);
assert.equal(status('test',all).search,false);
assert.equal(status('test',all).summary,'Read files · 1 file');
assert.match(status('draft').detail,/No direct access/);
form.web.mode='off';
assert.equal(status('find').summary,'Web off');
Object.assign(form.web,{mode:'topic',terms:1,limit:1});
assert.equal(status('find').summary,'Outside search group');
form.web.agents.set('find','General research');
assert.equal(status('find').summary,'Search needs review');
form.web.reviewed=true;
assert.equal(status('find').summary,'Topic reviewed');
assert.match(status('find').detail,/1 search per attempt/);
const missed=status('find',all,{skipped:true});
assert.equal(missed.summary,'Skipped on this route');
assert(!missed.source&&!missed.search);
assert.match(status('find',['read_source']).summary,/Read by ID/);
assert.match(status('find',['list_sources']).summary,/Names only/);
assert.match(status('find',['search_sources']).summary,/Search passages/);
form.count=0;
assert.match(status('test',all).summary,/No confirmed originals/);
form.files=false;
assert(!status('test',all).source);
form.web.mode='exact';
assert.equal(status('find').summary,'Exact terms reviewed');
assert.equal(status('draft').search,false);
assert.equal(JSON.stringify([g,input]),before);

console.log('Agent and Review configuration, readings, guidance, branches and explicit actions passed.');
