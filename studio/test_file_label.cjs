// Exercise file imports with synthetic bytes. Never open a chooser or start a run.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const web=process.argv[2]||__dirname+'/web';
const read=(name,root=web)=>fs.readFileSync(root+'/'+name+'.js','utf8');
const source=read('studio');
class Control extends EventTarget {
  constructor(){super();this.children=[];this.dataset={};this.value='';this.files=[];this.isConnected=true;}
  setAttribute(k,v){this[k]=v;}
  append(...els){this.children.push(...els);}
  replaceChildren(...els){this.children=els;}
  after(panel){this.panel=panel;}
  before(){}
  closest(){return null;}
  querySelector(){return null;}
  focus(){}
  click(){this.clicked=true;}
  dispatchEvent(e){super.dispatchEvent(e);this['on'+e.type]?.();}
  find(action){
    if(this.dataset.veAction===action) return this;
    for(const child of this.children){const el=child.find(action);if(el) return el;}
  }
}
const dom=new Map(),$=id=>dom.get(id);
const make=id=>{const el=new Control();dom.set(id,el);return el;};
const confirmations=[];
const ctx=vm.createContext({$,TextDecoder,Event,exactText:"",document:{createElement:()=>new Control()},
  field:id=>'<textarea id="'+id+'"></textarea>',esc:String,button:id=>'<button id="'+id+'"></button>',
  confirm:message=>{assert.equal(message,'Replace the current value with this file?');assert(confirmations.length);return confirmations.shift();}});
vm.runInContext(read('values')+'\n'+read('sources',process.argv[3]||web)+'\n'+
  source.slice(source.indexOf('function inputFields('),source.indexOf('function explain(')),ctx);
const entries=[{id:'place',label:'Place',out:'text'},{id:'docs',label:'Documents',out:'object'}];
const html=ctx.inputFields(entries,{docs:'pin'},()=>null);
assert.match(html,/<input id="file0" type="file" hidden/);
assert.match(html,/id="fileName0" role="status"/);
for(const [,id] of html.matchAll(/ id="([^"]+)"/g)) make(id);
make('modal').open=true;make('error');
const place=$('value0'),picker=$('file0'),label=$('fileName0'),button=$('loadFile0');
Object.defineProperty(place,'value',{set(text){this.display=text.replace(/\r\n?/g,'\n');},get(){return this.display;}});
place.value='Prior\r\nplace';
vm.runInContext("recordedText.set($('value0'),{text:'Prior\\r\\nplace',display:$('value0').value})",ctx);
$('modeInput1').value='Prepared JSON';
const mark=ctx.attachInputs(entries,()=>{});
function file(name,text){
  const bytes=new TextEncoder().encode(text);
  return {name,size:bytes.length,arrayBuffer:async()=>bytes.buffer};
}
function choose(data,i=0){
  const el=$('file'+i);el.files=data?[data]:[];el.value=data?'synthetic-picker-value':'';
  return el.onchange();
}
function delayed(i=0){
  let release;
  const bytes=new Promise(done=>{release=done;});
  const wait=choose({name:'late.txt',size:2,arrayBuffer:()=>bytes},i);
  return async()=>{release(await file('','{}').arrayBuffer());await wait;};
}
(async()=>{
  const original=file('C:\\hidden\\Café & <b>\\Grove\u202e.txt','Grove Library\r\n');
  button.onclick();assert(picker.clicked);
  confirmations.push(false);await choose(original);
  assert.equal(mark.raw().place,'Prior\r\nplace');assert(!label.textContent.includes('Grove'));
  confirmations.push(true);await choose(original);
  assert.equal(place.value,'Grove Library\n');assert.equal(mark.raw().place,'Grove Library\r\n');
  assert.equal(label.textContent,'Loaded from Grove.txt');assert.equal(picker.value,'');
  await choose(null);await choose(original);
  assert.equal(label.textContent,'Loaded from Grove.txt');assert.equal(picker.value,'');
  confirmations.push(false);await choose(file('/private/unused.md','Changed'));
  assert.equal(label.textContent,'Loaded from Grove.txt');
  const canceled=delayed();assert.equal(button.textContent,'Cancel load');assert.match(mark.problem().message,/Reading/);
  assert.throws(()=>mark(true),/Reading/);button.onclick();await canceled();
  assert.equal(mark.raw().place,'Grove Library\r\n');
  const pending=delayed();place.value='Garden';place.oninput();await pending();
  assert.equal(mark.raw().place,'Garden');assert.equal(label.textContent,'Edited after loading Grove.txt');
  for(const invalid of [{size:2000001},{size:1,arrayBuffer:async()=>Uint8Array.of(255).buffer}]){
    await choose(invalid);assert.match(mark.problem().message,/UTF-8/);
    assert.equal($('keepValue0').hidden,false);$('keepValue0').onclick();assert.equal(mark.raw().place,'Garden');
  }
  confirmations.push(true);await choose(file('/secret/folder/<b>notes.md','Second'));
  assert.equal(label.textContent,'Loaded from <b>notes.md');assert(!label.innerHTML);
  assert(!JSON.stringify(mark.raw()).includes('notes.md'));
  const json=file('read.json','{"count":1}');
  await choose(json,1);
  const mode=$('modeInput1'),late=delayed(1);
  mode.value='Check against inventory';mode.onchange();await late();
  mode.value='Prepared JSON';mode.onchange();
  assert.equal(mark.raw().docs,'{"count":1}');assert.equal($('fileName1').textContent,'Loaded from read.json');
  const edit=$('value1').panel.find('value');
  edit.value='-';edit.oninput();assert(mark.problem());assert.match($('fileName1').textContent,/Edited/);
  confirmations.push(true);await choose(json,1);assert.equal(mark.problem(),null);
  assert.equal($('fileName1').textContent,'Loaded from read.json');
  mark(true);assert(button.disabled&&picker.disabled);mark(false);
  const detached=delayed();place.isConnected=false;await detached();
  assert.equal(place.value,'Second');assert(!confirmations.length);
  console.log('PASS: prefill, import, cancel, reselect, edits, privacy, errors, modes and stale reads.');
})().catch(err=>{console.error(err);process.exitCode=1;});
