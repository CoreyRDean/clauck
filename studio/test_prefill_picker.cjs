'use strict';
// Small DOM stand-in. The editor owns oninput and receives only committed edits.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
class Element {
  constructor(tag){Object.assign(this,{tag,children:[],attrs:{},value:'',isConnected:true});}
  append(el){this.children.push(el);el.parentElement=this;}
  after(el){this.sibling=el;}
  setAttribute(name,value){this.attrs[name]=value;}
  replaceChildren(){this.children.forEach(el=>el.isConnected=false);this.children=[];}
  focus(){this.focused=true;}
  addEventListener(name,fn){this.listener=fn;}
  dispatchEvent(event){this.oninput(event);this.listener(event);}
  set innerHTML(s){assert.match(s,/^<svg name="(check|input|list)">$/);}
}
const picker=vm.runInNewContext(fs.readFileSync(process.argv[2]||__dirname+'/web/prefill-picker.js','utf8')+
  '\nPrefillPicker',{document:{createElement:tag=>new Element(tag)},Event,icon:k=>'<svg name="'+k+'">'});
const rows=Array.from({length:22},(_,i)=>({path:'/input/'+i,label:'Name '+i,type:'text',origin:'Source',kind:'field'}));
rows[21]={path:'/input/a~1b~0c',origin:'<img>',label:'<b>Final</b>',type:'number',kind:'port'};
function fixture(data){
  const input=new Element('input'), label=new Element('label'), edits=[];
  label.append(input);
  input.value='/custom';
  input.oninput=e=>{assert.equal(e.type,'input');assert(e.bubbles);edits.push(input.value);};
  const box=picker.mount(input,data,{label:'Initial value',kind:'text'});
  assert.equal(label.sibling,box);
  const [summary,filter,status,list,more,actions]=box.children;
  const [apply,clear]=actions.children;
  assert.equal(box.tag,'details');
  assert.equal(summary.tag,'summary');
  assert.match(summary.attrs['aria-label'],/Initial value/);
  assert.equal(status.attrs.role,'status');
  assert(!list.children.length);
  const open=()=>{box.open=true;box.ontoggle();};
  open();
  return {input,box,filter,status,list,apply,clear,more,edits,open};
}
{
  const {input,box,filter,status,list,apply,clear,more,edits,open}=fixture(rows);
  assert.equal(list.children.length,20);
  more.onclick();
  assert(list.children[20].focused && more.hidden);
  const old=list.children[0];
  function search(q){filter.value=q;filter.oninput({stopPropagation(){}});}
  search('unknown');
  assert.match(status.textContent,/No matches/);
  search('FINAL');
  assert.equal(list.children.length,1);
  old.onclick();
  assert(apply.disabled);
  const row=list.children[0];
  assert.equal(row.children[1].children[0].textContent,rows[21].label);
  row.onclick();
  assert.equal(row.attrs['aria-pressed'],'true');
  assert.match(status.textContent,/a~1b~0c.*number.*text.*when this step runs/);
  assert.equal(input.value,'/custom');
  assert.deepEqual(edits,[]);
  assert.equal(apply.textContent,'Replace path');
  apply.onclick();
  apply.onclick();
  assert(box.children[0].focused && !box.open);
  assert.match(box.children[0].textContent,/a~1b~0c/);
  assert.equal(box.children.at(-1).children[1],input.parentElement);
  assert.deepEqual(edits,[rows[21].path]);
  open();
  clear.onclick();
  assert.deepEqual(edits,[rows[21].path,'']);
  open();
  assert(clear.disabled);
  assert.equal(apply.textContent,'Use path');
}
{
  const {input,list,apply,edits,box}=fixture(rows.slice(0,2));
  list.children[0].onclick();
  box.open=false;
  box.ontoggle();
  box.open=true;
  box.ontoggle();
  assert(apply.disabled);
  list.children[0].onclick();
  input.value='/manual';
  input.dispatchEvent(new Event('input',{bubbles:true}));
  apply.onclick();
  assert(apply.disabled);
  list.children[1].onclick();
  input.value='/changed';
  apply.onclick();
  assert.equal(input.value,'/changed');
  list.children[0].onclick();
  box.isConnected=false;
  apply.onclick();
  assert.deepEqual(edits,['/manual']);
}
{
  const {filter,status,clear,edits}=fixture([]);
  assert(filter.hidden);
  assert.match(status.textContent,/No sources/);
  clear.onclick();
  assert.deepEqual(edits,['']);
}
console.log('Prefill picker checks passed');
