'use strict';
// Local metadata only. No catalog, network or provider in this test.
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const ctx=vm.createContext({window:{addEventListener(){}},location:{},sessionStorage:{getItem(){}}});
for(const name of ['setup-review','arrange','studio']){
  const path=__dirname+'/web/'+name+'.js';
  vm.runInContext(fs.readFileSync(path,'utf8').replace(/\ninit\(\);\s*$/,''),ctx,{filename:path});
}
const setup=ctx.SetupReview;
const copy=value=>JSON.parse(JSON.stringify(value));
const agent=(id,tools=['read_source'])=>({id,kind:'agent',label:'User <file> & '+id,out:'object',x:380,y:160,
  config:{prompt:'Read selected material',fields:['reply'],access:{tools,instructions:[]}}});
const input={id:'originals',kind:'input',out:'text',label:'Input',x:60,y:160,config:{}};
const edge=(from,to,port=from,when='always')=>({from,to,port,when,type:'text'});
const graph={nodes:[input,agent('author')],edges:[edge(input.id,'author')],packages:{}};
const inventory={digest:'demo',plan:{collections:{},gates:[]},findings:[],recipients:{author:['read_source']}};
const snapshot=copy(graph);
const view=setup.assess(graph,inventory),[item]=view.rows;
assert.equal(view.gaps,1);
assert.equal(item.canAdd,true);
assert.match(setup.overview(view,true),/Preview file input/);
assert(!setup.overview(view,true).includes('<file>'));
assert(!setup.overview(view,false).includes('Preview file input'));
const change=copy(setup.addSource(graph,item));
assert.deepEqual(graph,snapshot);
assert.equal(change.source.id,'originals_2');
assert.equal(change.port,'originals_2');
assert.deepEqual(change.draft.nodes.slice(0,2),snapshot.nodes);
assert.deepEqual(change.draft.edges.slice(0,1),snapshot.edges);
assert.deepEqual(change.check.config,{op:'sources',arg:''});
assert.equal(change.draft.edges.at(-1).to,'author');
assert.equal(change.draft.edges.at(-1).when,'always');
assert.throws(()=>setup.addSource(copy(graph),item));
const root=agent('author');
root.config.startOnRun=true;
const independent={nodes:[root],edges:[],packages:{}};
const checkStart=setup.assess(independent,inventory);
assert(!setup.overview(checkStart,true).includes('Preview file input'));
assert.throws(()=>setup.addSource(independent,{...checkStart.rows[0],canAdd:true}));
const linked={...inventory,plan:{...inventory.plan,collections:{originals_2:''}}};
assert.equal(setup.assess(change.draft,linked).gaps,0);
const pinned={...inventory,plan:{...inventory.plan,collections:{index:'fixed'}}};
assert(!setup.assess(graph,pinned).rows[0].canAdd);
const choices=copy(graph);
choices.edges[0].when='true';
choices.edges[0].type='boolean';
choices.nodes[0].out='boolean';
assert(!setup.assess(choices,inventory).rows[0].canAdd);
choices.edges[0].port='only-false';
const branch=setup.assess(choices,{...inventory,findings:[{node:'author',code:'branch_port',message:'Check branch',fix:'Compare'}]});
assert.equal(branch.rows[0].wires[0].index,0);
assert.match(setup.overview(branch,true),/setupWire0/);
const nested={nodes:[input,{id:'child',kind:'repeat',label:'Practice',config:{pin:'p',limit:0}}],
  packages:{p:graph},edges:[edge(input.id,'child')]};
assert.equal(setup.assess(nested,inventory).rows.length,0);
nested.nodes[1].config.limit=2;
const [inside]=setup.assess(nested,inventory).rows;
assert.equal(inside.key,'child/author');
assert(!inside.canAdd);
const offline=copy(graph);
offline.nodes[1].config.access.tools=[];
const assigned={...linked,findings:[{node:'author',code:'reader'}],
  passages:{author:{routes:[{source:'reader',port:'excerpt',conditional:true}]}}};
assert.equal(setup.assess(offline,inventory).rows.length,0);
const earlier=setup.assess(offline,assigned);
assert.equal(earlier.gaps,0);
assert.match(setup.compact(earlier),/conditional route/);
assert.equal(setup.assess(offline,{...assigned,passages:{author:{skipped:true}}}).rows.length,0);
assert.equal(setup.assess(offline,{...assigned,findings:assigned.findings.concat({node:'author',code:'supplied_only'})}).rows.length,0);
const registered=copy(offline);
Object.assign(registered.nodes[1].config.access,{instructions:[{id:'studio/study',digest:'1'}],
  mcp:[{server:'local',tools:[{name:'inspect',digest:'2'}]}]});
const work=setup.assess(registered,inventory);
assert.equal(work.versions.length,1);
const matched={instructions:[{id:'studio/study',digest:'1'}],servers:[{name:'local',tools:['inspect']}]};
assert.equal(setup.compare(work,matched).length,0);
assert.equal(setup.compare(work,{instructions:[],servers:[]})[0].issues.length,2);
matched.instructions[0].digest='3';
matched.servers[0].tools=['other'];
const [missing]=setup.compare(work,matched);
assert.match(missing.issues[0],/Version changed/);
assert.match(missing.issues[1],/Tools missing/);
assert.equal(registered.nodes[1].config.access.mcp[0].tools[0].digest,'2');
assert.equal(registered.nodes[1].config.access.instructions[0].digest,'1');
// Only the required result stops a live run. Keep the actual wires editable.
const flag={...input,id:'ask',label:'Change <choice>',out:'boolean'};
const writer=agent('join',[]);
delete writer.config.access;
const conflicting={nodes:[flag,writer,{...input,kind:'check',out:'object',id:'done',label:'Final',config:{op:'result',arg:''}}],
  edges:['true','false'].map(k=>({...edge('ask','join','want'+k,'only-'+k),type:'boolean'}))
    .concat({...edge('join','done','item'),type:'object'}),packages:{}};
const stop={node:'done',conflict:'join',source:'join',flag:'ask',blocked:true,conditional:false};
const checkRoute=r=>setup.assess(conflicting,{...inventory,plan:{...inventory.plan,resultRoutes:[r]}});
const ready=checkRoute(stop);
assert.equal(ready.rows[0].stop,true);
assert.equal(ready.gaps,1);
assert.deepEqual(copy(ready.rows[0].wires.map(w=>w.condition)),['only-true','only-false']);
assert.match(setup.compact(ready),/data-route-stop/);
assert.match(setup.compact(ready),/both true and false/);
assert(!setup.compact(ready).includes('<choice>'));
const inactive=checkRoute({...stop,blocked:false,conditional:true});
assert.equal(inactive.gaps,0);
assert(!setup.compact(inactive).includes('data-route-stop'));
assert.match(setup.compact(inactive),/Check this branch/);
// A suspected order error is advice. The deterministic result routes still govern start.
const timed={nodes:[input,agent('maker',[]),
  {kind:'review',id:'early',label:'First review',config:{criteria:['Secret clause','private'],target:'maker'}},
  {kind:'program',id:'write',label:'Writer <img>',config:{}}],
  edges:[edge(input.id,'maker'),edge('maker','early'),edge('early','write')],packages:{}};
const orderWork=setup.assess(timed,{plan:inventory.plan,coverage:{reviewOrder:[
  {node:'early',kind:'file',criterion:0,later:'write',conditional:true},
  {node:'early',kind:'policy',criterion:1,conditional:true}]}});
const markup=setup.overview(orderWork,true);
assert.match(markup,/Check 1 may need a later result/);
assert.match(markup,/If this route runs, the review runs before/);
assert.match(markup,/Writer &lt;img&gt;/);
assert.match(markup,/Check 2 may need the expected policy/);
assert.match(markup,/Inspect author inputs/);
assert.match(markup,/Inspect later step/);
assert.doesNotMatch(markup,/<img>|Blocks this run|Secret clause/);
assert.equal(orderWork.gaps,0);
assert.match(setup.compact(orderWork,true),/Check evidence order/);
assert.doesNotMatch(setup.compact(orderWork),/Inspect author inputs|Inspect later step/);
console.log('Setup review keeps existing wires, instruction pins, private tasks and conditional paths intact.');
