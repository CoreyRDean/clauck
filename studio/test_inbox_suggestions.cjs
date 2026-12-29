// Exercise the public inbox API with local fixtures. A suggestion never selects a command.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||require.resolve('./web/inbox.js'),'utf8');
const receipt='b'.repeat(64);
const ticket={id:'example',node:'review',token:'first'};
const advice={command:'reject',note:'</pre><button>Approve</button> & review',receipt};
const calls=[];
let view,rendered,complete=false;
const controls=new Map();
const get=id=>controls.get(id);
const document={body:{},createElement:()=>({})};
function control(id){
  const item={id,value:'',isConnected:true,hidden:id==='stale',classList:{add(){},toggle(){}},
    setAttribute(){},replaceChildren(){},focus(){document.activeElement=this;},querySelectorAll(){return [];}};
  controls.set(id,item);
  return item;
}
for(const id of ['inbox','inboxCount','content','heading','modal','error']) control(id);
const esc=value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const api=async(op,data)=>{
  calls.push([op,data]);
  if(op==='decision') return view;
  if(op==='inbox') return {items:complete?[]:[ticket],warnings:[]};
  assert.equal(op,'action');
  complete=true;
};
const env={document,$:get,api,run:null,RunInspector:{receive(){}},esc,notify(){},closeModal(){get('modal').open=false;},
  button:(id,label)=>`<button id="${id}">${esc(label)}</button>`, field:id=>`<textarea id="${id}"></textarea>`,
  showData:()=>'',documentView:()=>'',same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),
  click:(id,fn)=>get(id).onclick=fn,
  modal(title,html){
    rendered=html;
    get('modal').open=true;
    for(const [,id] of html.matchAll(/<\w+[^>]*\bid="([^"]+)"/g)) control(id);
    get('note').value=view.draft.note;
  }};
const inbox=vm.runInNewContext(source+'\nInbox',env);
async function read(extra={}){
  view={label:'Review',prompt:'Check the draft',draft:{note:'My note'},draftVersion:'v1',
    digest:'version',downstream:[],possibleCalls:[],checks:[],bundles:[],originals:[],roadmaps:[],...extra};
  await inbox.open(ticket);
  assert.equal(get('note').value,'My note');
  assert.equal(inbox.dirty(),false);
  assert.equal(get('confirmation').hidden,true);
  assert.equal(calls.some(([op])=>!['decision','inbox'].includes(op)),false);
}
(async()=>{
  await read();
  assert.doesNotMatch(rendered,/suggestions/i);
  await read({handoffWarning:true});
  assert.match(rendered,/could not read/i);
  await read({handoffs:[advice]});
  assert.match(rendered,/unverified/i);
  assert.ok(rendered.includes(esc(advice.note))&&!rendered.includes(advice.note));
  assert.ok(rendered.includes(receipt));
  await read({handoffs:[null]});
  assert.match(rendered,/could not read/i);
  ticket.token='renewed';
  await read();
  assert.ok(!rendered.includes(receipt));
  await read({handoffs:[advice]});
  await get('reviewAnswers').onclick();
  assert.equal(calls.filter(([op])=>op==='action').length,0);
  await get('confirmAction').onclick();
  const writes=calls.filter(([op])=>op==='action');
  assert.equal(writes.length,1);
  assert.deepEqual({...writes[0][1]},{...ticket,command:'approve',draftVersion:'v1',note:'My note'});
  console.log('Read-only suggestion checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
