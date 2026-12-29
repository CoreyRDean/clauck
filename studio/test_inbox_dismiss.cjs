'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const code=fs.readFileSync(process.argv[2]||__dirname+'/web/inbox.js','utf8');
const settle=()=>new Promise(setImmediate);
async function test(list){
  const tickets=['a','b'].map(node=>({id:'run',token:'v1',node,label:node,name:'Review',prompt:'Check',mode:'approval'}));
  const elements=new Map(),timers=[],opened=[];
  const document={hidden:false,createElement:()=>({})};
  function $(id){
    if(!elements.has(id))elements.set(id,{id,hidden:id==='stale',value:'',addEventListener(){},matches:()=>false,
      classList:{add(){},toggle(){},contains:c=>c==='decisions'},setAttribute(){},replaceChildren(){},
      focus(){document.activeElement=this;},querySelectorAll:()=>[]});
    return elements.get(id);
  }
  let offline=false;
  const ctx={$,document,run:{id:'run'},acting:false,drag:false,guard:f=>f,Option:class{},icon:()=>'',esc:String,
    button:()=>'',field:()=>'',showData:()=>'',documentView:()=>'',RunInspector:{receive(){}},
    modal(){$('modal').open=true;},closeModal(){$('modal').open=false;},click:(id,f)=>$(id).onclick=f,
    same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),setTimeout:f=>timers.push(f),
    api:async(op,t)=>{
      if(op==='inbox'){
        if(offline) throw Error('Offline');
        return {items:tickets,warnings:[]};
      }
      assert.equal(op,'decision');
      opened.push(t.node);
      return {...t,label:t.node,prompt:'Check',draft:{},candidate:{},downstream:[],possibleCalls:[],
        bundles:[],originals:[],checks:[],roadmaps:[],digest:'abc'};
    }};
  const inbox=vm.runInNewContext(code+'\nInbox',ctx);
  inbox.init();
  await settle();
  inbox.follow('run');
  await settle();
  assert.deepEqual(opened,['a']);
  if(list){
    await inbox.show();
    assert.equal(document.activeElement,$('ticket0'));
  }
  await inbox.dismiss();
  assert.equal($('modal').open,false);
  offline=true;
  await timers.shift()();
  assert.equal($('inboxCount').textContent,'?');
  offline=false;
  await timers.shift()();
  assert.equal($('inboxCount').textContent,'2');
  assert.deepEqual(opened,['a'],list?'List reopened':'Sibling reopened');
  assert.equal($('modal').open,false);
  await inbox.show();
  await $('ticket1').onclick();
  assert.deepEqual(opened,['a','b']);
  tickets.splice(0,1);
  await timers.shift()();
  assert.equal($('switchRequest').disabled,true);
  tickets.push({...tickets[0],node:'d'});
  await timers.shift()();
  assert.equal($('otherRequest').selectedIndex,-1);
  assert.equal($('switchRequest').disabled,true);
  $('otherRequest').selectedIndex=0;
  $('otherRequest').onchange();
  assert.equal($('switchRequest').disabled,false);
  await inbox.dismiss();
  tickets.push({...tickets[0],node:'c'});
  inbox.follow('run');
  await settle();
  assert.equal($('modal').open,true);
}
(async()=>{for(const list of (process.argv.includes("--list-first")?[true,false]:[false,true]))await test(list);console.log('Inbox dismissal passed');})();
