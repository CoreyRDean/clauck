'use strict';
// Run with node studio/test_library.cjs. Use a synthetic DOM and local bootstrap data.
const assert=require('node:assert/strict');
const fs=require('node:fs'), vm=require('node:vm'), path=require('node:path');
const read=(name,file)=>fs.readFileSync(file||path.join(__dirname,'web',name),'utf8');
const document={body:{dataset:{}},getElementById:id=>root.find(e=>e.id===id)};
class Element {
  constructor(tag,attrs=''){
    this.tag=tag;this.children=[];this.value='';this.dataset={};
    for(const [,k,v] of attrs.matchAll(/([\w-]+)="([^"]*)"/g)) this.setAttribute(k,v);
    this.classList={add(){},remove(){}};
  }
  setAttribute(k,v){
    if(k.startsWith('data-')) this.dataset[k.slice(5)]=v;
    else this[k==='class'?'className':k]=v;
  }
  get isConnected(){return this===root||!!this.parentNode?.isConnected;}
  get firstElementChild(){return this.children[0];}
  focus(){document.activeElement=this;}
  select(){this.focus();}
  showModal(){this.open=true;}
  close(){this.open=false;}
  removeAttribute(k){delete this[k];}
  click(){if(!this.disabled)return this.onclick({target:this});}
  find(fn){return fn(this)?this:this.children.map(e=>e.find(fn)).find(Boolean);}
  querySelectorAll(selector){
    const matches=e=>selector==='button[role=option]'?e.tag==='button'&&e.role==='option':
      selector.startsWith('.')?e.className?.split(' ').includes(selector.slice(1)):e.tag===selector;
    return this.children.flatMap(e=>[...(matches(e)?[e]:[]),...e.querySelectorAll(selector)]);
  }
  querySelector(selector){return this.querySelectorAll(selector)[0];}
  replaceChildren(){for(const e of this.children)e.parentNode=null;this.children=[];}
  set innerHTML(html){
    this.replaceChildren();this.html=html;
    let parent=this;
    for(const [,end,tag,attrs] of html.matchAll(/<(\/?)(\w+)([^>]*)>/g)){
      if(end){parent=parent.parentNode;continue;}
      const e=new Element(tag,attrs);
      e.parentNode=parent;parent.children.push(e);
      if(!attrs.endsWith('/')&&!['input','br','hr'].includes(tag))parent=e;
    }
  }
}
const root=new Element('body'), get=document.getElementById;
root.innerHTML='<dialog id="modal"><h2 id="heading"></h2><div id="content"></div></dialog><input id="intent"><button id="send"></button>';
const effects=[], data={graphs:[],graphSources:[],savedPins:[]};
const env=vm.createContext({document,window:{addEventListener(){}},location:{},sessionStorage:{getItem(){}},
  Contracts:{route(){}},Steps:{documentNames(){}},RunInspector:{receive(){}},ArchiveReader:{open(){}},
  CycleEditor:{active:()=>false,reset(){},refresh(){},remember(){}},
  data,effects,confirm:()=>false});
const run=code=>vm.runInContext(code,env);
run(read('library.js',process.argv[2]));
run(read('studio.js',process.argv[3]).replace(/\ninit\(\);\s*$/,''));
run(`
  saved=JSON.stringify(graph);
  api=async op=>{if(op!=='bootstrap')throw Error('Unexpected API '+op);return data;};
  updateComposer=()=>{};
  const realLoad=loadGraph,realAddChild=addChild;
  loadGraph=g=>effects.push(['open',g]);
  addChild=(g,kind)=>effects.push([kind,g]);
  notify=message=>{throw Error(message);};
`);
const rows=()=>get('graphRows').querySelectorAll('button[role=option]');
function search(value){get('graphSearch').value=value;get('graphSearch').oninput();}
function fixture(name,version='1.0.0'){
  return {name,version,packages:{},edges:[],nodes:[{id:'item',kind:'input',label:'Item',out:'text',x:0,y:0,config:{}}]};
}
function add(g,pin,origin='saved'){
  data.graphs.push(g);data.savedPins.push(pin);data.graphSources.push({pin,origin});
}
(async()=>{
  await run('libraryModal()');
  assert.ok(get('modal').open);
  assert.equal(rows().length,0);
  assert.ok(get('openSelected').disabled&&get('copyListed').disabled);
  assert.ok(get('graphStatus').textContent);
  await get('openSelected').click();
  assert.deepEqual(effects,[]);
  // Use the real palette, picker and addChild with a synthetic pin response.
  run(read('arrange.js'));
  run(read('steps.js'));
  run(`
    Steps.documentNames=()=>{};
    CycleEditor.outputOf=g=>sink(g).out;
    CycleEditor.track=()=>{};
    const originalApi=api, originalAdd=addChild, originalRender=render, originalCheck=queueDraftCheck;
    api=async op=>op==='pin'?{digest:'abc'}:originalApi(op);
    addChild=realAddChild;render=()=>{};queueDraftCheck=()=>{};
    closeModal();
    key({key:'n',target:{matches:()=>false}});
  `);
  assert.ok(get('new-loop'));
  assert.equal(get('new-repeat'),undefined);
  await get('new-loop').click();
  assert.equal(document.activeElement,get('loopStarter'));
  assert.equal(rows().length,0);
  const placement={position:{x:172,y:405}};
  env.placement=placement;
  env.NodeDrawer={placed:(n,p)=>assert.equal(p,placement)};
  await run("chooseChild('repeat',placement)");
  await get('loopStarter').click();
  assert.equal(run('past.length'),1);
  assert.equal(run('current().kind'),'repeat');
  assert.equal(run('current().config.limit'),2);
  assert.equal(run('current().x'),172);
  assert.equal(run('current().y'),405);
  assert.equal(run('graph.nodes.length'),2);
  assert.equal(run('graph.edges[0].port'),'list');
  assert.equal(run('graph.packages.abc.nodes[1].config.arg'),'{list}\n- [ ]');
  assert.match(run('Steps.summary(current())'),/updated.*list.*next pass/);
  assert.doesNotMatch(run('Steps.summary(current())'),/allowance/);
  run(`travel(past,future)`);
  assert.equal(run('graph.nodes.length'),0);
  assert.equal(run('Object.keys(graph.packages).length'),0);
  await run("chooseChild('repeat',placement)");
  await get('loopAction').click();
  assert.equal(run('current().kind'),'loop');
  assert.equal(run('current().x'),172);
  for(const op of ['trim','upper','lower','append']){
    env.legacy=op;
    assert.match(run("current().config.op=legacy;Steps.summary(current())"),/stop phrase/);
  }
  await run("chooseChild('repeat',placement)");
  await get('loopStarter').click();
  assert.equal(run("graph.nodes.filter(n=>n.kind==='input').length"),0);
  assert.match(run('Steps.summary(current())'),/Connect a text value/);
  run(`
    graph=empty();selection=null;past=[];future=[];
    api=originalApi;addChild=originalAdd;render=originalRender;queueDraftCheck=originalCheck;
  `);
  add(fixture('Stress test · My saved draft'),'a'.repeat(64));
  add(fixture('Stress test · Festival dispatch'),'b'.repeat(64),'example');
  get('intent').value='Preserve my large request';
  await run("GraphLibrary.show('', 'Stress test')");
  assert.equal(rows().length,1);
  assert.equal(get('graphSearch').value,'Stress test');
  await get('openSelected').click();
  assert.equal(get('intent').value,'Preserve my large request');
  assert.deepEqual(effects,[]);
  get('intent').value='';
  data.graphs.length=data.graphSources.length=data.savedPins.length=0;
  const older=fixture('Echo','1.2.0'),newer=fixture('Echo','1.10.0'),other=fixture('Other');
  add(older,'a'.repeat(64));add(newer,'b'.repeat(64));
  add(older,'a'.repeat(64),'example');add(other,'c'.repeat(64),'example');
  const summary='Inspect synthetic rainfall <detail>';
  data.graphSources[3].sample={item:'demo',summary};
  data.graphSources[0].sample={item:'saved'};
  await run('libraryModal()');
  assert.equal(rows().length,2);
  assert.equal(get('versionPick').children.length,2);
  assert.match(get('graphPreview').html,/bbbbbbbbbbbb/);
  await rows()[1].click();
  assert.equal(rows()[1]['aria-selected'],'true');
  assert.match(get('graphPreview').html,/cccccccccccc/);
  search('absent');
  assert.ok(get('openSelected').disabled&&get('copyListed').disabled);
  assert.equal(get('graphPreview').html,'');
  await get('resetFind').click();
  assert.equal(rows().length,2);
  const pick=get('versionPick');
  pick.value=pick.children[1].value;pick.onchange({target:pick});
  assert.match(get('graphPreview').html,/aaaaaaaaaaaa/);
  await get('openSelected').click();
  assert.equal(effects.length,1);assert.equal(effects.pop()[1],older);
  assert.equal(get('modal').open,false);

  await run("chooseChild('repeat')");
  assert.ok(get('loopStarter'));
  assert.match(get('graphPreview').html,/next pass/);
  assert.ok(run("GraphLibrary.usesModel({nodes:[{kind:'cycle',config:{pin:'a'}}],packages:{a:{nodes:[{kind:'agent'}]}}})"));
  assert.ok(!run("GraphLibrary.usesModel({nodes:[{kind:'repeat',config:{pin:'a',limit:0}}],packages:{a:{nodes:[{kind:'agent'}]}}})"));
  search('other');
  await get('openSelected').click();
  assert.deepEqual([...effects.pop()],['repeat',other]);
  await run("chooseChild('cycle')");
  run('revision++');
  await get('openSelected').click();
  assert.deepEqual(effects,[],'Discard a stale selection after an edit');
  await run('libraryModal()');
  search('RAINFALL synthetic');
  assert.equal(rows().length,1,'Search the summary of an example');
  assert.doesNotMatch(get('graphPreview').html,/<detail>/);
  assert.ok(get('graphPreview').html.includes('&lt;detail&gt;'));
  assert.match(get('graphPreview').html,/<details\b[^>]*>[\s\S]*?>c{64}<[\s\S]*?<\/details>/);
  assert.deepEqual(JSON.parse(JSON.stringify(run("GraphLibrary.sample('c'.repeat(64))"))),{item:'demo',summary});
  assert.ok(!run("GraphLibrary.sample('a'.repeat(64))"),'Saved data is not a sample');
  assert.ok(!run("GraphLibrary.sample('c'.repeat(12))"),'Do not match a partial ID');
  const filters=get('graphFilters').querySelectorAll('button');
  await filters.find(e=>e.dataset.filter==='saved').click();
  assert.equal(rows().length,0);
  await filters.find(e=>e.dataset.filter==='example').click();
  assert.equal(rows().length,1);
  get('intent').value='Keep these changes';
  await get('openSelected').click();
  await get('blank').click();
  assert.equal(get('intent').value,'Keep these changes');
  assert.equal(get('modal').open,true);
  assert.deepEqual(effects,[]);
  get('intent').value='';
  await get('copyListed').click();
  assert.equal(get('copyName').value,'Other copy');
  const name=get('copyName');
  name.value='  ECHO ';name.oninput();
  assert.ok(get('makeCopy').disabled,'The copy must have a distinct name');
  name.value='Independent';name.oninput();
  assert.equal(get('makeCopy').disabled,false);
  await get('cancelCopy').click();
  assert.ok(get('graphSearch'));
  {
    assert.equal(get('heading').textContent,'Library');
    // A saved example is still available as a single example. Names alone do not qualify.
    data.graphSources[0].builtin=true;
    await run('libraryModal()');
    await get('graphFilters').querySelectorAll('button').find(e=>e.dataset.filter==='example').click();
    assert.equal(rows().length,2);
    assert.equal(run("GraphLibrary.sample('a'.repeat(64)).item"),'saved');
    delete data.graphSources[0].builtin;
    const subject=fixture('Test trim Cog'),pin='9'.repeat(64),tickets=[];
    subject.nodes.push({...subject.nodes[0],id:'trim',label:'Trim',kind:'script',config:{op:'trim',arg:''}});
    subject.edges.push({from:'item',to:'trim',port:'title',type:'text',when:'always'});
    const item={pin,name:subject.name,version:subject.version,kind:'script',favorite:false};
    add(subject,pin);
    const items=new Map([[pin,item]]);
    env.CogShelf={metadata:()=>({items}),reload:async()=>{},terms:()=>item.name,category:()=>'Transform',
      describe:()=>'title → text',requirements:()=>'Local',readiness(){},
      useSaved(id,mode,live,g){assert.equal(id,pin);assert.equal(g,subject);tickets.push([mode,live]);}};
    const api=run('api'),ops=[];
    env.localAPI=async op=>{
      ops.push(op);
      if(op==='library-origins')return {items:[{pin,source:'Private catalog',registry:'alias',name:'x',
        version:'1.0.0',sourceID:'5'.repeat(64),digest:'6'.repeat(64)}]};
      return api(op);
    };
    await run('api=localAPI; libraryModal()');
    search('5'.repeat(64));
    assert.equal(rows().length,1);
    assert.match(get('graphPreview').html,/Source ID <code>5{64}/);
    await get('libInsert').click();
    await get('libCopy').click();
    assert.deepEqual(tickets.map(([mode,live])=>[mode,live()]),[['starts',false],['edit',true]]);
    search('Other');search(pin);
    assert.equal(tickets[1][1](),false,'Changing and reselecting cancels the original copy');
    await get('openSelected').click();
    assert.equal(tickets[2][0],'design');
    assert.equal(tickets[2][1](),true);
    await run('closeModal()');
    assert.equal(tickets[2][1](),false);
    assert.deepEqual(ops,['bootstrap','library-origins']);
    delete env.CogShelf;
    data.graphSources.pop();data.graphs.pop();data.savedPins.pop();
    await run('api=originalApi; libraryModal()');
    search('Other');
    run("builderUpdate={pending:true}");
    await get('openSelected').click();await get('blank').click();
    assert.deepEqual(effects,[],'No pending Builder update may be silently discarded');
    run("builderUpdate=null");
  }
  add(fixture('Invalid ID'),'D'.repeat(64));
  add(fixture('Short ID'),'e'.repeat(63));
  await run('libraryModal()');
  for(const query of ['Invalid ID','Short ID']){
    search(query);
    assert.equal(rows().length,1);
    assert.doesNotMatch(get('graphPreview').html,/<details[^>]*graphID/);
  }
  const chain=fixture('Coincident steps');
  chain.nodes.push({...chain.nodes[0],kind:'human',id:'next'});
  chain.edges.push({from:'item',to:'next'});
  add(chain,'f'.repeat(64));
  await run('libraryModal()');
  search('Coincident');
  const preview=get('graphPreview').html;
  assert.equal(new Set([...preview.matchAll(/<rect class="(?:step|terminal)" x="([^"]+)"/g)].map(m=>m[1])).size,2);
  assert.match(preview,/2 steps · 1 connection/);
  assert.match(preview,/<path d="M/);
  // Same name and version, different saves within a minute. The comparison
  // must survive filtering by ID and must not include the prompt or child pin.
  const time=Date.UTC(2026,4,6,9,10,12);
  function savedCopy(pin,child,modified,version='1.0.0'){
    const g=fixture('Two saves',version);
    g.nodes.push({id:'part',kind:'cycle',config:{pin:child},out:'text',label:'Part'});
    g.packages[child]=fixture('Nested');
    g.edges.push({from:'item',to:'part',port:'item'});
    add(g,pin.repeat(64));
    data.graphSources.at(-1).modified=modified;
    return g;
  }
  savedCopy('1','7'.repeat(64),time);
  const second=savedCopy('2','8'.repeat(64),time+17000);
  savedCopy('3','9'.repeat(64),null,'2.0.0');
  await run('libraryModal()');
  search('Two saves');
  assert.doesNotMatch(get('graphPreview').html,/snapshotChange/,'No date for the highest version');
  const selector=get('snapshotChoice1');
  assert.ok(selector&&!get('versionPick'),'One picker for mixed versions and close saves');
  selector.onchange({target:selector});
  const stamp=new Intl.DateTimeFormat(undefined,{year:'numeric',month:'short',day:'numeric',
    hour:'numeric',minute:'2-digit',second:'2-digit'});
  const panel=()=>get('graphPreview').html;
  assert.ok(panel().includes(stamp.format(time+17000)));
  assert.ok(panel().includes(stamp.format(time)));
  assert.match(panel(),/Pinned Cycle changed/);
  assert.doesNotMatch(panel(),/7{64}|8{64}/);
  search('2'.repeat(64));
  assert.match(panel(),/Pinned Cycle changed/);
  assert.ok(panel().includes('2'.repeat(64)));
  search('1'.repeat(64));
  assert.doesNotMatch(panel(),/snapshotChange/);
  search('Two saves');
  await get('openSelected').click();
  assert.equal(effects.pop()[1],second);

  // Two exact-name saves in one second must be distinguishable without
  // opening a menu, revealing input text or guessing from a short hash.
  const closePin='ab'.repeat(31);
  function nearby(num,ms,arg){
    const g=fixture('Garden signs');
    g.nodes.push({id:'find',label:'Find',kind:'check',out:'text',config:{op:'contains',arg}});
    g.edges.push({from:'item',to:'find',port:'item'});
    add(g,closePin+num);
    data.graphSources.at(-1).modified=time+ms;
    return g;
  }
  const priorSign=nearby('01',21,'private earlier phrase');
  const laterSign=nearby('02',89,'private later phrase');
  await run('libraryModal()');
  search('Garden signs');
  const shortStamp=new Intl.DateTimeFormat(undefined,{year:'numeric',month:'short',day:'numeric',
    hour:'numeric',minute:'2-digit',second:'2-digit',fractionalSecondDigits:3});
  const pair=()=>panel().split('<details')[0];
  assert.ok(pair().includes(shortStamp.format(time+21))&&pair().includes(shortStamp.format(time+89)));
  assert.match(pair(),/Search text changed/);
  assert.ok(!pair().includes(closePin.slice(0,12)));
  assert.doesNotMatch(panel(),/private (earlier|later)/);
  assert.match(pair(),/id="snapshotChoice0"[^>]* checked/);
  const earlier=get('snapshotChoice1');
  earlier.onchange({target:earlier});
  assert.equal(document.activeElement,get('snapshotChoice1'));
  assert.ok(get('graphStatus').textContent.includes(shortStamp.format(time+21)));
  assert.ok(!get('graphStatus').textContent.includes(closePin.slice(0,12)));
  assert.match(pair(),/id="snapshotChoice1"[^>]* checked/);
  assert.ok(panel().indexOf(closePin+'01')<panel().indexOf(closePin+'02'));
  await get('openSelected').click();
  assert.equal(effects.pop()[1],priorSign);
  data.graphSources.at(-1).modified=time+21;
  await run('libraryModal()');
  search('Garden signs');
  assert.match(pair(),/Same time, order unknown/);
  assert.doesNotMatch(pair(),/Later|Earlier/);
  search(closePin+'02');
  assert.ok(!get('snapshotChoice0'));
  await get('openSelected').click();
  assert.equal(effects.pop()[1],laterSign);
  await run("chooseChild('cycle')");
  search('Garden signs');
  assert.ok(get('versionPick')&&!get('snapshotChoice0'),'Keep the Cycle picker unchanged');
  // A third save and older history must not hide close saves in a menu.
  const thirdSign=nearby('03',77,'private third phrase');
  const oldSign=nearby('04',-120000,'private archived phrase');
  await run('libraryModal()');
  search('Garden signs');
  const options=()=>get('snapshotOptions').querySelectorAll('input');
  assert.equal(options().length,4);
  assert.ok(!get('versionPick'));
  assert.ok(options().every(it=>it.type==='radio'&&it.name==='savedSnapshot'));
  assert.equal((pair().match(/ checked/g)||[]).length,1);
  assert.match(pair(),/Same time, order unknown/);
  assert.ok(pair().includes(shortStamp.format(time+77)));
  assert.doesNotMatch(panel(),/private (third|archived|earlier|later)/);
  const stale=options()[0];
  const archived=options()[3];
  archived.onchange({target:archived});
  assert.equal(document.activeElement,get('snapshotChoice3'));
  stale.onchange({target:stale});
  assert.match(pair(),/id="snapshotChoice3"[^>]* checked/);
  await get('openSelected').click();
  assert.equal(effects.pop()[1],oldSign);
  await run('libraryModal()');
  search('Garden signs');
  const tied=options()[2];
  tied.onchange({target:tied});
  assert.ok(panel().includes('Selected · #3'));
  assert.ok(panel().indexOf(closePin+'02')<panel().indexOf(closePin+'04'));
  await get('openSelected').click();
  assert.equal(effects.pop()[1],laterSign);
  await run('libraryModal()');
  search('Garden signs');
  await get('openSelected').click();
  assert.equal(effects.pop()[1],thirdSign);
  const newerCopy=savedCopy('4','8'.repeat(64),time+22000);
  newerCopy.nodes[1].label='Unpublished detail';
  newerCopy.nodes[1].x=100;
  await run('libraryModal()');
  search('4'.repeat(64));
  assert.match(panel(),/Labels changed · Layout changed/);
  assert.doesNotMatch(panel().match(/class="snapshotChange".*?<\/div>/s)[0],/Unpublished detail/);
  const changed=savedCopy('5','8'.repeat(64),time+26000);
  changed.nodes[1].kind='human';
  changed.nodes[1].config={prompt:'Private prompt'};
  const edited=savedCopy('6','8'.repeat(64),time+29000);
  edited.nodes[1].kind='human';
  edited.nodes[1].config={prompt:'Updated private prompt'};
  await run('libraryModal()');
  search('6'.repeat(64));
  assert.match(panel(),/Step settings changed/);
  assert.doesNotMatch(panel(),/private prompt/i);
  // A missing timestamp cannot outrank a valid pre-epoch time at the same version.
  add(fixture('No time'),'a1'.repeat(32));
  const dated=fixture('No time');
  add(dated,'b1'.repeat(32));
  data.graphSources.at(-1).modified=-1000;
  await run('libraryModal()');
  search('No time');
  await get('openSelected').click();
  assert.equal(effects.pop()[1],dated);

  // An omitted source cannot lend its neighbor a date or hide that neighbor.
  const left=fixture('Before gap'),right=fixture('After gap');
  add(left,'d'.repeat(64));
  add(right,'e'.repeat(64));
  data.graphSources.at(-1).modified=time;
  data.graphSources.splice(-2,1);
  await run('libraryModal()');
  search('Before gap');
  assert.ok(panel().includes('d'.repeat(64)));
  assert.doesNotMatch(panel(),/Modified|e{64}/);
  search('After gap');
  assert.ok(panel().includes('e'.repeat(64)));
  assert.ok(panel().includes(stamp.format(time)));
  await get('openSelected').click();
  assert.equal(effects.pop()[1],right);

  const delayed=run('libraryModal()');
  run(`modal('New edit','<input id="editing">')`);
  await delayed;
  assert.ok(get('editing'),'A late response must preserve a newer dialog');
  assert.deepEqual(effects,[]);
  // The legacy snapshot can be viewed, but saving it requires a real phrase.
  const legacy=fixture('Old filter');
  legacy.nodes.push({...legacy.nodes[0],id:'check',kind:'check',config:{op:'contains',arg:'\u001c\u0085'}});
  legacy.edges.push({from:'item',to:'check',port:'text'});
  const original=JSON.stringify(legacy),pin='d4'.repeat(32);
  add(legacy,pin);
  const secondBroken=JSON.parse(original);
  secondBroken.name='Second filter';
  Object.assign(secondBroken.nodes[1],{kind:'script',out:'boolean',label:'<Find>'});
  add(secondBroken,'d5'.repeat(32));
  const valid=fixture('Second filter','2.0.0');
  add(valid,'d6'.repeat(32));
  await run('libraryModal()');
  search('Second filter');
  assert.doesNotMatch(panel(),/Fill in Text to find/);
  assert.doesNotMatch(get('graphStatus').textContent,/Needs search text/);
  assert.match(panel(),/v1.0.0 · Needs search text/);
  const versions=get('versionPick');
  versions.value=versions.children[1].value;
  versions.onchange({target:versions});
  assert.match(panel(),/Fill in Text to find for “&lt;Find&gt;”/);
  assert.match(get('graphStatus').textContent,/Second filter.*Needs search text/);
  assert.equal(get('openSelected').disabled,false);
  await get('openSelected').click();
  assert.equal(effects.pop()[1],secondBroken);
  assert.equal(get('modal').open,false);
  await run("chooseChild('cycle')");
  search(pin);
  assert.equal(get('openSelected').disabled,true);
  search('d6'.repeat(32));
  assert.equal(get('openSelected').disabled,false);
  assert.doesNotMatch(panel(),/Fill in Text to find/);
  await run('libraryModal()');
  search(pin);
  assert.match(panel(),/Make a Copy to fix it/);
  await get('copyListed').click();
  assert.match(get('content').html,/Open unsaved copy/);
  get('copyName').value='OLD FILTER';get('copyName').oninput();
  assert.equal(get('makeCopy').disabled,true);
  get('copyName').value='New filter';get('copyName').oninput();
  for(const flag of ['snapshot','locked','saving','repair','inspectorDraft','preparingBuilder']){
    run(flag+'=true');
    await get('makeCopy').click();
    run(flag+'=null');
    assert.ok(get('modal').open,flag);
    assert.deepEqual(effects,[]);
  }
  run('revision++');
  await get('makeCopy').click();
  assert.deepEqual(effects,[],'A stale copy dialog must leave the editor alone');
  assert.match(get('nameNotice').textContent,/Cycle changed/);
  await get('cancelCopy').click();
  search(pin);
  await get('copyListed').click();
  for(const id of ['mode','thread','save','cfg-arg']){
    const el=new Element('input');el.id=id;el.parentNode=root;root.children.push(el);
  }
  run(`
    loadGraph=realLoad;
    queueDraftCheck=fit=render=()=>{};
    renderChrome=()=>{$("save").disabled=saving;};
    notify=message=>effects.push(message);
    api=async(op,payload)=>{
      effects.push(op);
      if(op==='copy-graph'){
        if(payload.originalName!=='Old filter')throw Error('Missing original name');
        if(payload.name===payload.originalName) throw Error('Name conflict');
        if(!payload.graph.nodes[1].config.arg.includes('real'))throw Error('Needs a phrase');
      }
      return {digest:'f'.repeat(64)};
    };
  `);
  await get('makeCopy').click();
  assert.equal(effects.length,1);
  assert.match(effects.pop(),/Unsaved copy/);
  assert.equal(run('graph.name'),'Old filter copy');
  assert.equal(run('dirty()&&!locked&&selection==="check"&&!past.length&&!future.length'),true);
  assert.equal(document.activeElement,get('cfg-arg'));
  assert.equal(document.body.dataset.savedDigest,'');
  await assert.rejects(run('save()'),/Needs a phrase/);
  assert.equal(run('dirty()'),true);
  run("graph.nodes[1].config.arg='real';graph.name='Old filter'");
  await assert.rejects(run('save()'),/Name conflict/);
  assert.equal(document.body.dataset.savedDigest,'');
  await run("graph.name='New filter';save()");
  assert.equal(run('dirty()'),false);
  assert.equal(document.body.dataset.savedDigest,'f'.repeat(64));
  await run('save()');
  assert.deepEqual(effects.filter(x=>['copy-graph','save'].includes(x)),['copy-graph','copy-graph','copy-graph','save']);
  assert.equal(JSON.stringify(legacy),original);
  run("graph.nodes[1].kind='script';graph.nodes[1].config.arg='';GraphLibrary.duplicate()");
  assert.match(get('content').html,/Open unsaved copy/);
  await get('cancelCopy').click();
  run("graph.nodes[1].config.arg='\\ufeff';GraphLibrary.duplicate()");
  assert.match(get('content').html,/Save &amp; open copy/);
  effects.length=0;
  run("api=async op=>{effects.push(op);throw Error('Disk full');}");
  await get('makeCopy').click();
  assert.deepEqual(effects,['copy-graph','Disk full']);
  assert.ok(get('modal').open,'An ordinary write error cannot become a repair copy');
  console.log('Library picker passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
