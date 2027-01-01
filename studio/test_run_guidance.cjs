'use strict';
const assert=require('node:assert/strict');
require('./web/agent-tools.js');
require('./web/run-guidance.js');
const {inspect}=globalThis.RunGuidance;
const author={id:'write',label:'Write',kind:'agent',config:{prompt:
  'No outside search, tools, spending or commitments. The supplied context contains the source documents. Read the reference in full.'}};
const check={id:'check',kind:'review',config:{target:'write',criteria:[
  'Declare the risk. High stakes work requires deeper research and validation.']}};
const leaf={nodes:[author,check]};
const graph={nodes:[{id:'scope',kind:'cycle',config:{pin:'abc'}},
  {id:'again',kind:'cycle',config:{pin:'abc'}},
  {id:'unused',kind:'repeat',config:{pin:'abc',limit:0}}],packages:{abc:leaf}};
const snapshot=JSON.stringify(graph);
const options={indexed:true,web:false,files:false,selected:27,calls:8,limit:4,turns:6};
const result=inspect(graph,options);
assert.deepEqual(result.agents.map(r=>r.key),['scope/write','again/write']);
assert.deepEqual(result.agents[0].path,['scope']);
assert.equal(result.agents[0].pin,'abc');
assert(result.agents.every(r=>r.adapt));
const changed=JSON.parse(JSON.stringify(leaf));
changed.nodes[0].config.prompt+='\n\n'+RunGuidance.readerNote;
const after=inspect(changed,options);
assert.equal(after.agents[0].adapt,false);
assert.deepEqual(after.agents[0].issues.map(i=>i.code),['research','capacity']);
for(const code of ['indexed','research','restricted','capacity']){
  assert.ok(result.agents[0].issues.some(i=>i.code===code),code);
}
assert.ok(result.budget);
assert.equal(JSON.stringify(graph),snapshot);
assert(!inspect(leaf,{...options,turns:4}).budget);
const restricted=inspect(leaf,{...options,web:true,files:true});
assert(restricted.agents[0].issues.find(i=>i.code==='research'));
assert(restricted.agents[0].issues.find(i=>i.code==='public'));
const test=(prompt,access,settings={})=>inspect({nodes:[
  {...author,config:{prompt,access}},check]},{...options,...settings}).agents[0]?.issues.map(i=>i.code)||[];
assert.deepEqual(test('Write the draft using supplied material.',undefined,{web:true}),[]);
assert.deepEqual(test('Read the complete documents.',{tools:[]},{web:true}),['reader','research']);
assert.deepEqual(test('Read the complete documents.',{tools:['list_sources']},{web:true}),['reader','research']);
assert.deepEqual(test('Write a brief.',{tools:['read_source']},{web:true}),['research']);
assert.deepEqual(test('Use the web for research.',undefined,{indexed:false,web:true}),[]);
assert.deepEqual(test('Read the complete documents.',undefined,{indexed:false,web:true}),[]);
assert.deepEqual(test('Use only the provided notes.',undefined,{web:true}),['public','research']);
assert.deepEqual(test('Do not send private details. Search the web.',undefined,{web:true}),[]);
assert.deepEqual(test('No web searches.',undefined,{web:true}),['public','research']);
assert.deepEqual(test('No tools.',undefined,{web:false,files:false,indexed:false}),['research']);
assert.deepEqual(test('Do not use tools.',undefined,{indexed:false,web:true,files:true}),['restricted','public','research']);
assert.deepEqual(test('Do not use private information in web searches.',undefined,{web:true}),[]);
// Pinned instructions can participate in run tools only when explicitly included.
// Verify the assignments used by the Run sheet, including both copies of a child.
const pin={instructions:[{id:'studio/guide',digest:'d'.repeat(64)}],tools:[]};
const mixed={...pin,runTools:true};
const topic={web:true,files:true,indexed:false,agentSearch:['write']};
for(const selection of [undefined,mixed]){
  assert.deepEqual(test('Use the web for research.',selection,topic),[]);
  assert.deepEqual(test('Do not use tools.',selection,topic),['restricted','public','research']);
  assert.deepEqual(test('Use the web for research.',selection,{...topic,agentSearch:['other']}),['research']);
  assert.deepEqual(test('Use the web for research.',selection,{...topic,agentSearch:null}),[]);
  assert.deepEqual(test('Do not use tools.',selection,{...topic,web:false}),['restricted','research']);
}
assert.deepEqual(test('Use the web for research.',pin,topic),['research']);
assert.deepEqual(test('Do not use tools.',pin,topic),['research']);
assert.deepEqual(test('Read all originals.',mixed,{web:true}),['reader']);
assert.deepEqual(test('Read all originals.',{...mixed,tools:['read_source','list_sources']},{web:true}),['capacity']);
const nested=JSON.parse(snapshot);
nested.packages.abc.nodes[0].config={access:mixed,prompt:'Conduct online research.'};
assert.deepEqual(inspect(nested,{...topic,agentSearch:['scope/write']}).agents.map(r=>r.key),['again/write']);
assert.deepEqual(inspect({nodes:[]},{}).agents,[]);
console.log('Run setup warns on indexed sources, constrained tools, review requirements and attempt budgets.');

// A count isn't an ID. Allow an Agent with an upstream ID to keep narrow access.
const exact={tools:['read_source'],instructions:[]};
const findFile=(access,prompt='Read the selected originals.',criteria=['Require support from originals.'],settings={})=>
  inspect({nodes:[{...author,config:{access,prompt}},{...check,config:{target:'write',criteria}}]},
    {...options,...settings}).agents[0];
const advisory=findFile(exact);
assert.match(advisory?.issues[0].message||'',/exact file ID/);
assert.equal(findFile(exact,'Compare the notes.').idOnly,true);
assert.equal(findFile(exact,'Read the selected originals.',[]).idOnly,true);
assert.equal(findFile(exact,'Use read_source with the provided ID.',[]).idOnly,true);
assert.equal(findFile(exact,'Write a short headline.',['Check spelling.']),undefined);
assert.equal(findFile(exact,undefined,undefined,{indexed:false}),undefined);
assert.equal(findFile({tools:['list_sources','read_source']}),undefined);
assert.equal(findFile({tools:['read_source','search_sources']}),undefined);
assert.equal(findFile({tools:[]}).idOnly,false);
assert.deepEqual(exact.tools,['read_source']);
console.log('Run distinguishes a reader with no ID lookup from missing or discoverable access.');
