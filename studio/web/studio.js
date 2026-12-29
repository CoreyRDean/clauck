'use strict';
if(location.hash){
  sessionStorage.setItem('studio',location.hash.slice(1));
  history.replaceState(null,'',location.pathname);
}
const sessionHeaders={'X-Studio-Session':sessionStorage.getItem('studio')||''};
const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[c]);
const json = value => JSON.stringify(value, null, 2);
const copy = value => JSON.parse(JSON.stringify(value));
const same = (a,b) => JSON.stringify(a) === JSON.stringify(b);
const slug = /^[a-zA-Z][a-zA-Z0-9_-]{0,47}$/;
const types = ['text','object','boolean','number','array'];
const kinds = {
  input: ['Run input', {}],
  script: ['Transform values', {op:'upper',arg:''}],
  agent: ['Generate fields', {prompt:'',fields:['text']}],
  review: ['Assess an agent', {criteria:[''],target:''}],
  check: ['Assert a condition', {op:'nonempty',arg:''}],
  loop: ['Repeat a transform', {op:'trim',arg:'',limit:3,until:''}],
  human: ['Wait for approval', {prompt:''}],
  cycle: ['Pinned graph', {pin:''}],
  repeat: ['Repeat a pinned graph', {pin:'',limit:2}]
};
const ops = {
  script:'identity join upper lower trim collect bundle documents dependencies program field contains equals count fixture template',
  check:'nonempty contains equals sources schema', loop:'upper lower trim append'
};
const paths = {
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6',
  copy:'M4 15H3V3h12v2M8 8h13v13H8z',
  graph:'M3 9h6v6H3zM15 3h6v6h-6zM15 15h6v6h-6zM9 12h3V6h3m-3 6v6h3',
  folder:'M2 6a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2z',
  list:'M4 6h1m4 0h11M4 12h1m4 0h11M4 18h1m4 0h11',
  plus:'M5 12h14M12 5v14',minus:'M5 12h14',close:'M6 6l12 12M18 6 6 18',
  fit:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
  undo:'M8 5l-5 5 5 5M3 10h11a6 6 0 0 1 6 6v2',
  redo:'M16 5l5 5-5 5m5-5H10a6 6 0 0 0-6 6v2',
  play:'M6 4l13 8-13 8z',save:'M4 3h12l5 5v13H3V3zM8 3v6h8V3M7 21v-7h10v7',
  code:'M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16',
  keys:'M2 5h20v14H2zM6 9h.1m4 0h.1m4 0h.1m4 0h.1M6 12h.1m4 0h.1m4 0h.1m4 0h.1M9 15h6',
  arrow:'M12 19V5M5 12l7-7 7 7',down:'M6 9l6 6 6-6',
  sliders:'M4 7h4m4 0h8M4 17h8m4 0h4M8 5h4v4H8zM12 15h4v4h-4z',
  pulse:'M2 12h5l3-9 4 18 3-9h5',
  spark:'M10 3Q11 12 19 13Q11 14 10 22Q9 14 1 13Q9 12 10 3M19 2v6m-3-3h6',
  input:'M3 12h13m-5-5 5 5-5 5M14 3h6v18h-6',
  check:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M8 12l3 3 5-6',
  review:'M12 2l8 3v6q0 7-8 11-8-4-8-11V5zM8 11l3 3 5-6',
  human:'M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21a8 7 0 0 1 16 0',
  loop:'M4 10V9a4 4 0 0 1 4-4h12l-3-3m3 3-3 3M20 14v1a4 4 0 0 1-4 4H4l3 3m-3-3 3-3',
  cycle:'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10'
};
paths.repeat = paths.loop;
paths.script = paths.code;
paths.agent = paths.spark;
function icon(name,size=16){
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
}
const tile = k => `<span class="tile ${esc(k)}">${icon(k,20)}</span>`;
const button = (id,label,cls='raised') => `<button id="${id}" class="${cls}">${esc(label)}</button>`;
const field = (id,label,value,choices) => `<label>${esc(label)}${Array.isArray(choices)
  ? `<select id="${id}">${choices.map(v=>`<option ${v===value?'selected':''} value="${esc(v)}">${esc(v||'None')}</option>`).join('')}</select>`
  : choices ? `<textarea id="${id}" rows="${choices}">\n${esc(value)}</textarea>`
  : `<input id="${id}" value="${esc(value)}">`}</label>`;
const showData = data => `<pre>${esc(json(data))}</pre>`;
const badge = status => `<span class="badge ${esc(status)}">${esc(status)}</span>`;
const empty = () => ({format:1,name:'Untitled graph',version:'1.0.0',nodes:[],edges:[],packages:{}});
const node = (id,g=graph) => g.nodes.find(n=>n.id===id);
const sink = g => g.nodes.find(n=>!g.edges.some(e=>e.from===n.id));
const unique = (base,used) => {
  let id=base;
  for(let i=2;used.includes(id);i++) id=base.slice(0,42)+'_'+i;
  return id;
};
function output(n,input){
  if(['agent','review'].includes(n.kind)||(n.kind==='human'&&n.config.form)) return 'object';
  if(n.kind==='loop') return 'text';
  if(n.kind==='script'){
    const op=n.config.op;
    if(op==='field'||op==='program') return n.out;
    if(op!=='identity') return ({contains:'boolean',equals:'boolean',count:'number',collect:'object',bundle:'object',documents:'object',dependencies:'object',fixture:'object'})[op]||'text';
  }
  return input||n.out;
}
function propagate(g){
  for(const n of g.nodes.filter(n=>n.kind==='review')){
    const links=g.edges.filter(e=>e.to===n.id);
    const subject=links.length===1?links[0]:links.find(e=>e.port==='artifact');
    n.config.target=subject&&node(subject.from,g)?.kind==='agent'?subject.from:'';
  }
  for(let i=0;i<g.nodes.length;i++){
    let changed=false;
    for(const n of g.nodes){
      const incoming=g.edges.find(e=>e.to===n.id);
      const type=output(n,['input','cycle','repeat'].includes(n.kind)?null:incoming?.type);
      if(n.out!==type){ n.out=type; changed=true; }
      for(const e of g.edges.filter(e=>e.from===n.id)){
        const sourceType=e.outlet?CycleEditor.wireType(e,g):type;
        if(!sourceType) continue;
        if(e.type!==sourceType){
          if(e.when!=='always'&&sourceType!=='boolean') continue;
          e.type=sourceType;changed=true;
        }
      }
    }
    if(!changed) break;
  }
}
function connect(g,from,to){
  if(!node(from,g)||!node(to,g)||node(to,g).kind==='input') throw Error('Choose a valid input.');
  const seen=new Set([to]);
  for(let i=0;i<g.nodes.length;i++) for(const e of g.edges) if(seen.has(e.from)) seen.add(e.to);
  if(seen.has(from)) throw Error('That wire would create a cycle.');
  const attached=g.edges.filter(e=>e.to===to);
  let port=unique(from,attached.map(e=>e.port));
  if(node(to,g).kind==='review'&&attached.length===1){
    const first=node(attached[0].from,g).kind==='agent';
    attached[0].port=first?'artifact':'context';
    port=first?'context':'artifact';
  }
  const ins=CycleEditor.ports(node(to,g),g).ins;
  if(ins.length>1){
    const free=ins.filter(p=>!attached.some(e=>e.port===p.id));
    const match=free.find(p=>p.id===from)||free.find(p=>p.out===node(from,g).out)||free[0];
    if(match) port=match.id;
  }
  g.edges.push({from,to,port,type:node(from,g).out,when:'always'});
  const dest=node(to,g);
  if(dest.kind==='review' && node(from,g).kind==='agent') dest.config.target=from;
  propagate(g);
}
function rename(g,id,next){
  if(!slug.test(next)||node(next,g)) throw Error('Use a unique ID starting with a letter, then letters, digits, _ or - (48 maximum).');
  node(id,g).id=next;
  for(const e of g.edges) for(const k of ['from','to']) if(e[k]===id) e[k]=next;
  for(const n of g.nodes) if(n.config.target===id) n.config.target=next;
}
function discardNode(g,id){
  g.nodes=g.nodes.filter(n=>n.id!==id);
  g.edges=g.edges.filter(e=>e.from!==id&&e.to!==id);
  for(const n of g.nodes) if(n.config.target===id){
    if(n.kind!=='review') delete n.config.target;
    else n.config.target='';
  }
}
function diff(a,b){
  const lines=[];
  function compare(x,y,path){
    if(same(x,y)) return;
    if(x && y && typeof x==='object' && typeof y==='object' && Array.isArray(x)===Array.isArray(y)){
      for(const k of new Set([...Object.keys(x),...Object.keys(y)])) compare(x[k],y[k],path?path+'.'+k:k);
    }else{
      if(x!==undefined) lines.push(['remove','− '+path+'  '+JSON.stringify(x)]);
      if(y!==undefined) lines.push(['insert','+ '+path+'  '+JSON.stringify(y)]);
    }
  }
  compare(a,b,'');
  return lines.map(([c,s])=>`<div class="mono ${c}">${esc(s)}</div>`).join('')||'<p>No changes</p>';
}
let edition=null, repair=null, builderUpdate=null;
let graph=empty(), saved='', selection=null, past=[], future=[], parents=[], locked=false;
let library=[], savedPins=[], runs=[], run=null, snapshot=null, polling, adapter='', runNode='';
let outline=false, tab='inspect', pending='', drag=null, view={x:0,y:0,z:1};
// The native host checks this before closing or replacing the session.
Object.defineProperty(window,'studioSavePending',{get:()=>saving});
let providerChoice={},providerDefault='',preparingBuilder=false;
let saving=false, messages=[], proposal=null, epoch=0, revision=0, builderEpoch=0, noticeTimer;
const current = () => typeof selection==='string'?node(selection):null;
const edge = () => typeof selection==='number'?graph.edges[selection]:null;
const dirty = () => saved!==JSON.stringify(graph);
const pinned = n => ['cycle','repeat'].includes(n?.kind);
const qualified = id => [...parents.map(p=>p.selection+(p.iteration?':'+p.iteration:'')),id].join('/');
function heldInside(key){
  if(!snapshot) return '';
  const children=Object.keys(run.states).filter(child=>child.startsWith(key+'/')||child.startsWith(key+':'));
  for(const status of ['waiting','uncertain','failed','running']){
    const match=children.find(child=>run.states[child].status===status);
    if(match) return match;
  }
  return '';
}
function visibleStatus(key){
  const state=run.states[key],child=state?.status==='ready'&&heldInside(key);
  if(child) return run.states[child].status;
  if(state?.status==='ready'){
    const eligible=run.trace?.[key]?.eligible;
    if(eligible==='blocked') return 'pending';
    if(eligible==='inactive') return 'inactive';
    if(run.callHold?.node===key) return 'limited';
  }
  return state?.status;
}
function displayState(n){
  if(!snapshot) return;
  const status=visibleStatus(qualified(n.id));
  return status?{status}:undefined;
}
const evidence = id => snapshot?run?.states[qualified(id)]:null;
function notify(message){
  clearTimeout(noticeTimer);
  const el=$('modal').open?$('error'):$('toast');
  el.textContent=message;
  el.hidden=false;
  noticeTimer=setTimeout(()=>el.hidden=true,6000);
}
let pendingWrites=0;
async function api(op,body){
  const write=body!==undefined&&!['inbox','read','updates','update-readiness','status','validate','build-check'].includes(op);
  if(write) pendingWrites++;
  try{return await requestStudio(op,body);}
  finally{if(write) pendingWrites--;}
}
async function requestStudio(op,body){
  const r=await fetch('/api/'+op,body===undefined?{headers:sessionHeaders}:{
    method:'POST',headers:{...sessionHeaders,'Content-Type':'application/json','X-Clauck':'1'},body:JSON.stringify(body)
  });
  const data=await r.json();
  if(!r.ok){
    const message=data.code?explain(data.code)+(data.attempted?' Check the run and account before retrying.':' No turn was sent.'):data.error;
    throw Object.assign(Error(message||r.statusText),{code:data.code,attempted:data.attempted,repair:data.repair});
  }
  return data;
}
function guard(fn){
  return async event=>{
    try{ await fn(event); }
    catch(error){ notify(error.message); }
  };
}
function click(id,fn){ $(id).onclick=guard(fn); }
function modal(title,body){
  lastTap=null; // A click before a dialog cannot start a subsequent double-click.
  $('modal').removeAttribute('aria-busy');
  $('modal').classList.remove('reader','designer','decisions','stacked','graphPicker','stepsDialog');
  $('content').oninput=null;
  $('heading').textContent=title;
  $('content').innerHTML='<p class="bad" id="error" role="alert" hidden></p>'+body;
  if(!$('modal').open) $('modal').showModal();
  else{
    $('heading').tabIndex=-1;
    $('heading').focus();
  }
  $('modal').scrollTop=0;
}
function closeModal(){
  $('content').oninput=null;
  $('modal').close();
  $('content').replaceChildren();
}
function mark(){return {graph:copy(graph),selection,repair:copy(repair)};}
function record(before){
  if(same(before.graph,graph)) return;
  past.push(before);
  if(past.length>100) past.shift();
  future=[];
  revision++;
  proposal=null;builderUpdate=null;
  queueDraftCheck();
  CycleEditor.track();
  if(Object.keys(graph.packages).some(pin=>!before.graph.packages[pin])) CycleEditor.refresh();
}
function edit(fn,refresh=true){
  if(locked) return;
  const before=mark();
  try{fn();}catch(error){graph=before.graph;selection=before.selection;render();throw error;}
  record(before);
  pending='';
  render(refresh);
}
function travel(from,to){
  if(locked||!from.length) return;
  to.push(mark());
  ({graph,selection,repair=null}=from.pop());
  builderUpdate=null;CycleEditor.reset();CycleEditor.refresh();CycleEditor.track();
  proposal=null;
  pending='';
  revision++;
  queueDraftCheck();
  render();
}
function context(){
  return {graph,saved,selection,past,future,locked,edition,repair,builderUpdate,view:{...view},messages,proposal,builderMode:$('mode').value,intent:$('intent').value};
}
function restore(c){
  ({graph,saved,selection,past,future,locked,edition,repair,builderUpdate,view,messages,proposal}=c);
  $('mode').value=c.builderMode;
  updateComposer();
  $('intent').placeholder=c.builderMode==='local'?'Try “Add a human gate”':'Describe a workflow or change…';
  $('intent').value=c.intent;
  switchScope();
}
function switchScope(){
  epoch++;
  queueDraftCheck();
  CycleEditor.reset();CycleEditor.refresh();
  pending='';
  $('thread').hidden=true;
  tab=snapshot?'runs':'inspect';
  if(snapshot) runNode=current()?qualified(selection):'';
  render();
}
function confirmedSnapshot(pin){
  document.body.dataset.savedDigest=pin;
  window.studioSaveFailed=false;
  window.webkit?.messageHandlers?.studioSnapshot?.postMessage(pin);
}
function loadGraph(g,readOnly=false,isSaved=true){
  if(!parents.length&&!snapshot) confirmedSnapshot(savedPins[library.indexOf(g)]||'');
  graph=copy(g);
  edition=repair=builderUpdate=null;
  saved=isSaved?JSON.stringify(graph):'';
  selection=graph.nodes[0]?.id??null;
  past=[];future=[];messages=[];proposal=null;
  locked=readOnly;
  $('mode').value=providerDefault||'local';
  updateComposer();
  $('intent').value='';
  switchScope();
  fit();
  if(!outline && view.z<.64 && current()){
    view.z=.92;
    view.x=42-current().x*view.z;
    view.y=bounds().h/2-(current().y+59)*view.z;
    transform();
  }
}
function select(value){
  if(snapshot) RunInspector.manual();
  CycleEditor.reset();
  selection=value;
  pending='';
  tab=snapshot?'runs':'inspect';
  if(snapshot) runNode=current()?qualified(selection):'';
  render();
}
function updateUndo(){
  $('undo').disabled=locked||!past.length;
  $('redo').disabled=locked||!future.length;
}
function renderChrome(){
  $('title').innerHTML='<span>'+esc(graph.name)+'</span>'+icon('down',13);
  $('status').textContent=repair?'Repair draft':edition?'New version':locked?(snapshot?'Run snapshot':'Pinned'):dirty()?'Unsaved':parents.length?'Saved · pin pending':'Saved';
  updateUndo();
  $('add').disabled=locked;
  $('save').disabled=locked||saving||!!repair;
  $('saveAs').disabled=locked||saving||!!parents.length||!!repair;
  $('start').disabled=locked||!!parents.length||!!repair;
  $('library').disabled=!!parents.length||!!snapshot;
  $('compose').hidden=locked;
  $('canvasTab').classList.toggle('active',!outline);
  $('outlineTab').classList.toggle('active',outline);
  $('canvasTab').setAttribute('aria-pressed',String(!outline));
  $('outlineTab').setAttribute('aria-pressed',String(outline));
  $('stage').hidden=$('zoom').hidden=outline;
  $('outline').hidden=!outline;
  const counts=graph.nodes.length+' node'+(graph.nodes.length===1?'':'s')+'  ·  '+graph.edges.length+' wire'+(graph.edges.length===1?'':'s');
  $('hint').textContent=pending?'Select an input · Esc to cancel':counts;
  const back=parents.length;
  $('crumbs').innerHTML=(back?button('back','‹ '+parents[back-1].graph.name,''):'')+
    (back?'<span class="cut">'+esc(graph.name)+' · '+(edition?'v'+esc(graph.version):locked?'Pinned':'Fork')+
      (parents[back-1].iteration?' · Round '+parents[back-1].iteration:'')+'</span>':'')+
    (back&&!snapshot?(locked&&!parents[back-1].locked?button('editVersion','Edit next version','primary')+button('fork','Fork to edit'):!locked&&!edition?button('repin','Pin to parent','primary'):''):'')+
    (repair?'<span class="bad cut" id="repairError">'+esc(repair.error)+'</span>'+button('undoRepair','Undo'):'')+
    (snapshot?button('return','Return to editor'):'');
  if(back) click('back',leaveChild);
  if($('fork')) click('fork',()=>{locked=false;graph=copy(graph);graph.name=(graph.name.slice(0,96)+' · fork '+crypto.randomUUID().slice(0,6));saved='';switchScope();});
  if($('editVersion')) click('editVersion',CycleEditor.editNext);
  if($('undoRepair')) click('undoRepair',()=>travel(past,future));
  if($('repin')) click('repin',repin);
  if(snapshot) click('return',exitRun);
}
function render(panel=true){
  renderChrome();
  draw();
  if(panel) renderPanel();
  if(!$('thread').hidden) thread();
}
function transform(){
  const {x,y,z}=view;
  $('world').style.transform='translate('+x+'px,'+y+'px) scale('+z+')';
  const grid=z<.35?88:z<.72?44:22;
  $('stage').style.backgroundSize=grid*z+'px '+grid*z+'px';
  $('stage').style.backgroundPosition=x+'px '+y+'px';
  $('scale').textContent=Math.round(100*z)+'%';
}
function bounds(){
  const w=$('stage').clientWidth||$('work').clientWidth;
  const h=($('stage').clientHeight||$('work').clientHeight-58)-(locked?60:135);
  return {w,h:Math.max(120,h)};
}
function fit(){
  const {w,h}=bounds();
  const xs=graph.nodes.map(n=>n.x),ys=graph.nodes.map(n=>n.y);
  if(!xs.length){view={x:0,y:0,z:1};transform();return;}
  const left=Math.min(...xs),top=Math.min(...ys);
  const width=Math.max(...xs)+208-left,height=Math.max(...ys)+118-top;
  const z=Math.max(.05,Math.min(1.08,(w-68)/width,(h-44)/height));
  view={z,x:(w-width*z)/2-left*z,y:(h-height*z)/2-top*z};
  transform();
}
function zoom(z,x=bounds().w/2,y=bounds().h/2){
  z=Math.max(.05,Math.min(2.5,z));
  view={x:x-(x-view.x)*z/view.z,y:y-(y-view.y)*z/view.z,z};
  transform();
}
function point(e){
  const r=$('stage').getBoundingClientRect();
  return {x:(e.clientX-r.left-view.x)/view.z,y:(e.clientY-r.top-view.y)/view.z};
}
function curve(a,x,y){
  const start=a.x+208,top=a.y+59,d=Math.max(32,Math.abs(x-start)*.46);
  return 'M'+start+' '+top+' C'+(start+d)+' '+top+' '+(x-d)+' '+y+' '+x+' '+y;
}
function connectionPath(a,b,offset=0){
  const x=a.x+208,y=a.y+59,to=b.y+59;
  if(offset&&b.x>x){
    const mid=(x+b.x)/2,level=(y+to)/2+offset,gap=Math.min(40,(b.x-x)*.36);
    return `M${x} ${y} C${x+gap} ${y} ${mid-gap/2} ${level} ${mid} ${level} S${b.x-gap} ${to} ${b.x} ${to}`;
  }
  if(x>b.x && Math.abs(y-to)>155){
    const sign=Math.sign(to-y),mid=(y+to)/2;
    return 'M'+x+' '+y+' h12 q12 0 12 '+(12*sign)+' V'+(mid-12*sign)+
      ' q0 '+(12*sign)+' -12 '+(12*sign)+' H'+(b.x-12)+' q-12 0 -12 '+(12*sign)+
      ' V'+(to-12*sign)+' q0 '+(12*sign)+' 12 '+(12*sign)+' H'+b.x;
  }
  if(x+40<b.x&&graph.nodes.some(n=>n!==a&&n!==b&&n.x>x&&n.x<b.x&&
      Math.abs(n.y+59-(y+to)/2)<84)){
    const mid=Math.min(a.y,b.y)-32;
    return 'M'+x+' '+y+' C'+(x+36)+' '+y+' '+(x+12)+' '+mid+' '+(x+50)+' '+mid+
      ' H'+(b.x-50)+' C'+(b.x-12)+' '+mid+' '+(b.x-36)+' '+to+' '+b.x+' '+to;
  }
  return curve(a,b.x,to);
}
function wires(){
  $('wires').innerHTML=graph.edges.map((e,i)=>{
    const a=node(e.from),b=node(e.to);
    if(!a||!b) return '';
    const peers=graph.edges.filter(w=>w.from===e.from&&w.to===e.to);
    const offset=(peers.indexOf(e)-(peers.length-1)/2)*Math.min(58,300/peers.length);
    const d=connectionPath(a,b,offset);
    const text=[e.outlet,e.when==='always'?'':e.when].filter(Boolean).join(' · ');
    const width=Math.floor((b.x-a.x-212)/7);
    const label=e.outlet&&width>=3&&text.length>width?text.slice(0,width-1)+'…':text;
    const related=selection===e.from||selection===e.to;
    const source=evidence(e.from+(e.outlet?'/'+e.outlet:''));
    const active=source?.status==='completed'&&(e.when==='always'||String(source.output)===e.when.replace(/^only-/,''));
    return `<g data-edge="${i}" class="${selection===i?'selected':related?'related':''} ${active?'traversed':''} ${CycleEditor.issuesFor(e)?'brokenWire':''}"><title>${esc(e.from+(e.outlet?'.'+e.outlet:'')+' → '+e.to+'.'+e.port+' · '+e.when)}</title>
      <path class="link" d="${d}"/><path class="hit" d="${d}"/>
      <text text-anchor="middle" x="${(a.x+208+b.x)/2}" y="${(a.y+b.y)/2+53+offset}">${esc(label)}</text></g>`;
  }).join('')+'<path class="preview" id="preview"/>';
}
function draw(){
  transform();
  wires();
  const selectedWire=edge();
  if(selectedWire) $('stage').setAttribute('aria-description','Selected connection: '+selectedWire.from+' → '+selectedWire.to+'.'+selectedWire.port+' · '+selectedWire.when);
  else $('stage').removeAttribute('aria-description');
  $('nodes').innerHTML=graph.nodes.map(n=>{
    const state=displayState(n);
    const update=CycleEditor.next(n),isMember=CycleEditor.chosen(n.id);
    const child=pinned(n)?graph.packages[n.config.pin]:null;
    const desc=child?(n.kind==='repeat'?n.config.limit+'× ':'')+'v'+child.version+' · '+child.nodes.length+' nodes · '+n.config.pin.slice(0,7):n.config.prompt||Steps.action(n)||n.config.criteria?.join(' · ')||kinds[n.kind][0];
    return `<div role="button" tabindex="0" aria-pressed="${selection===n.id}" aria-label="${esc(n.label+' '+Steps.label(n)+(state?' · '+state.status:'')+(update?' · update available':'')+(isMember?' · selected for packaging':''))}" data-node="${esc(n.id)}" class="node ${esc(n.kind)} ${esc(state?.status||'')} ${selection===n.id?'selected':''} ${isMember?'member':''}" style="left:${Number(n.x)}px;top:${Number(n.y)}px">
      ${update?`<span class="updatePill">Update · v${esc(update.version)}</span>`:''}
      <div class="nodeHead">${tile(n.kind)}<div class="cut"><div class="kicker">${esc(Steps.label(n))}</div><strong class="cut">${esc(n.label)}</strong></div></div>
      <div class="desc cut">${esc(desc)}</div>
      <div class="row foot"><span class="cut">${state?badge(state.status):esc(n.id)}</span><span>${esc(n.out)} →</span></div>
      ${n.kind!=='input'?'<span class="port in" title="Input"></span>':''}
      <span class="port out ${pending===n.id?'armed':''}" title="Connect output"></span></div>`;
  }).join('');
  if(!graph.nodes.length) $('nodes').innerHTML='<p style="width:240px;margin:40px">Add a node or describe a graph below.</p>';
  if(outline){
    $('outline').innerHTML='<h2>Nodes</h2>'+
      (graph.nodes.length?'':'<p>Add a node or describe a graph below.</p>')+graph.nodes.map(n=>
      `<button class="item ${selection===n.id?'active':''} ${CycleEditor.chosen(n.id)?'member':''}" aria-pressed="${selection===n.id}" data-node="${esc(n.id)}">${tile(n.kind)}<span class="grow cut">${esc(n.label)}</span><small>${esc(Steps.label(n))} · ${esc(n.out)}</small>${CycleEditor.next(n)?'<b>Update available</b>':''}${displayState(n)?badge(displayState(n).status):''}</button>`
    ).join('')+'<hr><h2>Wires</h2>'+graph.edges.map((e,i)=>
      `<button class="item ${selection===i?'active':''} ${CycleEditor.issuesFor(e)?'brokenWire':''}" aria-pressed="${selection===i}" data-edge="${i}">${esc(e.from+(e.outlet?'.'+e.outlet:'')+' → '+e.to+'.'+e.port)}<span class="grow"></span>${esc(e.when)}</button>`
    ).join('');
  }
}
function wire(from,to){
  edit(()=>{connect(graph,from,to);selection=graph.edges.length-1;});
}
function focusSelection(){
  const el=$(outline?'outline':'nodes').querySelector('.selected,.active');
  if(el) el.focus({preventScroll:true});
  else if(!outline) $('stage').focus({preventScroll:true});
  if(outline) el?.scrollIntoView({block:'nearest'});
  else if(current()){
    const {w,h}=bounds(),n=current();
    const x=view.x+n.x*view.z,y=view.y+n.y*view.z;
    if(x<0||x+208*view.z>w||y<0||y+118*view.z>h){
      view.x=w/2-(n.x+104)*view.z;
      view.y=h/2-(n.y+59)*view.z;
      transform();
    }
  }
}
function rewire(index,from,to,changes={}){
  const prev=graph.edges[index];
  const next={...prev,from,to,...changes};
  if(!slug.test(next.port)||graph.edges.some(a=>a!==prev&&a.to===to&&a.port===next.port))
    throw Error('Use a unique input name for this destination.');
  // Check reachability with the old wire removed.
  graph.edges.splice(index,1);
  connect(copy(graph),from,to);
  if(from!==prev.from) delete next.outlet;
  next.type=CycleEditor.wireType(next)||node(from).out;
  if(next.type!=='boolean') next.when='always';
  if(node(to).kind==='review') node(to).config.target=node(from).kind==='agent'?from:'';
  graph.edges.splice(index,0,next);
  propagate(graph);
  selection=index;
}
function startPointer(e){
  if(e.button!==0||drag) return;
  e.preventDefault();
  const box=e.target.closest('[data-node]'),line=e.target.closest('[data-edge]');
  const id=box?.dataset.node;
  // Commit the inspector before replacing any of its controls.
  document.activeElement?.blur();
  if(id&&!node(id)) return;
  if(id&&CycleEditor.toggle(id)) return;
  if(line){select(Number(line.dataset.edge));return;}
  if(id&&pending&&!e.target.closest('.out')){
    const from=pending;
    pending='';
    wire(from,id);
    return;
  }
  const base={x:e.clientX,y:e.clientY,pointer:e.pointerId};
  if(id&&!locked&&e.target.closest('.in')){
    const matches=graph.edges.map((a,i)=>a.to===id?i:-1).filter(i=>i>=0);
    const index=matches.includes(selection)?selection:matches.length===1?matches[0]:null;
    if(index===null){
      select(id);
      notify(matches.length?'Select a wire before moving this end.':'Connect from a colored output.');
      return;
    }
    selection=index;
    pending=graph.edges[index].from;
    drag={...base,from:pending,index};
    render();
  }else if(id&&!locked&&e.target.closest('.out')){
    pending=id;
    drag={...base,from:id};
    renderChrome();draw();
  }else if(id){
    select(id);
    if(!locked) drag={...base,id,before:mark(),origin:{...node(id)}};
  }else{
    select(null);
    drag={...base,pan:{...view}};
  }
  $('stage').focus({preventScroll:true});
  if(drag) $('stage').setPointerCapture(e.pointerId);
}
function movePointer(e){
  if(!drag||drag.pointer!==e.pointerId) return;
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
  if(Math.hypot(dx,dy)<3&&!drag.moved) return;
  drag.moved=true;
  if(drag.pan){
    view.x=drag.pan.x+dx;view.y=drag.pan.y+dy;transform();
  }else if(drag.from){
    const p=point(e);
    $('preview').setAttribute('d',curve(node(drag.from),p.x,p.y));
  }else{
    const n=node(drag.id);
    n.x=Math.round(drag.origin.x+dx/view.z);
    n.y=Math.round(drag.origin.y+dy/view.z);
    const box=$('nodes').querySelector('.selected');
    box.style.left=n.x+'px'; box.style.top=n.y+'px';
    wires();
  }
}
let lastTap=null;
function endPointer(e){
  if(!drag||drag.pointer!==e.pointerId) return;
  const d=drag;
  drag=null;
  if(d.before) record(d.before);
  if(!d.moved&&d.id&&pinned(node(d.id))){
    const old=lastTap;
    lastTap={id:d.id,scope:epoch,time:e.timeStamp,x:d.x,y:d.y};
    if(old?.id===d.id&&old.scope===epoch&&e.timeStamp-old.time<420&&Math.hypot(d.x-old.x,d.y-old.y)<6){
      lastTap=null;enterChild();return;
    }
  }else lastTap=null;
  if(d.from&&d.moved){
    const target=document.elementFromPoint(e.clientX,e.clientY)?.closest('[data-node]');
    pending='';
    render();
    if(target){
      if(d.index!==undefined) edit(()=>rewire(d.index,d.from,target.dataset.node));
      else wire(d.from,target.dataset.node);
    }
  }else{
    if(d.index!==undefined) pending='';
    render();
  }
}
function cancelPointer(){
  if(drag?.before) graph=drag.before.graph;
  pending='';drag=null;render();
}
function newNode(kind,pin='',child=null){
  const id=unique(kind,graph.nodes.map(n=>n.id));
  const coords=[[60,160],[330,160],[600,60],[600,290],[870,160]];
  let [x,y]=coords[graph.nodes.length]||[Math.max(...graph.nodes.map(n=>n.x))+270,160];
  while(graph.nodes.some(n=>Math.abs(x-n.x)<222&&Math.abs(y-n.y)<132)) y+=160;
  const n={id,label:child?.name||kind[0].toUpperCase()+kind.slice(1),kind,x,y,out:'text',config:copy(kinds[kind][1])};
  if(child){n.config.pin=pin;n.out=CycleEditor.outputOf(child);}
  if(kind==='review') n.config.target=graph.nodes.find(a=>a.kind==='agent')?.id||'';
  n.out=output(n);
  tab='inspect';
  edit(()=>{if(child) graph.packages[pin]=copy(child);graph.nodes.push(n);selection=id;});
  closeModal();
  fit();
  $('label')?.select();
}
const palette=()=>Steps.palette();
const chooseChild=kind=>GraphLibrary.show(kind);
async function addChild(g,kind){
  const scope=epoch,rev=revision,control=$('openSelected');
  if(g.name===graph.name) throw Error('Make a separate copy before adding this graph to itself.');
  const {digest}=await api('pin',{graph:g});
  if(scope!==epoch||rev!==revision||!$('modal').open||control!==$('openSelected')) return;
  if(kind==='repeat'&&(g.nodes.filter(n=>n.kind==='input').length!==1||g.nodes.filter(n=>!g.edges.some(e=>e.from===n.id)).length!==1))
    throw Error('Repeat requires one input and one final node.');
  if(kind==='repeat' && g.nodes.find(n=>n.kind==='input').out!==sink(g).out)
    throw Error('Choose a graph that preserves its input type.');
  newNode(kind,digest,g);
}
function enterChild(iteration){
  if(snapshot) RunInspector.manual();
  const n=current();
  const g=graph.packages[n.config.pin];
  if(!g) throw Error('Missing pinned package.');
  const parent=context();
  if(snapshot && n.kind==='repeat'){
    if(!n.config.limit) throw Error('This run has no iterations. Inspect the definition in the editor.');
    parent.iteration=Number.isInteger(iteration)?iteration:1;
    if(parent.iteration<1||parent.iteration>n.config.limit) throw Error('Select an available round.');
  }
  parents.push(parent);
  loadGraph(g,true);
  focusSelection();
}
function leaveChild(){
  if(snapshot) RunInspector.manual();
  if(saving) return;
  if(!locked&&!confirm(dirty()?'Discard these edits? The parent will keep its previous pin.':
    'This fork is saved separately. Go back without updating the parent pin?')) return;
  restore(parents.pop());
  focusSelection();
}
async function pinUses(pin){
  const origin=$('uses'),rev=revision,scope=epoch;
  origin.disabled=true;
  try{
    const result=await api('consumers',{pin,graph});
    if(!origin.isConnected||rev!==revision||scope!==epoch||$('modal').open) return;
    const render=entry=>{
      const here=entry.digest===result.current;
      const tags=[here?'Open here':'',entry.saved?'Saved':'',entry.runs.length?entry.runs.length+' runs':''].filter(Boolean);
      return `<details ${here?'open':''}><summary>${esc(entry.name)} · ${esc(entry.version)} · ${entry.paths.length} uses</summary>
        <p>${esc(tags.join(' · '))}</p><div class="mono">${esc(entry.digest)}</div>
        ${entry.paths.map(path=>'<p class="mono">'+esc(path.join(' → '))+'</p>').join('')}
        ${entry.runs.map(r=>'<p>Run · '+esc(r.id)+' · '+esc(r.status)+'</p>').join('')}</details>`;
    };
    const entries=result.consumers.sort((a,b)=>Number(b.digest===result.current)-Number(a.digest===result.current));
    modal('Uses of this pin',`<p class="mono">${esc(pin)}</p>
      <p class="scope">${result.instances} references across ${entries.length} local graph versions. A fork changes only the parent step you repin. Saved versions and existing runs keep their pins.</p>
      ${result.warnings.length?'<p role="alert" class="bad">Incomplete results · '+result.warnings.length+' unreadable local records.</p>':''}
      <div class="reading" id="pinResults" tabindex="0">${entries.map(render).join('')}</div>
      <p>Includes the open graph, saved graphs and run snapshots in this workspace. Repeats count once per reference, even at zero. Other copies and registries are outside this search.</p>`);
    $('modal').classList.add('reader');
  }finally{if(origin.isConnected) origin.disabled=false;}
}
async function repin(){
  const scope=epoch,rev=revision;
  const {digest}=await api('pin',{graph});
  if(scope!==epoch||rev!==revision) return;
  const child=graph,parent=parents[parents.length-1],g=copy(parent.graph);
  const n=node(parent.selection,g),old=n.config.pin;
  n.config.pin=digest;
  n.out=CycleEditor.outputOf(child);
  g.packages[digest]=child;
  if(!g.nodes.some(a=>a.config.pin===old)) delete g.packages[old];
  propagate(g);
  await api('validate',{graph:g});
  if(scope!==epoch||rev!==revision) return;
  restore(parents.pop());
  edit(()=>graph=g);
  notify('Parent pin updated. Save to keep the change.');
}
function remove(){
  if(selection===null||locked) return;
  const at=typeof selection==='string'?graph.nodes.indexOf(current()):graph.nodes.length;
  edit(()=>{
    if(current()){
      const pin=current().config.pin;
      discardNode(graph,selection);
      if(pin&&!graph.nodes.some(n=>n.config.pin===pin)) delete graph.packages[pin];
    }else graph.edges.splice(selection,1);
    propagate(graph);
    selection=graph.nodes[Math.min(at,graph.nodes.length-1)]?.id??null;
  });
  if(current()) focusSelection();
  else $('add').focus();
}
// Update the preview as text changes, but group the entire edit into one undo.
function live(id,apply){
  const input=$(id);
  let before;
  input.oninput=()=>{
    if(locked) return;
    if(!before) before=mark();
    apply(input.value);
    proposal=null;
    revision++;
    render(false);
  };
  input.onblur=()=>{
    // Replacing the breadcrumbs on blur would drop a click on Pin to parent.
    if(before){record(before);before=null;updateUndo();}
  };
}
function bind(id,apply,refresh=false){
  $(id).onchange=guard(e=>{
    const focused=document.activeElement===e.target;
    try{edit(()=>apply(e.target.value),refresh);}
    finally{
      const replacement=$(id);
      if(focused&&replacement&&replacement!==e.target&&!replacement.disabled) replacement.focus();
    }
  });
}
function renderPanel(){
  $('inspectTab').classList.toggle('active',tab==='inspect');
  $('runsTab').classList.toggle('active',tab==='runs');
  $('inspectTab').setAttribute('aria-pressed',String(tab==='inspect'));
  $('runsTab').setAttribute('aria-pressed',String(tab==='runs'));
  const panel=$('panel');
  panel.scrollTop=0;
  if(tab==='runs'){runPanel();return;}
  if(CycleEditor.panel()) return;
  if(current()) inspectNode(current());
  else if(edge()) inspectWire(edge());
  else{
    panel.innerHTML='<h2>Graph settings</h2>'+field('name','Name',graph.name)+field('version','Version',graph.version)+
      '<hr><h3>Structure</h3><p>'+graph.nodes.length+' nodes · '+graph.edges.length+' wires · '+Object.keys(graph.packages).length+' packages</p>'+
      '<p>Drag from a colored output to another node. Select a wire to edit its input name or branch.</p>';
    live('name',v=>graph.name=v);
    live('version',v=>graph.version=v);
  }
  if(locked) panel.querySelectorAll('input,textarea,select,button.edit').forEach(el=>el.disabled=true);
}
function inspectWire(e){
  const source=node(e.from),issue=CycleEditor.issuesFor(e);
  const inputs=CycleEditor.ports(node(e.to)).ins;
  const choices=inputs.length>1?[...new Set([e.port,...inputs.map(p=>p.id)])]:null;
  $('panel').innerHTML='<h2>Connection</h2><p>'+esc(e.type)+' output</p>'+
    (issue?'<p class="bad">'+esc(issue)+'</p>':'')+
    field('from','Source',e.from,graph.nodes.map(n=>n.id))+CycleEditor.selectOutlet(e)+
    field('to','Destination',e.to,graph.nodes.filter(n=>n.kind!=='input').map(n=>n.id))+
    field('port','Input name',e.port,choices)+field('when','Follow wire',e.when,(e.type==='boolean'||e.when!=='always')?['always','true','false','only-true','only-false']:['always'])+
    (e.type==='boolean'?'<p>True or false joins the matching input with any others. Only-true or only-false skips the entire destination if the condition does not match.</p>':'')+
    '<hr>'+button('remove','Delete wire','danger edit');
  if($('outlet')) bind('outlet',v=>{
    if(v) e.outlet=v; else delete e.outlet;
    const type=CycleEditor.wireType(e);
    if(type!=='boolean'&&e.when!=='always') throw Error('Choose a Boolean output or explicitly change the branch first.');
    e.type=type;propagate(graph);
  },true);
  for(const k of ['from','to','port','when']) bind(k,v=>{
    if(k==='from'||k==='to'){
      rewire(selection,k==='from'?v:e.from,k==='to'?v:e.to);
    }else{
      if(k==='port'&&(!slug.test(v)||graph.edges.some(a=>a!==e&&a.to===e.to&&a.port===v)))
        throw Error('Use a unique input name for this destination.');
      e[k]=v;
      propagate(graph);
    }
  },true);
  click('remove',remove);
}
function inspectNode(n){
  const k=n.kind,c=n.config;
  const config=Object.keys(kinds[k][1]).filter(f=>!['arg','op'].includes(f)&&!(f==='fields'&&c.contract));
  const isContract=k==='agent'||(k==='check'&&c.op==='schema');
  if(k==='human') config.push('target','expiresAfter');
  if(['script','check'].includes(k)) config.push('target');
  const names={expiresAfter:'Decision window in seconds · optional',prompt:'Instructions',fields:'Output fields · one per line',
    criteria:'Criteria · one per line',limit:'Number of passes · 0 to 25',until:'Stop when text contains (optional)',target:k==='review'?'Agent to review':k==='human'?'Revision target':'On failure · return to agent'};
  const links=graph.edges.map((e,i)=>({e,i})).filter(({e})=>[e.from,e.to].includes(n.id));
  const targets=graph.nodes.filter(a=>a!==n&&a.kind==='agent').map(a=>a.id);
  const options={target:['',...targets],prompt:5,fields:3,criteria:4};
  const free=k==='input'||(k==='script'&&['field','program'].includes(c.op));
  $('panel').innerHTML=`<div class="row ${esc(k)}">${tile(k)}<div class="cut"><div class="kicker">${esc(Steps.label(n))}</div><h2 class="cut" id="nodeTitle">${esc(n.label)}</h2></div></div>
    ${CycleEditor.summary(n)}
    ${field('label','Label',n.label)}${field('id','Node ID',n.id)}
    ${field('out','Output type',n.out,types)}
    ${config.length?'<hr><div class="caps">Configuration</div>':''}
    ${Steps.summary(n)}
    ${config.map(key=>key==='pin'?'<pre>'+esc(c.pin)+'</pre>'+button('openChild','Open pinned graph')+button('uses','Find uses of this pin','item'):
      field('cfg-'+key,names[key],Array.isArray(c[key])?c[key].join('\n'):c[key],options[key])).join('')}
    ${k==='review'?'<p>Connect the author first. A second wire can supply evidence derived only from that artifact.</p>':''}
    ${isContract?Contracts.summary(n):''}
    ${k==='human'?Forms.summary(n):''}
    <hr><div class="caps">Connections · ${links.length}</div>
    ${links.map(({e,i})=>button('link'+i,(e.from===n.id?'→ '+e.to:'← '+e.from)+(e.outlet?' · '+e.outlet+' → ':' · ')+e.port,CycleEditor.issuesFor(e)?'item bad':'item')).join('')}
    ${locked?'':button('extractCycle','Package branch…','item edit extractLink')}
    ${locked?'':'<div class="row wrap">'+button('connect','Connect…','raised edit')+button('remove','Delete node','danger edit')+'</div>'}`;
  CycleEditor.mount(n);
  Steps.mount(n);
  $('out').disabled=!free;
  if(isContract) Contracts.mount(n);
  if(k==='human') Forms.mount(n);
  if(k==='review') $('cfg-target').disabled=true;
  live('label',v=>{n.label=v;$('nodeTitle').textContent=v;});
  bind('id',v=>{if(n.id!==v){rename(graph,n.id,v);selection=v;}},true);
  bind('out',v=>{n.out=v;propagate(graph);},true);
  for(const key of config){
    if(key==='pin'){
      click('openChild',enterChild);
      click('uses',()=>pinUses(c.pin));
      continue;
    }
    const update=['target','limit','expiresAfter'].includes(key)?bind:live;
    update('cfg-'+key,v=>{
      if(key==='target'&&!v&&k!=='review') delete c.target;
      else if(key==='expiresAfter'){
        if(!v) delete c.expiresAfter;
        else if(!/^\d+$/.test(v)||Number(v)<1||Number(v)>604800) throw Error('Choose 1 to 604800 seconds, or leave blank.');
        else c.expiresAfter=Number(v);
      }else if(key==='limit'){
        if(!/^\d+$/.test(v)||Number(v)>25) throw Error('Choose 0 to 25 iterations.');
        c.limit=Number(v);
      }else c[key]=Array.isArray(c[key])?v.split('\n'):v;
      propagate(graph);
    });
  }
  links.forEach(({i})=>click('link'+i,()=>select(i)));
  if(locked) return;
  click('remove',remove);
  click('connect',()=>{
    const ids=graph.nodes.filter(a=>a!==n&&a.kind!=='input').map(a=>a.id);
    if(!ids.length) throw Error('Add a destination node first.');
    modal('Connect '+n.label,field('dest','Destination',ids[0],ids)+button('make','Connect','primary'));
    click('make',()=>{wire(n.id,$('dest').value);closeModal();$('from')?.focus();});
  });
}
function pickFile(fn){
  $('file').value='';
  $('file').onchange=guard(async()=>{
    const file=$('file').files[0];
    if(file) await fn(await api('parse',{raw:await file.text()}));
  });
  $('file').click();
}
function jsonModal(){
  modal('Graph JSON',field('source','Graph and pinned packages',json(graph),16)+
    '<div class="row">'+button('export','Download JSON')+(locked?'':button('import','Import file')+button('replace','Apply JSON','primary'))+'</div>');
  $('source').className='mono';
  $('source').readOnly=locked;
  click('export',async()=>{
    const source=$('source'),raw=source.value;
    await api('parse',{raw});
    if(source!==$('source')||!$('modal').open||raw!==source.value) return;
    if(!confirm('Save this graph privately? It includes prompts and all pinned definitions. Check sharing rights and keep it out of shared folders.')) return;
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([raw],{type:'application/json'}));
    a.download=graph.name.replace(/[^a-z0-9_-]/gi,'_')+'.json';
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  });
  if(locked) return;
  click('import',()=>pickFile(g=>{$('source').value=json(g);}));
  click('replace',async()=>{
    const scope=epoch,editor=$('source'),raw=editor.value;
    const g=await api('parse',{raw});
    await api('validate',{graph:g});
    if(scope!==epoch||editor!==$('source')||!$('modal').open||raw!==editor.value) return;
    closeModal();
    tab='inspect';
    edit(()=>{graph=g;selection=null;});
    fit();
  });
}
async function bootstrap(){
  const data=await api('bootstrap');
  Contracts.route(data.route);
  Steps.documentNames(data.documentNames);
  GraphLibrary.receive(data.graphSources);
  providerChoice=data.provider||{};
  if(!providerDefault) providerDefault=providerChoice.configured?'codex':'local';
  library=data.graphs;savedPins=data.savedPins||[];RunInspector.receive(data);adapter=providerChoice.label||data.codex;
  updateComposer();
  if(data.warnings?.length) notify(data.warnings.join(' · '));
  return data;
}
const libraryModal=()=>GraphLibrary.show();
async function save(){
  if(locked||$('save').disabled) return;
  const scope=epoch,value=JSON.stringify(graph);
  saving=true;
  $('save').disabled=true;
  try{
    const prior=edition, parent=parents.at(-1);
    const {digest}=prior?await api('version-save',{graph,previous:prior}):await api('save',{graph});
    if(epoch===scope){
      saved=value;
      if(prior){
        if(value!==JSON.stringify(graph)) throw Error('Saved the earlier revision. Your later edits remain unsaved.');
        CycleEditor.changedVersion(graph,digest,node(parent.selection,parent.graph).config.pin);
        window.studioSaveFailed=false;
        return;
      }
      CycleEditor.remember(graph,digest);
      window.studioSaveFailed=false;
      if(!parents.length&&!snapshot) confirmedSnapshot(digest);
      notify('Saved locally · '+digest.slice(0,12));
    }
  }catch(error){
    if(epoch===scope) window.studioSaveFailed=true;
    throw error;
  }finally{saving=false;renderChrome();}
}
async function validate(){
  const rev=revision,scope=epoch;
  let result;
  try{result=await api('validate',{graph});}
  catch(error){
    if(scope===epoch&&rev===revision) modal('Check this graph','<pre class="bad">'+esc(error.message)+'</pre>');
    return;
  }
  const {effects,digest,plan}=result;
  if(scope!==epoch||rev!==revision) return;
  modal('Graph is valid',planSummary(plan)+'<h3>Required grants</h3><p>'+esc(effects.join(', ')||'None')+'</p><h3>SHA-256</h3><pre>'+esc(digest)+'</pre>');
}
// Compare execution consequences even when the model summary omits them.
function effectChanges(before,after){
  function inspect(scope){
    let calls=0;
    const stops=new Map();
    function visit(g,path){
      for(const n of g.nodes){
        const c=n.config, key=path+n.id;
        if(n.kind==='human'){
          const mode=c.form?.mode||'approval';
          stops.set(key,{mode,prompt:c.prompt,target:c.target,window:c.expiresAfter});
          if(['guided','adaptive'].includes(mode)) calls++;
        }
        if(n.kind==='agent') calls++;
        if(n.kind==='review') calls+=c.criteria.length;
        if(pinned(n)&&g.packages[c.pin]){
          const limit=n.kind==='repeat'?c.limit:1;
          for(let i=0;i<limit;i++) visit(g.packages[c.pin],key+(n.kind==='repeat'?':'+(i+1):'')+'/');
        }
      }
    }
    visit(scope,'');
    return {calls,stops};
  }
  const a=inspect(before),b=inspect(after);
  const updates=[];
  for(const k of new Set([...a.stops.keys(),...b.stops.keys()])){
    const left=a.stops.get(k),right=b.stops.get(k);
    if(same(left,right)) continue;
    const detail=left&&right&&left.mode===right.mode?'scope or revision settings changed':
      (left?.mode||'none')+' → '+(right?.mode||'removed');
    updates.push(`<li>${esc(k)} · ${esc(detail)}</li>`);
  }
  return `<div class="plan proposalPlan"><strong>Model turns per pass · ${a.calls} → ${b.calls}</strong>
    <div>Human gates · ${a.stops.size} → ${b.stops.size}</div>
    ${updates.length?`<ul>${updates.join('')}</ul>`:''}
    <p>${b.calls?'A new run needs permission to send data to a model. ':''}Applying only changes the editor.</p></div>`;
}
async function proposalLibrary(){
  if(parents.length||snapshot||locked) return;
  modal('Local proposals','<p id="findingProposals">Checking saved replies…</p>');
  const anchor=$('findingProposals');
  const {items,warnings}=await api('proposals',{});
  if(!anchor.isConnected) return;
  modal('Local proposals','<p>Up to 100 recent Codex previews. Open a proposal to compare it to its original graph without calling Codex.</p>'+
    warnings.map(w=>`<p class="bad">${esc(w)}</p>`).join('')+
    (items.length?items.map((e,i)=>`<button class="ticket item" id="proposal${i}">
      <span class="grow"><strong>${esc(e.name)}</strong><span class="teaser">${esc(e.summary)}</span></span>
      <small>${esc(new Date(e.time*1000).toLocaleDateString())}<br>${esc(e.receipt.slice(0,10))}</small></button>`).join(''):
     '<p>No local proposals yet. Use Codex in the builder to create one.</p>'));
  items.forEach((entry,i)=>click('proposal'+i,async()=>{
    const trigger=$('proposal'+i);
    const data=await api('proposal',{receipt:entry.receipt});
    if(!trigger.isConnected) return;
    const label=same(data.source,graph)?'Preview revision':'Open original & preview';
    modal('Review proposal',`<p class="caps">Request</p><div class="document">${esc(data.intent)}</div>
      <p class="caps">Proposal</p><div class="document">${esc(data.summary)}</div>
      ${data.question?`<p>${esc(data.question)}</p>`:''}
      ${data.sameInstructions?'':'<p class="bad">Builder instructions have changed since this proposal was made.</p>'}
      ${effectChanges(data.source,data.graph)}
      <details><summary>Verified reply · ${esc(entry.receipt.slice(0,10))}</summary>
        ${showData({base:data.base,request:data.request,response:data.response,provenance:data.provenance})}</details>
      <details><summary>Exact changes</summary>${diff(data.source,data.graph)}</details>
      <div class="row wrap">${button('backProposals','Back')}<span class="grow"></span>${button('previewSaved',label,'primary')}</div>`);
    $('modal').classList.add('reader');
    click('backProposals',proposalLibrary);
    click('previewSaved',()=>{
      if(parents.length||snapshot||locked) return;
      const changed=!same(data.source,graph);
      if((changed&&dirty()||proposal||$('intent').value.trim())&&
         !confirm('Replace the current draft with the original graph and its proposal? Unsaved changes to this draft will close.')) return;
      closeModal();
      if(changed) loadGraph(data.source,false,false);
      builderEpoch++;
      messages=[['You',data.intent],['Studio',data.summary]];
      if(data.question) messages.push(['Question',data.question,data.intent,null,data.attachment]);
      proposal=same(graph,data.graph)?null:data.graph;
      $('intent').value='';
      $('mode').value='codex';updateComposer();
      $('intent').placeholder='Describe a workflow or change…';
      $('thread').hidden=false;thread();$('thread').scrollTop=$('thread').scrollHeight;
    });
  }));
}
function updateComposer(recheck=true){
  if(recheck) queueDraftCheck();
  const use=$('mode').value==='codex',btn=$('send');
  $('providerLine').hidden=$('reviewSend').hidden=!use;
  $('intent').placeholder=use?'Describe a workflow or change…':'Try “Add a human gate”';
  btn.title=use?'Send one turn to Codex':'Propose a local revision';
  btn.setAttribute('aria-label',btn.title);
  $('sendScope').textContent=providerChoice.reason?explain(providerChoice.reason):
    providerChoice.credits?'Codex credits allowed after included usage':
    providerChoice.reserve?'Included usage · Keep '+providerChoice.reserve+'% available':'Included usage';
}
async function chooseProvider(choice, options={}){
  const settings=choice==='forget'?{}:{reserve:0,credits:false,...options};
  const picked=await api('select-provider',{choice,revision:providerChoice.revision??null,...settings});
  providerChoice=picked;
  adapter=picked.label;
  providerDefault=picked.configured?'codex':'local';
  updateComposer();
}
function providerSettings(){
  const p=providerChoice,changeable=p.canSelect||p.remembered;
  modal('Codex settings',`<div id="providerState">
    <p class="providerLead">Use your signed-in Codex account for this workspace.</p>
    ${p.reason?'<p class="bad">'+esc(explain(p.reason))+'</p>':''}
    <fieldset id="usagePolicy" ${changeable?'':'disabled'}>
      <legend class="caps">Usage</legend>
      <div class="usageCard">
        <label><input name="usage" type="radio" value="included" id="includedChoice" ${p.credits?'':'checked'}>
          <span><strong>Use included allowance</strong>
          <small>Use all of it or keep some available for other work.</small></span></label>
        <div id="usageAdjust">
          <div class="row"><label for="reserveValue">Keep available</label><span class="grow"></span>
            <input id="reserveValue" type="number" min="0" max="99" step="1" required value="${esc(p.reserve||0)}"><span>%</span></div>
          <input type="range" id="reserveRange" min="0" max="99" step="1" value="${esc(p.reserve||0)}" aria-label="Percentage to keep available">
          <div class="row"><small>Use all</small><span class="grow"></span><small id="reserveSummary"></small></div>
        </div>
      </div>
      <div class="usageCard"><label><input name="usage" type="radio" value="credits" id="creditChoice" ${p.credits?'checked':''}>
        <span><strong>Allow Codex credits</strong>
        <small>Keep going after included usage runs out. Codex can spend credits and charge you if auto-reload is on.</small></span>
      </label></div>
    </fieldset>
    <p id="usageNote"></p>
    ${!changeable&&!p.reason?'<p>This session has a fixed limit. Choose File → Reopen with Saved Settings to edit it.</p>':''}
    <details><summary>What Studio shares with Codex</summary>
      <p>The builder sends your request, labels, wires and Cycle interfaces. Use the sliders beside Send to inspect the prompt or include settings. Runs send only the inputs and instructions for each model step.</p>
      <p>Studio saves these preferences locally. It never buys credits or changes billing settings.</p>
    </details>
    <p id="providerStatus" role="status"></p><div class="row wrap">
      ${p.remembered?button('forgetChoice','Forget provider','quiet'):''}
      <span class="grow"></span>${p.configured?button('testCodex','Check access'):''}
      ${changeable?button('chooseCodex','Save settings','primary'):''}
    </div></div>`);
  const status=$('providerStatus'),field=$('reserveValue'),slider=$('reserveRange'),credit=$('creditChoice');
  const saveButton=$('chooseCodex'),form=$('usagePolicy');
  function update(){
    const amount=field.valueAsNumber;
    $('usageAdjust').hidden=credit.checked;
    $('reserveSummary').textContent=field.validity.valid?(amount?'Use up to '+(100-amount)+'%':'No reserve'):'Enter 0–99';
    $('usageNote').textContent=credit.checked?
      'This choice applies to the builder and new runs. Earlier runs keep their original permissions.':
      'Studio checks before each turn. A turn already in progress or shared usage can still cross the limit and use credits.';
    if(saveButton){
      saveButton.disabled=!credit.checked&&!field.validity.valid;
      saveButton.textContent=credit.checked&&!p.credits?'Allow credit use':p.remembered?'Save settings':'Use Codex';
    }
  }
  form.oninput=event=>{
    if(event.target===slider) field.value=slider.value;
    if(event.target===field&&field.validity.valid) slider.value=field.value;
    update();
  };
  update();
  function connect(id,choice){
    if(!$(id)) return;
    click(id,async()=>{
      const sender=$(id);
      if(sender.disabled||form.getAttribute('aria-busy')==='true') return;
      const credits=credit.checked,reserve=credits?0:field.valueAsNumber;
      const controls=[...$('providerState').querySelectorAll('button')];
      controls.forEach(b=>b.disabled=true);
      form.setAttribute('aria-busy','true');form.disabled=true;
      status.textContent=choice==='forget'?'Removing choice…':'Checking your account without sending a prompt…';
      try{
        if(choice){
          await chooseProvider(choice,{credits,reserve});
          $('mode').value=providerDefault;updateComposer();
          if(!sender.isConnected||!$('modal').open) return;
          closeModal();$('intent').focus();
        }else{
          const data=await api('status',{});
          status.textContent=data.available?'Connected. No turn was sent.':explain(data.reason);
        }
      }catch(error){status.textContent=error.message;}
      finally{
        controls.forEach(b=>b.disabled=false);
        form.disabled=!changeable;form.removeAttribute('aria-busy');
        if(status.isConnected) update();
      }
    });
  }
  connect('chooseCodex','codex');connect('forgetChoice','forget');connect('testCodex','');
}
function thread(){
  const issue=messages.at(-1)?.[3];
  $('thread').innerHTML='<div class="row"><h3>Revisions</h3><span class="grow"></span>'+
    (parents.length||snapshot?'':button('pastProposals','Local proposals','quiet'))+button('collapse','Hide','')+'</div>'+
    (messages.length?messages.map(([who,msg])=>'<div class="caps">'+esc(who)+'</div><p class="messageBody '+(who==='Error'?'error':'')+'">'+esc(msg)+'</p>').join(''):'<p>Describe a change. Review the diff before applying it.</p>')+
    (issue&&!$('send').disabled&&issue.revision===revision?
      '<div class="row wrap">'+button('repairProposal','Ask Codex to fix this','raised')+'<small>Uses one more turn</small></div>':'')+
    ($('send').disabled?'<p id="sendStatus" role="status">'+($('mode').value==='codex'?'Waiting for the Codex proposal…':'Preparing preview…')+'</p>':'')+
    (proposal?'<details><summary>Exact changes</summary>'+diff(graph,proposal)+'</details>'+effectChanges(graph,proposal)+'<div class="row">'+button('apply','Apply revision','primary')+(!parents.length?button('copyProposal','Save as copy…'):'')+button('discard','Discard')+'</div>':'');
  click('collapse',()=>$('thread').hidden=true);
  if($('pastProposals')) click('pastProposals',proposalLibrary);
  if($('repairProposal')) click('repairProposal',e=>{
    if(issue.revision!==revision||$('mode').value!=='codex'||$('intent').value!==issue.text)
      throw Error('You have changed the draft. Send your current request instead.');
    return build(e,false,issue);
  });
  if(!proposal) return;
  $('apply').disabled=$('discard').disabled=$('send').disabled;
  if($('copyProposal')){
    $('copyProposal').disabled=$('send').disabled;
    click('copyProposal',()=>GraphLibrary.duplicate(proposal,false,true));
  }
  click('discard',()=>{proposal=null;queueDraftCheck();thread();});
  click('apply',()=>{
    const g=proposal;
    messages.push(['Studio','Applied revision']);
    edit(()=>{graph=g;selection=null;proposal=null;});
    fit();$('thread').hidden=true;
  });
}
function reviewBuilderRequest(request,send){
  modal('Review one Codex turn',`<p>Codex will receive your request, the graph layout, labels, wires and package summaries. Studio leaves out run history and child definitions.</p>
    <h3>Your request</h3><pre id="reviewedIntent">${esc(request.intent)}</pre>
    <label><input type="checkbox" id="shareConfig">Include editable node settings</label>
    <small>Enable to revise prompts, rules and forms. Large settings stay local.</small>
    <label><input type="checkbox" id="keepReply">Keep a private proposal receipt</label>
    <small>Saves the request, full source graph and original reply as plaintext on this Mac.</small>
    <p role="status" id="outboundInfo"></p>
    <details><summary>Exact prompt and output schema</summary>
      <pre tabindex="0" id="outbound"></pre><pre tabindex="0" id="outSchema"></pre>
    </details>
    <p class="runtime">${esc(adapter)}. A preview never runs the graph.</p>
    <div class="row wrap"><button id="dontSend">Cancel</button><span class="grow"></span>
      <button id="confirmSend" class="primary" disabled>Send one turn</button></div>`);
  const confirm=$('confirmSend'),share=$('shareConfig'),keep=$('keepReply'),info=$('outboundInfo');
  let seq=0,checked=null;
  async function preview(){
    const current=++seq;
    checked=null;
    confirm.disabled=true;
    info.textContent='Preparing a local preview…';
    $('outbound').textContent=$('outSchema').textContent='';
    const options={...request,share:share.checked,keep:keep.checked};
    try{
      const data=await api('build-preview',options);
      if(current!==seq||confirm!==$('confirmSend')||!$('modal').open) return;
      info.textContent=data.bytes.toLocaleString()+' prompt bytes · '+data.packages+
        (data.packages===1?' package':' packages')+' · '+data.retained.length+
        (data.retained.length===1?' setting kept local':' settings kept local');
      $('outbound').textContent=data.prompt;
      $('outSchema').textContent=json(data.schema);
      checked={...options,ticket:data.ticket,material:data.material,confirmed:true};
      confirm.disabled=false;
    }catch(error){
      if(current===seq) info.textContent=error.message;
    }
  }
  share.onchange=keep.onchange=preview;
  click('dontSend',closeModal);
  click('confirmSend',async()=>{
    if(!checked||confirm.disabled||checked.share!==share.checked||checked.keep!==keep.checked) return;
    confirm.disabled=true;
    closeModal();
    await send(checked);
  });
  preview();
}
function builderRequest(intent,mode,retry){
  const last=messages.at(-1);
  let request=retry?retry.request:intent;
  if(!retry&&mode==='codex'&&last?.[0]==='Question'){
    const attachment=last[4];
    request=(attachment?.instructions??last[2])+'\n'+last[1]+'\n'+intent;
    if(attachment)request+='\n'+attachment.raw;
  }
  const payload={graph:copy(proposal||graph),intent:request,mode};
  if(retry) payload.repair=retry.category;
  if(builderUpdate&&!proposal&&mode==='codex') payload.update=builderUpdate;
  return payload;
}
let draftTimer, draftSerial=0, textRevision=0;
function resetDraftCheck(){
  clearTimeout(draftTimer);
  $('draftLine').hidden=true;
  $('draftInfo').textContent='';
  $('locateIssue').onclick=null;
  $('intent').removeAttribute('aria-invalid');
  return ++draftSerial;
}
function queueDraftCheck(){
  const serial=resetDraftCheck();
  if(locked||$('send').disabled||$('mode').value!=='codex'||!$('intent').value.trim()) return;
  draftTimer=setTimeout(()=>{
    if(serial===draftSerial) checkDraft(builderRequest($('intent').value,'codex'),serial);
  },320);
}
async function checkDraft(payload,serial){
  const editor=$('intent'),text=editor.value,rev=revision,scope=epoch;
  let result;
  try{result=await api('build-check',payload);}
  catch(error){result={problem:error.message};}
  if(serial!==draftSerial||editor.value!==text||rev!==revision||scope!==epoch||locked||
      $('mode').value!=='codex'||!same(payload.graph,proposal||graph)) return false;
  const {problem,filename,files}=result;
  const line=$('draftLine'),show=$('locateIssue');
  line.hidden=!problem&&!files;
  line.classList.toggle('issue',!!problem);
  if(problem) editor.setAttribute('aria-invalid','true');
  $('draftInfo').textContent=problem||(!files?'':files+(files===1?' ZIP file name':' ZIP file names')+
    ' checked locally. Studio will keep your exact list.');
  let start=-1,needle='';
  if(typeof filename==='string'){
    for(const key of text.matchAll(/"(?:[^"\\]|\\.)*"(?=\s*:)/g)){
      try{
        if(JSON.parse(key[0])===filename){start=key.index;needle=key[0];}
      }catch(_){/* Ignore unrelated prose. */}
    }
  }
  show.hidden=start<0;
  show.onclick=()=>{
    if(start<0||serial!==draftSerial||text!==editor.value) return;
    editor.focus();
    editor.setSelectionRange(start+1,start+needle.length-1);
  };
  return !problem;
}
async function build(e,review=false,retry=null){
  e.preventDefault();
  if(preparingBuilder) return;
  const intent=$('intent').value;
  if(!intent.trim()||locked||$('send').disabled) return;
  const scope=epoch,rev=revision;
  const mode=$('mode').value,generation=builderEpoch,typed=textRevision;
  const payload=builderRequest(intent,mode,retry),request=payload.intent;
  async function send(approved){
    if(locked||rev!==revision||scope!==epoch||generation!==builderEpoch||typed!==textRevision||
       intent!==$('intent').value||!same(payload.graph,proposal||graph)||$('send').disabled)
      throw Error('The draft changed. Review it again.');
    resetDraftCheck();
    messages.push(['You',retry?'Fix the validation issue':intent]);
    $('intent').value='';$('intent').style.height='';
    $('send').disabled=true;
    $('thread').hidden=false;
    thread();$('thread').scrollTop=$('thread').scrollHeight;
    try{
      const data=await api('build',approved);
      if(scope!==epoch||generation!==builderEpoch) return;
      if(rev!==revision){
        if(typed===textRevision&&!$('intent').value) $('intent').value=intent;
        messages.push(['Studio','The graph changed. Review your draft before sending again.']);
        return;
      }
      proposal=data.graph&&!same(graph,data.graph)?data.graph:null;
      if(data.summary) messages.push(['Studio',data.summary]);
      if(data.receipt) messages.push(['Local proposal',data.receipt.slice(0,12)]);
      if(data.question) messages.push(['Question',data.question,request,null,data.attachment]);
    }catch(error){
      if(scope===epoch&&generation===builderEpoch){
        if(error.repair&&rev===revision){
          const issue={revision:rev,text:intent,request,category:error.repair};
          messages.push(['Needs a fix','Your graph is unchanged. '+error.message,null,issue]);
        }else messages.push(['Error',error.message]);
        if(typed===textRevision&&!$('intent').value) $('intent').value=intent;
      }
    }finally{
      $('send').disabled=false;
      if($('intent').value){
        $('intent').style.height='auto';
        $('intent').style.height=$('intent').scrollHeight+'px';
      }
      queueDraftCheck();
      thread();$('thread').scrollTop=$('thread').scrollHeight;
    }
  }
  if(mode!=='codex') return send(payload);
  async function prepare(action){
    if(preparingBuilder) return;
    preparingBuilder=true;
    try{
      // Check the exact current request before even looking up an account.
      // A delayed typing check never grants permission to send.
      if(!await checkDraft(payload,resetDraftCheck())) return;
      if(providerChoice.reason) throw Error(explain(providerChoice.reason));
      if(providerChoice.canSelect){
        $('sendScope').textContent='Checking included allowance…';
        await chooseProvider('codex');
      }
      if(locked||rev!==revision||scope!==epoch||generation!==builderEpoch||typed!==textRevision||
         intent!==$('intent').value||!same(payload.graph,proposal||graph))
        throw Error('The draft changed. Send the current version when ready.');
      await action();
    }catch(error){
      if(scope===epoch&&generation===builderEpoch){
        messages.push(['Error',error.message]);
        $('thread').hidden=false;thread();$('thread').scrollTop=$('thread').scrollHeight;
      }
    }finally{preparingBuilder=false;updateComposer(false);}
  }
  if(review) return reviewBuilderRequest(payload,async approved=>{
    if(providerChoice.canSelect){
      // Binding the account invalidates preview tickets. Recreate and compare
      // the material before using the user's exact approval.
      await prepare(async()=>{
        const fresh=await api('build-preview',approved);
        if(fresh.material!==approved.material) throw Error('Request changed. Review the current prompt.');
        await send({...approved,ticket:fresh.ticket});
      });
    }else await send(approved);
  });
  await prepare(async()=>{
    const options={...payload,share:false,keep:false};
    const preview=await api('build-preview',options);
    if($('modal').open) throw Error('Close the dialog before sending.');
    await send({...options,confirmed:true,ticket:preview.ticket,material:preview.material});
  });
}
// Preserve the exact submitted text until the server has checked duplicate keys.
function attachInputs(inputs){
  const buttons=[$('begin'),$('step')],blocked=new Set(),fields=[];
  if($('callLimit')) fields.push($('callLimit'),$('grant0'));
  let submitting=false;
  function update(){
    buttons.forEach(b=>b.disabled=submitting||blocked.size>0);
  }
  inputs.forEach((entry,i)=>{
    const picker=$('file'+i),field=$('value'+i);
    fields.push(picker,field);
    if($('capture'+i)) Sources.bind(i,fields,blocked,update);
    let generation=0;
    if($('modeInput'+i)) $('modeInput'+i).addEventListener('change',()=>{generation++;picker.value='';});
    field.oninput=()=>{
      generation++;blocked.delete(i);picker.value='';update();
      if(field.isConnected) $('error').hidden=true;
    };
    picker.onchange=guard(async()=>{
      const file=picker.files[0];
      if(!file) return;
      const generationAtStart=++generation;
      blocked.add(i);update();
      const active=()=>field.isConnected&&$('modal').open&&generation===generationAtStart;
      try{
        if(file.size>2000000) throw Error('Use up to 2 MB of UTF-8 text.');
        const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
        if(!active()) return;
        if(!field.value||confirm('Replace the current value with this file?')) field.value=text;
        blocked.delete(i);picker.value='';update();
        $('error').hidden=true;
        field.focus();
      }catch(error){
        if(!active()) return;
        picker.value='';
        throw Error('Cannot read '+entry.label+'. Choose a UTF-8 file up to 2 MB or edit the value to continue.');
      }
    });
  });
  return busy=>{
    if(busy&&(blocked.size||submitting)) throw Error('Finish loading the inputs.');
    submitting=busy;
    fields.forEach(f=>f.disabled=busy);
    update();
  };
}
function explain(code){
  return ({
    sensitive_material:'Possible credential. Remove sensitive values and inspect the run before continuing.',
    account:'Use an eligible personal ChatGPT sign-in.',
    allowance:'Codex has no available usage or could not confirm it. Check your account and usage settings.',
    reserve:'Your Codex reserve is reached. Change it in Settings or wait for the next reset.',
    included_only:'This run allows included usage only. Switch back to included usage in Settings to retry.',
    credit_risk:'Studio could not verify the account’s credit status. Check Codex access in Settings.',
    provider_changed:'Your saved provider changed. Reopen Studio before sending.',
    preference_unavailable:'Studio cannot verify the saved Codex preference. Check its private file and permissions.',
    prior_attempt:'An earlier turn may have used allowance. Check the run and account, then open a new guarded session to reconcile it.',
    trial_storage:'Studio cannot verify the guarded session record. Keep the files intact and check the private store.',
    trial_stopped:'The guarded session stopped. Reconcile your account before another session.',
    version:'The installed Codex version differs from the tested release.',
    busy:'Another Codex call is in progress. Wait for it to finish.',
    unavailable:'The tested local Codex CLI is unavailable. Check the installation path.',
    size:'The request or reply exceeded the route limit. Reduce the supplied text.',
    service_error:'Codex reported an error. Check the run and allowance before deciding whether to retry.',
    unexpected_event:'The adapter stopped on an unknown Codex event. Check the version and allowance.',
    balance_changed:'Your Codex account or credit balance changed. Check usage, then forget the provider and select it again.',
    invalid_output:'The response did not match the requested fields. Check the output contract.',
    timeout:'The call timed out. Reconcile any possible use before deciding whether to retry.'
  })[code]||code;
}
function planSummary(plan){
  const count=plan.turns;
  return '<div class="plan">' +
    '<strong>'+plan.expanded+' steps</strong> · '+plan.gates.length+' human gates · '+count+' model turns'+
    (count?Contracts.runtime()+'<p>One pass through all branches, including nested Cycles. Skipped branches use fewer turns. A revision or retry can spend more of your allowance.</p>'+
      '<details><summary>Review model calls</summary>'+plan.calls.map(c=>
       '<p><strong>'+esc(c.node)+'</strong> · '+esc(c.kind)+' · '+c.turns+'</p>').join('')+
       '<p>Up to '+plan.revisions+' revisions per author and '+plan.retries+' retries per step. No automatic retries.</p></details>':'')+
    (plan.gates.length?'<details><summary>Human decisions</summary>'+plan.gates.map(g=>
     '<p><strong>'+esc(g.node)+'</strong> · '+esc(g.mode)+' · '+esc(g.prompt)+'</p>').join('')+'</details>':'')+'</div>';
}
async function saveZip(proof,name){
  const bytes=Uint8Array.from(atob(proof.data),x=>x.charCodeAt(0));
  const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
  if(digest!==proof.sha256) throw Error('Archive changed during transfer.');
  const a=document.createElement('a');
  a.download=name+'.zip';a.href=URL.createObjectURL(new Blob([bytes],{type:'application/zip'}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  return digest;
}
function documentView(value,depth=0){
  if(typeof value==='string') return '<div class="document">'+esc(value)+'</div>';
  if(!value||typeof value!=='object'||depth>7) return showData(value);
  const entries=Object.entries(value);
  if(!entries.length || entries.length>100) return showData(value);
  return entries.map(([key,v])=>'<details '+(depth===0?'open':'')+'><summary>'+esc(key)+'</summary>'+
    documentView(v,depth+1)+'</details>').join('');
}
function assessments(checks){
  if(!checks.length) return '<p>This decision has no upstream assessments.</p>';
  return '<div class="assessments">'+checks.map((c,i)=>
    '<details><summary>'+badge(c.pass?'completed':'failed')+' '+esc(c.node)+' · '+(i+1)+' · '+esc(c.criterion)+'</summary>'+
    '<blockquote>'+esc(c.evidence)+'</blockquote><div class="document">'+esc(c.feedback)+'</div>'+
    '<p class="mono">Revision '+esc(c.version)+'</p></details>').join('')+'</div>';
}
async function decisionReader(id,target,token){
  const ticket={id,node:target,token};
  const decision=await api('decision',ticket);
  if(id!==run?.id||run.states[target]?.token!==token||runNode!==target||$('modal').open) return;
  modal('Read · '+target,'<div class="scope">'+esc(decision.prompt)+'</div>'+
    Inbox.evidence(decision)+button('defer','Back to run'));
  $('modal').classList.add('reader');
  Inbox.bindEvidence(decision,ticket);
  click('defer',closeModal);
}
async function startDialog(){
  const scope=epoch,rev=revision;
  const {effects,digest,plan}=await api('validate',{graph});
  if(scope!==epoch||rev!==revision) return;
  const inputs=graph.nodes.filter(n=>n.kind==='input');
  modal('Run '+graph.name,'<p>Current graph · '+esc(digest.slice(0,12))+'</p>'+
    planSummary(plan)+inputs.map((n,i)=>'<div id="fileInput'+i+'">'+field('value'+i,n.label+' · '+n.out,'',n.out==='text'?3:2)+
      '<label class="loadFile">Load from a local file<input id="file'+i+'" type="file" accept=".txt,.md,.json"></label></div>'+
      Sources.controls(n,i,plan.collections)).join('')+
    (plan.turns?'<hr>'+field('callLimit','Maximum model attempts for this run',String(plan.turns))+
      '<p>Starts, retries and revisions count, even if a request fails before sending. Set 0 to stop before the first model step. At the limit, you can add attempts or cancel. Allowance checks still apply.</p>':'')+
    '<hr><h3>Required grants</h3>'+
    (effects.length?effects.map((name,i)=>`<label><input type="checkbox" id="grant${i}">Allow ${esc(name)}${providerChoice.credits?" and Codex credit use":""} for this run</label>`).join('')+
      '<p>Send inputs, prompts, revision requests and upstream decision scopes to Codex. Approval notes stay local. Review the active route before continuing. Adapter · '+esc(adapter)+'</p>'+button('preflight','Check Codex access')+'<p id="eligibility" role="status"></p>':'<p>None</p>')+
    '<div class="row">'+button('begin','Start run','primary')+button('step','Step once')+'</div>');
  const occurrence=crypto.randomUUID().replaceAll('-','');
  const markBusy=attachInputs(inputs),startButton=$('begin');
  if($('preflight')) click('preflight',async()=>{
    const status=$('eligibility'),button=$('preflight');
    button.disabled=true;status.textContent='Checking sign-in and allowance without sending a prompt…';
    try{
      const check=await api('status',{});
      status.textContent=check.available?'Available · '+check.model+' · '+check.effort+' effort · '+(check.creditsAllowed?'Credits allowed':check.reservePercent?'Keep '+check.reservePercent+'% available':'Included usage')+'.':
        'Held · '+explain(check.reason);
    }finally{button.disabled=false;}
  });
  async function begin(step){
    if(scope!==epoch||rev!==revision) throw Error('Graph changed. Open Run again.');
    const grants=effects.filter((_,i)=>$('grant'+i).checked);
    if(grants.length!==effects.length) throw Error('Confirm each required grant before starting.');
    if(grants.includes('inference')&&providerChoice.credits) grants.push('usageCredits');
    const callLimit=$('callLimit')?attemptCount('callLimit',0,100000):undefined;
    const rawInputs=Object.fromEntries(inputs.map((n,i)=>[n.id,$('value'+i).value]));
    markBusy(true);
    let id;
    try{
      if(grants.includes('inference')&&providerChoice.canSelect){
        await chooseProvider('codex');
        if(scope!==epoch||rev!==revision||!$('modal').open||$('begin')!==startButton)
          throw Error('Review this run again before starting.');
      }
      ({id}=await api('start',{graph,rawInputs,grants,step,occurrence,callLimit}));
    }finally{markBusy(false);}
    if(scope!==epoch||!$('modal').open||$('begin')!==startButton){notify('Started run '+id);return;}
    closeModal();
    await openRun(id);
    if(run?.id===id) Inbox.follow(id);
  }
  click('begin',()=>begin(false));
  click('step',()=>begin(true));
}
let readSequence=0,acting=false;
function exitRun(){
  clearTimeout(polling);
  polling=null;readFailures=0;readSequence++;
  const editor=snapshot;
  snapshot=null;run=null;runNode='';
  parents=editor.parents;
  restore(editor);
}
function seekRun(path){
  if(!snapshot||!path) return;
  RunInspector.manual();
  const parts=path.split('/');
  parents=[];
  loadGraph(run.graph,true);
  for(const part of parts.slice(0,-1)){
    const [id,round]=part.split(':');
    selection=id;
    if(!pinned(current())) break;
    enterChild(round?Number(round):undefined);
  }
  runNode=path;
  selection=node(parts[parts.length-1])?.id??null;
  tab='runs';
  render();
  focusSelection();
}
async function openRun(id){
  const seq=++readSequence;
  const data=await api('read',{id,display:true});
  if(seq!==readSequence) return;
  if(!snapshot) snapshot={...context(),parents};
  run=data;
  readFailures=0;
  RunInspector.start();
  runNode=RunInspector.focus(data);
  if(runNode) RunInspector.move(runNode);
  else{parents=[];loadGraph(run.graph,true);}
  schedule();
}
let readFailures=0;
function schedule(force=false){
  clearTimeout(polling);polling=null;
  if(run&&(force||(!run.needsRecovery&&!run.needsBaseline&&(['ready','running'].includes(run.status)||
     Object.values(run.states).some(s=>s.status==='running'))))){
    const id=run.id;
    polling=setTimeout(async()=>{
      if(run?.id!==id) return;
      polling=null;
      if(acting){schedule(force);return;}
      const expected=readSequence+1;
      try{await refreshRun();readFailures=0;}
      catch(err){
        if(run?.id!==id||expected!==readSequence) return;
        if($('liveAlert')) $('liveAlert').textContent='Last known state · reconnecting…';
        else notify('Cannot read run. Retrying…');
        readFailures=Math.min(4,readFailures+1);
        schedule(true);
      }
    },850*2**readFailures);
  }
}
async function refreshRun(){
  if(!run) return;
  const seq=++readSequence;
  const data=await api('read',{id:run.id,display:true,since:run.frame});
  if(seq!==readSequence) return;
  if($('liveAlert')) $('liveAlert').textContent='';
  if(!data.unchanged&&!same(run,data)){
    const focus=RunInspector.next(data);
    run=data;
    const scroll=$('panel').scrollTop;
    const open=Array.from($('panel').querySelectorAll('details[open]'),d=>d.id);
    const keyboard=$('panel').contains(document.activeElement)?document.activeElement.id:'';
    const anchor=Array.from($('panel').querySelectorAll('.traceLog li')).find(el=>el.getBoundingClientRect().bottom>=$('panel').getBoundingClientRect().top);
    const anchorTop=anchor?.getBoundingClientRect().top;
    const offsets=Array.from($('panel').querySelectorAll('.traceValue'),el=>[el.scrollTop,el.scrollLeft]);
    if(focus&&focus!==runNode&&tab==='runs') RunInspector.move(focus);
    else{
      draw();
      if(tab==='runs'){
        runPanel();
        for(const id of open) if($(id)) $(id).open=true;
        $('panel').querySelectorAll('.traceValue').forEach((el,i)=>{
          if(offsets[i]) [el.scrollTop,el.scrollLeft]=offsets[i];
        });
        if(keyboard) ($(keyboard)||$('stepPath')||$('refresh')).focus({preventScroll:true});
        $('panel').scrollTop=scroll;
        if(anchor&&$(anchor.id)&&scroll&&anchorTop<$('panel').getBoundingClientRect().bottom)
          $('panel').scrollTop+=$(anchor.id).getBoundingClientRect().top-anchorTop;
      }
    }
  }
  schedule();
}
function attemptCount(id,low,high){
  const text=$(id).value.trim();
  if(!/^(0|[1-9][0-9]{0,5})$/.test(text)||Number(text)<low||Number(text)>high)
    throw Error('Enter a whole number from '+low+' to '+high+'.');
  return Number(text);
}
function commands(status){
  if(status==='limited') return run.callBudget.maximum<100000?['extend','cancel']:['cancel'];
  if(status==='ready') return ['continue','pause','cancel'];
  if(status==='running') return ['pause','cancel'];
  if(status==='paused') return ['step','resume','cancel'];
  if(['waiting','failed','uncertain'].includes(status)) return ['cancel'];
  return [];
}
function decisions(state){
  if(!state||!current()||qualified(current().id)!==runNode) return [];
  if(state.status==='waiting'&&state.token){
    if(state.expiresAt && Date.now()>=1000*state.expiresAt) return ['refresh'];
    if(current()?.config.form) return ['respond','reject'];
    return current()?.config.target?['approve','revise','reject']:['approve','reject'];
  }
  if(state.denied) return ['revise'];
  if(['failed','uncertain'].includes(state.status)) return ['retry'];
  return [];
}
function commandButton(cmd){
  return button('cmd-'+cmd,cmd==='cancel'?'Stop':cmd==='extend'?'Add attempts…':cmd==='refresh'?'Renew decision window':cmd==='respond'?'Answer questions':cmd[0].toUpperCase()+cmd.slice(1),
    ['cancel','reject'].includes(cmd)?'danger':['approve','resume','respond'].includes(cmd)?'primary':'raised');
}
function actionDialog(command,atNode){
  const id=run.id,target=atNode?runNode:'',state=run.states[target];
  const token=command==='extend'?run.callHold.token:state?.token||'';
  const expected=['step','resume','retry'].includes(command)?run.events.at(-1).seq:undefined;
  const confirmAction=['cancel','approve','revise','reject','retry','extend'].includes(command);
  if(command==='extend'){
    const {maximum}=run.callBudget;
    modal('Add model attempts?',budgetSummary()+
      '<p>Continuing permits additional model steps under the original run grant. Studio will check your allowance again. This cannot change account limits.</p>'+
      field('extraAttempts','Additional attempts','1')+
      '<p id="newTotal" aria-live="polite"></p>'+button('confirmAction','Add and continue','primary'));
    const more=()=>attemptCount('extraAttempts',1,100000-maximum);
    const update=()=>{
      try{$('newTotal').textContent='New maximum · '+(maximum+more());}
      catch(error){$('newTotal').textContent=error.message;}
    };
    $('extraAttempts').oninput=update;update();
    click('confirmAction',()=>submit('',more()));
    return;
  }
  if(state?.status==='waiting' && ['approve','revise','reject','respond','refresh'].includes(command))
    return Inbox.open({id,node:target,token},command);
  if(confirmAction){
    modal(command[0].toUpperCase()+command.slice(1)+' '+(target||'run')+'?',
      (command==='cancel'?'<p>Stop this run and keep its journal. An in-flight request may finish. Studio will discard its result.</p>':'')+
      (command==='retry'?'<p>Retrying can repeat previous effects. Check the evidence first.</p>':'')+
      (state?(state.reviews?assessments(state.reviews):showData(state)):'')+
      field('note',command==='revise'?'Revision instructions':
        command==='retry'&&state?.status==='uncertain'?'Acknowledgment of possible duplicate cost (required)':'Note (optional)','',3)+
      button('confirmAction','Confirm '+command,'primary'));
    click('confirmAction',()=>submit($('note').value));
    return;
  }
  return submit('');
  async function submit(note,add){
    if(acting||id!==run?.id) return;
    if(command==='revise'&&!note.trim()) throw Error('Describe the revision.');
    if(command==='retry'&&state?.status==='uncertain'&&!note.trim()) throw Error('Explain how you checked for previous effects and accept the risk of a repeated call.');
    const original=$('confirmAction');
    acting=true;
    clearTimeout(polling);
    readSequence++;
    try{
      const result=await api('action',{id,command,node:target,token,note,add,expected});
      if(confirmAction&&original&&$('confirmAction')===original) closeModal();
      if(id!==run?.id) return;
      if(result.id!==id) await openRun(result.id);
      else{
        if(['step','resume','continue'].includes(command)) RunInspector.start();
        await refreshRun();
        if(['retry','resume','continue','revise','extend'].includes(command)) Inbox.follow(id);
        if(!['ready','running'].includes(run?.status)) polling=setTimeout(guard(refreshRun),800);
      }
    }catch(error){
      if(run?.id===id) schedule(true);
      throw error;
    }finally{acting=false;}
  }
}
function incomingEvidence(){
  const n=current();
  if(!n||n.kind!=='human'||qualified(n.id)!==runNode) return '';
  const candidate=run.states[runNode];
  if(candidate?.status==='waiting') return '<p>'+esc(n.config.prompt)+'</p>'+
    (typeof candidate.candidate==='string'?showData(candidate.candidate):'')+
    (candidate.expiresAt?'<p>Decision expires '+esc(new Date(candidate.expiresAt*1000).toLocaleString())+'</p>':'')+
    button('readCandidate','Read artifact and checks');
  return '<p>'+esc(n.config.prompt)+'</p>'+
    (n.config.target?'<p>Revision target · '+esc(qualified(n.config.target))+'</p>':'');
}
function nestedButtons(){
  const held=heldInside(runNode),n=current();
  let html=held?button('openHold','Inspect '+held+' · '+run.states[held].status,'item active'):'';
  if(n.kind==='repeat'){
    if(!n.config.limit) return html+'<p>Zero iterations. The input passes through unchanged.</p>';
    return html+field('whichRound','Inspect round','',['',...Array.from({length:n.config.limit},(_,i)=>String(i+1))]);
  }
  return html+button('nested','Open pinned graph');
}
function canReport(state){
  const n=current();
  return state?.status==='ready'&&run.status==='paused'&&n?.kind==='review'&&
    !state.report&&!state.target_version&&run.states[qualified(n.config.target)]?.status==='completed';
}
function reportDialog(){
  const id=run.id,node=runNode,version=run.states[qualified(current().config.target)].version;
  modal('Attach a report','<p>Paste observations, scope and provenance for this revision. Every assessment will receive the text as untrusted evidence. A report cannot be replaced after attachment. Verify it before proceeding.</p>'+
    '<p class="mono">'+esc(version)+'</p>'+field('reportText','Report · 12 KB maximum','',10)+button('attachReport','Attach to this revision','primary'));
  click('attachReport',async()=>{
    if(id!==run?.id||node!==runNode) throw Error('The selected run changed.');
    await api('report',{id,node,version,text:$('reportText').value});
    closeModal();await refreshRun();
  });
}
function exportControls(){
  if(run.status!=='completed') return '';
  const downloads=(run.approvedBundles||[]).map((item,i)=>'<hr><h3>Reviewed archive</h3>'+
      '<p>'+esc(item.node)+' · '+esc(item.bytes)+' bytes · Approved at '+esc(item.gate)+'</p>'+
      '<p class="mono">'+esc(item.sha256)+'</p>'+button('approvedBundle'+i,'Download reviewed ZIP','primary')).join('');
  return downloads+'<hr><h3>Private evidence</h3><p>Includes the full journal. Keep it out of shared folders.</p>'+
      '<div class="row wrap">'+button('deliver','Save verified copy','primary')+button('proof','Download ZIP')+'</div>'+
      (run.deliveryWarning?'<p class="bad">'+esc(run.deliveryWarning)+'</p>':'')+
      (run.deliveryIds||[]).map((id,i)=>button('checkReceipt'+i,'Recheck copy · '+id.slice(0,12),'item')).join('');
}
async function deliveryDialog(existing){
  const id=run.id,occurrence=existing||crypto.randomUUID().replaceAll('-','');
  if(!existing&&!confirm('Create a new private evidence ZIP under this Studio workspace? It includes all inputs, results, notes and earlier revisions.')) return;
  const button=$('deliver');
  button.disabled=true;
  try{
    const result=await api(existing?'reconcile':'deliver',{id,occurrence,confirmPrivate:!existing});
    const receipt=result.receipt;
    modal('Private copy · '+receipt.copies.local,
      '<p>'+(receipt.copies.local==='verified'?'Studio reopened this file and checked its bytes and manifest.':
      'The existing file could not be verified. Keep the receipt and inspect the destination before taking another action.')+
      '</p><pre>'+esc(result.path)+'</pre><h3>SHA-256</h3><pre>'+esc(receipt.sha256)+'</pre>'+
      '<details><summary>Delivery receipt</summary>'+showData(receipt)+'</details>');
    if(run?.id===id) await refreshRun();
  }catch(error){
    notify('Check the exports folder before retrying · '+occurrence+' · '+error.message);
  }finally{button.disabled=false;}
}

function budgetSummary(){
  if(!run.callBudget) return '';
  const {used,maximum}=run.callBudget;
  return '<p><strong>'+used+' of '+maximum+'</strong> model attempts used</p>'+
    (run.status==='limited'?'<p role="status">Stopped before <strong>'+esc(run.callHold.node)+
      '</strong>. Other available local steps have finished.'+(maximum>=100000?' The maximum for this run has been reached.':'')+'</p>':'');
}
async function viewRoadmap(){
  const {id,digest,events}=run,seq=events[events.length-1].seq;
  const result=await api('run-roadmap',{id,digest,seq});
  if(run?.id!==id||$('modal').open) return;
  modal('Work list at event '+seq,'<p class="mono">'+esc(id)+' · '+esc(digest.slice(0,12))+'</p><p>Read-only snapshot. Reopen for new results. A hold here is a simulation.</p><div id="runPlan"></div>');
  $('modal').classList.add('reader');
  Roadmap.mount($('runPlan'),result.plans,{run:id,graph:digest,event:seq});
}
function runPanel(){
  if(!run) return RunInspector.index();
  const info=run.trace?.[runNode];
  const state=run.states[runNode];
  const draining=run.status==='paused'&&Object.values(run.states).some(s=>s.status==='running');
  const controls=run.needsBaseline||run.needsRecovery?[]:draining?['cancel']:commands(run.status);
  const actions=run.needsBaseline||run.needsRecovery||['completed','cancelled','rejected'].includes(run.status)?[]:decisions(state);
  const ids=Object.keys(run.states).sort((a,b)=>run.trace[a].order-run.trace[b].order);
  const setup=!run.needsBaseline&&!run.needsRecovery&&canReport(state)?button('report','Attach independent report'):'';
  $('panel').innerHTML=`<div class="row"><h2 class="cut">${esc(run.graph.name)}</h2>${badge(run.status)}</div>
    <p class="mono runID">${esc(run.id)}</p>${RunInspector.progress()}${budgetSummary()}
    ${run.needsBaseline?'<section role="alert"><h3>Check this older run</h3><p>This journal has no freshness record. Read the events and compare any prior calls or exports with your records. If an effect is unclear, leave this run on hold.</p><p class="mono">'+esc(run.needsBaseline)+'</p>'+button('baseline','Record my check')+'</section>':''}
    ${run.needsRecovery?'<section role="alert"><h3>Interrupted run</h3><p>The worker stopped. Check the log, then mark unfinished work for recovery. An uncertain model call needs a separate decision.</p>'+button('recover','Recover checkpoint')+'</section>':''}
    ${run.hasRoadmap&&!run.needsBaseline?button('runPlanOpen','Inspect work list') : ''}
    ${run.workerWarning?'<p role="alert" class="bad">'+esc(run.workerWarning)+'</p>':''}
    <div class="row wrap runControls">${controls.map(commandButton).join('')}${button('refresh','Refresh')}</div>
    ${draining?'<p>Pausing after the current steps finish…</p>':run.status==='paused'&&!run.needsRecovery?'<p class="stepHelp">Step starts one ready step or one review criterion. Resume continues all ready branches.</p>':''}
    ${state?`<hr><div class="row"><h3 class="grow stepPath" id="stepPath" tabindex="-1">${esc(runNode)}</h3>${badge(visibleStatus(runNode))}</div>
      ${pinned(current())?nestedButtons():''}
      ${incomingEvidence()}
      ${state.error?'<pre class="bad">'+esc(typeof state.error==='string'?explain(state.error):json(state.error))+'</pre>':''}
      <div class="row wrap runControls">${actions.map(commandButton).join('')}</div>
      ${info?RunInspector.view(state,info):''}
      ${setup}<details id="stateData"><summary>Node evidence</summary>${showData(state)}</details>`:''}
    <hr><div class="caps">Execution</div><div class="executionList">
    ${ids.map((id,i)=>`<button class="item ${runNode===id?'active':''}" id="state${i}" title="${esc(id)}"><span class="grow cut">${esc(run.trace[id].label)}<br><small>${esc(id)}</small></span>${badge(visibleStatus(id))}</button>`).join('')}
    </div><hr><details id="events"><summary>Events · ${run.events.length}</summary>${showData(run.events)}</details>
    <details id="inputs"><summary>Inputs and grants</summary>${showData({inputs:run.inputs,grants:run.grants})}</details>
    ${exportControls()}
    ${button('allRuns','All runs')}`;
  RunInspector.bind(info);
  if($('runPlanOpen')) click('runPlanOpen',viewRoadmap);
  if($('recover')) click('recover',async()=>{
    const {id,needsRecovery:checkpoint}=run;
    if(!confirm('Record this interruption? No step will start or retry.')) return;
    await api('recover',{id,checkpoint});
    if(run?.id===id) await refreshRun();
  });
  if($('baseline')) click('baseline',async()=>{
    const {id,needsBaseline:expected}=run;
    if(!confirm('Have you checked that this is the latest journal and reconciled all prior effects? This enables controls. No steps will start.')) return;
    await api('baseline',{id,expected,reconciled:true});
    if(run?.id===id) await refreshRun();
  });
  if($('report')) click('report',reportDialog);
  if($('deliver')) click('deliver',()=>deliveryDialog());
  (run.approvedBundles||[]).forEach((archive,i)=>click('approvedBundle'+i,async()=>{
    const id=run.id;
    if(!confirm('Save this exact reviewed ZIP privately? Its contents can include original sources.')) return;
    const file=await api('approved-bundle',{id,archive,confirmPrivate:true});
    if(file.sha256!==archive.sha256) throw Error('The selected archive changed.');
    await saveZip(file,'reviewed-'+file.sha256.slice(0,12));
    if(id===run?.id) notify('Archive bytes match the reviewed digest.');
  }));
  (run.deliveryIds||[]).forEach((id,i)=>click('checkReceipt'+i,()=>deliveryDialog(id)));
  if($('readCandidate')) click('readCandidate',()=>decisionReader(run.id,runNode,state.token));
  if($('proof')) click('proof',async()=>{
    const id=run.id;
    if(!confirm('Download a private archive of this graph, all inputs, outputs and decision history? Keep it out of shared folders.')) return;
    const proof=await api('evidence',{id,confirmPrivate:true});
    const digest=await saveZip(proof,'evidence-'+id);
    modal('Private evidence','<p>SHA-256</p><pre>'+esc(digest)+'</pre>');
  });
  ids.forEach((id,i)=>click('state'+i,()=>seekRun(id)));
  for(const cmd of controls) click('cmd-'+cmd,()=>actionDialog(cmd,false));
  for(const cmd of actions) click('cmd-'+cmd,()=>actionDialog(cmd,true));
  if($('nested')) click('nested',enterChild);
  if($('openHold')) click('openHold',()=>seekRun(heldInside(runNode)));
  if($('whichRound')) $('whichRound').onchange=guard(e=>{
    if(e.target.value) enterChild(Number(e.target.value));
  });
  click('refresh',refreshRun);
  click('allRuns',()=>{exitRun();return showRuns();});
}
async function showRuns(){
  tab='runs';renderPanel();
  if(!snapshot){
    const pending=await api('inbox',{});
    if(tab==='runs'&&!snapshot) RunInspector.receive(pending);
  }
}
function mode(list){
  outline=list;
  render();
  focusSelection();
}
function key(e){
  if(document.body.inert){e.preventDefault();return;}
  if($('modal').open||drag&&e.key!=='Escape') return;
  const cmd=e.metaKey||e.ctrlKey,k=e.key.toLowerCase();
  const input=e.target.matches('input,textarea,select');
  if(cmd&&k==='s'){e.preventDefault();if(input) e.target.blur();return e.shiftKey?GraphLibrary.duplicate():save();}
  if(cmd&&k===','){e.preventDefault();return providerSettings();}
  if(cmd&&k==='i'){e.preventDefault();return Inbox.show();}
  if(input) return;
  if(cmd&&k==='z'){e.preventDefault();return e.shiftKey?travel(future,past):travel(past,future);}
  if(cmd) return;
  if(k==='escape'){cancelPointer();$('thread').hidden=true;select(null);return;}
  if(k==='f'){fit();return;}
  if(k==='o'){mode(!outline);return;}
  if(k==='n'&&!locked){palette();return;}
  if(k==='?' ){shortcuts();return;}
  const id=e.target.closest('[data-node]')?.dataset.node;
  const index=e.target.closest('[data-edge]')?.dataset.edge;
  const focused=id??(index===undefined?selection:Number(index));
  const inGraph=e.target.closest('#stage,#outline');
  if(inGraph&&k==='p'&&!locked&&typeof focused==='string'){e.preventDefault();CycleEditor.begin(focused);return;}
  if(['backspace','delete'].includes(k)){
    if(!inGraph) return;
    e.preventDefault();
    if(locked) return;
    selection=focused;
    remove();
    return;
  }
  if(k==='+'||k==='=') zoom(view.z*1.2);
  if(k==='-') zoom(view.z/1.2);
  if((k==='enter'||k===' ')&&id&&!outline){
    e.preventDefault();
    select(id);
    if(tab==='inspect'&&!locked) $('label')?.focus();
    else focusSelection();
    return;
  }
  if(!inGraph||!['arrowup','arrowdown','arrowleft','arrowright'].includes(k)) return;
  e.preventDefault();
  const sign=['arrowup','arrowleft'].includes(k)?-1:1;
  if(outline){
    const entries=[...graph.nodes.map(n=>n.id),...graph.edges.map((_,i)=>i)];
    const start=entries.indexOf(focused);
    if(entries.length) select(entries[start<0?0:(start+sign+entries.length)%entries.length]);
  }else if(!locked&&(id||current())){
    selection=id||selection;
    edit(()=>current()[['arrowup','arrowdown'].includes(k)?'y':'x']+=sign*(e.shiftKey?10:1));
  }
  focusSelection();
}
function shortcuts(){
  modal('Keyboard shortcuts','<pre>⌘ I          Decision inbox\n⌘ S          Save graph\n⇧ ⌘ S        Save As…\n⌘ ,          Settings\n⌘ Z          Undo\n⇧ ⌘ Z        Redo\nN            Add node\nO            Canvas or outline\nF            Fit graph\n+ / −        Zoom\nArrows       Move node or browse outline\n⇧ Arrows     Move 10 pixels\nDelete       Remove selection\nEsc          Cancel or deselect</pre><p>Drag the background or scroll to pan. Pinch to zoom. Drag an output onto a node, or use Connect in the inspector. Drag the input end of a selected wire to move it.</p>');
}
window.studioUpdateReadiness=async()=>{
  document.activeElement?.blur();
  const {busy}=await api('update-readiness',{});
  if(busy||preparingBuilder||pendingWrites||$('send').disabled) return 'Wait for current work to finish, or pause the run before updating.';
  if(saving||window.studioSaveFailed) return 'Confirm the save before updating.';
  if($('modal').open||Inbox.dirty()||CycleEditor.active()) return 'Finish or close the open editor first.';
  const root=snapshot||{graph,saved,parents,locked,proposal,intent:$('intent').value};
  if([root,...root.parents].some(c=>!c.locked&&(JSON.stringify(c.graph)!==c.saved||c.proposal||c.intent?.trim())))
    return 'Save the graph and finish or clear any builder draft before updating.';
  return 'ready:'+(document.body.dataset.savedDigest||'');
};
function init(){
  document.querySelectorAll('[data-icon]').forEach(el=>{
    el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon));
    if(el.title) el.setAttribute('aria-label',el.title);
  });
  const handlers={
    save,saveAs:()=>GraphLibrary.duplicate(),validate,library:libraryModal,start:startDialog,json:jsonModal,keys:shortcuts,fit,
    close:Inbox.dismiss,inbox:Inbox.show,
    undo:()=>travel(past,future),redo:()=>travel(future,past),add:palette,
    inspectTab:()=>{tab='inspect';renderPanel();},runsTab:showRuns,
    title:()=>{select(null);tab='inspect';render();$('name')?.focus();},
    outlineTab:()=>mode(true),canvasTab:()=>mode(false),
    minus:()=>zoom(view.z/1.2),plus:()=>zoom(view.z*1.2),scale:()=>zoom(1),
    history:()=>{$('thread').hidden=!$('thread').hidden;thread();}
  };
  for(const [id,fn] of Object.entries(handlers)) click(id,fn);
  $('mode').onchange=()=>{
    builderEpoch++;builderUpdate=null;
    providerDefault=$('mode').value;
    updateComposer();
    messages=[];proposal=null;thread();$('thread').hidden=true;
  };
  $('ask').onsubmit=guard(build);
  click('reviewSend',e=>build(e,true));
  click('providerSettings',providerSettings);
  $('intent').oninput=e=>{textRevision++;queueDraftCheck();e.target.style.height='auto';e.target.style.height=e.target.scrollHeight+'px';};
  $('intent').onkeydown=e=>{
    if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('ask').requestSubmit();}
  };
  $('outline').onclick=e=>{
    const el=e.target.closest('button');
    if(el?.dataset.node&&CycleEditor.toggle(el.dataset.node)) return;
    if(el){select(el.dataset.node??Number(el.dataset.edge));focusSelection();}
  };
  const stage=$('stage');
  stage.onpointerdown=guard(startPointer);
  stage.onpointermove=movePointer;
  stage.onpointerup=guard(endPointer);
  stage.onpointercancel=cancelPointer;
  stage.onlostpointercapture=()=>{if(drag) cancelPointer();};
  stage.addEventListener('wheel',e=>{
    e.preventDefault();
    if(drag) return;
    const r=stage.getBoundingClientRect();
    if(e.ctrlKey||e.metaKey) zoom(view.z*Math.exp(-e.deltaY*.01),e.clientX-r.left,e.clientY-r.top);
    else{view.x-=e.deltaX;view.y-=e.deltaY;transform();}
  },{passive:false});
  window.addEventListener('keydown',guard(key));
  window.addEventListener('resize',fit);
  window.addEventListener('beforeunload',e=>{
    const root=snapshot||{graph,saved,parents};
    if(Inbox.dirty()||[root,...root.parents].some(c=>!c.locked&&JSON.stringify(c.graph)!==c.saved)){
      e.preventDefault();e.returnValue='';
    }
  });
  render();
  Inbox.init();CycleEditor.init();
  const rev=revision,scope=epoch;
  bootstrap().then(data=>{
    if(scope!==epoch||rev!==revision) return;
    loadGraph(library[0]||empty(),false,!!library.length);
    if(data.openInbox&&!$('modal').open) return Inbox.show();
  }).catch(error=>notify(error.message));
}
init();
