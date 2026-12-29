// Exercise the public inbox with a synthetic approval and no browser or network.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync(process.argv.slice(2).find(arg=>arg!=='--race')||require.resolve('./web/inbox.js'),'utf8');
const ticket={id:'example',node:'step',token:'sample'};
const view={canRevise:true,draft:{},candidate:{},label:'Sample',prompt:'Review this draft',target:'Editor',
  downstream:[],possibleCalls:[],bundles:[],originals:[],checks:[],roadmaps:[],digest:'0123456789abcdef'};
const elements=new Map();
const document={body:{},createElement:()=>({})};
function $(id){
  if(!elements.has(id)) elements.set(id,{
    id,addEventListener(){},hidden:id==='stale',value:'',isConnected:true,
    classList:{add(){},toggle(){}},setAttribute(){},replaceChildren(){},querySelectorAll(){return [];},
    focus(){if(!this.disabled&&!this.hidden) document.activeElement=this;},
    set disabled(value){this.off=value;if(value&&document.activeElement===this) document.activeElement=document.body;},
    get disabled(){return this.off;}
  });
  return elements.get(id);
}
let race=false, stale=false, moved=false, offline=false, success=false, submissions=0;
async function api(op){
  if(op==='decision') return view;
  if(op==='inbox'&&race){
    race=false;
    inbox.init();
    await new Promise(setImmediate);
    return {items:[ticket],warnings:[]};
  }
  if(op==='inbox'&&offline) throw Error('Offline');
  if(op==='inbox') return {items:stale?[]:[ticket],warnings:[]};
  assert.equal(op,'action');
  submissions++;
  if(success){stale=true;return {};}
  if(moved) $('allTickets').focus();
  throw Error('Unavailable');
}
const context={document,$,api,guard:fn=>fn,setTimeout(){},run:null,closeModal(){ $('modal').open=false; },notify(){},RunInspector:{receive(){}},modal(){ $('modal').open=true; },
  esc:String,field:()=>'',button:()=>'',showData:()=>'',documentView:()=>'',
  same:(a,b)=>JSON.stringify(a)===JSON.stringify(b), click:(id,fn)=>$(id).onclick=fn};
const inbox=vm.runInNewContext(source+'\nInbox',context);
async function activate(id){
  $(id).focus();
  await $(id).onclick();
}
const focused=id=>assert.equal(document.activeElement?.id,id);
async function check(){
  await inbox.open(ticket);
  focused('heading');
  for(const id of ['reviewAnswers','decline','revise']){
    await activate(id);
    focused(id==='revise'?'note':'reviewTitle');
    if(id==='revise'){
      $('notes').open=false;
      await assert.rejects(activate('confirmAction'),/Describe the change/);
      assert.ok($('notes').open);
      focused('note');
    }
    await activate('editAnswers');
    focused(id);
  }
  assert.equal(submissions,0);
  await activate('reviewAnswers');
  await assert.rejects(activate('confirmAction'),/Submission not confirmed/);
  focused('editAnswers');
  moved=true;
  await assert.rejects(activate('confirmAction'),/Submission not confirmed/);
  focused('allTickets');
  moved=false;
  offline=true;
  await assert.rejects(activate('confirmAction'),/Submission not confirmed/);
  focused('editAnswers');
  assert.equal($('stale').hidden,true);
  offline=false;
  stale=true;
  race=process.argv.includes('--race');
  await assert.rejects(activate('confirmAction'),/request changed/);
  focused('allTickets');
  assert.equal($('confirmAction').disabled,true);
  await $('confirmAction').onclick();
  assert.equal(submissions,4);
  elements.clear();
  stale=false;
  success=true;
  view.expiresAt=1;
  $('inbox').focus();
  await inbox.open(ticket);
  await activate('renew');
  focused('reviewTitle');
  await activate('editAnswers');
  focused('renew');
  await activate('renew');
  await activate('confirmAction');
  assert.equal(submissions,5);
  assert.equal($('modal').open,false);
  focused('inbox');
  console.log('Decision focus checks passed');
}
check().catch(error=>{console.error(error);process.exitCode=1;});
