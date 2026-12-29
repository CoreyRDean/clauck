'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(__dirname+'/web/prefill-inventory.js','utf8');
const {list} = vm.runInNewContext(source+'\nPrefillInventory');
const read = (graph,ports) => JSON.parse(JSON.stringify(list(graph,ports)));
const wire = (from,port=from,type='object',to='gate') => ({from,port,type,to});
const node = (id,kind,config,out='object') => ({id,label:id+' label',kind,config,out});
const object = properties => ({type:'object',properties,required:Object.keys(properties),additionalProperties:false});
const contract = {version:1,schema:object({stats:object({
  'sum~/net':{type:'integer'},'x\ny':{type:'string'},'x\ud800':{type:'boolean'},
  ['a'.repeat(510)]:{type:'integer'}, rows:{type:'array',items:{type:'number'}}
}),ok:{type:'boolean'},memo:{type:'string'},nothing:{type:'null'}})};
const gate = node('questions','human',{form:{mode:'guided',fields:[
  {id:'ready',label:'Ready?',kind:'toggle'}, {id:'pick',kind:'choice'},
  {id:'note',kind:'paragraph'}, {id:'tags',kind:'multiple'}
]}});
const agent = node('generator','agent',{fields:contract.schema.required,contract});
const nodes = [gate,agent,node('a','input',{},'text'),node('plain','agent',{fields:['title']}),
  node('group','script',{op:'collect'}),node('reviewed','review',{target:'generator'}),
  node('schema','check',{op:'schema',arg:JSON.stringify(contract)})];
const edges = [wire('generator','artifact','object','reviewed'),wire('a','name','text','group')];
const graph = {nodes,edges};
Object.defineProperty(graph,'inputs',{get(){throw Error('Do not inspect runtime inputs');}});
Object.defineProperty(agent,'output',{get(){throw Error('Do not inspect runtime outputs');}});
const ports = [wire('questions','form'),wire('a','title','text')];
const rows = read(graph,ports);
assert.deepEqual(rows[1],{path:'/form/ready',type:'boolean',kind:'field',label:'Ready?',origin:'questions label'});
assert.deepEqual(rows.map(x=>x.type),['object','boolean','text','text','array','text']);
assert.deepEqual(rows.at(-1),{path:'/title',type:'text',kind:'port',label:'title',origin:'a label'});
for(const id of ['generator','reviewed','schema']){
  assert.deepEqual(read(graph,[wire(id,'data')]).map(x=>[x.path,x.type]),[
    ['/data','object'],['/data/stats','object'],['/data/stats/sum~0~1net','number'],
    ['/data/stats/rows','array'],['/data/ok','boolean'],['/data/memo','text'],['/data/nothing','null']
  ]);
}
assert.deepEqual(read(graph,[wire('group'),wire('plain')]).map(x=>x.path),
                 ['/group','/group/name','/plain','/plain/title']);
assert.deepEqual(read(null,null),[]);
assert.deepEqual(read(graph,[null,wire('missing'),wire('a','bad/key'),ports[0],ports[0]]),[]);
const drafts = [node('auto','human',{form:{mode:'adaptive',fields:gate.config.form.fields}}),
  node('malformed','check',{op:'schema',arg:'{'}),node('bad','agent',{fields:['title'],contract}),
  node('unknown','input',{}),node('dupes','agent',{fields:['x','x']})];
assert.deepEqual(read({nodes:drafts},drafts.map(n=>wire(n.id))).map(x=>x.path),drafts.map(n=>'/'+n.id));
assert.deepEqual(read(graph,ports),rows);

// Use a reduced budget to exercise truncation without a large fixture.
const tiny = vm.runInNewContext(source.replace('fieldsLeft = 2048','fieldsLeft = 1')+'\nPrefillInventory');
assert.deepEqual(Array.from(tiny.list(graph,ports),x=>x.path),['/form','/form/ready','/title']);
