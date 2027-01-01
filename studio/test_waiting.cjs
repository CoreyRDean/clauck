// In-memory requests and a monotonic clock. No Studio service or provider.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const web=process.argv[2]||__dirname+'/web';
const read=file=>fs.readFileSync(web+'/'+file,'utf8');
let now=0;
const timers=new Set(),requests=[],fields=new Map();
class Element {
  constructor(){this.dataset={};this.style={};this.children=[];this.classList={toggle(){}};
    this.isConnected=true;this.textContent='';this.value='';}
  setAttribute(k,v){this[k]=v;}
  removeAttribute(k){delete this[k];}
  append(...items){for(const item of items){item.parent=this;this.children.push(item);}}
  remove(){this.isConnected=false;this.parent.children=this.parent.children.filter(x=>x!==this);}
  closest(sel){return sel.includes('dialog')?this.closed:this.role==='status';}
}
const get=id=>fields.get(id);
for(const name of 'sendStatus thread intent mode send modal draftLine draftInfo locateIssue tryStatus'.split(' '))
  fields.set(name,new Element());
get('sendStatus').role='status';
const ctx=vm.createContext({
  location:{},window:{addEventListener(){}},sessionStorage:{getItem(){}},
  document:{createElement:()=>new Element(),getElementById:get},performance:{now:()=>now},
  setInterval(fn,delay){assert.equal(delay,1000);timers.add(fn);return fn;},
  clearInterval(fn){timers.delete(fn);},clearTimeout(){},
  event:{preventDefault(){}},requests
});
const run=script=>vm.runInContext(script,ctx);
run(read('waiting.js'));
const host=new Element();
const first=ctx.StudioWait.start(host,'Checking…');
const [caption,clock]=host.children[0].children;
assert.equal(caption.role,'status');
assert.equal(clock['aria-hidden'],'true');
assert.equal(clock.dataset.elapsed,'0s');
now=62300;
for(const tick of timers) tick();
assert.equal(clock.dataset.elapsed,'1m 02s');
assert.equal(caption.textContent,'Checking…');
const second=ctx.StudioWait.start(host,'Local check');
first.stage('Stale');first.stop();
assert.equal(host.children.length,1);
assert.equal(host.children[0].children[0].textContent,'Local check');
host.children[0].closed=true;
for(const tick of timers) tick();
assert.equal(timers.size,0);
second.stop();

run(read('studio.js').replace(/\ninit\(\);\s*$/,''));
run(`
  thread=updateComposer=queueDraftCheck=()=>{};
  requestStudio=op=>new Promise((resolve,reject)=>requests.push({op,resolve,reject}));
  providerChoice={canSelect:true};
`);
const row=()=>get('sendStatus').children[0];
const label=()=>row().children[0].textContent;
const quiet=()=>{assert(!row());assert.equal(timers.size,0);};
async function reply(op,data){
  const request=requests.shift();
  assert.equal(request.op,op);
  if(data instanceof Error) request.reject(data);else request.resolve(data);
  await new Promise(resolve=>setImmediate(resolve));
}
(async()=>{
  get('mode').value='codex';
  get('intent').value='Private example';
  const failed=run('build(event)');
  assert.match(label(),/draft locally/);
  const initial=row();
  await reply('build-check',{});
  assert.match(label(),/allowance/);
  await reply('select-provider',{configured:true});
  assert.match(label(),/request locally/);
  await reply('build-preview',{ticket:'synthetic',material:'example'});
  assert.equal(row(),initial);
  assert.equal(row().children[0].role,undefined);
  assert.match(label(),/Waiting for the Codex proposal/);
  assert.equal(timers.size,1);
  now+=73000;
  for(const tick of timers) tick();
  assert.equal(row().children[1].dataset.elapsed,'1m 13s');
  await reply('build',Error('Synthetic failure'));
  await failed;quiet();
  assert.equal(get('intent').value,'Private example');
  const blocked=run('build(event)');
  await reply('build-check',{problem:'Check the draft'});
  await blocked;quiet();
  get('mode').value='local';
  const local=run('build(event)');
  assert.match(label(),/local proposal/);
  await reply('build',{summary:'No changes'});
  await local;quiet();
  const rehearsal=run("api('rehearse',{})");
  assert.equal(get('tryStatus').children.length,1);
  assert.equal(get('tryStatus').children[0]['aria-hidden'],'true');
  await reply('rehearse',{});
  await rehearsal;quiet();
  assert.equal(get('tryStatus').children.length,0);
  for(const name of 'file0 value0 fileError0 loadFile0 fileName0 keepValue0 workWait save'.split(' '))
    fields.set(name,new Element());
  get('modal').open=true;
  run("bindLocalFile({label:'Example',out:'text'},0,[],new Set(),()=>{})");
  let reject;
  get('file0').files=[{size:5,arrayBuffer:()=>new Promise((_,fail)=>reject=fail)}];
  const file=get('file0').onchange();
  assert.equal(timers.size,1);
  reject(Error('unreadable'));
  await file;quiet();
  assert.match(get('fileError0').textContent,/Cannot read/);
  run('finishInspectorEdit=()=>true;renderChrome=()=>{}');
  const check=run('validate()');
  assert.equal(timers.size,1);
  await reply('validate',{});
  await check;quiet();
  get('modal').open=false;
  const save=assert.rejects(run('save()'),/storage/);
  assert.equal(timers.size,1);
  await reply('save',Error('storage'));
  await save;quiet();
  assert.equal(get('workWait').children.length,0);
  const css=read('waiting.css');
  assert.match(css,/prefers-reduced-motion: no-preference/);
  assert.match(css,/forced-colors: none/);
  assert.match(css,/:root:not\(\[data-reduce-motion\]\)/);
  const html=read('index.html');
  assert.equal(html.match(/id="sendStatus"/g).length,1);
  assert(html.includes('href="waiting.css"')&&html.includes('src="waiting.js"'));
  console.log('Builder stages, elapsed time, supersession and request cleanup passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
