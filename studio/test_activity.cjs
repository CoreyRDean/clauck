// Exercise the renderer with synthetic DOM controls and no browser or server.
'use strict';
const assert=require('node:assert/strict');

class Element {
  constructor(tag){
    this.tag=tag;
    this.children=[];
    this.dataset={};
    this.open=false;
    this.textContent='';
  }
  append(...items){this.children.push(...items);}
  replaceChildren(...items){this.children=items;}
  setAttribute(name,value){this[name]=value;}
  focus(){document.activeElement=this;}
  all(){return [this,...this.children.flatMap(item=>item.all())];}
  find(tag,text){return this.all().find(item=>item.tag===tag&&(!text||item.textContent===text));}
  text(){return this.all().map(item=>item.textContent).join(' ');}
  querySelector(tag){return this.find(tag);}
  contains(item){return this.all().includes(item);}
  get firstElementChild(){return this.children[0];}
}
global.window={};
global.document={createElement:tag=>new Element(tag),activeElement:null};
require('./web/activity.js');

const host=new Element('div');
const calls=[];
const options={open:event=>calls.push(event),refresh:()=>calls.push('refresh')};
const render=data=>window.Activity.render(host,data,options);
const record={
  operation:'start',status:'succeeded',actor:'mcp',timestamp:'2026-04-02T00:01:00.123456Z',
  session_id:'a'.repeat(32),request_id:'b'.repeat(32),run_id:'c'.repeat(32),pin:'d'.repeat(64),
  prompt:'PRIVATE',client:'PRIVATE'
};
render({events:[]});
assert.match(host.text(),/No .*recorded/i);
assert.equal(host.find('details').open,false);
host.find('details').open=true;
host.find('button','Refresh').focus();
document.activeElement.onclick();
assert.deepEqual(calls,['refresh']);
render({events:[],error:'PRIVATE'});
assert.equal(host.find('details').open,true);
assert.equal(document.activeElement,host.find('button','Refresh'));
assert.match(host.text(),/unavailable/i);
assert.doesNotMatch(host.text(),/PRIVATE|No .*recorded/i);

render({events:[record]});
assert.match(host.text(),/MCP/);
assert.match(host.text(),/succeeded/i);
assert.doesNotMatch(host.text(),/PRIVATE|unavailable|run completed/i);
assert.equal(host.find('time').dateTime,record.timestamp);
assert.equal(host.find('button','Open graph'),undefined);
const run=host.find('button','Open run');
run.focus();
run.onclick();
assert.equal(calls[1],record);
render({events:[record]});
assert.equal(document.activeElement,host.find('button','Open run'));

const graph={...record,operation:'graph-read',actor:'cli',status:'started',request_id:'e'.repeat(32)};
delete graph.run_id;
render({events:[graph]});
assert.equal(document.activeElement,host.find('summary'));
assert.match(host.text(),/CLI|Command line/);
assert.match(host.text(),/started/i);
assert.doesNotMatch(host.text(),/running|succeeded/i);
assert.equal(host.find('button','Open graph'),undefined);
const saved={...graph,operation:'save',status:'succeeded'};
for(const change of [{operation:'validate'},{operation:'extract-preview'},{status:'failed'},
  {status:'denied'},{status:'started'},{status:'unconfirmed'}]){
  render({events:[{...saved,...change}]});
  assert.equal(host.find('button','Open graph'),undefined);
}
render({events:[saved]});
host.find('button','Open graph').onclick();
assert.equal(calls[2],saved);
assert.match(host.text(),/CLI · aaaaaa/);
assert.match(host.text(),/Graph dddddddd/);
assert.doesNotMatch(host.text(),/a{32}|d{64}/);
render({events:[{...record,operation:'handoff-open'}]});
assert.match(host.text(),/Open handoff.*MCP · aaaaaa.*Run cccccccc/);

for(const bad of [null,{...record,actor:'PRIVATE'},{...record,status:'PRIVATE'},
  {...record,run_id:'PRIVATE'},{...record,session_id:null},{...record,pin:'PRIVATE'},
  {...record,timestamp:'2026-02-30T00:01:00Z'},{...record,timestamp:'PRIVATE'}]){
  render({events:[bad]});
  assert.match(host.text(),/Incomplete/);
  assert.doesNotMatch(host.text(),/PRIVATE|No .*recorded/i);
  assert.equal(host.find('li'),undefined);
}
render(null);
assert.match(host.text(),/unavailable/i);
render({events:[record],error:'PRIVATE'});
assert.match(host.text(),/out of date/i);
assert.doesNotMatch(host.text(),/PRIVATE/);
render({events:[{...record,status:'unconfirmed',operation:'PRIVATE'}],partial:true});
assert.match(host.text(),/Incomplete/);
assert.match(host.text(),/Outcome unknown/);
assert.doesNotMatch(host.text(),/PRIVATE/);
// Exercise every declared workspace name through the UI. No user workspace is opened.
const operations=JSON.parse(require('node:child_process').execFileSync('/usr/bin/python3',
  ['-B','-c','import json, activity_meta; print(json.dumps(sorted(activity_meta._OPERATIONS)))'],
  {cwd:__dirname,encoding:'utf8'}));
for(const operation of operations){
  const item={...graph,operation,actor:'mcp',status:'succeeded'};
  delete item.pin;
  render({events:[item]});
  assert.notEqual(host.find('strong').textContent,'Other request',operation);
  assert.doesNotMatch(host.text(),/PRIVATE/);
}
for(const [operation,label] of [['transfer-list','List imports'],['transfer-history','List imported files'],
    ['transfer-verify','Check imported files'],['unknown','Other request']]){
  render({events:[{...graph,operation,actor:'mcp',status:'succeeded'}]});
  assert.equal(host.find('strong').textContent,label);
  assert.equal(host.find('button','Open graph'),undefined);
}

const many=Array.from({length:51},(_,i)=>({...record,request_id:i.toString(16).padStart(32,'0')}));
render({events:many});
assert.equal(host.all().filter(e=>e.tag==='li').length,50);
assert.match(host.text(),/50\+/);
render({events:[{...record,status:'failed',operation:'action',command:'pause'},
  {...graph,status:'denied'}],truncated:true});
assert.match(host.text(),/Pause run.*Request failed.*Request denied/);
assert.match(host.text(),/2\+/);

// Two saves of the same graph are two requests, even within one clock second.
const second={...saved,request_id:'f'.repeat(32)};
const pendingSave={...saved,status:'started'};
render({events:[pendingSave,second]});
assert.match(host.text(),/Request started/i);
const buttons=()=>host.all().filter(e=>e.textContent==='Open graph');
assert.equal(buttons().length,1);
buttons()[0].focus();
host.find('ol').scrollTop=71;
render({events:[saved,second]});
assert.equal(host.find('ol').scrollTop,71);
assert.equal(document.activeElement,buttons()[1]);
assert.equal(buttons().length,2);
assert.notEqual(buttons()[0]['aria-label'],buttons()[1]['aria-label']);
assert.match(buttons()[0]['aria-label'],/Open graph dddddddd.*eeeeee/);
assert.match(host.text(),/Request eeeeee.*Request ffffff/);
assert.doesNotMatch(host.text(),/started|created|authorized/i);
const outside=new Element('button');
outside.focus();
render({events:[second]});
assert.equal(document.activeElement,outside);
buttons()[0].focus();
let escaped=false;
host.find('details').onkeydown({key:'Escape',stopPropagation(){escaped=true;}});
assert.ok(escaped);
assert.equal(host.find('details').open,false);
assert.equal(document.activeElement,host.find('summary'));
host.find('details').open=true;

async function navigation(){
  for(const success of [false,true]){
    window.Activity.render(host,{events:[record]},{open:async()=>success});
    const button=host.find('button','Open run');
    button.focus();
    await button.onclick();
    assert.equal(host.find('details').open,!success);
    assert.equal(document.activeElement,success?host.find('summary'):button);
  }
  host.find('details').open=true;
  const pending=host.find('button','Open run').onclick();
  render({events:[]});
  await pending;
  assert.equal(host.find('details').open,true);
  console.log('Activity renderer passed');
}
navigation().catch(error=>{console.error(error);process.exitCode=1;});
