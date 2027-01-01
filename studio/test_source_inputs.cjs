'use strict';
// node studio/test_source_inputs.cjs
// Real run-input bindings, in-memory picker data, no browser or service.
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const web=process.argv[2]||__dirname+'/web';
const read=name=>fs.readFileSync(web+'/'+name+'.js','utf8');
const source=read('studio'),start=source.indexOf('function inputFields('),end=source.indexOf('function explain(',start);
assert.ok(start>=0 && end>start);
const elements=new Map(), $=id=>elements.get(id);
function control(id,value=''){
  const listeners={};
  const el={id,value,files:[],disabled:false,hidden:false,isConnected:true,
    focus(){},before(){},setAttribute(name,value){this[name]=value;},replaceChildren(){this.innerHTML='';},
    addEventListener(key,fn){(listeners[key]??=[]).push(fn);},
    async emit(key){
      const event={target:this};
      const result=this['on'+key]?.(event);
      for(const fn of listeners[key]||[]) fn(event);
      await result;
    }
  };
  elements.set(id,el);
  return el;
}
function field(id,label,value){
  control(id,value);
  return '<input id="'+id+'">';
}
function render(markup){
  for(const [,id] of markup.matchAll(/ id="([^"]+)"/g)) if(!$(id)) control(id);
}
const plain=v=>JSON.parse(JSON.stringify(v));
let authorize,allowed=false,editorIssue='',busy=false;
const selection={token:'synthetic',selected:['S1/note.md'],sources:[{label:'Example'}]};
const SourceReferences={mount(container,notify){
  assert.ok(container);
  authorize=()=>{allowed=true;notify();};
  return {
    value:()=>allowed?{...selection,problem:''}:{problem:'Choose local sources.'},
    busy(flag){busy=flag;},
    clear(){allowed=false;notify();}
  };
}};
const ValueEditor={mount(field){field.hidden=true;return {problem:()=>editorIssue,sync(){},destroy(){}};}};
const captures=[];
const digest='a'.repeat(64);
const context=vm.createContext({
  $,field,esc:String,button:id=>'<button id="'+id+'"></button>',
  guard:fn=>fn,click:(id,fn)=>{$(id).onclick=fn;},SourceReferences,ValueEditor,
  TextDecoder,crypto:{subtle:{digest:async()=>new Uint8Array(32).fill(170)}},
  Evidence:{documents:()=>''},
  api:async(op,payload)=>{
    assert.equal(op,'capture');
    captures.push(plain(payload));
    return {digest,bytes:10,value:{request:payload.request,units:[{text:payload.files[0].text}]}};
  }
});
const timers=new Set();
context.setTimeout=fn=>{timers.add(fn);return fn;};
context.clearTimeout=fn=>timers.delete(fn);
vm.runInContext(source.slice(source.indexOf('const exactAttributes='),source.indexOf('const exactFields=')),context);
vm.runInContext(read('sources')+'\n'+source.slice(start,end),context);
const inputs=[{id:'note',label:'Note',out:'text'},{id:'collection',label:'Collection',out:'object'}];
for(const id of ['begin','step','error','modal']) control(id);
$('modal').open=true;
const note='  plain\ntext  ';
render(context.inputFields(inputs,{collection:''},n=>n.id==='note'?note:''));
const mark=context.attachInputs(inputs,()=>{});
async function change(id,value,event='input'){
  $(id).value=value;
  await $(id).emit(event);
}
const mode=value=>change('modeInput1',value,'change');
function check(raw){
  assert.equal(mark.problem(),null);
  assert.deepEqual(plain(mark.raw()),{note,collection:raw});
}
async function settle(){
  for(const fn of [...timers]) if(timers.delete(fn)) await fn();
  await new Promise(resolve=>setImmediate(resolve));
}
function file(text){
  const bytes=new TextEncoder().encode(text);
  return {name:'note.md',size:bytes.length,arrayBuffer:async()=>bytes.buffer};
}
(async()=>{
  const prepared=' { "request" : "keep spaces", "units": [] }\n';
  const question='  Which item?\nKeep this line.  ';
  const request='Summarize the originals.';
  await mode('Prepared JSON');
  await change('value1',prepared);
  check(prepared);
  assert.equal(mark.references(),undefined);
  // Guided edits can be invalid while the textarea still holds valid JSON.
  editorIssue='Complete the unfinished field.';
  assert.match(mark.problem().message,/unfinished field/);
  assert.throws(()=>mark(true),/unfinished field/);
  await mode('Local references');
  await change('request1',question);
  assert.ok(mark.problem());
  authorize();
  check(question);
  assert.deepEqual(plain(mark.references()),{
    token:selection.token,selected:selection.selected,confirmed:true,input:'collection'
  });
  mark(true);
  assert.equal(busy,true);
  mark(false);
  assert.equal(busy,false);
  await mode('Prepared JSON');
  assert.match(mark.problem().message,/unfinished field/);
  editorIssue='';
  check(prepared);
  assert.equal(mark.references(),undefined);
  await mode('Local references');
  assert.ok(mark.problem(),'Changing modes must clear permission');
  await mode('Select documents');
  await change('request1',request);
  $('docs1').files=[file('Tea ☕')];
  await $('docs1').emit('change');
  await settle();
  assert.deepEqual(captures,[{request,files:[{name:'note.md',text:'Tea ☕',sha256:digest}]}]);
  check(JSON.stringify({request,units:[{text:'Tea ☕'}]}));
  assert.equal(mark.references(),undefined);
  await change('request1','New question');
  assert.ok(mark.problem(),'The previous capture no longer matches the request');
  await settle();
  check(JSON.stringify({request:'New question',units:[{text:'Tea ☕'}]}));
  await mode('Check against inventory');
  assert.ok(mark.problem());
  assert.equal(captures.length,2);
  await change('pin1',digest);
  $('inventory1').files=[{...file('{"items":[]}'),name:'inventory.json'}];
  await $('inventory1').emit('change');
  await settle();
  assert.deepEqual(captures[2],{...captures[1],comparison:{text:'{"items":[]}',expected:digest}});
  check(JSON.stringify({request:'New question',units:[{text:'Tea ☕'}]}));
  let release;
  const pending=new Promise(resolve=>{release=resolve;});
  $('docs1').files=[{...file('old'),arrayBuffer:()=>pending}];
  const loading=$('docs1').emit('change');
  await mode('Prepared JSON');
  release(await file('old').arrayBuffer());
  await loading;
  await settle();
  check(prepared);
  assert.equal(captures.length,3);
  assert.equal(mark.references(),undefined);
  console.log('Run input mode checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
