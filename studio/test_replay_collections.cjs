'use strict';
// Exercise the real collection bindings and the run sheet with synthetic picker and start boundaries.
const assert=require('node:assert/strict'), fs=require('node:fs'),vm=require('node:vm');
const elements=new Map(), $=id=>elements.get(id);
let focused;
class Control {
  constructor(tag,id){
    Object.assign(this,{tag,id,children:[],textContent:'',checked:false,disabled:false,files:[],dataset:{}});
    if(id) elements.set(id,this);
  }
  get value(){return this.text||'';}
  set value(v){this.text=this.tag==='textarea'?v.replace(/\r\n?/g,'\n'):v;}
  get isConnected(){return this.id?$(this.id)===this:!!this.parent?.isConnected;}
  get childElementCount(){return this.children.length;}
  addEventListener(type,fn){this['on'+type]=fn;}
  setAttribute(k,v){this[k]=v;}
  focus(){focused=this;}
  remove(){if(this.parent) this.parent.children=this.parent.children.filter(el=>el!==this);this.parent=null;}
  replaceChildren(...items){for(const item of this.children) item.parent=null;this.children=[];this.append(...items);}
  append(...items){
    for(const item of items){
      if(typeof item==='string') this.textContent+=item;
      else {this.children.push(item);item.parent=this;}
    }
  }
  all(){return [this,...this.children.flatMap(el=>el.all())];}
}
function mount(title,html){
  elements.clear();
  new Control('dialog','modal').open=true;
  new Control('p','error');
  for(const [,tag,id,tail] of html.matchAll(/<(\w+)\b[^>]*?\bid="([^"]+)"([^>]*)>/g)){
    const el=new Control(tag,id);
    el.value=tail.match(/value="([^"]*)"/)?.[1]||'';
  }
  for(const [,id,options] of html.matchAll(/<select id="([^"]+)">([\s\S]*?)<\/select>/g))
    $(id).value=options.match(/selected value="([^"]+)"/)[1];
}
new Control('dialog','modal');
const graph={name:'Read',nodes:[{id:'request',label:'Request',kind:'input',config:{},out:'object'}],packages:{}};
const provider={configured:true,credits:true,canSelect:false};
const prior={id:'saved',frame:'v1',digest:'digest',status:'cancelled',events:[],states:{},grants:['inference'],
  providerHold:'',graph};
const plan={turns:1,calls:[],gates:[],expanded:1,collections:{request:''}};
const starts=[];
let saved,fresh=prior;
const send=async(op,body)=>{
  if(op==='validate') return {effects:['inference'],digest:prior.digest,plan};
  if(op==='read') return body.replayInputs?saved:fresh;
  if(op==='provider') return provider;
  if(op==='start'){starts.push(JSON.parse(JSON.stringify(body)));return {id:'fresh'};}
  throw Error('Unexpected operation '+op);
};
const context=vm.createContext({document:{getElementById:$,createElement:tag=>new Control(tag),body:{dataset:{}}},
  location:{},sessionStorage:{getItem(){}},mount,prior,provider,send,Contracts:{runtime:()=>''},
  ValueEditor:{mount:()=>({sync(){}})},Evidence:{documents:()=>''},Inbox:{follow(){}},
  crypto:{randomUUID:()=> '12345678-1234-4000-8000-000000000001'}});
context.window=context;
const run=code=>vm.runInContext(code,context);
for(const file of ['references','sources','studio'])
  run(fs.readFileSync(__dirname+'/web/'+file+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`modal=mount; closeModal=()=>$('modal').open=false; api=send; providerChoice=provider;
  notify=message=>{throw Error(message)}; openRun=async id=>{run={id}}; snapshot={};run=prior;`);
const question='\r\n☕\r🌱</textarea>'+('長い文 '.repeat(15000))+'\r\n';
const preview={token:'new',maxSelectedBytes:1000,sources:[1,3].map(n=>({prefix:'S'+n+'/',label:'docs'+n+'.zip',
  entries:Array.from({length:n===1?24:23},(_,i)=>({name:'a/'+i+'.md',reason:'',bytes:10}))}))};
async function open(raw,item){
  saved={...prior,replayInputs:{request:raw},replayCollections:{request:item}};
  $('modal').open=false;
  await run('run=prior;runAgain()');
}
function toggle(el){el.checked=!el.checked;el.onchange();}
function edit(text){$('request0').value=text;$('request0').oninput();}
function grant(){
  for(const id of ['grant0','grantCredits']){
    assert.equal($(id).checked,false);
    toggle($(id));
  }
}
(async()=>{
  await open(question,{kind:'local',preview});
  assert.equal($('value0').value,'');
  assert.equal($('request0').value,question.replace(/\r\n?/g,'\n'));
  const controls=$('references0').all();
  assert(controls.some(el=>el.textContent==='S3 · docs3.zip'));
  assert.equal(controls.filter(el=>el.type==='checkbox'&&el.checked).length,49);
  const allow=controls.find(el=>el.type==='checkbox'&&el.parent.textContent.includes('Allow agents'));
  grant();
  assert($('begin').disabled&&!allow.checked);
  await $('runFix').onclick();
  assert.equal(focused,allow);
  toggle(allow);
  assert(!$('begin').disabled);
  toggle(controls.find(el=>el['aria-label']?.endsWith('docs1.zip')));
  assert(!allow.checked&&$('begin').disabled);
  toggle(allow);
  fresh={...prior,frame:'v2'};
  await $('begin').onclick();
  assert.equal(starts.length,0);
  fresh=prior;
  await $('begin').onclick();
  assert.equal(starts[0].rawInputs.request,question);
  assert.deepEqual(starts[0].references,{token:'new',confirmed:true,input:'request',
    selected:preview.sources[1].entries.map(e=>'S3/'+e.name).sort()});

  await open(question,{kind:'local'});
  grant();
  assert($('begin').disabled);
  assert.match($('runStatus').textContent,/could not verify/);
  edit('Use another source');
  assert.equal($('request0').value,'Use another source');

  const before='{"extra":{"ownerRequest":"keep","amount":-0.0},"ownerRequest":',after=',"units":[{"name":"café.md"}]}';
  const raw=before+JSON.stringify(question)+after;
  plan.collections.request='a'.repeat(64);
  await open(raw,{kind:'documents',requestSpan:[before.length,raw.length-after.length]});
  assert.equal($('modeInput0').value,'Recorded documents');
  assert($('selectDocs0').hidden);
  assert.match($('savedDocs0').innerHTML,/café.md/);
  grant();
  edit('  New 🌱\n');
  await $('step').onclick();
  assert.equal(starts[1].rawInputs.request,before+JSON.stringify('  New 🌱\n')+after);
  assert.equal(starts[1].references,undefined);
  await open(raw,{kind:'prepared'});
  assert.equal($('modeInput0').value,'Prepared JSON');
  assert.equal($('value0').value,raw);
  console.log('Recorded collection, request, consent, selection and stale replay checks passed.');
})().catch(error=>{ console.error(error); process.exitCode=1; });
