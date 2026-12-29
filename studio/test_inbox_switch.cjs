// A dirty switch must preserve the form when the request disappears mid-save.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const code=fs.readFileSync(require.resolve('./web/inbox.js'),'utf8');
const first={id:'sample',node:'when',token:'A',label:'Choose a day'};
const second={id:'sample',node:'where',token:'B',label:'Choose a room'};
let waiting=[first,second],answer='',title='',rejectWrite,version='a'.repeat(64);
const writes=[],prompts=[],responses=[];
const document={body:{},createElement:()=>({})};
const controls=new Map();
function $(id){
  if(!controls.has(id)) controls.set(id,{
    id,value:'',hidden:id==='stale',matches:()=>false,addEventListener(){},
    classList:{add(){},toggle(){}},setAttribute(){},replaceChildren(){},
    querySelectorAll(){return [];},focus(){document.activeElement=this;}
  });
  return controls.get(id);
}
async function api(op,data){
  if(op==='inbox') return {items:waiting,warnings:[]};
  if(op==='defer'){
    writes.push(data);
    return new Promise((resolve,reject)=>{rejectWrite=reject;});
  }
  assert.equal(op,'decision');
  const ticket=waiting.find(t=>t.token===data.token);
  if(!ticket) throw Error('Request changed');
  return {...ticket,draft:{values:{reply:ticket===first?'Monday':'Blue room'}},draftVersion:version,
    isForm:true,digest:ticket.node,prompt:'Your answer',candidate:{form:{fields:[{label:'Reply'}]}},
    checks:[],bundles:[],roadmaps:[],downstream:[],possibleCalls:[],originals:[]};
}
const inbox=vm.runInNewContext(code+'\nInbox',{
  document,$,api,guard:fn=>fn,Option:class{},setTimeout(){},RunInspector:{receive(){}},
  confirm:text=>{prompts.push(text);return responses.shift();},
  modal(label){title=label;controls.clear();$('modal').open=true;},
  Forms:{render:()=>'',bindAnswers:(_,values)=>{answer=values.reply;},raw:()=>({reply:answer})},
  same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),click:(id,fn)=>$(id).onclick=fn,
  esc:String,field:()=>'',button:()=>'',showData:()=>'',documentView:()=>''
});
(async()=>{
  await inbox.open(first);
  assert.equal(answer,'Monday');
  answer='Thursday';
  $('content').oninput({target:{closest:()=>true}});
  responses.push(false,false);
  await $('switchRequest').onclick();
  assert.equal(writes.length,0);
  assert.equal(inbox.dirty(),true);
  responses.push(true);
  const conflicting=$('switchRequest').onclick();
  version='b'.repeat(64);
  rejectWrite(Error('Another window saved a draft'));
  await assert.rejects(conflicting,/Another window/);
  assert.equal(answer,'Thursday');
  assert.equal(inbox.dirty(),true);
  assert.equal($('stale').hidden,true);
  assert.equal($('saveDraft').disabled,false);
  responses.push(true);
  const switching=$('switchRequest').onclick();
  assert.equal(writes[1].draftVersion,'a'.repeat(64));
  assert.equal(writes[0].draft.values.reply,'Thursday');
  assert.equal(writes[0].token,'A');
  waiting=[second];
  inbox.init(); // Run the normal background poll once, with a stub timer.
  await new Promise(setImmediate);
  rejectWrite(Error('Request changed'));
  await assert.rejects(switching,/Request changed/);
  assert.equal(title,first.label);
  assert.equal(answer,'Thursday');
  assert.equal(inbox.dirty(),true);
  assert.equal($('stale').hidden,false);
  assert.equal($('saveDraft').disabled,true);
  assert.equal($('later').disabled,true);
  responses.push(false);
  await $('switchRequest').onclick();
  assert.match(prompts.at(-1),/request changed/i);
  assert.equal(answer,'Thursday');
  responses.push(true);
  await $('switchRequest').onclick();
  assert.equal(writes.length,2);
  assert.equal(title,second.label);
  assert.equal(answer,'Blue room');
  assert.equal(inbox.dirty(),false);
  console.log('Stale switch passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
