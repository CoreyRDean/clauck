// Use controlled decision reads to check dismissal without a browser.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(process.argv[2]||__dirname+'/web/inbox.js','utf8');
const tickets=['one','two'].map(node=>({id:'run',node,token:node,label:node,prompt:'Review',name:'Sample'}));
const view={draft:{},candidate:{},prompt:'Review',downstream:[],possibleCalls:[],bundles:[],originals:[],checks:[],roadmaps:[],digest:'sample'};
async function scenario(mode){
  const controls={},document={createElement:()=>({})};
  const $=id=>controls[id]??={hidden:id==='stale',value:'',isConnected:true,matches:()=>false,
    classList:{add(){},toggle(){},contains:name=>name==='decisions'},
    focus(){document.activeElement=this;},setAttribute(){},replaceChildren(){},addEventListener(){}};
  const titles=[];
  let resolve,reject;
  const pending=new Promise((yes,no)=>{resolve=yes;reject=no;});
  let releaseSave;
  function api(op,body){
    if(op==='defer'&&mode==='saving') return new Promise(done=>releaseSave=done);
    if(op==='inbox') return {items:tickets,warnings:[]};
    assert.equal(op,'decision');
    return body.node==='two'?pending:{...view,label:body.node};
  }
  const inbox=vm.runInNewContext(source+'\nInbox',{document,$,api,confirm:()=>true,run:null,Option:class {},
    RunInspector:{receive(){}},guard:fn=>fn,setTimeout(){},closeModal(){$('modal').open=false;},
    modal(title){titles.push(title);$('modal').open=true;},click:(id,fn)=>$(id).onclick=fn,
    esc:String,showData:()=>'',button:()=>'',field:()=>'',documentView:()=>'',
    same:(a,b)=>JSON.stringify(a)===JSON.stringify(b)});
  $('inbox').focus();
  inbox.init();
  await inbox.open(tickets[0]);
  if(mode==='saving'){
    $('note').value='Draft';
    $('content').oninput({target:{id:'note'}});
  }
  const operation=$('switchRequest').onclick();
  if(mode==='saving'){
    assert.equal(typeof releaseSave,'function');
    await inbox.dismiss();
    assert.equal($('modal').open,true);
    releaseSave({draftVersion:'a'.repeat(64)});
    await new Promise(setImmediate);
  }
  if(mode==='escape') await $('modal').oncancel({preventDefault(){}});
  else if(mode!=='normal') await inbox.dismiss();
  if(mode==='error') reject(Error('late failure'));
  else resolve({...view,label:'two'});
  await operation;
  assert.deepEqual(titles,mode==='normal'?['one','two']:['one'],mode);
  assert.equal($('modal').open,mode==='normal');
  if(mode!=='normal'){
    assert.equal(document.activeElement,$('inbox'));
    await inbox.open(tickets[0]);
    assert.equal($('modal').open,true);
    assert.deepEqual(titles,['one','one']);
  }
}
(async()=>{for(const mode of ['normal','escape','close','error','saving']) await scenario(mode);
  console.log('Switch and dismissal checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
