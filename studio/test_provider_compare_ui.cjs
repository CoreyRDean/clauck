// Local fixtures only. Each action must use the original receipt and no model operation.
'use strict';
const assert=require('node:assert/strict');
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.isConnected=true;this.open=false;}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this.children=children;}
  setAttribute(name,value){this[name]=value;}
  contains(child){return this===child||this.children.some(item=>item.contains(child));}
  find(tag){return this.tag===tag?this:this.children.map(item=>item.find(tag)).find(Boolean);}
  review(){return this.className==='holdReview'?this:this.children.map(item=>item.review()).find(Boolean);}
  text(){return [this.textContent,...this.children.map(item=>item.text())].join(' ');}
}
global.window={};
global.document={createElement:tag=>new Element(tag)};
require('./web/provider-hold.js');
const pending={status:'pending',at:1735732800,savedAt:1735732200,ticket:'PRIVATE TICKET',canCompare:true};
const compared={status:'compared',match:true,reason:'ok',checkedAt:1735733000,savedAt:pending.savedAt,
  reserve:45,usedPercent:12,account:'PRIVATE ACCOUNT',balance:'PRIVATE AMOUNT'};
const panel=new Element('div');
let calls,answers,changes=0;
global.api=async(op,body)=>{
  calls.push([op,body]);
  const next=answers.shift();
  if(next instanceof Error) throw next;
  return next;
};
function mount(...list){
  calls=[];
  answers=list;
  return window.ProviderHold.mount(panel,()=>changes++);
}
const compare=()=>panel.find('button').onclick();
function noReview(){
  assert.equal(panel.find('input'),undefined);
  assert.equal(panel.review(),undefined);
  assert.doesNotMatch(panel.text(),/PRIVATE|Review recorded/);
  assert.equal(changes,0);
}
function verified(){
  const disclosure=panel.review();
  const button=disclosure.find('button'),box=disclosure.find('input');
  assert.equal(disclosure.open,false);
  assert.equal(button.disabled,true);
  disclosure.open=true;
  box.checked=true;
  box.onchange();
  return {button,box,disclosure};
}
async function test(){
  for(const patch of [{savedAt:null},{canCompare:false,canAcknowledge:false},{canCompare:null},
    {canCompare:false},{ticket:''},{at:0}]){
    await mount({...pending,...patch});
    assert.equal(panel.find('button'),undefined);
    noReview();
  }
  for(const value of [
    null,new Error('PRIVATE ERROR'),{status:'clear'}, {status:'unavailable',reason:'PRIVATE ERROR'},
    {...compared,match:null},{...compared,match:false},{...compared,savedAt:pending.savedAt-1},
    {...compared,savedAt:undefined},{...compared,checkedAt:pending.at-1},{...compared,reason:'PRIVATE'},
    {...compared,reserve:100},{...compared,usedPercent:'PRIVATE'},
    ...['reserve','allowance','balance_changed','account'].map(reason=>({...compared,reason}))
  ]){
    await mount(pending,value);
    noReview();
    assert.deepEqual(calls,[['provider-hold',{}]]);
    await compare();
    assert.deepEqual(calls,[['provider-hold',{}],['provider-compare',{ticket:pending.ticket}]]);
    noReview();
    if(value?.reason==='reserve') assert.match(panel.text(),/Edit the reserve for future turns/);
    if(value?.reason==='allowance') assert.match(panel.text(),/included usage/);
  }
  await mount({...pending,canAcknowledge:false},compared);
  await compare();noReview();

  const stale=Promise.withResolvers();
  await mount(pending,stale.promise);
  const pendingCompare=compare();
  await compare();
  assert.equal(calls.length,2);
  await mount({...pending,canCompare:false,canAcknowledge:false});
  stale.resolve(compared);
  await pendingCompare;noReview();

  await mount(pending,{...compared,usedPercent:undefined},{...compared,match:false});
  await compare();
  assert.match(panel.text(),/Usage unavailable/);
  const old=verified();
  await compare();
  await old.button.onclick();
  assert.equal(calls.length,3);
  noReview();

  const receipt=Promise.withResolvers();
  await mount(pending,compared,receipt.promise);
  await compare();
  assert.match(panel.text(),/outcome unknown/);
  assert.match(panel.text(),/12% used/);
  assert.match(panel.text(),/Reserve setting 45%/);
  assert.doesNotMatch(panel.text(),/PRIVATE/);
  assert.equal(changes,0);
  const {button,box,disclosure}=verified();
  disclosure.open=false;
  disclosure.ontoggle();
  assert.equal(box.checked,false);
  await button.onclick();
  assert.equal(calls.length,2);
  disclosure.open=true;
  box.checked=true;
  box.onchange();
  const writing=button.onclick();
  await compare();
  await button.onclick();
  assert.deepEqual(calls,[['provider-hold',{}],['provider-compare',{ticket:pending.ticket}],
    ['provider-ack',{ticket:pending.ticket,confirmed:true}]]);
  receipt.resolve({status:'clear'});
  await writing;
  assert.equal(changes,1);
  assert.match(panel.text(),/Review recorded/);
  console.log('PASS: comparison eligibility, unknown and reserve holds, disclosure, stale replies, exact receipt');
}
test().catch(err=>{console.error(err);process.exitCode=1;});
