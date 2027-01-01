'use strict';
// Exercise GraphLibrary.show with synthetic snapshots and a small modal stand-in.
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const vm=require('node:vm');
const source=readFileSync(join(__dirname,'web/library.js'),'utf8');
let focus,rows=[];
function control(){
  return {value:'',isConnected:true,focus(){focus=this;},setAttribute(k,v){this[k]=v;},
    querySelector(){return {};}};
}
const search=control(),list=control(),opened=[];
Object.defineProperty(list,'innerHTML',{set(html){
  rows=Array.from(html.matchAll(/role="option"/g),control);
}});
list.querySelectorAll=()=>rows;
const elements={
  content:control(),graphSearch:search,graphRows:list,graphFilters:{querySelectorAll:()=>[]},
  modal:{open:true,classList:{add(){}}},intent:control()
};
const $=id=>elements[id]||null;
function modal(title,html){
  for(const match of html.matchAll(/id="([^"]+)"/g)) elements[match[1]]??=control();
}
const library=['Alpha','Beta','Gamma'].map(name=>({
  name,version:'1.0.0',nodes:[{kind:'input',id:'input',label:'Text',out:'text',x:0,y:0}],edges:[]
}));
const picker=vm.runInNewContext(source+'\nGraphLibrary',{
  $,modal,library,savedPins:[],epoch:0,revision:0,bootstrap(){},snapshot:null,parents:[],locked:false,
  button:id=>'<button id="'+id+'"></button>',icon:()=>'',esc:String,pinned:()=>false,
  guard:fn=>fn,click:(id,fn)=>{$(id).onclick=fn;},proposalLibrary(){},ArchiveReader:{},
  proposal:null,dirty:()=>false,closeModal(){},loadGraph:g=>opened.push(g.name)
});
function selected(i){
  assert.equal(rows.filter(row=>row['aria-selected']==='true').length,1);
  assert.equal(rows.filter(row=>row.tabIndex===0).length,1);
  assert.equal(rows[i]['aria-selected'],'true');
  assert.equal(rows[i].tabIndex,0);
  assert.equal(focus,rows[i]);
}
async function key(key,handled=true,flags={}){
  let prevented=false;
  await (focus===search?search:list).onkeydown({target:focus,key,preventDefault(){prevented=true;},...flags});
  assert.equal(prevented,handled,key);
}
(async()=>{
  await picker.show();
  assert.equal(focus,search);
  assert.equal(rows.length,3);
  for(const k of ['Home','End','Tab','Escape']) await key(k,false);
  await key('ArrowDown');selected(0);
  await key('End');selected(2);
  await key('ArrowDown');selected(2);
  await key('ArrowUp');selected(1);
  await key('Enter',true,{repeat:true});
  await key('Home');selected(0);
  for(const flag of ['isComposing','defaultPrevented','metaKey','ctrlKey','altKey','shiftKey']){
    for(const k of ['Enter','ArrowDown','Escape']) await key(k,false,{[flag]:true});
  }
  assert.deepEqual(opened,[]);
  selected(0);
  await key('Escape');
  assert.equal(focus,search);
  search.value='ＧＡＭＭＡ text';search.oninput();
  assert.equal(rows.length,1);
  await key('ArrowDown');selected(0);
  await key('Escape');
  assert.equal(focus,search);
  assert.equal(search.value,'ＧＡＭＭＡ text');
  search.value='missing';search.oninput();
  assert.equal(rows.length,0);
  assert.equal($('openSelected').disabled,true);
  for(const k of ['Enter','ArrowDown','ArrowUp']) await key(k,false);
  await key('Escape');
  assert.equal(search.value,'');
  assert.equal(rows.length,3);
  assert.equal($('openSelected').disabled,false);
  await key('Escape',false);
  await key('ArrowDown');
  await key('End');
  await key('Enter');
  assert.deepEqual(opened,['Gamma']);
  console.log('Library keyboard checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
