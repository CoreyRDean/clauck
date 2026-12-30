// Exercise the full Run sheet, local file bindings and JSON editor with a fake DOM and transport.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const web=process.argv[2]||__dirname+'/web';
const read=name=>fs.readFileSync(web+'/'+name+'.js','utf8');
const controls=new Map(),get=id=>controls.get(id),starts=[];
let focused;
class Control extends EventTarget {
  children=[];dataset={};value='';files=[];hidden=false;disabled=false;isConnected=true;
  append(...children){this.children.push(...children);}
  after(panel){this.panel=panel;}
  replaceChildren(...children){this.children=children;}
  closest(){return null;}
  querySelector(){return null;}
  setAttribute(name,value){this[name]=value;}
  removeAttribute(name){delete this[name];}
  dispatchEvent(event){super.dispatchEvent(event);this['on'+event.type]?.(event);return true;}
  focus(){if(!this.disabled&&!this.hidden) focused=this.id;}
}
function add(id){
  const el=new Control();el.id=id;controls.set(id,el);return el;
}
const ctx=vm.createContext({
  location:{},window:{},sessionStorage:{getItem(){}},TextDecoder,Event,
  document:{getElementById:get,createElement:()=>new Control(),body:{dataset:{}}},
  crypto:{randomUUID:()=> '0'.repeat(32)},GraphLibrary:{},Contracts:{runtime:()=>''},
  confirm:()=>true, mount:(_,html)=>{
    add('modal').open=true;add('error');
    for(const [tag,id] of html.matchAll(/<\w+\b[^>]*?\bid="([^"]+)"[^>]*>/g))
      add(id).hidden=/\bhidden\b/.test(tag);
  },
  send:async(op,body)=>{
    if(op==='validate') return {effects:[],digest:'local',plan:{
      turns:0,expanded:2,collections:{},calls:[],gates:[],revisions:0,retries:0}};
    if(op==='start'){starts.push(JSON.parse(JSON.stringify(body)));return {id:'local'};}
    throw Error('Unexpected request '+op);
  }
});
const run=source=>vm.runInContext(source,ctx);
run(read('values')+'\n'+read('sources')+'\n'+read('studio').replace(/\ninit\(\);\s*$/,''));
run(`modal=mount; finishInspectorEdit=()=>true; api=send;
  closeModal=()=>$('modal').open=false;openRun=async()=>{};
  graph=empty();graph.nodes=[
    {id:'title',label:'Title',kind:'input',out:'text',config:{required:true}},
    {id:'info',label:'Details',kind:'input',out:'object',config:{}}
  ];`);
function edit(i,text){
  const el=get('value'+i);el.value=text;el.dispatchEvent(new Event('input'));
}
function file(text){
  const bytes=new TextEncoder().encode(text);
  return {name:'example.json',size:bytes.length,arrayBuffer:async()=>bytes.buffer};
}
function select(i,data){
  const input=get('file'+i);
  input.files=data?[data]:[];
  return input.onchange();
}
async function blocked(pattern,focus){
  const message=get('runStatus').textContent;
  assert.match(message,pattern);
  assert.ok(get('begin').disabled&&get('step').disabled&&!get('runFix').hidden,message);
  focused=null;await get('runFix').onclick();
  assert.equal(focused,focus);
  await get('begin').onclick();await get('step').onclick();
  assert.equal(starts.length,0);
}
function ready(){
  assert.ok(!get('begin').disabled&&!get('step').disabled&&get('runFix').hidden,get('runStatus').textContent);
}
(async()=>{
  await run('startDialog()');
  await blocked(/Title.*Spaces/,'value0');
  edit(0,'\u0085 \t');
  await blocked(/Title.*Spaces/,'value0');
  await select(0,file('  valid\r\n'));
  await select(1,file('{"a":1}'));
  ready();
  await select(1,file('{"a":1,"\\u0061":2}'));
  await blocked(/Details.*(unique|once|duplicate|same name)/i,'value1');
  edit(1,'{"items":[{"x":true,"x":false}]}');
  await blocked(/Details.*(unique|once|duplicate|same name)/i,'value1');
  edit(1,'{"n":1e400}');
  await blocked(/Details.*finite/,'value1');
  edit(1,'{"n":9007199254740992}');
  await blocked(/Details.*(range|9007199254740991)/,'value1');
  edit(1,'{"x":"\\ud800"}');
  await blocked(/Details.*Unicode/,'value1');
  edit(1,'{');
  await blocked(/Details.*JSON/,'value1');
  edit(1,'');
  await blocked(/Details/,'value1');
  edit(1,'{"many":['+Array(501).fill('0').join(',')+']}');
  ready();
  const valid=' {"a:b":"quote \\" : x","rows":[{"a":1},{"a":2}]}\r\n';
  await select(1,file(valid));
  ready();
  await select(1,null);
  ready();
  let release;
  const late=select(0,{...file('old'),arrayBuffer:()=>new Promise(resolve=>{release=resolve;})});
  await blocked(/Title.*Reading/,'loadFile0');
  edit(0,'Revised');
  release(await file('old').arrayBuffer());
  await late;
  assert.equal(get('value0').value,'Revised');
  ready();
  await select(0,{...file('short'),size:9});
  await blocked(/Title.*(read|changed)/,'loadFile0');
  await get('keepValue0').onclick();
  ready();
  assert.equal(get('value0').value,'Revised');
  await select(0,file(' \t'));
  await blocked(/Title.*Spaces/,'value0');
  edit(0,'Final');
  ready();
  await get('step').onclick();
  assert.equal(starts.length,1);
  assert.deepEqual(starts[0].rawInputs,{title:'Final',info:valid});
  console.log('Mixed Run sheet inputs, raw and file errors, recovery and exact submission passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
