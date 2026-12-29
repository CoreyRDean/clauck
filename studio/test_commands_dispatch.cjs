'use strict';
// Exercise dispatch with a small dialog stand-in. No browser or Studio session.
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const vm=require('node:vm');
const source=readFileSync(join(__dirname,'web/commands.js'),'utf8');
function element(){
  return {value:'',children:[],isConnected:true,focus(){},scrollIntoView(){},
    append(child){this.children.push(child);},replaceChildren(){this.children=[];},
    setAttribute(key,value){this[key]=value;},removeAttribute(key){delete this[key];}};
}
function palette(entries){
  const controls={modal:{open:false}}, errors=[];
  const $=key=>controls[key];
  const context={$,epoch:0,revision:0,drag:false,document:{body:{},createElement:element},
    guard:fn=>item=>{try{fn(item);}catch(e){errors.push(e.message);}},
    icon:()=>'',tile:()=>'',esc:String,
    modal(){
      controls.modal.open=true;
      for(const id of ['commandQuery','commandResults','commandCount']) controls[id]=element();
    },
    closeModal(){controls.modal.open=false;controls.commandQuery.isConnected=false;}
  };
  const commands=vm.runInNewContext(source+'\nStudioCommands',context);
  commands.open(entries);
  const input=$('commandQuery'),list=$('commandResults');
  function key(flags={}){
    let prevented=false;
    input.onkeydown({key:'Enter',preventDefault(){prevented=true;},...flags});
    return prevented;
  }
  return {key,context,errors,input,list,controls,reopen:()=>commands.open(entries)};
}
const calls=[];
const action={label:'Save',run:()=>calls.push('save')};
{
  const p=palette({actions:[action]});
  for(const flag of ['defaultPrevented','isComposing','metaKey','shiftKey','ctrlKey','altKey']){
    assert.equal(p.key({[flag]:true}),false,flag);
  }
  assert.equal(p.key({repeat:true}),true);
  assert.deepEqual(calls,[]);
  p.key();p.key();
  assert.deepEqual(calls.splice(0),['save']);
}
for(const update of [
  rows=>rows[0].disabled=true,rows=>rows.length=0,rows=>rows[0].label='Delete',
  rows=>rows.push({...action}),rows=>rows[0].detail='Another graph'
]){
  const rows=[{...action}];
  const p=palette(()=>({actions:rows}));
  update(rows);p.key();
  assert.deepEqual(calls,[]);
  assert.equal(p.errors.length,1);
}
{
  const row={...action};
  const p=palette({actions:[row]});
  row.disabled=true;
  p.key();
  assert.deepEqual(calls,[]);
}
{
  let current='before';
  const p=palette(()=>{const captured=current;return {actions:[{...action,run:()=>calls.push(captured)}]};});
  current='now';p.key();
  assert.deepEqual(calls.splice(0),['now']);
}
{
  const p=palette({actions:[action]});
  p.controls.modal.open=false;p.reopen();
  p.key();
  assert.equal(p.controls.modal.open,true);
  assert.deepEqual(calls,[]);
}
{
  const p=palette({actions:[action]});
  const row=p.list.children[0].children[0];
  p.input.value='not found';p.input.oninput();
  p.list.onclick({target:{closest:()=>row}});
  p.key();
  assert.deepEqual(calls,[]);
  p.input.value='save';p.input.oninput();
  p.list.onclick({target:{closest:()=>p.list.children[0].children[0]}});
  assert.deepEqual(calls.splice(0),['save']);
}
{
  const nodes=[{id:'a',label:'Source',kind:'input'}];
  const p=palette({nodes,selectNode:id=>calls.push(id)});
  nodes.length=0;p.key();
  assert.deepEqual(calls,[]);
  nodes.push({id:'b',label:'New',kind:'input'});
  p.reopen();p.controls.commandQuery.onkeydown({key:'Enter',preventDefault(){}});
  assert.deepEqual(calls.splice(0),['b']);
}
{
  const rows=[{...action},{...action,run:()=>calls.push('wrong')}];
  const p=palette({actions:rows});
  rows[0].disabled=true;
  p.key();
  assert.deepEqual(calls,[]);
  assert.equal(p.errors.length,1);
}
{
  const rows=[{...action,id:'first'},{...action,id:'other',run:()=>calls.push('wrong')}];
  const p=palette({actions:rows});
  rows.reverse();p.key();
  assert.deepEqual(calls.splice(0),['save']);
}
{
  const p=palette({actions:[action]});
  const close=p.context.closeModal;
  p.context.closeModal=()=>{p.key();close();};
  p.key();
  assert.deepEqual(calls.splice(0),['save']);
}
for(const key of ['revision','epoch']){
  const p=palette({actions:[action]});
  p.context[key]++;p.key();
  assert.deepEqual(calls,[]);
  assert.equal(p.errors.length,1);
}
console.log('Command dispatch checks passed.');
