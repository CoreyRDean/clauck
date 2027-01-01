'use strict';
// Exercise actual editor callbacks against isolated controls. No window, service or saved graph.
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const controls=new Map(),get=id=>{
  if(!controls.has(id)) controls.set(id,{id,value:'',checked:false,hidden:false,disabled:false,open:false,
    focus(){},select(){},addEventListener(){},setAttribute(){},removeAttribute(){},
    set innerHTML(s){this.html=s;parse(s);},get innerHTML(){return this.html||'';}});
  return controls.get(id);
};
function parse(html){
  for(const [,tag,id,attr,content] of html.replace(/<input [^>]*>/g,tag=>tag+"</input>").matchAll(/<(select|textarea|input) id="([^"]+)"([^>]*)>(.*?)<\/\1>/gs)){
    const text=tag==='select'?(content?.match(/<option [^>]*selected[^>]*value="([^"]*)"/)?.[1]??
      content?.match(/value="([^"]*)"/)?.[1]):tag==='input'?attr.match(/value="([^"]*)"/)?.[1]:content?.replace(/^\n/,'');
    get(id).value=(text||'').replaceAll('&quot;','"').replaceAll('&lt;','<').replaceAll('&gt;','>').replaceAll('&amp;','&');
  }
}
const calls=[];
const env=vm.createContext({document:{getElementById:get},window:{},location:{},sessionStorage:{getItem(){}},
  get,calls,parse,URL,console,AbortController,confirm:()=>false});
const run=code=>vm.runInContext(code,env);
const obj=code=>JSON.parse(run('JSON.stringify('+code+')'));
for(const name of ['arrange','returns','cycles','steps','cards','api-editor','studio'])
  run(fs.readFileSync(__dirname+'/web/'+name+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  render=queueDraftCheck=fit=()=>{};
  closeModal=()=>{$('modal').open=false;};
  modal=(title,html)=>{window.html=html;parse(html);$('modal').open=true;};
  click=(id,fn)=>{get(id).onclick=fn;};
  api=async(path,payload)=>{calls.push({path,payload});return path==='pin'?{digest:'a'.repeat(64)}:{ok:true};};
  const input=(id,out='text')=>({id,label:id,kind:'input',x:0,y:32,out,config:{}});
  graph.nodes.push(input('sku'));
  newNode('api');
  const inspectApi=()=>{selection='api';inspectNode(current());};
  const openEditor=()=>{inspectApi();get('apiConfigure').onclick();};
`);
run(`
  globalThis.Contracts={summary:()=>'',mount(){}};
  notify=focusSelection=()=>{};
  newNode('agent');
  const inspect=()=>{selection='agent';inspectNode(current());};
  inspect();
`);
const toggle=(checked=true)=>{const input=get('startOnRun');input.checked=checked;input.onchange();};
const type=text=>{const input=get('cfg-prompt');input.value=text;input.oninput();input.onblur();};
const off=()=>assert.equal(run("Object.hasOwn(current().config,'startOnRun')"),false);
const blocked=()=>{assert.equal(get('startOnRun').disabled,true);toggle();off();};
assert.match(get('panel').innerHTML,/Use only Instructions/);
blocked();
type('Make a short example.');
blocked();
assert.equal(run('current().config.access'),undefined);
type('');
run('render=refresh=>{if(refresh!==false)inspectNode(current());};');
get('startInstructions').onclick();
run('render=()=>{};');
const instructions=get('cfg-prompt');
for(const [text,invalid] of [['Say hello',false],['Use {name}',true],['Hello again',false],['',true]]){
  instructions.value=text;
  instructions.oninput();
  assert.equal(get('startOnRun').disabled,invalid);
  assert.equal(run('current().config.prompt'),text);
  instructions.onblur();
  assert.equal(get('startOnRun').disabled,invalid);
}
assert.match(get('startHelp').textContent,/Enter self-contained/);
// Exercise a field whose text is newer than its last accepted config until blur.
run(`
  const originalLive=live;
  live=(id,apply)=>{
    if(id!=='cfg-prompt')return originalLive(id,apply);
    get(id).oninput=()=>{};
    get(id).onblur=()=>apply(get(id).value);
  };
  inspect();
  live=originalLive;
`);
instructions.value='Draft instructions';
instructions.oninput();
assert.equal(run('current().config.prompt'),'');
assert.equal(get('startOnRun').disabled,false);
instructions.onblur();
assert.equal(run('current().config.prompt'),'Draft instructions');
instructions.value='Use {item}';
instructions.oninput();
assert.equal(get('startOnRun').disabled,true);
instructions.onblur();
assert.equal(get('startOnRun').disabled,true);
run('inspect()');
off();
assert.deepEqual(obj('current().config.access'),{tools:[],instructions:[]});
for(const text of ['   ','Use {item}', 'Use {{name}}','Use ${entry.field}']){type(text);blocked();}
type('Write JSON like {"name":"Test"}');
for(const invalid of [{needs:{search_web:'required'}},...[{runTools:true},{tools:['search_web']},{instructions:[{id:'example'}]},{connections:[{}]}].map(extra=>({access:{instructions:[],tools:[],...extra}}))]){
  run('Object.assign(current().config,'+JSON.stringify(invalid)+');inspect()');
  blocked();
  run('delete current().config.needs;current().config.access={tools:[],instructions:[]};');
}
run('inspect();proposal={}');
toggle();off();
assert.ok(run('proposal'));
run('proposal=null;parents.push({})');
assert.equal(run('startMarkup(current())'),'');
toggle();off();
run('parents.pop(); locked=true');toggle();off();
run('locked=false;inspect()');
assert.equal(run('startMarkup(node("sku"))'),'');
assert.equal(get('startOnRun').disabled,false);
toggle();
assert.equal(run('current().config.startOnRun'),true);
assert.match(run('renderNodeCard(current())'),/Start on run/);
const stale=get('startOnRun').onchange;
run('travel(past,future)');off();stale();off();
run('travel(future,past);inspect()');
assert.throws(()=>run("wire('sku','agent')"),/Turn off Start on run/);
assert.equal(run('graph.edges.length'),0);
run("connect(graph,'sku','api')");
assert.throws(()=>run("rewire(0,'sku','agent')"),/Turn off Start on run/);
assert.equal(run('graph.edges[0].to'),'api');
run('selection=0;remove();inspect()');toggle(false);off();
assert.deepEqual(obj('current().config.access'),{tools:[],instructions:[]});
run("wire('sku','agent');inspect()");
assert.doesNotMatch(get('panel').innerHTML,/id="startOnRun"/);
run('selection=0;remove();inspect()');off();
run('inspectApi()');blocked();
run("current().config.url='https://catalog.example.test/items'; inspectApi()");
assert.equal(get('startOnRun').disabled,false);
toggle();
assert.throws(()=>run("connect(graph,'sku','api')"),/Turn off Start on run/);
(async()=>{
  run('openEditor()');
  await get('apiApply').onclick();
  assert.equal(calls.length,1);
  assert.equal(calls[0].path,'api-config');
  assert.deepEqual(obj('calls[0].payload.ports'),{});
  assert.equal(calls[0].payload.node.config.startOnRun,true);
  run('openEditor()');
  for(const [key,value] of [['apiMode','live'],['apiUrl','https://catalog.example.test/{id}'],['apiAuth','bearer']]){
    const orig=get(key).value;
    get(key).value=value;
    await get('apiApply').onclick();
    assert.ok(get('apiIssue').textContent);
    assert.equal(calls.length,1);
    get(key).value=orig;
  }
  run('closeModal();inspectApi()');
  toggle(false);off();
  for(const config of [{body:'sku'},{auth:'bearer'},{mock:false},{headers:{item:'{sku}'}}]){
    assert.ok(run('ApiEditor.startProblem({...current().config,...'+JSON.stringify(config)+'})'));
  }
  // The imported file path also uses addChild, independently of the library picker.
  run(`
    const sample={...copy(node('api')),config:{...node('api').config,startOnRun:true}};
    const independent={...empty(),name:'Independent sample',nodes:[sample]};
    const mixed={...empty(),name:'Compatible shape',nodes:[input('source','object'),sample,
      {id:'result',label:'Result',kind:'script',config:{op:'bundle'},out:'object'}],
      edges:['source','api'].map(from=>({from,to:'result',port:from,type:'object',when:'always'}))};
    $('modal').open=true;
  `);
  const before=obj('graph');
  for(const attempt of ["addChild(independent,'cycle')","addChild(mixed,'repeat')","addChild(mixed,'cycle')"]){
    await assert.rejects(run(attempt),/Start on run works only at the top level/);
    assert.deepEqual(obj('graph'),before);
    assert.equal(calls.length,1);
  }
  run("const prior=graph;graph=mixed");
  await assert.rejects(run('repin()'),/Start on run/);
  assert.equal(calls.length,1);
  run("graph=prior;delete sample.config.startOnRun;const ordinary={...empty(),name:'Ordinary',nodes:[input('source')]};");
  assert.equal(run('nestedStartIssue(mixed)'),'');
  await run("addChild(ordinary,'cycle')");
  assert.equal(calls[1].path,'pin');
  assert.equal(calls[1].payload.child,true);
  console.log('Start on run editor checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
