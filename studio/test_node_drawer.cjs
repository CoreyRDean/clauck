'use strict';
// Real drawer gestures, placement, graph edits and undo. Fake the DOM and the Cycle chooser.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const handlers={},elements=new Map(),buttons=[];
let hit,focused;
class Element {
  constructor(id){
    this.id=id;
    if(id) elements.set(id,this);
    this.dataset={};this.isConnected=true;this.style={setProperty(){}};
    const set=new Set();
    this.classList={add:k=>set.add(k),remove:k=>set.delete(k),
      toggle:(k,on)=>{if(on??!set.has(k)){set.add(k);return true;}set.delete(k);return false;}};
  }
  set innerHTML(html){
    for(const [,kind,name] of html.matchAll(/data-insert="(\w+)" aria-label="Add ([^"]+)"/g)){
      const b=new Element();b.dataset.insert=kind;b.textContent=name;buttons.push(b);
    }
  }
  querySelectorAll(){return buttons;}
  querySelector(){return this;}
  setAttribute(k,v){this[k]=v;}
  setPointerCapture(id){this.pointer=id;}
  hasPointerCapture(id){return this.pointer===id;}
  releasePointerCapture(){delete this.pointer;}
  focus(){focused=this;}
  remove(){elements.delete(this.id);}
  contains(el){return el===this;}
  getBoundingClientRect(){return this.id==='stage'?{left:180,top:90}:{height:0};}
}
const get=id=>elements.get(id);
for(const id of ['nodeDrawer','drawerSize','insertStatus','modal','stage','work','compose','mode','intent','thread']) new Element(id);
get('stage').clientWidth=720;get('stage').clientHeight=580;
const document={body:{dataset:{},append:el=>elements.set(el.id,el)},createElement:()=>new Element(),
  getElementById:get,elementFromPoint:()=>hit};
const c=vm.createContext({document,location:{},sessionStorage:{getItem(){}},
  addEventListener:(name,fn)=>handlers[name]=fn,
  CycleEditor:{active:()=>false,track(){},reset(){},refresh(){},outputOf:()=> 'text'}});
c.window=c;
const run=code=>vm.runInContext(code,c);
for(const file of ['arrange','node_drawer','program','studio'])
  run(fs.readFileSync(__dirname+'/web/'+file+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  notify=message=>{throw Error(message);};
  render=()=>NodeDrawer.update(); transform=()=>{}; queueDraftCheck=()=>{};
  api=async op=>{throw Error('Unexpected operation '+op);};
  NodeDrawer.init();
`);
const find=kind=>buttons.find(b=>b.dataset.insert===kind);
const mouse=(x,y)=>({button:0,pointerId:1,isPrimary:true,clientX:x,clientY:y,detail:1,
  preventDefault(){this.blocked=true;},stopImmediatePropagation(){}});
async function begin(kind){
  const start=mouse(30,225);
  handlers.pointerdown(start);
  await find(kind).onpointerdown(start);
  hit=get('stage');
  handlers.pointermove(mouse(470,330));
}
async function up(kind){
  const e=mouse(470,330);
  await handlers.pointerup(e);
  handlers.click(e);
  if(!e.blocked) await find(kind).onclick(e);
}
(async()=>{
  assert.deepEqual(buttons.map(b=>b.dataset.insert).sort(),Array.from(run('Object.keys(kinds).filter(k=>k!==\'repeat\').sort()')));
  find('input').onkeydown({key:'ArrowDown',preventDefault(){}});
  assert.equal(focused,find('script'));
  find('script').onkeydown({key:'End',preventDefault(){}});
  assert.equal(focused,find('cycle'));
  assert.equal(find('loop').textContent,'Loop');
  assert.equal(find('repeat'),undefined);
  run('view={x:10,y:-40,z:2}');
  await begin('input');
  assert(get('nodePreview'));
  await up('input');
  assert(!get('nodePreview'));
  assert.equal(run('graph.nodes.length'),1);
  assert.equal(run('current().x'),36);
  assert.equal(run('current().y'),81);
  assert.equal(run('past.length'),1);
  run('travel(past,future)');
  assert.equal(run('graph.nodes.length'),0);
  run('travel(future,past)');
  assert.equal(run('current().kind'),'input');
  for(const kind of ['agent','agent','human','review','check','script','halt','dynamic','program']){
    const count=run('graph.nodes.length');
    await find(kind).onclick({detail:0});
    assert.equal(run('graph.nodes.length'),count+1);
    assert.equal(run('current().kind'),kind);
    assert.equal(focused,find(kind));
    assert.equal(run('past.length'),count+1);
  }
  assert.equal(run('new Set(graph.nodes.map(n=>n.id)).size'),10);
  const inserted=JSON.parse(run("JSON.stringify(graph.nodes.find(n=>n.kind==='dynamic'))"));
  assert.equal(inserted.out,'array');
  assert.equal(inserted.label,'Dynamic Cycle');
  assert.ok(inserted.config.goal.trim());
  assert.deepEqual(inserted.config,{generator:'folders',goal:inserted.config.goal,guidance:'',
    maxSteps:34,maxIterations:0,allowInference:false,allowScripts:false,allowHalt:false});
  assert.equal(run("graph.nodes.find(n=>n.kind==='halt').out"),'none');
  assert.equal(run("graph.nodes.find(n=>n.kind==='halt').config.mode"),'soft');
  assert.equal(run('current().config.language'),'bash');
  assert.equal(run('current().label'),'Script');
  const before=run('JSON.stringify(graph)');
  for(const cancel of [()=>hit=get('work'),()=>handlers.keydown({...mouse(0,0),key:'Escape'}),
    ()=>handlers.pointercancel(mouse(0,0)),()=>handlers.blur(),()=>run('revision++'),
    ()=>run('epoch++'),()=>run('locked=true;render()')]){
    await begin('agent');
    cancel();
    await up('agent');
    assert(!get('nodePreview'));
    assert.equal(run('JSON.stringify(graph)'),before);
  }
  assert(get('nodeDrawer').hidden);
  await find('input').onclick({detail:0});
  assert.equal(run('JSON.stringify(graph)'),before);
  run('locked=false;snapshot={};render()');
  assert(get('nodeDrawer').hidden);
  run('snapshot=null;outline=true;render()');
  assert(get('nodeDrawer').hidden);
  run('outline=false;render();view={x:10,y:-40,z:2}');
  assert(!get('nodeDrawer').hidden);
  c.GraphLibrary={show:(kind,query,placement)=>{
    c.pinKind=kind;c.placement=placement;
    run("newNode(pinKind,'fake',{...empty(),name:'Child'},placement)");
  }};
  await begin('cycle');
  await up('cycle');
  assert.equal(run('current().x'),36);
  assert.equal(run('current().y'),81);
  assert.equal(run('current().config.pin'),'fake');
  run('travel(past,future)');
  assert.equal(run('JSON.stringify(graph)'),before);
  await begin('loop');
  await up('loop');
  assert.equal(c.pinKind,'repeat');
  assert.equal(run('current().kind'),'repeat');
  assert.equal(run('current().config.limit'),2);
  assert.equal(run('current().x'),36);
  assert.equal(run('current().y'),81);
  assert.equal(focused,find('loop'));
  run('travel(past,future)');
  assert.equal(run('JSON.stringify(graph)'),before);
  await find('loop').onclick({detail:0});
  assert.equal(run('current().kind'),'repeat');
  assert.equal(c.placement.position,undefined);
  console.log('Drawer placement, cancellation, repeated insertion, read-only views and undo passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
