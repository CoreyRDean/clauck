'use strict';
// Run the local import dialog against synthetic controls and a recording bridge.
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const controls=new Map(), saved=[];
let title,markup,focus,boxes,reads=0,previewCount=0;
function $(id){
  if(!controls.has(id)) controls.set(id,{
    value:'',isConnected:true,focus(){focus=id;},scrollIntoView(){},
    setAttribute(k,v){this[k]=v;},removeAttribute(k){delete this[k];},getAttribute(k){return this[k];},
    closest:()=>({after(){}}),querySelector:()=>({before(){}}),
    querySelectorAll:()=>boxes,reportValidity:()=>boxes.every(b=>b.checked)
  });
  return controls.get(id);
}
function modal(name,html){
  for(const c of controls.values()) c.isConnected=false;
  controls.clear();
  $('modal').open=true;
  title=name;
  markup=html;
  boxes=Array.from(html.matchAll(/type="checkbox"/g),(_,i)=>$('box'+i));
}
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const context=vm.createContext({window:{},$,modal,btoa,esc,closeModal(){ $('modal').open=false; },
  exactText:' autocorrect="off" spellcheck="false"'});
vm.runInContext(fs.readFileSync(__dirname+'/web/legacy.js','utf8'),context);
const plan={sha256:'a'.repeat(64),enabled:false,schedule:null,name:'Card',body:'Use Input1.\r\n',
  description:'<data>',inputs:[{name:'ITEM',default:null,id:'Input1'}],review:[
    {id:'R1',source:'max_budget_usd: 5',status:'unsupported',destination:'Ignored'},
    {id:'R2',source:'<bad>',status:'unresolved',destination:'Check entry'},
    {id:'R3',source:'x'.repeat(401),status:'changed',destination:'New input'}
  ]};
const chosen={name:'<file>.md',size:3,arrayBuffer:async()=>{reads++;return Uint8Array.of(1,2,3).buffer;}};
async function select(file=chosen){
  $('legacyFile').files=[file];
  await $('legacyFile').onchange();
}
const submit=()=>$('legacyDraft').onsubmit({preventDefault(){}});
const start=context.window.openLegacyImport;
(async()=>{
  let result=plan;
  const callbacks={
    async preview(source){previewCount++;assert.equal(source,'AQID');return result;},
    async create(source,choices){
      saved.push({source,choices});
      return {digest:'b'.repeat(64),sourceDigest:saved.length===1?'mismatch':plan.sha256,
              enabled:false,schedule:null};
    }
  };
  start(callbacks);
  for(const size of [0,512001]) await select({...chosen,size});
  assert.equal(reads,0);
  await select({...chosen,size:4});
  assert.equal(previewCount,0);
  result={...plan,enabled:true};
  await select();
  assert.match($('legacyStatus').textContent,/could not verify/);
  assert.equal($('legacyFile').disabled,false);
  result=plan;
  await select();
  assert.match(markup,/Unsupported items \(1\)/);
  assert.match(markup,/Unmapped declarations \(1\)/);
  assert.match(markup,/cost limits/);
  assert.doesNotMatch(markup,/<file>|<data>|<bad>/);
  assert.match(markup,/id="legacySource2"/);
  assert.match(markup,/id="legacyFields"[^>]+autocorrect="off"/);
  boxes[0].checked=true;
  $('legacyNext').onclick();
  assert.equal(focus,'box1');
  await submit();
  assert.equal(saved.length,0);
  boxes.forEach(b=>b.checked=true);
  $('legacyDraft').onchange();
  assert.equal($('legacyNext').disabled,true);
  for(const name of ['constructor','toString','a,a','a,',Array(51).fill('x').join(',')]){
    $('legacyFields').value=name;
    await submit();
    assert.equal(focus,'legacyFields');
    assert.equal(saved.length,0);
  }
  $('legacyFields').value='Title';
  await submit();
  assert.match($('legacyIssue').textContent,/check My graphs/);
  assert.equal($('legacyDraft').inert,false);
  assert.equal($('legacyFields').value,'Title');
  await submit();
  assert.equal(title,'Markdown draft saved');
  assert.equal(saved.length,2);
  assert.equal(saved[1].source,'AQID');
  assert.equal(saved[1].choices.prompt,plan.body);
  assert.equal(saved[1].choices.accepted.join(','),'R1,R2,R3');
  assert.ok(markup.includes('b'.repeat(64))&&markup.includes(plan.sha256));
  $('legacyDone').onclick();
  assert.equal($('modal').open,false);
  let resolve;
  const pending=new Promise(r=>resolve=r);
  start({...callbacks,preview:()=>pending});
  const wait=select();
  await Promise.resolve();
  modal('New dialog','');
  resolve(plan);
  await wait;
  assert.equal(title,'New dialog');
  console.log('Import bounds, review, correction, receipt and stale preview passed.');
})();
