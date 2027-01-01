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
  api=async(path,payload)=>{calls.push({path,payload});return {ok:true};};
  const input=(id,out='text')=>({id,label:id,kind:'input',x:0,y:32,out,config:{}});
  const transform=(id,op)=>({id,label:id,kind:'script',x:800,y:32,out:'text',config:{op,arg:''}});
  graph.nodes.push(input('sku'));
  newNode('api');
  const inspectApi=()=>{selection='api';inspectNode(current());};
  const openEditor=()=>{inspectApi();get('apiConfigure').onclick();};
`);
const defaults={method:'GET',url:'https://catalog.example.test/items/{item}',headers:{},body:'',auth:'',
  fields:{itemId:{path:'/id',type:'text'}},timeout:30,maxBytes:1048576,mock:true,sample:{status:200,body:{id:'M-42'}}};
assert.deepEqual(obj('node("api").config'),defaults);
assert.equal(run('current().out'),'object');
assert.match(run('renderNodeCard(current())'),/Sample/);
run('inspectApi()');
assert.match(get('panel').innerHTML,/itemId/);
assert.match(get('panel').innerHTML,/item/);
run("wire('sku','api')");
assert.equal(run("graph.edges[0].port"),'item');
assert.equal(run("node('api').out"),'object');
run("selection=0;inspectWire(graph.edges[0]);");
get('port').isConnected=true;
get('port').value='code';
get('port').onchange();
assert.equal(run("node('api').config.url"),'https://catalog.example.test/items/{code}');
run("travel(past,future)");
const set=(id,v)=>{get(id).value=v;};
(async()=>{
  run("openEditor()");
  assert.match(env.window.html,/Sample/);
  assert.doesNotMatch(env.window.html,/type="password"/);
  await get('apiApply').onclick();
  assert.deepEqual(obj("node('api').config"),defaults);
  assert.equal(get('apiIssue').textContent,'');
  assert.equal(calls[0].path,'api-config');
  assert.deepEqual(obj('calls[0].payload.ports'),{item:'text'});
  run("openEditor()");
  set('apiMethod','POST');get('apiMethod').onchange();
  set('apiBody','item');set('apiAuth','bearer');
  get('apiAddHeader').onclick();
  set('apiHeader0','X-Product');set('apiValue0','{item}');
  get('apiAddField').onclick();
  set('apiName1','cost');set('apiPath1','/pricing/retail');set('apiType1','number');
  set('apiSample1','12');
  await get('apiApply').onclick();
  const expected={...defaults,method:'POST',auth:'bearer',body:'item',headers:{'X-Product':'{item}'},
    fields:{...defaults.fields,cost:{path:'/pricing/retail',type:'number'}},
    sample:{status:200,body:{id:'M-42',pricing:{retail:12}}}};
  assert.deepEqual(obj("node('api').config"),expected);
  run("travel(past,future)");assert.deepEqual(obj("node('api').config"),defaults);
  run("travel(future,past);openEditor()");
  set('apiName1','ok');
  await get('apiApply').onclick();assert.match(get('apiIssue').textContent,/reserved|different name/);
  assert.deepEqual(obj("node('api').config"),expected);
  set('apiName1','cost');set('apiMaxBytes','0');
  await get('apiApply').onclick();assert.match(get('apiIssue').textContent,/bytes/i);
  set('apiMaxBytes','1048576');
  run('revision++');
  await get('apiApply').onclick();assert.match(get('apiIssue').textContent,/changed/);
  run("closeModal();graph.nodes.push(transform('upper','upper'),transform('group','collect'));inspectApi()");
  get('connect').onclick();
  set('dest','upper');get('dest').onchange();
  assert.match(get('apiOutput').innerHTML,/itemId/);
  assert.doesNotMatch(get('apiOutput').innerHTML,/status|cost|Whole result/);
  set('apiOutput','cost');
  assert.throws(()=>get('make').onclick(),/compatible/);
  set('apiOutput','itemId');get('make').onclick();
  assert.deepEqual(obj("node('read_itemId').config"),{op:'field',arg:'itemId'});
  assert.equal(run("graph.edges.at(-1).type"),'text');
  run("travel(past,future);inspectApi()");
  assert.equal(run("node('read_itemId')"),undefined);
  get('connect').onclick();
  set('dest','group');get('dest').onchange();
  assert.match(get('apiOutput').innerHTML,/Whole result/);
  set('apiOutput','');get('make').onclick();
  assert.equal(run('graph.edges.at(-1).from'),'api');
  assert.equal(run('graph.edges.at(-1).type'),'object');
  for(const [key,type] of [['cost','number'],['ok','boolean'],['status','number']]){
    run("travel(past,future);wire('api','group')");
    set('apiOutput',key);get('make').onclick();
    assert.equal(run('graph.edges.at(-1).type'),type);
    assert.equal(run('graph.edges.at(-2).type'),'object');
    assert.equal(run('graph.edges.at(-2).from'),'api');
    assert.throws(()=>get('make').onclick(),/changed/);
  }
  run("travel(past,future);connect(graph,'api','group');graph.nodes.push(transform('bad','collect'));connect(graph,'bad','api');inspectApi()");
  get('connect').onclick();
  set('dest','bad');set('apiOutput','cost');
  assert.throws(()=>get('make').onclick(),/available|compatible|cycle/);
  run(`
    closeModal();
    graph.packages.p={nodes:[input('tax','number'),input('cost','number'),input('word')],edges:[]};
    graph.nodes.push({id:'destination',label:'Pricing',kind:'cycle',out:'object',x:720,y:0,config:{pin:'p'}});
    wire('api','destination');
  `);
  assert.doesNotMatch(get('apiOutput').innerHTML,/Whole result|boolean/);
  set('apiOutput','cost');get('make').onclick();
  assert.equal(run('graph.edges.at(-1).port'),'cost');
  assert.equal(run('graph.edges.at(-1).type'),'number');
  // Replacing a direct wire is a single undoable change. The field becomes
  // a real node, so later breaking edits require the operator's decision.
  run("closeModal();graph=empty();past=[];future=[];newNode('api');inspectApi()");
  get('apiInput').onclick();
  assert.equal(run("graph.edges[0].port"),'item');
  assert.equal(run("graph.nodes.find(n=>n.kind==='input').out"),'text');
  run("graph.nodes.push(transform('clean','identity'));connect(graph,'api','clean');node('clean').config.op='trim';propagate(graph);wire('api','clean')");
  assert.match(get('apiHint').textContent,/Replaces the direct wire/);
  get('make').onclick();
  assert.equal(run("graph.edges.filter(e=>e.to==='clean').length"),1);
  assert.equal(run("graph.edges.find(e=>e.to==='clean').from"),'read_itemId');
  assert.equal(run("graph.edges.find(e=>e.to==='clean').port"),'api');
  run("openEditor()");
  set('apiName0','otherId');
  await get('apiApply').onclick();
  assert.deepEqual(obj("node('api').config"),defaults);
  assert.equal(get('modal').open,true);
  run("closeModal();travel(past,future)");
  assert.equal(run("graph.edges.find(e=>e.to==='clean').from"),'api');
  run("openEditor()");
  set('apiPath0','/items/0/data~1key/~0value');
  set('apiSample0','<diagnostic>');
  set('apiStatus','201');
  await get('apiApply').onclick();
  assert.deepEqual(obj("node('api').config.sample"),{status:201,body:{items:[{'data/key':{'~value':'<diagnostic>'}}]}});
  run('openEditor()');
  assert.doesNotMatch(get('apiFields').innerHTML,/<diagnostic>/);
  assert.match(get('apiFields').innerHTML,/&lt;diagnostic&gt;/);
  set('apiFormat','json');get('apiFormat').onchange();
  set('apiStatus','404');set('apiRaw','{"message":"Missing"}');
  await get('apiApply').onclick();
  run('openEditor()');
  assert.equal(get('apiFormat').value,'json');
  assert.deepEqual(JSON.parse(get('apiRaw').value),{message:'Missing'});
  await get('apiApply').onclick();
  assert.deepEqual(obj("node('api').config.sample"),{status:404,body:{message:'Missing'}});
  // Validator failures and replies after graph replacement cannot change history.
  run("openEditor(); api=async()=>{throw Error('Header is unavailable.');}");
  const before=run('JSON.stringify([graph,past,future])');
  set('apiMode','live');get('apiMode').onchange();
  assert.match(get('apiModeHint').textContent,/Review the exact request/);
  await get('apiApply').onclick();
  assert.equal(get('apiIssue').textContent,'Header is unavailable.');
  assert.equal(get('apiApply').disabled,false);
  assert.equal(run('JSON.stringify([graph,past,future])'),before);
  run('api=async()=>{epoch++;return {ok:true}}');
  await get('apiApply').onclick();
  assert.match(get('apiIssue').textContent,/changed/);
  assert.equal(run('JSON.stringify([graph,past,future])'),before);
  run('closeModal();locked=true;inspectApi()');
  assert.doesNotMatch(get('panel').innerHTML,/apiConfigure|apiInput/);
  assert(!calls.some(c=>c.path!=='api-config'));
  console.log('PASS API editor defaults, input mapping, validation, typed sample, whole and typed wires, stale state, cycles and undo');
})().catch(e=>{console.error(e);process.exitCode=1;});
