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
// Keep the spelling of identifiers, JSON and exact-match values intact.
const exactAttributes={autocorrect:'off',autocapitalize:'off',spellcheck:'false',autocomplete:'off'};
const exactText=Object.entries(exactAttributes).map(([key,value])=>' '+key+'="'+value+'"').join('');
const exactFields=new Set([
  'id','port','version','copyVersion','cfg-fields','cfg-until','source','schemaJSON','stepRaw',
  'fieldId','fieldSource','sc-id','sc-path','sc-glob','sc-process','sc-zone','sc-cron',
  'cfg-limit','cfg-expiresAfter','callLimit','extraAttempts','sc-quiet','sc-limit',
  'catNamespace','catRepo','catRepoId','catLogin','catUserId','catPackage','catReceiptId'
]);
const exactField=id=>exactFields.has(id)||/^(key|optionSource|optionValue)\d+$/.test(id);
const field = (id,label,value,choices,exact=exactField(id)) => `<label>${esc(label)}${Array.isArray(choices)
  ? `<select id="${id}">${choices.map(v=>`<option ${v===value?'selected':''} value="${esc(v)}">${esc(v||'None')}</option>`).join('')}</select>`
  : choices ? `<textarea id="${id}" rows="${choices}"${exact?exactText:''}>\n${esc(value)}</textarea>`
  : `<input id="${id}" value="${esc(value)}"${exact?exactText:''}>`}</label>`;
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
function reviewContext(g,author,context,edges){
  if(author===context||node(author,g)?.kind!=='agent') return false;
  const seen=new Set([context]);
  for(const id of seen){
    if(!['agent','script','check','review'].includes(node(id,g)?.kind)) return false;
    const incoming=edges.filter(e=>e.to===id);
    if(!incoming.length||incoming.some(e=>e.when!=='always')) return false;
    for(const e of incoming) if(e.from!==author) seen.add(e.from);
  }
  return true;
}
function needsText(n){
  return n.kind==='loop'||(n.kind==='check'&&['contains','equals'].includes(n.config.op))||
    (n.kind==='script'&&['trim','upper','lower','contains','equals','join','fixture'].includes(n.config.op));
}
// Compute both ends before editing. A second review wire also names the first wire.
function connectionPlan(g,from,to,type,previous,outlet){
  const dest=node(to,g);
  if(!node(from,g)||!dest||dest.kind==='input') throw Error('Choose a valid input.');
  const edges=g.edges.filter(e=>e!==previous);
  const seen=new Set([to]);
  for(const id of seen) for(const e of edges) if(e.from===id) seen.add(e.to);
  if(seen.has(from)) throw Error('That wire would create a cycle.');
  const attached=edges.filter(e=>e.to===to);
  const used=attached.map(e=>e.port);
  const keep=previous?.to===to;
  const bundle=dest.kind==='script'&&dest.config.op==='bundle';
  let port=previous?.port||(bundle?from:unique(from,used));
  if(dest.kind==='review'){
    if(attached.length>=2) throw Error('A review accepts one author and one supporting input. Change an existing wire.');
    if(type!=='object'||attached.some(e=>e.type!=='object')) throw Error('A review needs the object from its author.');
    if(attached.length){
      const peer=attached[0];
      let role;
      if(reviewContext(g,peer.from,from,edges)) role='context';
      else if(reviewContext(g,from,peer.from,edges)) role='artifact';
      else throw Error('Connect the author and evidence derived only from that author on unconditional wires.');
      if(keep&&['artifact','context'].includes(port)&&role!==port)
        throw Error('This changes the review author. Reconnect the author and its supporting evidence.');
      return {port:role,peer,peerPort:role==='artifact'?'context':'artifact'};
    }
    if(node(from,g).kind!=='agent') throw Error('Connect the authoring agent first. Then add supporting evidence.');
  }
  if(pinned(dest)){
    const ins=CycleEditor.ports(dest,g).ins;
    const free=ins.filter(p=>!used.includes(p.id));
    if(!free.length||attached.length>=ins.length) throw Error('No free Cycle input. Select an existing wire to change its source.');
    const compatible=free.filter(p=>p.out===type);
    if(!compatible.length) throw Error('Free Cycle inputs need '+[...new Set(free.map(p=>p.out))].join(' or ')+'. This output is '+type+'.');
    if(!keep||ins.length>1&&!compatible.some(p=>p.id===port))
      port=(compatible.find(p=>p.id===(outlet||from))||compatible[0]).id;
  }
  if(bundle){
    if(used.length>=510) throw Error('A ZIP can have up to 510 inputs.');
    const taken=new Set(['manifest',...used.map(p=>p.toLowerCase())]);
    const base=port;
    for(let i=2;taken.has(port.toLowerCase());i++) port=base.slice(0,42)+'_'+i;
  }
  const op=dest.config.op;
  const single=dest.kind==='loop'||dest.kind==='check'||(dest.kind==='human'&&!dest.config.form)||
    (dest.kind==='script'&&!['join','collect','bundle','documents','template','program'].includes(op));
  if(single&&attached.length) throw Error('This step takes one input. Change its existing wire instead.');
  if(['check','script'].includes(dest.kind)&&['field','dependencies','schema','sources'].includes(op)&&type!=='object')
    throw Error('This step needs an object. This output is '+type+'.');
  if(dest.kind==='script'&&op==='count'&&!['object','array','text'].includes(type))
    throw Error('Count needs text, an array or an object.');
  if(needsText(dest)&&type!=='text')
    throw Error('This step needs text. '+(node(from,g).kind==='agent'?'Open Connect on the agent and choose a text field.':'Choose a text output.'));
  if(!slug.test(port)||used.includes(port)) throw Error('Use a unique input name for this destination.');
  return {port};
}
function connect(g,from,to,outlet){
  const type=outlet?CycleEditor.wireType({from,outlet},g):node(from,g)?.out;
  if(!type) throw Error('Choose a valid output.');
  const {port,peer,peerPort}=connectionPlan(g,from,to,type,null,outlet);
  if(peer) peer.port=peerPort;
  g.edges.push({from,to,port,type,when:'always',...(outlet?{outlet}:{})});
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
  const write=body!==undefined&&!['inbox','read','updates','update-readiness','status','validate','rehearse','build-check'].includes(op);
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
    const message=data.code?(data.guidance||explain(data.code))+
      (data.attempted?' The turn may have started. Check the run and account usage.':' No turn was sent.'):data.error;
    throw Object.assign(Error(message||r.statusText),{code:data.code,attempted:data.attempted,
      repair:data.repair,providerHold:data.providerHold});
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
  if(!snapshot&&!parents.some(parent=>parent.past===past)&&jsonDrafts.has(past)&&
      !confirm('Close this graph and discard its JSON draft? Cancel to keep the draft.')){
    jsonModal();
    throw Error('The graph remains open. Apply or discard the JSON draft, or keep it here.');
  }
  if(!parents.length&&!snapshot) confirmedSnapshot(savedPins[library.indexOf(g)]||'');
  graph=copy(g);
  edition=repair=builderUpdate=null;
  saved=isSaved?JSON.stringify(graph):'';
  selection=graph.nodes[0]?.id??null;
  past=[];future=[];messages=[];proposal=null;
  locked=readOnly;
  if(!graph.nodes.length) globalThis.BuilderDock?.open();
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
  if(snapshot) RunInspector.manual(typeof value==='string'&&qualified(value)!==runNode);
  CycleEditor.reset();
  selection=value;
  pending='';
  tab=snapshot?'runs':'inspect';
  if(snapshot) runNode=current()?qualified(selection):'';
  render();
  if(snapshot&&current()) RunInspector.showStep();
}
function updateUndo(){
  $('undo').disabled=locked||!past.length;
  $('redo').disabled=locked||!future.length;
}
function renderChrome(){
  jsonBadge();
  $('title').innerHTML='<span>'+esc(graph.name)+'</span>'+icon('down',13);
  $('status').textContent=inspectorDraft?.rejected?'Check field':repair?'Repair draft':edition?'New version':locked?(snapshot?'Run snapshot':'Pinned'):dirty()?'Graph unsaved':parents.length?'Saved · pin pending':'Graph saved';
  updateUndo();
  $('add').disabled=locked;
  if($('arrange')) $('arrange').disabled=locked||graph.nodes.length<2||CycleEditor.active();
  $('save').disabled=locked||saving||!!repair;
  $('saveAs').disabled=locked||saving||!!parents.length||!!repair;
  $('start').disabled=locked||!!parents.length||!!repair;
  if($('trySafely')) $('trySafely').disabled=!globalThis.Rehearsal?.available();
  $('library').disabled=!!parents.length||!!snapshot;
  $('compose').hidden=locked;
  $('canvasTab').classList.toggle('active',!outline);
  $('outlineTab').classList.toggle('active',outline);
  $('canvasTab').setAttribute('aria-pressed',String(!outline));
  $('outlineTab').setAttribute('aria-pressed',String(outline));
  $('stage').hidden=$('zoom').hidden=outline;
  $('outline').hidden=!outline;
  if(typeof EmptyCanvas!=='undefined') EmptyCanvas.render();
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
  if(typeof Recovery!=='undefined') Recovery.refresh();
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
  const h=($('stage').clientHeight||$('work').clientHeight-58)-(locked||globalThis.BuilderDock?.minimized?60:135);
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
function wires(){
  const connectionPath=wireRouter(graph.nodes);
  $('wires').innerHTML=graph.edges.map((e,i)=>{
    const a=node(e.from),b=node(e.to);
    if(!a||!b) return '';
    const peers=graph.edges.filter(w=>w.from===e.from&&w.to===e.to);
    const offset=(peers.indexOf(e)-(peers.length-1)/2)*Math.min(58,300/peers.length);
    const {d,arrow,x,y,width:span}=connectionPath(a,b,offset,peers.length);
    const text=[e.outlet,e.when==='always'?'':e.when].filter(Boolean).join(' · ');
    const width=Math.floor(span/7);
    const label=text.length<=width?text:width>=3?text.slice(0,width-1)+'…':'';
    const related=selection===e.from||selection===e.to;
    const source=evidence(e.from+(e.outlet?'/'+e.outlet:''));
    const active=source?.status==='completed'&&(e.when==='always'||String(source.output)===e.when.replace(/^only-/,''));
    return `<g data-edge="${i}" class="${selection===i?'selected':related?'related':''} ${active?'traversed':''} ${CycleEditor.issuesFor(e)?'brokenWire':''}"><title>${esc(e.from+(e.outlet?'.'+e.outlet:'')+' → '+e.to+'.'+CycleEditor.inputLabel(e)+' · '+e.when)}</title>
      <path class="link" d="${d}"/><path class="link direction" stroke-linecap="round" d="${arrow}"/><path class="hit" d="${d}"/>
      <text text-anchor="middle" x="${x}" y="${y}">${esc(label)}</text></g>`;
  }).join('')+'<path class="preview" id="preview"/>';
}
// A named Cycle exit keeps the original step label in the graph.
function stepTitle(n){
  return n.kind==='script'&&n.config?.op==='identity' ? (cardCopy(n).title??n.label) : n.label;
}
function draw(){
  transform();
  wires();
  const revisions=Returns.rows(graph);
  $('returnPaths').innerHTML=Returns.paths(revisions,selection);
  const selectedWire=edge();
  if(selectedWire) $('stage').setAttribute('aria-description','Selected connection: '+selectedWire.from+' → '+selectedWire.to+'.'+CycleEditor.inputLabel(selectedWire)+' · '+selectedWire.when);
  else $('stage').removeAttribute('aria-description');
  $('nodes').innerHTML=graph.nodes.map(n=>{
    const state=displayState(n);
    const update=CycleEditor.next(n),isMember=CycleEditor.chosen(n.id);
    const child=pinned(n)?graph.packages[n.config.pin]:null;
    const status=cardState(state,run);
    return `<div role="button" tabindex="0" ${locked?'':'aria-haspopup="menu" aria-keyshortcuts="Shift+F10"'} aria-pressed="${selection===n.id}" aria-label="${esc(stepTitle(n)+' '+Steps.label(n)+' · '+n.out+(child?' · v'+child.version:'')+(status?' · '+status.label:'')+(update?' · update available':'')+(isMember?' · selected for packaging':'')+Returns.badgeLabel(revisions,n))}" data-node="${esc(n.id)}" class="node ${esc(n.kind)} ${esc(status?.tone||'')} ${selection===n.id?'selected':''} ${isMember?'member':''}" style="left:${Number(n.x)}px;top:${Number(n.y)}px">
      ${renderNodeCard(n,state,child,update,{status,locked,snapshot,canOpen:child&&!locked&&!pending&&!CycleEditor.active()})}
      ${Returns.badgeMarkup(revisions,n)}
      ${n.kind!=='input'?'<span class="port in" title="Input"></span>':''}
      <span class="port out ${pending===n.id?'armed':''}" title="Connect output"></span></div>`;
  }).join('');

  if(outline){
    $('outline').innerHTML='<h2>Nodes</h2>'+
      (graph.nodes.length?'':'<p>Add a node or describe a graph below.</p>')+graph.nodes.map(n=>
      `<button class="item ${selection===n.id?'active':''} ${CycleEditor.chosen(n.id)?'member':''}" ${locked?'':'aria-haspopup="menu" aria-keyshortcuts="Shift+F10"'} aria-pressed="${selection===n.id}" data-node="${esc(n.id)}">${tile(n.kind)}<span class="grow cut">${esc(stepTitle(n))}</span><small>${esc(Steps.label(n))} · ${esc(n.out)}</small>${CycleEditor.next(n)?'<b>Update available</b>':''}${displayState(n)?badge(displayState(n).status):''}</button>`
    ).join('')+'<hr><h2>Wires</h2>'+graph.edges.map((e,i)=>
      `<button class="item ${selection===i?'active':''} ${CycleEditor.issuesFor(e)?'brokenWire':''}" aria-pressed="${selection===i}" data-edge="${i}">${esc(e.from+(e.outlet?'.'+e.outlet:'')+' → '+e.to+'.'+CycleEditor.inputLabel(e))}<span class="grow"></span>${esc(e.when)}</button>`
    ).join('')+Returns.outlineMarkup(revisions,selection);
  }
}
function wire(from,to,outlet){
  edit(()=>{connect(graph,from,to,outlet);selection=graph.edges.length-1;});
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
  if(from!==prev.from||!next.outlet) delete next.outlet;
  next.type=CycleEditor.wireType(next);
  if(!next.type) throw Error('Choose a valid output.');
  if(next.when!=='always'&&next.type!=='boolean')
    throw Error('Choose a Boolean output or explicitly change the branch first.');
  const {port,peer,peerPort}=connectionPlan(graph,from,to,next.type,prev,next.outlet);
  if(peer) peer.port=peerPort;
  graph.edges[index]={...next,port};
  propagate(graph);
  selection=index;
}
function startPointer(e){
  if(e.button!==0||e.ctrlKey||drag) return;
  e.preventDefault();
  const box=e.target.closest('[data-node]'),line=e.target.closest('[data-edge]');
  const id=box?.dataset.node;
  // Commit the inspector before replacing any of its controls.
  document.activeElement?.blur();
  if(Returns.activate(e)) return;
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
    if(snapshot){focusSelection();return;}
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
    $('returnPaths').innerHTML=Returns.paths(Returns.rows(graph),selection);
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
  const {x,y}=Arrange.initial(graph,kind,selection);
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
function enterChild(iteration,seeking=false){
  if(snapshot) RunInspector.manual(!seeking);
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
  if(snapshot&&!seeking) RunInspector.showStep();
}
function leaveChild(){
  if(snapshot) RunInspector.manual(true);
  if(saving) return;
  if(!locked&&jsonDrafts.has(past)){
    if(!confirm('Return to the parent and discard the JSON draft and any unsaved graph edits?')) return;
  }else if(!locked&&!confirm(dirty()?'Discard these edits? The parent will keep its previous pin.':
    'This fork is saved separately. Go back without updating the parent pin?')) return;
  restore(parents.pop());
  focusSelection();
  if(snapshot) RunInspector.showStep();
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
    function omissions(){
      const skipped=result.omitted;
      const fallback='<p role="alert" class="bad">Incomplete results · Some local records could not be checked.</p>';
      if(!skipped) return result.warnings.length?fallback:'';
      const {saved,runs,missing,repairs}=skipped;
      const safeId=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
      if(![saved,runs,missing].every(n=>Number.isSafeInteger(n)&&n>=0)||!Array.isArray(repairs)||
         repairs.some(r=>!safeId(r?.digest))) return fallback;
      const total=saved+runs+missing+repairs.length;
      if(!total) return result.warnings.length?fallback:'';
      const reasons=[];
      if(saved) reasons.push(saved+(saved===1?' saved graph':' saved graphs')+' could not be verified.');
      if(runs) reasons.push(runs+(runs===1?' run snapshot':' run snapshots')+' could not be verified.');
      if(missing) reasons.push(missing+(missing===1?' run journal is missing.':' run journals are missing.'));
      if(repairs.length) reasons.push(repairs.length+(repairs.length===1?' saved graph needs':' saved graphs need')+' text in a Contains step.');
      const versionLabel=value=>typeof value==='string'&&/^[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}$/.test(value)
        ? 'v'+esc(value) : 'Version unavailable';
      const ids=repairs.map(({digest,version})=>
        '<li>'+versionLabel(version)+' · <code class="mono">'+esc(digest)+'</code></li>').join('');
      const issues=result.skippedRecords;
      const known=Number.isSafeInteger(issues?.invalid)&&issues.invalid>0&&issues.invalid<=saved&&
        Array.isArray(issues.snapshots)&&issues.snapshots.length<=Math.min(40,issues.invalid)&&
        issues.snapshots.every(row=>safeId(row?.digest));
      const explain=reason=>reason==='version'?'Check the version number. Use three numbers such as 1.2.3.':
        reason==='format'?'Check which Studio version created this graph.':'Check the graph definition against a trusted copy.';
      const records=known?issues.snapshots.map(row=>
        '<li>Saved graph · '+versionLabel(row.version)+'<br>'+explain(row.reason)+
        '<br><code class="mono">'+esc(row.digest)+'</code></li>').join(''):'';
      const inspect=saved||runs||missing?'<details><summary>Inspect skipped records</summary>'+
        (saved?'<p>Keep the originals unchanged. Compare saved graphs with a trusted backup before changing this pin.</p>':'')+
        (records?'<p>These snapshot IDs match the saved files, but Studio could not validate the graphs.</p>'+
          '<ul>'+records+'</ul>'+(issues.invalid>issues.snapshots.length?
            '<p>Showing '+issues.snapshots.length+' of '+issues.invalid+' invalid graphs.</p>':''):'')+
        (saved>(known?issues.invalid:0)?'<p>Some saved graph IDs are unavailable. Check that the files are readable and unchanged.</p>':'')+
        (runs||missing?'<p>Check Runs against your backup. Keep the run history intact. Starting a new run cannot restore an earlier record.</p>':'')+
        '</details>':'';
      return `<p role="alert" class="bad">Incomplete results · ${total} ${total===1?'record':'records'} skipped. ${reasons.join(' ')}</p>
        <p>Skipped records may also use this pin.</p>`+inspect+
        (ids?`<details><summary>Find the snapshots that need search text</summary>
          <p>Search Graphs for each snapshot ID. Choose Make a Copy and fill in Text to find. The original stays unchanged and remains outside this count.</p>
          <ul>${ids}</ul></details>`:'');
    }
    const notice=omissions();
    const count=result.instances+' '+(notice?'verified ':'')+(result.instances===1?'reference':'references');
    modal('Uses of this pin',`<p class="mono">${esc(pin)}</p>
      <p class="scope">${count} across ${entries.length} local graph ${entries.length===1?'version':'versions'}. A fork changes only the parent step you repin. Saved versions and existing runs keep their pins.</p>
      ${notice}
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
// An inspector edit can outlive focus. Do not let actions use the previous graph.
let inspectorDraft=null;
Object.defineProperty(window,'studioInspectorPending',{get:()=>!!inspectorDraft});
function finishInspectorEdit(){
  if(inspectorDraft&&!inspectorDraft.rejected) inspectorDraft.commit();
  if(!inspectorDraft) return true;
  inspectorDraft.input.focus();
  return false;
}
function guardInspectorAction(event){
  if(!inspectorDraft||$('modal').open) return;
  const {target}=event;
  if(target===inspectorDraft.input) return;
  if(target===$('revertField')){
    if(event.type==='pointerdown') event.preventDefault();
    return;
  }
  if(!finishInspectorEdit()){
    event.preventDefault();
    event.stopImmediatePropagation();
  }
}
function bind(id,apply,refresh=false){
  const input=$(id);
  let accepted=input.value;
  function commit(){
    if(!input.isConnected||locked) return;
    const focused=document.activeElement===input,value=input.value;
    const correcting=!!$('revertField');
    inspectorDraft=null;
    try{
      if(value!==accepted) edit(()=>apply(value),refresh||correcting);
      else if(correcting) render();
      accepted=value;
    }catch(error){
      // edit restored a graph copy. Use the new field and its new graph bindings.
      const field=$(id);
      field.value=value;
      inspectorDraft={input:field,rejected:true};
      field.setAttribute('aria-invalid','true');
      field.setAttribute('aria-describedby','fieldError');
      field.closest('label').insertAdjacentHTML('afterend',
        '<p id="fieldError" role="alert" class="bad">'+esc(error.message)+'</p>'+
        button('revertField','Revert field'));
      // Tab must not move to a second editor and overwrite this draft.
      $('panel').querySelectorAll('input,textarea,select').forEach(el=>{if(el!==field) el.disabled=true;});
      $('status').textContent='Check field';
      $('revertField').onclick=()=>{
        inspectorDraft=null;
        render();
        $(id)?.focus();
      };
      field.focus();
      return;
    }
    const replacement=$(id);
    if(focused&&replacement&&replacement!==input&&!replacement.disabled) replacement.focus();
  }
  input.oninput=()=>{
    // Discard in-flight validation and run previews as soon as typing starts.
    revision++;
    inspectorDraft={input,commit};
  };
  input.onchange=commit;
  input.onblur=()=>{
    if(inspectorDraft?.input===input&&!inspectorDraft.rejected) commit();
  };
}
function renderPanel(){
  if(inspectorDraft) return; // Background pin updates can refresh the panel after blur.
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
  $('panel').innerHTML='<h2>Connection</h2><p>'+esc(e.type)+' output</p>'+
    (issue?'<p class="bad">'+esc(issue)+'</p>':'')+
    field('from','Source',e.from,graph.nodes.map(n=>n.id))+CycleEditor.selectOutlet(e)+
    field('to','Destination',e.to,graph.nodes.filter(n=>n.kind!=='input').map(n=>n.id))+
    CycleEditor.inputField(e)+field('when','Follow wire',e.when,(e.type==='boolean'||e.when!=='always')?['always','true','false','only-true','only-false']:['always'])+
    (e.type==='boolean'?'<p>True or false joins the matching input with any others. Only-true or only-false skips the entire destination if the condition does not match.</p>':'')+
    '<hr>'+button('remove','Delete wire','danger edit');
  if($('outlet')) bind('outlet',v=>{
    if(v&&!CycleEditor.ports(source).outs.some(p=>p.id===v)) throw Error('Choose a pinned Cycle output.');
    rewire(selection,e.from,e.to,{outlet:v});
  },true);
  for(const k of ['from','to','port','when']) bind(k,v=>{
    if(k==='from'||k==='to'){
      rewire(selection,k==='from'?v:e.from,k==='to'?v:e.to);
    }else{
      if(k==='port'&&pinned(node(e.to))&&!CycleEditor.ports(node(e.to)).ins.some(p=>p.id===v))
        throw Error('Choose a pinned Cycle input.');
      if(k==='port'&&(!slug.test(v)||graph.edges.some(a=>a!==e&&a.to===e.to&&a.port===v)))
        throw Error('Use a unique input name for this destination.');
      e[k]=v;
      propagate(graph);
    }
  },true);
  click('remove',remove);
}
function revisionAgents(n){
  if(n.kind==='review'){
    const inputs=graph.edges.filter(e=>e.to===n.id);
    const subject=inputs.length===1?inputs[0]:inputs.find(e=>e.port==='artifact');
    return subject&&node(subject.from)?.kind==='agent'?[subject.from]:[];
  }
  const parents=new Map(graph.nodes.map(a=>[a.id,[]]));
  for(const e of graph.edges) if(parents.has(e.from)) parents.get(e.to)?.push(e.from);
  const seen=new Set([n.id]);
  for(const id of seen) for(const parent of parents.get(id)) seen.add(parent);
  return graph.nodes.filter(a=>a.kind==='agent'&&seen.has(a.id)).map(a=>a.id);
}
function revisionField(n,label,agents,stale){
  const id=n.config.target,review=n.kind==='review';
  const hint=review?(stale?'Reconnect the author directly to this review. Use the artifact port if there are two inputs.':''):
    stale?(agents.length?'Choose another agent or select None to clear the target.':
      'Reconnect the agent or select None to clear the target.'):
    !agents.length?'No agent supplies this step. Connect an agent earlier in this branch to allow revision requests.':'';
  const disabled=review||(!agents.length&&!stale);
  const attrs=(disabled?' disabled':'')+(stale?' aria-invalid="true"':'')+(hint?' aria-describedby="revisionHelp"':'');
  return `<label>${esc(label)}<select id="cfg-target"${attrs}>
    ${stale?`<option selected disabled value="${esc(id)}">${esc(id)} · unavailable</option>`:''}
    <option value="">${review?'No author connected':'None'}</option>
    ${agents.map(agent=>`<option ${agent===id?'selected':''} value="${esc(agent)}">${esc(agent)}</option>`).join('')}
    </select></label>${hint?`<p id="revisionHelp">${esc(hint)}</p>`:''}`;
}
function inspectNode(n){
  const k=n.kind,c=n.config;
  const config=Object.keys(kinds[k][1]).filter(f=>!['arg','op'].includes(f)&&!(f==='fields'&&c.contract));
  const isContract=k==='agent'||(k==='check'&&c.op==='schema');
  const optionalTarget=['script','check','human'].includes(k);
  const targets=optionalTarget||k==='review'?revisionAgents(n):[];
  // Keep disconnected targets available for repair. Review always needs an author.
  if(optionalTarget&&(targets.length||Object.hasOwn(c,'target'))) config.push('target');
  if(k==='human') config.push('expiresAfter');
  const names={expiresAfter:'Decision window (seconds)',prompt:'Instructions',fields:'Output fields · one per line',
    criteria:'Criteria · one per line',limit:'Number of passes · 0 to 25',until:'Stop when text contains (optional)',target:k==='review'?'Agent to review':k==='human'?'Revision target':'On failure · return to agent'};
  const links=graph.edges.map((e,i)=>({e,i})).filter(({e})=>[e.from,e.to].includes(n.id));
  const stale=c.target&&!targets.includes(c.target);
  const options={prompt:5,fields:3,criteria:4};
  const free=k==='input'||(k==='script'&&['field','program'].includes(c.op));
  $('panel').innerHTML=`<div class="row ${esc(k)}">${tile(k)}<div class="cut"><div class="kicker">${esc(Steps.label(n))}</div><h2 class="cut" id="nodeTitle">${esc(stepTitle(n))}</h2></div></div>
    ${globalThis.Rehearsal?.available()?button('tryStep','Try this step safely','raised tryStepButton'):''}
    ${CycleEditor.summary(n)}
    ${field('label',CycleEditor.returnValue?.(n)?'Label when used as a script':'Label',n.label)}${field('id','Node ID',n.id)}
    ${field('out','Output type',n.out,types)}
    ${k==='input'&&n.out==='text'?`<label><input type="checkbox" id="requireValue"${c.required===true?' checked':''}${locked?' disabled':''}>Require a value</label>`:''}
    ${config.length?'<hr><div class="caps">Configuration</div>':''}
    ${Steps.summary(n)}
    ${config.map(key=>key==='pin'?'<pre>'+esc(c.pin)+'</pre>'+button('openChild','Open pinned graph')+button('uses','Find uses of this pin','item'):
      key==='target'?revisionField(n,names[key],targets,stale):field('cfg-'+key,names[key],Array.isArray(c[key])?c[key].join('\n'):c[key],options[key])).join('')}
    ${k==='review'&&!stale?'<p>Connect the author first. A second wire can supply evidence derived only from that artifact.</p>':''}
    ${isContract?Contracts.summary(n):''}
    ${k==='human'?`<p id="decisionWindowHelp">Enter whole seconds (1–604800). Leave blank for no deadline.
      The timer starts when this step asks for a decision and continues during pauses. If it expires, the step keeps waiting.
      Choose <strong>Renew window</strong> in Inbox before you decide.</p>${Forms.summary(n)}`:''}
    ${stale?'':Returns.inspectorMarkup(Returns.rows(graph),n)}
    <hr><div class="caps">Connections · ${links.length}</div>
    ${links.map(({e,i})=>button('link'+i,(e.from===n.id?'→ '+e.to:'← '+e.from)+(e.outlet?' · '+e.outlet+' → ':' · ')+CycleEditor.inputLabel(e),CycleEditor.issuesFor(e)?'item bad':'item')).join('')}
    ${locked?'':button('extractCycle','Package branch…','item edit extractLink')}
    ${locked?'':'<div class="row wrap">'+button('connect','Connect…','raised edit')+button('remove','Delete node','danger edit')+'</div>'}`;
  if($('tryStep')) click('tryStep',()=>Rehearsal.open(n.id));
  CycleEditor.mount(n);
  Steps.mount(n);
  $('out').disabled=!free;
  if(isContract) Contracts.mount(n);
  if(k==='human'){
    $('cfg-expiresAfter').setAttribute('aria-describedby','decisionWindowHelp');
    $('cfg-expiresAfter').setAttribute('inputmode','numeric');
    Forms.mount(n);
  }
  live('label',v=>{n.label=v;$('nodeTitle').textContent=stepTitle(n);});
  bind('id',v=>{if(n.id!==v){rename(graph,n.id,v);selection=v;}},true);
  bind('out',v=>{
    if(k==='input'&&v!=='text') delete c.required;
    n.out=v;
    propagate(graph);
  },true);
  if(k==='input'&&n.out==='text'&&!locked){
    const required=$('requireValue');
    required.onchange=()=>edit(()=>{
      if(required.checked) c.required=true;
      else delete c.required;
    },false);
  }
  for(const key of config){
    if(key==='pin'){
      click('openChild',enterChild);
      click('uses',()=>pinUses(c.pin));
      continue;
    }
    const update=['target','limit','expiresAfter'].includes(key)?bind:live;
    update('cfg-'+key,v=>{
      if(key==='target'){
        if(k==='review'||(v&&!revisionAgents(n).includes(v))) throw Error('Choose an agent that supplies this step.');
        if(v) c.target=v; else delete c.target;
      }else if(key==='expiresAfter'){
        if(!v) delete c.expiresAfter;
        else if(!/^\d+$/.test(v)||Number(v)<1||Number(v)>604800) throw Error('Enter whole seconds (1–604800). Leave blank for no deadline.');
        else c.expiresAfter=Number(v);
      }else if(key==='limit'){
        if(!/^\d+$/.test(v)||Number(v)>25) throw Error('Choose 0 to 25 iterations.');
        c.limit=Number(v);
      }else c[key]=Array.isArray(c[key])?v.split('\n'):v;
      propagate(graph);
    },key==='target');
  }
  links.forEach(({i})=>click('link'+i,()=>select(i)));
  if(locked) return;
  click('remove',remove);
  click('connect',()=>{
    const ids=[],blocked=[],reads=new Map(),choices=new Map(),rev=revision;
    const fields=n.kind==='agent'&&Array.isArray(c.fields)?c.fields.filter(key=>
      typeof key==='string'&&slug.test(key)&&(!c.contract||c.contract.schema?.properties?.[key]?.type==='string')):[];
    const outputs=[{id:'',out:n.out}];
    if(n.kind==='cycle') outputs.push(...CycleEditor.ports(n).outs);
    for(const target of graph.nodes){
      if(target.id===n.id||target.kind==='input') continue;
      try{
        if(n.kind==='agent'&&needsText(target)){
          const incoming=graph.edges.filter(e=>e.to===target.id);
          const direct=incoming.filter(e=>e.from===n.id);
          connectionPlan(graph,n.id,target.id,'text',direct[0]);
          if(direct.length>1)
            throw Error('This step needs one text input. Remove its current wires first.');
          if(!fields.length) throw Error('This step needs text. Add a text output field to this agent.');
          reads.set(target.id,direct[0]);
        }else{
          let reason;
          const available=outputs.filter(output=>{
            try{connectionPlan(graph,n.id,target.id,output.out,null,output.id);return true;}
            catch(error){reason=reason||error;return false;}
          });
          if(!available.length) throw reason;
          choices.set(target.id,available);
        }
        ids.push(target.id);
      }catch(error){
        blocked.push('<li><strong>'+esc(target.id)+'</strong> — '+esc(error.message)+'</li>');
      }
    }
    const reasons=blocked.length?'<details'+(ids.length?'':' open')+'><summary>Unavailable destinations ('+blocked.length+')</summary><ul>'+blocked.join('')+'</ul></details>':'';
    const picker=reads.size?`<div id="readField" hidden><p id="readHint"></p>
      <label>Agent text field<select id="textKey"><option value="">Choose a field…</option>
      ${fields.map(key=>'<option value="'+esc(key)+'">'+esc(key)+'</option>').join('')}</select></label></div>`:'';
    const outlets=outputs.length>1?'<label>Cycle output<select id="connectOutput"></select></label>':'';
    const controls=ids.length?field('dest','Destination',ids[0],ids)+picker+outlets+button('make','Connect','primary')
      :'<p>No destination is available. Add a node to receive this output.</p>';
    modal('Connect '+n.label,controls+reasons);
    if(!ids.length) return;
    if(outlets){
      const update=()=>{
        const matches=choices.get($('dest').value);
        const needChoice=matches.length>1&&matches[0].id;
        $('connectOutput').innerHTML=(needChoice?'<option value="">Choose an output…</option>':'')+
          matches.map(o=>`<option value="${esc(o.id)}">${esc(o.id||'Whole result')} · ${esc(o.out)}</option>`).join('');
        $('make').disabled=!!needChoice;
      };
      $('dest').onchange=update;
      $('connectOutput').onchange=()=>$('make').disabled=!choices.get($('dest').value).some(o=>o.id===$('connectOutput').value);
      update();
    }
    if(reads.size){
      const update=()=>{
        const dest=$('dest').value;
        $('readField').hidden=!reads.has(dest);
        $('readHint').textContent=reads.get(dest)
          ?'Replace the direct wire with a Read one field step.'
          :'Connect will add a Read one field step to send text instead of the whole object.';
        $('make').disabled=reads.has(dest)&&!$('textKey').value;
      };
      $('dest').onchange=()=>{$('textKey').value='';update();};
      $('textKey').onchange=update;
      update();
    }
    click('make',()=>{
      const to=$('dest').value;
      if(rev!==revision||node(n.id)!==n) throw Error('The graph changed. Open Connect again.');
      if(!ids.includes(to)) throw Error('Choose an available destination.');
      if(!reads.has(to)){
        const outlet=outlets?$('connectOutput').value:'';
        if(!choices.get(to).some(o=>o.id===outlet)) throw Error('Choose a compatible output.');
        wire(n.id,to,outlet);
      }else{
        const arg=$('textKey').value,previous=reads.get(to);
        if(!fields.includes(arg)) throw Error('Choose a text field.');
        edit(()=>{
          const id=unique('read_'+arg.slice(0,43),graph.nodes.map(a=>a.id));
          const x=Math.round((n.x+node(to).x)/2);
          let y=Math.round((n.y+node(to).y)/2);
          const step=y>0?-160:160;
          while(graph.nodes.some(a=>Math.abs(a.x-x)<222&&Math.abs(a.y-y)<132)) y+=step;
          graph.nodes.push({id,label:'Read '+arg,kind:'script',x,y,out:'text',config:{op:'field',arg}});
          if(previous) graph.edges.splice(graph.edges.indexOf(previous),1);
          connect(graph,n.id,id);
          connect(graph,id,to);
          selection=graph.edges.length-1;
          if(previous) graph.edges[selection].port=previous.port;
        });
      }
      closeModal();
      if(reads.has(to)) fit();
      $('from')?.focus();
    });
  });
}
function pickFile(fn,valid=()=>true){
  $('file').value='';
  $('file').onchange=guard(async()=>{
    const file=$('file').files[0];
    if(!file) return;
    let raw,g;
    try{
      raw=await file.text();
      if(!valid()) return;
      g=await api('parse',{raw});
    }catch(error){
      if(valid()) throw error;
      return;
    }
    if(valid()) await fn(g,raw);
  });
  $('file').click();
}
// Each open graph owns its undo history. Its JSON scratch follows that history
// through child graphs and snapshots, independently of graph saves and undo.
const jsonDrafts=new WeakMap();
// A repair copy has no snapshot yet. Bind its first save to this editor's history.
const pendingCopyNames=new WeakMap();
function hasJsonDraft(){
  const root=snapshot||{past,parents};
  return [root,...root.parents].some(item=>jsonDrafts.has(item.past));
}
function jsonBadge(){
  const control=$('json');
  if(!control?.lastChild) return;
  const pending=jsonDrafts.has(past);
  control.title=pending?'Return to your unapplied JSON draft':'Graph JSON';
  control.setAttribute('aria-label',control.title);
  control.lastChild.textContent=pending?'JSON · Draft':'JSON';
}
function jsonModal(){
  const key=past,scope=epoch,base=json(graph);
  const draft=locked?null:jsonDrafts.get(key);
  const original=draft?.base??base;
  const changed=()=>json(graph)!==original;
  modal('Graph JSON','<p id="jsonState" role="status"></p>'+
    '<div id="jsonBody">'+field('source','Graph and pinned packages',draft?.raw??base,16)+'</div>'+
    '<div class="row wrap">'+button('export','Download JSON')+(locked?'':button('import','Import file')+
      button('editJsonFields','Edit fields')+button('replace','Apply JSON','primary')+
      button('keepJson','Keep draft and return')+button('discardJson','Discard draft'))+'</div>');
  // Keep incomplete guided fields too. They may have no valid JSON equivalent.
  if(draft?.body) $('jsonBody').replaceWith(draft.body);
  const editor=$('source'),body=$('jsonBody'),identity=$('export');
  let fields=draft?.fields,serial=0;
  editor.className='mono';
  editor.readOnly=locked;
  if(draft&&!fields) editor.value=draft.raw;
  const current=()=>key===past&&scope===epoch&&identity===$('export')&&$('modal').open&&editor===$('source');
  const pending=()=>editor.hidden&&fields?.problem();
  function remember(){
    if(!current()||locked) return;
    serial++;
    const raw=editor.value;
    const keep=raw!==original||pending();
    if(keep) jsonDrafts.set(key,{raw,base:original,fields,body:fields?body:null});
    else jsonDrafts.delete(key);
    $('discardJson').disabled=!keep;
    $('jsonState').textContent=(changed()?'The graph changed. Applying this text replaces those changes. ':'')+
      (keep?'Draft kept in this window. Reopen JSON to continue. Only Apply JSON changes the graph.':
            'Apply JSON changes the graph. Use Save on the canvas to save it locally.');
    jsonBadge();
  }
  function capture(){
    if(pending()) throw Error(fields.problem());
    const raw=editor.value,version=serial,rev=revision,canvas=json(graph);
    function valid(){
      if(!current()||version!==serial||editor.value!==raw||pending()) return false;
      if(rev!==revision||json(graph)!==canvas){
        remember();
        throw Error('The graph changed. Review the JSON draft and try again.');
      }
      return true;
    }
    async function request(op,data){
      try{return await api(op,data);}
      catch(error){if(valid()) throw error;}
    }
    return {raw,valid,request};
  }
  click('export',async()=>{
    const {raw,valid,request}=capture();
    await request('parse',{raw});
    if(!valid()) return;
    if(!confirm('Save this graph privately? It includes prompts and all pinned definitions. Check sharing rights and keep it out of shared folders.')) return;
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([raw],{type:'application/json'}));
    a.download=graph.name.replace(/[^a-z0-9_-]/gi,'_')+'.json';
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  });
  if(locked){
    $('jsonState').textContent='Read only';
    return;
  }
  editor.oninput=remember;
  remember();
  $('editJsonFields').hidden=!!fields||!globalThis.ValueEditor;
  click('editJsonFields',()=>{
    if(!current()||locked||fields) return;
    fields=ValueEditor.mount(editor,{type:'object',label:'Graph and pinned packages'});
    $('editJsonFields').hidden=true;
    remember();
  });
  click('keepJson',()=>{remember();closeModal();});
  click('discardJson',()=>{
    if(!current()||locked||!confirm('Discard the JSON draft and show the current graph?')) return;
    jsonDrafts.delete(key);
    jsonBadge();
    jsonModal();
  });
  click('import',()=>{
    const {valid}=capture();
    pickFile((g,raw)=>{
      if(!valid()||locked) return;
      if(jsonDrafts.has(key)&&!confirm('Replace the JSON draft with the selected file?')) return;
      editor.value=raw;
      fields?.sync();
      remember();
    },valid);
  });
  click('replace',async()=>{
    if(locked||!current()) return;
    const {raw,valid,request}=capture();
    if(changed()&&!confirm('The graph changed after this draft started. Replace the current graph with this JSON?')) return;
    const g=await request('parse',{raw});
    if(!valid()||locked) return;
    await request('validate',{graph:g});
    if(!valid()||locked) return;
    tab='inspect';
    edit(()=>{graph=g;selection=null;});
    jsonDrafts.delete(key);
    jsonBadge();
    closeModal();
    fit();
  });
}
async function bootstrap(){
  const data=await api('bootstrap');
  window.StudioAppearance?.load(data.appearance,api);
  Contracts.route(data.route);
  tutorialGraph=data.graphs.find((g,i)=>data.graphSources?.[i]?.origin==='example'&&g.name==='Clean text');
  Steps.documentNames(data.documentNames);
  GraphLibrary.receive(data.graphSources);
  providerChoice={...data.provider,hold:data.providerHold};
  if(!providerDefault) providerDefault=providerChoice.configured?'codex':'local';
  library=data.graphs;savedPins=data.savedPins||[];RunInspector.receive(data);adapter=providerChoice.label||data.codex;
  updateComposer();
  if(data.warnings?.length) notify(data.warnings.join(' · '));
  return data;
}
const libraryModal=()=>GraphLibrary.show();
async function save(){
  if(!finishInspectorEdit()) return;
  if(typeof EmptyCanvas!=='undefined'&&EmptyCanvas.guide('save')) return;
  if(locked||$('save').disabled) return;
  if(edition&&jsonDrafts.has(past)){
    jsonModal();
    throw Error('Saving this version closes its editor. Apply or discard the JSON draft first.');
  }
  const scope=epoch,value=JSON.stringify(graph);
  saving=true;
  $('save').disabled=true;
  try{
    const prior=edition, parent=parents.at(-1);
    const history=past,originalName=pendingCopyNames.get(history);
    const {digest}=prior?await api('version-save',{graph,previous:prior}):
      originalName!==undefined?await api('copy-graph',{graph,name:graph.name,version:graph.version,originalName}):
      await api('save',{graph});
    pendingCopyNames.delete(history);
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
      notify(jsonDrafts.has(past)?'Saved the graph. The separate JSON draft remains in this window.':'Saved locally · '+digest.slice(0,12));
    }
  }catch(error){
    if(epoch===scope) window.studioSaveFailed=true;
    throw error;
  }finally{saving=false;renderChrome();}
}
async function validate(){
  if(!finishInspectorEdit()) return;
  if(typeof EmptyCanvas!=='undefined'&&EmptyCanvas.guide('validate')) return;
  const rev=revision,scope=epoch;
  let result;
  try{result=await api('validate',{graph});}
  catch(error){
    if(scope===epoch&&rev===revision&&!$('modal').open) modal('Check this graph','<pre class="bad">'+esc(error.message)+'</pre>'+CycleEditor.aliasSummary());
    return;
  }
  const {effects,digest,plan}=result;
  if(scope!==epoch||rev!==revision||$('modal').open) return;
  modal('Graph is valid',CycleEditor.aliasSummary(plan.inputAliases,digest)+planSummary(plan)+'<h3>Required grants</h3><p>'+esc(effects.join(', ')||'None')+'</p><h3>SHA-256</h3><pre>'+esc(digest)+'</pre>');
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
  const scope=epoch,rev=revision,generation=builderEpoch;
  const available=()=>scope===epoch&&rev===revision&&generation===builderEpoch&&!parents.length&&
    !snapshot&&!locked&&!saving&&!preparingBuilder&&!$('send').disabled&&!inspectorDraft;
  if(!available()) return;
  modal('Local proposals','<p id="findingProposals">Checking saved replies…</p>');
  const anchor=$('findingProposals');
  const visible=el=>available()&&el.isConnected&&$('modal').open;
  let list;
  try{list=await api('proposals',{});}
  catch(error){if(visible(anchor)) throw error;return;}
  if(!visible(anchor)) return;
  const {items,warnings}=list;
  modal('Local proposals','<p>Up to 100 recent Codex previews. Open a proposal to compare it to its original graph without calling Codex.</p>'+
    warnings.map(w=>`<p class="bad">${esc(w)}</p>`).join('')+
    (items.length?items.map((e,i)=>`<button class="ticket item" id="proposal${i}">
      <span class="grow"><strong>${esc(e.name)}</strong><span class="teaser">${esc(e.summary)}</span></span>
      <small>${esc(new Date(e.time*1000).toLocaleDateString())}<br>${esc(e.receipt.slice(0,10))}</small></button>`).join(''):
     '<p>No local proposals yet. Use Codex in the builder to create one.</p>'));
  let latest=0;
  items.forEach((entry,i)=>{
    const trigger=$('proposal'+i);
    click('proposal'+i,async()=>{
      if(!visible(trigger)) return;
      const request=++latest;
      let data;
      try{data=await api('proposal',{receipt:entry.receipt});}
      catch(error){if(request===latest&&visible(trigger)) throw error;return;}
      if(request!==latest||!visible(trigger)) return;
      if(data.receipt!==entry.receipt) throw Error('The saved reply changed. Open the list again.');
      const label=same(data.source,graph)?(data.question?'Continue question':'Preview revision'):'Open original & preview';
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
      const preview=$('previewSaved');
      click('previewSaved',()=>{
        if(!visible(preview)) return;
        const changed=!same(data.source,graph);
        if((changed&&dirty()||proposal||messages.length||builderUpdate||$('intent').value)&&
           !confirm(changed?'Close the current draft and conversation to open the original graph and its saved reply?':
             'Replace the current conversation, proposal and request with this saved reply? The graph stays open.')) return;
        closeModal();
        if(changed) loadGraph(data.source,false,false);
        builderEpoch++;
        messages=[['You',data.intent],['Studio',data.summary]];
        if(data.question) messages.push(['Question',data.question,data.intent,null,data.attachment,revision]);
        builderUpdate=data.question&&data.update?copy(data.update):null;
        proposal=data.question||same(graph,data.graph)?null:data.graph;
        $('intent').value='';textRevision++;
        $('mode').value='codex';updateComposer();
        $('intent').placeholder='Describe a workflow or change…';
        globalThis.BuilderDock?.open();
        $('thread').hidden=false;thread();$('thread').scrollTop=$('thread').scrollHeight;
      });
    });
  });
}
function updateComposer(recheck=true){
  globalThis.BuilderDock?.sync();
  const use=$('mode').value==='codex',btn=$('send');
  if(!use&&(builderUpdate||pendingQuestion())) endContinuation();
  if(recheck) queueDraftCheck();
  const onHold=['prior_attempt','trial_stopped','trial_storage'].includes(providerChoice.hold);
  const held=use&&onHold;
  $('providerLine').hidden=!use&&!onHold;
  btn.hidden=held;
  $('reviewSend').hidden=!use||held;
  $('providerSettings').textContent=onHold?'Review hold':'Settings';
  $('intent').placeholder=use?'Describe a workflow or change…':'Try “Add a human gate”';
  btn.title=use?'Send one turn to Codex':'Propose a local revision';
  btn.setAttribute('aria-label',btn.title);
  $('sendScope').textContent=onHold?'Codex on hold · '+(providerChoice.credits?'Credits allowed':(providerChoice.reserve||0)+'% reserve · Credits off'):
    providerChoice.reason?explain(providerChoice.reason):
    providerChoice.credits?'Codex credits allowed after included usage':
    providerChoice.reserve?'Included usage · Keep '+providerChoice.reserve+'% available':'Included usage';
  if(typeof EmptyCanvas!=='undefined') EmptyCanvas.render();
}
async function chooseProvider(choice, options={}){
  const settings=choice==='forget'?{}:{reserve:0,credits:false,...options};
  const picked=await api('select-provider',{choice,revision:providerChoice.revision??null,...settings});
  providerChoice=picked;
  adapter=picked.label;
  providerDefault=picked.configured?'codex':'local';
  updateComposer();
}
function focusAfterProviderEdit(){
  if(locked) return;
  if(!globalThis.BuilderDock?.minimized) return $('intent').focus();
  const hold=$('builderHold');
  (hold.hidden?$('builderToggle'):hold).focus();
}
function providerSettings(){
  const p=providerChoice,changeable=p.canSelect||p.remembered;
  modal('Codex settings',`<div id="providerReview" hidden></div>
    <div id="providerState">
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
  let review=null;
  const status=$('providerStatus'),field=$('reserveValue'),slider=$('reserveRange'),credit=$('creditChoice');
  const saveButton=$('chooseCodex'),form=$('usagePolicy');
  function update(){
    const amount=field.valueAsNumber;
    $('usageAdjust').hidden=credit.checked;
    $('reserveSummary').textContent=field.validity.valid?(amount?'Use up to '+(100-amount)+'%':'No reserve'):'Enter 0–99';
    $('usageNote').textContent=credit.checked?
      'This choice applies to the builder and new runs. Earlier runs keep their original permissions.':
      'Studio checks before each turn. A turn already in progress or shared usage can still cross the limit and use credits.';
    const held=review?.status==='pending';
    const stale=held&&p.remembered&&review.revision!==undefined&&review.revision!==p.revision;
    const local=held&&!stale&&review.canSetReserve===true&&p.remembered&&!p.credits;
    const locked=!review||review.status!=='clear';
    credit.disabled=locked;
    if($('forgetChoice')) $('forgetChoice').disabled=locked;
    if($('testCodex')) $('testCodex').disabled=locked;
    if(stale) $('usageNote').textContent='These settings changed in another window. Reopen Studio to load them.';
    else if(local) $('usageNote').textContent='Save a reserve for future turns, including scheduled and resumed runs. Sending stays on hold. Credit use stays off. Shared usage can still change while a turn runs.';
    else if(locked) $('usageNote').textContent=review?'Review the previous turn before changing provider or credit settings.':'Reading the local turn record…';
    if(saveButton){
      saveButton.disabled=(!credit.checked&&!field.validity.valid)||(locked&&!local);
      saveButton.textContent=credit.checked&&!p.credits?'Allow credit use':p.remembered?'Save settings':'Use Codex';
    }
  }
  form.oninput=event=>{
    if(event.target===slider) field.value=slider.value;
    if(event.target===field&&field.validity.valid) slider.value=field.value;
    update();
  };
  update();
  function syncHold(){
    p.hold=review?.status==='pending'?'prior_attempt':review?.status==='stopped'?'trial_stopped':review?.reason;
    if(typeof updateComposer==='function') updateComposer(false);
    update();
  }
  const reviewed=()=>{review={status:'clear'};syncHold();};
  // Only Settings can leave for Runs. Preserve in-progress edits and never
  // replace a run snapshot or fetch new records as a side effect of navigation.
  function viewRuns(){
    if(!status.isConnected||!$('modal').open||form.getAttribute('aria-busy')==='true') return 'Wait for Settings to finish.';
    if(field.value!==String(p.reserve||0)||credit.checked!==!!p.credits)
      return 'You have unsaved settings. Finish editing before opening Runs.';
    if(snapshot||run||inspectorDraft||acting||CycleEditor.active())
      return 'Finish the current edit or run view before opening Runs.';
    closeModal();
    tab='runs';
    renderPanel();
    $('runsTab').focus();
  }
  const navigate=$('runsTab')&&!snapshot&&!run?viewRuns:null;
  window.ProviderHold.mount($('providerReview'),reviewed,navigate).then(state=>{
    if(!status.isConnected) return;
    review=state;
    syncHold();
  });
  function connect(id,choice){
    if(!$(id)) return;
    click(id,async()=>{
      const sender=$(id);
      if(sender.disabled||form.getAttribute('aria-busy')==='true') return;
      const credits=credit.checked,reserve=credits?0:field.valueAsNumber;
      const local=choice==='codex'&&review?.canSetReserve===true&&!credits&&p.remembered&&!p.credits;
      const controls=[...$('providerState').querySelectorAll('button')];
      controls.forEach(b=>b.disabled=true);
      form.setAttribute('aria-busy','true');form.disabled=true;
      status.textContent=local?'Saving your reserve on this Mac…':choice==='forget'?'Removing choice…':'Checking your account without sending a prompt…';
      try{
        if(local){
          const picked=await api('provider-reserve',{ticket:review.ticket,revision:p.revision,reserve});
          providerChoice={...picked,hold:'prior_attempt'};
          adapter=picked.label;
          updateComposer();
          if(!sender.isConnected||!$('modal').open) return;
          closeModal();
          notify('Saved '+reserve+'% reserve for future turns. Credits are off. The earlier turn stays on hold.');
          focusAfterProviderEdit();
        }else if(choice){
          await chooseProvider(choice,{credits,reserve});
          $('mode').value=providerDefault;updateComposer();
          if(!sender.isConnected||!$('modal').open) return;
          closeModal();focusAfterProviderEdit();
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
function pendingQuestion(){
  const last=messages.at(-1);
  const question=last?.[0]==='Question'?last:last?.[3]?.question;
  // A reply belongs to the graph revision that asked the question.
  if(!question||question[6]==='local'||(question[5]!==undefined&&question[5]!==revision)) return null;
  return question;
}
function endContinuation(){
  builderUpdate=null;
  messages.push(['Studio','The next request will omit the previous question and Cycle update.']);
}
function thread(){
  if(typeof Recovery!=='undefined') Recovery.refresh();
  if(typeof EmptyCanvas!=='undefined') EmptyCanvas.render();
  const last=messages.at(-1),issue=last?.[3],question=pendingQuestion();
  const failed=last?.[0]==='Error'||last?.[0]==='Needs a fix';
  const selected=proposal,scope=epoch,rev=revision,generation=builderEpoch;
  const busy=$('send').disabled;
  const canCopy=!parents.length&&!snapshot&&!locked&&!repair;
  const followup=!busy&&$('mode').value==='codex'&&(question||builderUpdate);
  const heading=failed?'Earlier proposal · Your latest request failed.':question?
    'Earlier proposal · The latest reply asks a question.':'Review the proposed changes.';
  $('thread').innerHTML='<div class="row"><h3>Revisions</h3><span class="grow"></span>'+
    (parents.length||snapshot?'':button('pastProposals','Local proposals','quiet'))+button('collapse','Hide','')+'</div>'+
    (messages.length?messages.map(([who,msg])=>'<div class="caps">'+esc(who)+'</div><p class="messageBody '+(who==='Error'?'error':'')+'">'+esc(msg)+'</p>').join(''):'<p>Describe a change. Review the proposal before applying it.</p>')+
    (failed&&!busy?'<p>Nothing was applied. Edit your request or keep working on the graph.</p>':'')+
    (issue?.category&&!busy&&issue.revision===revision&&issue.typed===textRevision?
      '<div class="row wrap">'+button('repairProposal','Ask Codex to fix this','raised')+'<small>Uses one more turn</small></div>':'')+
    (followup?'<div class="row wrap"><small>'+(question?'Your next reply includes the previous request and question. ':'')+
      (builderUpdate?'Cycle update · '+esc(builderUpdate.id)+' · '+esc(builderUpdate.pin.slice(0,12)):'')+'</small>'+
      button('dismissQuestion','Start a separate request','quiet')+'</div>':'')+
    (busy?'<p id="sendStatus" role="status">'+($('mode').value==='codex'?'Waiting for the Codex proposal…':'Preparing preview…')+'</p>':'')+
    (selected?'<p><strong>'+heading+'</strong></p><details><summary>Exact changes</summary>'+diff(graph,selected)+'</details>'+
      effectChanges(graph,selected)+'<div class="row wrap">'+button('apply','Apply to draft','primary')+
      (canCopy?button('copyProposal','Save as new graph…'):'')+button('discard','Discard proposal')+'</div>':'');
  const anchor=$('collapse');
  const active=()=>anchor===$('collapse')&&scope===epoch&&rev===revision&&generation===builderEpoch&&
    selected===proposal&&last===messages.at(-1)&&!locked&&!snapshot&&!saving&&!preparingBuilder&&!$('send').disabled;
  click('collapse',()=>$('thread').hidden=true);
  if($('pastProposals')) click('pastProposals',proposalLibrary);
  if($('dismissQuestion')) click('dismissQuestion',()=>{
    if(!active()) return;
    endContinuation();queueDraftCheck();thread();
  });
  if($('repairProposal')) click('repairProposal',e=>{
    if(!active()) return;
    if(issue.revision!==revision||issue.typed!==textRevision||$('mode').value!=='codex'||
       $('intent').value!==issue.text||!same(issue.update,builderUpdate))
      throw Error('The draft changed. Review your current request before sending.');
    return build(e,false,issue);
  });
  if(!selected) return;
  $('apply').disabled=$('discard').disabled=busy;
  if($('copyProposal')){
    $('copyProposal').disabled=busy;
    click('copyProposal',()=>{
      if(active()&&!parents.length&&!repair) GraphLibrary.duplicate(selected,false,true);
    });
  }
  click('discard',()=>{
    if(!active()) return;
    proposal=null;builderUpdate=null;
    messages.push(['Studio','Proposal discarded. Your graph is unchanged.']);
    queueDraftCheck();thread();
  });
  click('apply',()=>{
    if(!active()) return;
    messages.push(['Studio','Applied to the draft. Save the graph to keep these changes.']);
    edit(()=>{graph=selected;selection=null;proposal=null;builderUpdate=null;});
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
  const last=pendingQuestion();
  let request=retry?retry.request:intent;
  if(!retry&&mode==='codex'&&last){
    const attachment=last[4];
    request=(attachment?.instructions??last[2])+'\n'+last[1]+'\n'+intent;
    if(attachment)request+='\n'+attachment.raw;
  }
  const payload={graph:copy(proposal||graph),intent:request,mode};
  if(retry) payload.repair=retry.category;
  if(builderUpdate&&!proposal&&mode==='codex') payload.update=copy(builderUpdate);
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
function builderInput(e){
  textRevision++;
  if(!e.target.value.trim()&&(builderUpdate||pendingQuestion())){
    endContinuation();thread();
  }else if($('repairProposal')) thread();
  queueDraftCheck();
  e.target.style.height='auto';
  e.target.style.height=e.target.scrollHeight+'px';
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
  const linked=payload.update?'Updating '+payload.update.id+' · '+payload.update.pin.slice(0,12):
    pendingQuestion()?'Replying to the previous question':'';
  line.hidden=!problem&&!files&&!linked;
  line.classList.toggle('issue',!!problem);
  if(problem) editor.setAttribute('aria-invalid','true');
  globalThis.BuilderDock?.sync();
  const detail=problem||(!files?'':files+(files===1?' ZIP file name':' ZIP file names')+
    ' checked locally. Studio will keep your exact list.');
  $('draftInfo').textContent=[linked,detail].filter(Boolean).join(' · ');
  let start=-1,needle='';
  if(typeof filename==='string'){
    for(const key of text.matchAll(/"(?:[^"\\]|\\.)*"(?=\s*:)/g)){
      try{
        if(JSON.parse(key[0])===filename){start=key.index;needle=key[0];}
      }catch(_){/* Ignore unrelated prose. */}
    }
  }
  show.hidden=start<0&&!linked;
  show.textContent=start<0&&linked?'Unlink request':'Show in draft';
  show.onclick=()=>{
    if(serial!==draftSerial||text!==editor.value||scope!==epoch||rev!==revision||preparingBuilder||$('send').disabled) return;
    if(start<0){
      if(!linked) return;
      endContinuation();queueDraftCheck();thread();editor.focus();
      return;
    }
    editor.focus();
    editor.setSelectionRange(start+1,start+needle.length-1);
  };
  return !problem;
}
async function build(e,review=false,retry=null){
  e.preventDefault();
  if(preparingBuilder||globalThis.BuilderDock?.minimized) return;
  const intent=$('intent').value;
  if(!intent.trim()||locked||$('send').disabled) return;
  if($('mode').value==='codex'&&$('send').hidden) return providerSettings();
  const scope=epoch,rev=revision;
  const mode=$('mode').value,generation=builderEpoch,typed=textRevision;
  const payload=builderRequest(intent,mode,retry),request=payload.intent;
  const question=pendingQuestion();
  async function send(approved){
    if(locked||rev!==revision||scope!==epoch||generation!==builderEpoch||typed!==textRevision||
       intent!==$('intent').value||mode!==$('mode').value||!same(payload,builderRequest(intent,mode,retry))||$('send').disabled)
      throw Error('The draft changed. Review it again.');
    resetDraftCheck();
    builderUpdate=null;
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
      if(!data.question) proposal=data.graph&&!same(graph,data.graph)?data.graph:null;
      if(data.summary) messages.push(['Studio',data.summary]);
      if(data.receipt) messages.push(['Local proposal',data.receipt.slice(0,12)]);
      if(data.question){
        messages.push(['Question',data.question,request,null,data.attachment,revision,mode]);
        if(typed===textRevision) builderUpdate=payload.update||null;
        else if(mode==='codex') endContinuation();
      }else if(!proposal) messages.push(['Studio','No changes to review. Try a more specific request.']);
    }catch(error){
      if(scope===epoch&&generation===builderEpoch){
        const restore=typed===textRevision&&!$('intent').value;
        if(restore) $('intent').value=intent;
        const hold=error.providerHold||error.code;
        if(mode==='codex'&&['prior_attempt','trial_stopped','trial_storage'].includes(hold)){
          providerChoice.hold=hold;
          updateComposer(false);
        }
        if(restore&&rev===revision){
          builderUpdate=payload.update||null;
          const issue={revision:rev,typed,text:intent,request,category:error.repair,update:builderUpdate,question};
          messages.push([error.repair?'Needs a fix':'Error',error.message,null,issue]);
        }else messages.push(['Error',error.message]);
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
        // A failed preview did not consume the clarification or its file list.
        const keep=rev===revision&&typed===textRevision&&question===pendingQuestion();
        messages.push(['Error',error.message,null,keep?{question}:null]);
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
function inputFields(inputs,collections,value){
  return inputs.map((n,i)=>Sources.controls(n,i,collections)+
    '<div id="fileInput'+i+'">'+field('value'+i,n.label+' · '+({boolean:'Yes or no',number:'Number',array:'List',object:'Named fields'}[n.out]||n.out)+
      (n.out==='text'?(n.config?.required===true?' · Required':' · Optional'):''),value(n),n.out==='text'?3:2,true)+
    (n.out==='text'&&n.config?.required===true?'<p id="requiredError'+i+'" class="bad" hidden></p>':'')+
    '<div class="loadFile">'+
      '<input id="file'+i+'" type="file" hidden accept=".txt,.md,.json">'+
      '<button id="loadFile'+i+'" type="button" class="raised" aria-describedby="fileName'+i+' fileError'+i+'">Load file…</button>'+
      '<span id="fileName'+i+'" role="status" class="fileOrigin"></span>'+
      '<button id="keepValue'+i+'" type="button" hidden>Keep current value</button></div>'+
    '<p id="fileError'+i+'" role="status" hidden></p></div>').join('');
}

// Check the original JSON without rewriting numbers or imposing the visual editor's limits.
function runJSONProblem(text,type){
  if(!text.trim()) return 'Enter a '+type+' value.';
  let keys=0,parsed;
  try{
    parsed=JSON.parse(text,(key,value)=>{
      if(typeof value==='number'){
        if(!Number.isFinite(value)) throw Error('Enter a finite number.');
        if(Math.abs(value)>Number.MAX_SAFE_INTEGER) throw Error('Use numbers between −9007199254740991 and 9007199254740991.');
      }
      if(/[\ud800-\udfff]/u.test(key)||(typeof value==='string'&&/[\ud800-\udfff]/u.test(value)))
        throw Error('Enter valid Unicode text for each field name and value.');
      if(value&&typeof value==='object'&&!Array.isArray(value)) keys+=Object.keys(value).length;
      return value;
    });
  }catch(error){
    if(error instanceof SyntaxError) return 'Enter valid JSON for this '+type+'.';
    if(error instanceof RangeError) return 'Use fewer levels of nested JSON.';
    return error.message;
  }
  const kind=Array.isArray(parsed)?'array':parsed===null?'null':typeof parsed;
  if(kind!==type) return 'Expected '+type+' but found '+kind+'.';
  // Parsing collapses duplicate keys. Count original separators outside quoted strings.
  let quoted=false;
  for(let i=0;i<text.length;i++){
    if(quoted&&text[i]==='\\') i++;
    else if(text[i]==='"') quoted=!quoted;
    else if(!quoted&&text[i]===':') keys--;
  }
  return keys?'Two fields have the same name. Give each field a unique name.':'';
}

function attachInputs(inputs,refresh){
  const fields=[],blocked=new Set(),required=[];
  const missingText='Enter a value. Spaces alone do not count.';
  let submitting=false,ready=false,firstMissing=-1;
  const update=()=>{if(ready&&!submitting) refresh();};
  const bindings=inputs.map((entry,i)=>{
    const field=$('value'+i);
    const editor=['array','object'].includes(entry.out)?
      ValueEditor.mount(field,{type:entry.out,label:entry.label}):
      ['number','boolean'].includes(entry.out)?globalThis.ValueEditor?.mountScalar?.(field,{type:entry.out,label:entry.label}):null;
    const file=bindLocalFile(entry,i,fields,blocked,update,editor);
    const source=$('capture'+i)?Sources.bind(i,fields,update,file):null;
    const warning=entry.out==='text'&&entry.config?.required===true?$('requiredError'+i):null;
    if(warning){
      warning.textContent=missingText;
      field.required=true;
      field.setAttribute('aria-describedby','requiredError'+i);
      required.push({field,warning,file,i});
    }
    const focus=()=>{
      if(source?.active()) return source.focus();
      if(blocked.has(i)) return $('loadFile'+i).focus();
      if(!field.hidden) return field.focus();
      if(editor?.focus) return editor.focus();
      $('fileInput'+i).querySelector('[aria-invalid=true],.ve-toolbar button:not(:disabled)')?.focus();
    };
    let lastText,lastProblem;
    function problem(){
      if(source?.active()) return source.problem();
      if(blocked.has(i)) return $('fileError'+i).textContent;
      if(editor&&field.hidden&&editor.problem()) return editor.problem();
      if(entry.out==='text') return i===firstMissing?missingText:'';
      const text=file.raw();
      if(text!==lastText){
        lastProblem=runJSONProblem(text,entry.out);
        lastText=text;
      }
      return lastProblem;
    }
    return {entry,source,editor,focus,problem,raw:()=>source?.active()?source.raw():file.raw()};
  });
  ready=true;
  function markBusy(busy){
    if(busy&&submitting) throw Error('A run is already starting.');
    if(busy){
      const issue=markBusy.problem();
      if(issue) throw Error(issue.message);
    }
    submitting=busy;
    for(const field of fields) field.disabled=busy;
    for(const {source,editor} of bindings){
      source?.busy(busy);
      editor?.sync();
    }
  }
  markBusy.problem=()=>{
    // Use the same whitespace set as Python str.strip(). Preserve the submitted text.
    firstMissing=-1;
    for(const {field,warning,file,i} of required){
      const invalid=firstMissing===-1&&!blocked.has(i)&&/^[\p{White_Space}\u001c-\u001f]*$/u.test(file.raw());
      warning.hidden=!invalid;
      field.setAttribute('aria-invalid',String(invalid));
      if(invalid) firstMissing=i;
    }
    let reference=false;
    for(const {entry,source,problem,focus} of bindings){
      const message=problem();
      if(message) return {message:entry.label+' · '+message,focus};
      const grant=source?.references();
      if(grant?.problem) return {message:entry.label+' · '+grant.problem,focus};
      if(grant&&reference) return {message:'Use local references for only one input in this run.',focus};
      if(grant) reference=true;
    }
    return null;
  };
  markBusy.raw=()=>Object.fromEntries(bindings.map(({entry,raw})=>[entry.id,raw()]));
  markBusy.references=()=>{
    for(const {entry,source} of bindings){
      const grant=source?.references();
      if(grant&&!grant.problem)
        return {token:grant.token,selected:grant.selected,confirmed:true,input:entry.id};
    }
  };
  return markBusy;
}

const recordedText=new WeakMap();
function bindLocalFile(entry,i,fields,blocked,update,editor){
  const picker=$('file'+i),field=$('value'+i),message=$('fileError'+i);
  const choose=$('loadFile'+i),origin=$('fileName'+i),keep=$('keepValue'+i);
  fields.push(picker,field,choose,keep);
  let name='',reading=false;
  let generation=0,loaded=recordedText.get(field)||null;
  recordedText.delete(field);
  // A textarea exposes LF even when the file contains CR or CRLF.
  function raw(){
    return loaded&&loaded.display===field.value?loaded.text:field.value;
  }
  function describe(){
    const label=name?(loaded?'Loaded from ':'Edited after loading ')+name:'TXT, Markdown or JSON · Up to 2 MB';
    if(origin.textContent!==label) origin.textContent=label;
    choose.textContent=reading?'Cancel load':name?'Replace file…':'Load file…';
  }
  function status(text,busy=false){
    reading=busy;
    keep.hidden=!text||busy;
    describe();
    picker.setAttribute('aria-busy',String(busy));
    message.textContent=text;
    message.hidden=!text;
    if(text) blocked.add(i);
    else blocked.delete(i);
    update();
  }
  function cancel(){
    generation++;
    picker.value='';
    status('');
  }
  choose.onclick=()=>{
    if(reading) return cancel();
    picker.click();
  };
  keep.onclick=()=>{cancel();choose.focus();};
  describe();
  field.oninput=()=>{
    loaded=null;
    cancel();
    if(field.isConnected) $('error').hidden=true;
  };
  picker.onchange=async()=>{
    const file=picker.files[0];
    if(!file||picker.disabled||field.disabled) return;
    const id=++generation;
    const active=()=>id===generation&&field.isConnected&&$('modal').open;
    picker.value='';
    status('Reading file…',true);
    let text;
    try{
      if(file.size>2000000) throw Error();
      const bytes=await file.arrayBuffer();
      if(!active()) return;
      if(bytes.byteLength!==file.size) throw Error();
      text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes);
    }catch{
      if(active()) status('Cannot read '+entry.label+'. Choose a UTF-8 file up to 2 MB or edit the value to continue.');
      return;
    }
    const pending=['object','array'].includes(entry.out)&&editor?.problem();
    if((pending||(field.value&&raw()!==text))&&!confirm('Replace the current value with this file?')){
      if(active()) cancel();
      return;
    }
    if(!active()) return;
    field.value=text;
    loaded={text,display:field.value};
    // The input contains a copy. Never display a picker path or include a filename in raw().
    name=(file.name||'').split(/[\\/]/).pop().replace(/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g,'').trim()||'local file';
    editor?.sync(true);
    $('error').hidden=true;
    cancel();
    if(!field.hidden) field.focus();
  };
  return {cancel,raw};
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
    prior_attempt:'An earlier turn may have used your allowance or credits. Check the result and Codex usage. Open Settings to review the hold.',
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
function planSummary(plan,definition=graph,runSource=null){
  const count=(n,unit,plural=unit+'s')=>esc(n)+' '+(n===1?unit:plural);
  const modes=new Map([['approval','Artifact approval'],['manual','Your form'],
    ['guided','Agent layout'],['adaptive','Agent questions']]);
  const gates=new Map(plan.gates.map(g=>[g.node,g.mode]));
  const labels=new Map(),seen=new Set(),duplicates=new Set(),returns=[];
  const item=(name,detail)=>'<li><strong>'+esc(name)+'</strong><small>'+esc(detail)+'</small></li>';
  const group=(title,rows)=>rows.length?'<details><summary>'+title+'</summary><ul>'+rows.join('')+'</ul></details>':'';

  // Keep the server totals. Resolve only the labels of expanded steps in this graph.
  function describe(scope,prefix,path){
    for(const n of scope.nodes){
      const key=prefix+n.id,name=path+(n.label||n.id);
      if(n.kind==='agent'||n.kind==='review'||n.kind==='human'){
        if(seen.has(name)) duplicates.add(name);
        seen.add(name);
        labels.set(key,name);
      }
      if(n.kind==='script'&&n.config.op==='identity'){
        const link=CycleEditor.returnValue(n,scope);
        if(link) returns.push(item(path+'Return '+n.id,
          'Passes through the output of '+link.source.label+' unchanged. No extra model turn.'));
      }
      if(!pinned(n)) continue;
      const child=scope.packages[n.config.pin];
      if(!child) continue;
      if(n.kind==='cycle'){
        returns.push(item(name,'Returns the Cycle output. Multiple outputs form one object.'));
        describe(child,key+'/',name+' › ');
      }else{
        const rounds=n.config.limit;
        returns.push(item(name,rounds?count(rounds,'round')+' · Returns the last result.':
          'Zero rounds · Passes the input through unchanged.'));
        for(let i=1;i<=rounds;i++) describe(child,key+':'+i+'/',name+' · round '+i+' of '+rounds+' › ');
      }
    }
  }
  describe(definition,'','');
  const label=key=>duplicates.has(labels.get(key))?labels.get(key)+' · '+key:labels.get(key)||key;
  const calls=plan.calls.map(c=>{
    const mode=gates.get(c.node);
    const action=c.kind==='canvas'?(['guided','adaptive'].includes(mode)?modes.get(mode):'Agent form design'):
      c.kind==='review'?'Review · one turn per criterion':c.kind==='agent'?'Agent':c.kind;
    return item(label(c.node),action+' · '+c.turns+(c.turns===1?' turn':' turns'));
  });
  const decisions=plan.gates.map(g=>item(label(g.node)+' · '+(modes.get(g.mode)||g.mode),g.prompt));
  const designed=plan.calls.some(c=>c.kind==='canvas');
  const revisions=plan.calls.some(c=>c.kind==='agent')?
    ' Up to '+count(plan.revisions,'revision')+' per target agent. A revision can rerun later steps.':'';
  const totals=[count(plan.expanded,'step')];
  if(!runSource||plan.gates.length) totals.push(count(plan.gates.length,'human decision'));
  if(!runSource||plan.turns) totals.push(count(plan.turns,'model turn'));
  const retryTitle=revisions?'Retries and revisions':'Retries';
  const retryText='<p>Up to '+count(plan.retries,'retry','retries')+
    ' per eligible step across the run. Studio does not retry steps automatically.'+revisions+'</p>';
  const returnTitle='Cycle returns included in the step count';
  const technical=runSource?
    '<details class="runDetails"><summary>Run details</summary><small>'+esc(runSource)+'</small>'+
      (returns.length?'<h4>'+returnTitle+'</h4><ul>'+returns.join('')+'</ul>':'')+
      '<h4>'+retryTitle+'</h4>'+retryText+'</details>':
    group(returnTitle,returns)+'<details><summary>'+retryTitle+'</summary>'+retryText+'</details>';
  return '<section class="planSummary" aria-label="Run plan"><strong>'+totals.join(' · ')+'</strong>'+
    (plan.turns?'<p>One pass counts all branches and repeat rounds. Skipped steps can use fewer turns. Retries and revisions can add turns.</p>'+
      Contracts.runtime():'')+
    group('Review model calls',calls)+
    (designed?'<p>The agent prepares the form. You decide.</p>':'')+
    group('Human decisions',decisions)+technical+'</section>';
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
// A cancelled run can still have an unresolved model attempt.
function replayProblem(source){
  if(!source?.frame||!['failed','cancelled','rejected','completed'].includes(source.status)||
      source.needsBaseline||source.needsRecovery||source.workerWarning||
      Object.values(source.states).some(s=>s.status==='running'))
    return 'Refresh the run and resolve any unfinished work first.';
  if(source.providerHold==='prior_attempt')
    return 'Review the previous turn in Settings, then refresh this run.';
  const pending=new Set();
  for(const event of source.events){
    if(event.status==='uncertain') return 'An earlier call may have used your allowance. Review the log and Codex usage.';
    if(!source.trace?.[event.node]?.usesModel) continue;
    const attempt=event.node+'#'+event.attempt;
    if(event.event==='started') pending.add(attempt);
    if(event.event==='inference'||(event.event==='error'&&event.status==='failed')) pending.delete(attempt);
  }
  if(pending.size||Object.values(source.states).some(s=>s.status==='uncertain'||s.error==='prior_attempt'))
    return 'Check the log and Codex usage. An earlier request may still be unresolved.';
  if(source.grants.includes('inference')&&source.providerHold!=='')
    return 'Review Codex access in Settings and refresh the run.';
  return '';
}
const sameReplay=(source,current)=>source.id===current?.id&&source.frame===current.frame&&source.digest===current.digest;
async function runAgain(){
  const prior=run,draft=snapshot,scope=epoch,rev=revision;
  if(!draft||!prior||acting||$('modal').open) return;
  const source=await api('read',{id:prior.id,display:true,replayInputs:true});
  if(scope!==epoch||rev!==revision||draft!==snapshot||!sameReplay(prior,run)||$('modal').open) return;
  if(!sameReplay(prior,source)) throw Error('This run changed. Refresh it before starting another run.');
  const problem=replayProblem(source);
  if(problem) throw Error(problem);
  if(!source.replayInputs) throw Error('Studio could not load the recorded inputs. Refresh the run.');
  return showRunSheet(copy(source.graph),source);
}
async function startDialog(){
  if(!finishInspectorEdit()) return;
  if(typeof EmptyCanvas!=='undefined'&&EmptyCanvas.guide('run')) return;
  return showRunSheet(graph);
}
async function showRunSheet(definition,prior=null,through=null){
  const scope=epoch,rev=revision,draft=snapshot;
  const currentSheet=()=>scope===epoch&&rev===revision&&
    (!through||(through.current()&&!parents.length&&!repair))&&
    (!prior||(snapshot===draft&&sameReplay(prior,run)&&!acting));
  const result=through?await api('run-to-plan',{graph:definition,target:through.id}):
    await api('validate',{graph:definition});
  const {effects,digest,plan}=result;
  if(!currentSheet()||$('modal')?.open) return;
  if(prior&&digest!==prior.digest) throw Error('The saved graph could not be verified. No run started.');
  if(through){
    if(result.target!==through.id||!result.graph?.nodes?.some(n=>n.id===through.id))
      throw Error('Could not verify the selected step. No run started.');
    definition=result.graph;
  }
  const inputs=definition.nodes.filter(n=>n.kind==='input');
  const sample=!through&&!prior&&!effects.length&&GraphLibrary.sample?.(digest);
  const value=n=>!sample?'':n.out==='text'?sample.inputs[n.id]:JSON.stringify(sample.inputs[n.id]);
  const copied=prior?inputs.filter(n=>!Object.hasOwn(plan.collections,n.id)&&
    Object.hasOwn(prior.replayInputs,n.id)&&typeof prior.replayInputs[n.id]==='string'):[];
  const omitted=inputs.filter(n=>!copied.includes(n));
  const inference=effects.includes('inference');
  const credits=inference&&providerChoice.credits;
  const policy=p=>JSON.stringify([p.revision,p.canSelect,p.credits,p.reserve,p.configured,p.reason]);
  let reviewed=policy(providerChoice);
  const permissions=effects.map((name,i)=>({
    id:'grant'+i,name,label:name==='inference'?'Allow Codex requests for this run':'Allow '+name+' for this run'
  }));
  if(credits) permissions.push({id:'grantCredits',name:'usageCredits',label:'Allow Codex credit use after included usage runs out'});
  modal(through?'Run to here · '+node(through.id,definition).label:(prior?'Run again · ':'Run ')+definition.name,
    '<div id="runSheet"><div id="runBody">'+
    (through?'<section class="replayNotice"><strong>New run through '+esc(through.id)+'</strong>'+
      '<p>Only this step and its dependencies are included. Earlier results are not reused. Conditions can still skip steps.</p>'+
      '<small>Source graph · '+esc(result.originalDigest.slice(0,12))+'</small></section>':'')+
    (prior?'<section class="replayNotice"><strong>New run from '+esc(prior.id)+'</strong>'+
      '<p>Edit the recorded inputs below. The previous run and your draft stay unchanged. Permissions and file selections do not carry over.</p>'+
      (omitted.length?'<p>Supply again · '+esc(omitted.map(n=>n.label).join(', '))+'</p>':'')+
      (inference?'<p>Starting again can repeat earlier Codex requests and use more allowance.</p>':'')+'</section>':'')+
    (inputs.length?'<section class="runSection"><h3>Inputs</h3>'+
      (sample?'<p>Offline example · '+esc(sample.summary)+' Edit these values or use them as shown.</p>':'')+
      inputFields(inputs,plan.collections,value)+'</section>':'')+
    '<section class="runSection">'+planSummary(plan,definition,
      (through?'Included steps':prior?'Recorded graph':'Current graph')+' · '+digest.slice(0,12))+'</section>'+
    (inference?'<section class="runSection">'+field('callLimit','Maximum model attempts for this run',String(plan.turns))+
      '<p>Retries, revisions and failed attempts count. Set 0 to stop before a model step. Local steps can still run. You can add attempts later or cancel.</p></section>':'')+
    '<section class="runSection">'+(permissions.length?'<h3>Permissions for this run</h3>':'')+
    (inference?'<p>Codex may receive inputs, prompts, answers, review evidence, revision requests and details of earlier decisions. Studio does not send approval notes to Codex. The private evidence ZIP includes them.</p>'+
      '<p>'+esc(adapter)+(prior&&providerChoice.canSelect?' · Select Codex in Settings before starting a new model run.':providerChoice.canSelect?' · With a positive attempt limit, both actions check access and save Codex as this workspace’s provider.':'')+'</p>'+
      button('preflight','Check Codex access')+'<p id="eligibility" role="status"></p><div id="runHold" hidden></div>':'')+
    (permissions.length?permissions.map(p=>'<label class="runGrant"><input type="checkbox" id="'+p.id+'"><span>'+esc(p.label)+'</span></label>').join(''):
      '<p>No Codex requests. Studio saves the run and inputs locally.</p>')+
    '<p>Step once starts a real run with at most one ready step or one review criterion.</p></section></div>'+
    '<footer class="runFooter"><p id="runStatus" role="status" aria-atomic="true"></p>'+button('runFix','Show me')+
    '<div class="runActions">'+button('begin','Start run','primary')+button('step','Step once')+'</div></footer></div>');

  const occurrence=crypto.randomUUID().replaceAll('-','');
  const start=$('begin'),stepButton=$('step'),status=$('runStatus'),fix=$('runFix');
  const limit=$('callLimit'),preflight=$('preflight');
  const controls=[limit,preflight,...permissions.map(p=>$(p.id))].filter(Boolean);
  const active=()=>$('modal').open&&$('begin')===start;
  let checking=false,submitting=false,held='',failure='',drift=false;
  inputs.forEach((n,i)=>{
    if(!copied.includes(n)) return;
    const field=$('value'+i),text=prior.replayInputs[n.id];
    field.value=text;
    recordedText.set(field,{text,display:field.value});
  });
  const markBusy=attachInputs(inputs,edited);
  const point=(message,el)=>({message,focus:()=>{
    el.focus();
    el.scrollIntoView({block:'center'});
  }});
  function blocker(){
    if(!currentSheet()) return point('The graph changed. Close this window and open Run again.',$('close'));
    if(inference&&(drift||policy(providerChoice)!==reviewed))
      return point('Codex settings changed. Close this window and open Run to review them.',$('close'));
    const input=markBusy.problem();
    if(input) return input;
    let count;
    if(limit){
      try{count=attemptCount('callLimit',0,100000);}
      catch(error){return point('Model attempts · '+error.message,limit);}
    }
    if(prior&&inference&&providerChoice.reason) return point(explain(providerChoice.reason),$('close'));
    if(prior&&inference&&count&&providerChoice.canSelect)
      return point('Select Codex in Settings first. Then reopen this run.',$('close'));
    if(checking) return {message:'Checking Codex access…'};
    if(held&&count) return point(held,$('runHold')?.querySelector?.('input:not(:disabled)')||preflight);
    for(const p of permissions){
      if(!$(p.id).checked) return point('Review the permission “'+p.label+'”.',$(p.id));
    }
    return null;
  }
  function refresh(){
    if(!active()) return;
    const issue=submitting?{message:'Starting the run…'}:blocker();
    const ready=!inference?'Ready for a local run.':Number(limit.value)===0?
      'Local steps can run. Model attempts are capped at zero.':'Permissions confirmed. Codex checks usage before each request.';
    const text=issue?.message||failure||ready;
    if(status.textContent!==text) status.textContent=text;
    status.dataset.state=(issue&&!submitting)||failure?'attention':'ready';
    start.disabled=stepButton.disabled=!!issue;
    fix.hidden=!issue?.focus;
  }
  click('runFix',()=>{if(!submitting) blocker()?.focus?.();});
  function edited(){failure='';refresh();}
  if(limit) limit.oninput=edited;
  for(const permission of permissions) $(permission.id).onchange=edited;
  if(preflight) click('preflight',async()=>{
    if(checking||submitting||!active()) return;
    const info=$('eligibility');
    checking=preflight.disabled=true;
    failure='';
    info.textContent='Checking sign-in and allowance without sending a prompt…';
    refresh();
    try{
      const check=await api('status',{});
      if(!active()) return;
      held=check.available?'':'Codex unavailable. '+explain(check.reason);
      info.textContent=held||'Available · '+check.model+' · '+check.effort+' effort · '+(check.creditsAllowed?'Credits allowed':check.reservePercent?'Keep '+check.reservePercent+'% available':'Included usage')+'.';
      if(!prior&&check.reason==='prior_attempt'&&window.ProviderHold)
        await window.ProviderHold.mount($('runHold'),()=>{if(active()) info.textContent='Review recorded. Check Codex access again.';});
    }catch(error){
      if(active()) info.textContent=held='Could not check access. '+error.message;
    }finally{
      checking=preflight.disabled=false;
      refresh();
    }
  });
  async function begin(step){
    if(!active()||submitting) return;
    if(blocker()){refresh();return;}
    const grants=permissions.map(p=>p.name);
    const callLimit=limit?attemptCount('callLimit',0,100000):undefined;
    const rawInputs=markBusy.raw(),references=markBusy.references();
    const unchanged=()=>active()&&currentSheet()&&permissions.every(p=>$(p.id).checked)
      &&(!limit||attemptCount('callLimit',0,100000)===callLimit);
    submitting=true;
    failure='';
    refresh();
    let id,busy=false;
    try{
      markBusy(true);
      busy=true;
      controls.forEach(control=>control.disabled=true);
      if(inference){
        const latest=await api('provider',{});
        if(!unchanged()) return;
        if(policy(latest)!==reviewed||policy(providerChoice)!==reviewed){
          drift=true;
          return;
        }
        if(!same(rawInputs,markBusy.raw())||!same(references,markBusy.references())){
          failure='Inputs changed. Review the current values before starting.';
          return;
        }
        if(!prior&&callLimit&&latest.canSelect){
          await chooseProvider('codex');
          if(!unchanged()) return;
          if(!!providerChoice.credits!==!!credits||providerChoice.reason){
            drift=true;
            return;
          }
          reviewed=policy(providerChoice);
        }
      }
      if(prior){
        const fresh=await api('read',{id:prior.id,display:true});
        if(inference&&policy(providerChoice)!==reviewed){drift=true;return;}
        if(!sameReplay(prior,fresh)||replayProblem(fresh))
          throw Error('The previous run changed. Close this window and refresh the run.');
      }
      if(!unchanged()) return;
      if(!same(rawInputs,markBusy.raw())||!same(references,markBusy.references())){
        failure='Inputs changed. Review the current values before starting.';
        return;
      }
      ({id}=await api('start',{graph:definition,rawInputs,grants,step,occurrence,callLimit,references}));
    }catch(error){
      if(active()) failure=error.message||'Could not confirm the start. Check Runs before trying again.';
      return;
    }finally{
      submitting=false;
      if(active()){
        if(busy) markBusy(false);
        controls.forEach(control=>control.disabled=false);
        refresh();
      }
    }
    if(!active()||!currentSheet()){notify('Started run '+id);return;}
    closeModal();
    try{
      await openRun(id,data=>!prior||(currentSheet()&&!$('modal').open&&data.id===id&&data.digest===digest));
      if(run?.id===id) Inbox.follow(id);
      else if(prior) notify('Started run '+id+'. Open Runs to check it.');
    }catch(error){notify('Started run '+id+'. Open Runs to check it. '+error.message);}
  }
  click('begin',()=>begin(false));
  click('step',()=>begin(true));
  refresh();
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
    enterChild(round?Number(round):undefined,true);
  }
  runNode=path;
  selection=node(parts[parts.length-1])?.id??null;
  tab='runs';
  render();
  focusSelection();
}
async function openRun(id,mayOpen=()=>true){
  const seq=++readSequence;
  // An old run's timer must not invalidate this navigation.
  clearTimeout(polling);polling=null;
  try{
    const data=await api('read',{id,display:true});
    if(seq!==readSequence||!mayOpen(data)) return;
    if(!snapshot) snapshot={...context(),parents};
    run=data;
    readFailures=0;
    RunInspector.start();
    runNode=RunInspector.focus(data);
    if(runNode) RunInspector.move(runNode);
    else{parents=[];loadGraph(run.graph,true);}
  }finally{
    // A refused or failed open leaves the previous run visible.
    if(seq===readSequence) schedule();
  }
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
      try{await refreshRun();if(expected===readSequence) readFailures=0;}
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
  let data;
  try{data=await api('read',{id:run.id,display:true,since:run.frame});}
  catch(error){
    // A manual refresh may have superseded the only pending poll.
    if(seq===readSequence) schedule();
    throw error;
  }
  if(seq!==readSequence) return;
  if($('liveAlert')) $('liveAlert').textContent='';
  if(!data.unchanged&&!same(run,data)){
    const previous=run;
    const surface=$(outline?'outline':'nodes');
    const card=surface.contains(document.activeElement)?document.activeElement.closest('[data-node]'):null;
    // A keyboard user may have tabbed to another card without activating it.
    const focus=card&&card.dataset.node!==selection?null:RunInspector.next(data);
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
      if(card) Array.from(surface.querySelectorAll('[data-node]'))
        .find(el=>el.dataset.node===card.dataset.node)?.focus({preventScroll:true});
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
    if(typeof StudioMotion!=='undefined') StudioMotion.frame(previous,data,graph,qualified,!!(outline||drag||readFailures||!snapshot));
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
  if(typeof run!=='undefined'&&run?.blockedReady&&['ready','paused','limited'].includes(status)) return ['cancel'];
  if(status==='limited') return run.callBudget.maximum<100000?['extend','cancel']:['cancel'];
  if(status==='ready') return ['continue','pause','cancel'];
  if(status==='running') return ['pause','cancel'];
  if(status==='paused'&&typeof run!=='undefined'&&run?.providerHold&&run.events?.at(-1)?.reason==='provider_hold')
    return ['cancel'];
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
  if(typeof run!=='undefined'&&run?.replayBlocked?.includes(runNode)) return [];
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
  const needsNote=command==='retry'&&(state?.status==='uncertain'||
    (state?.status==='failed'&&['trial_stopped','prior_attempt'].includes(state.error)&&
      run.events.some(e=>e.node===target&&e.status==='uncertain')));
  const expected=['step','resume','retry','continue'].includes(command)?run.events.at(-1).seq:undefined;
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
      (command==='cancel'?'<p>Stop this run and keep its journal. An in-flight request may finish. Studio will discard its result. You can read your note in Log under Whole run. Stopped runs have no evidence ZIP.</p>':'')+
      (command==='retry'?'<p>Retrying can repeat previous effects. Check the evidence first.</p>':'')+
      (state?(state.reviews?assessments(state.reviews):showData(state)):'')+
      field('note',command==='revise'?'Revision instructions':
        needsNote?'Acknowledgment of possible duplicate cost (required)':'Note (optional)','',3)+
      button('confirmAction','Confirm '+command,'primary'));
    click('confirmAction',()=>submit($('note').value));
    return;
  }
  return submit('');
  async function submit(note,add){
    if(acting||id!==run?.id) return;
    if(command==='revise'&&!note.trim()) throw Error('Describe the revision.');
    if(needsNote&&!note.trim()) throw Error('Explain how you checked for previous effects and accept the risk of a repeated call.');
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
        if(!['ready','running'].includes(run?.status)) schedule(true);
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
    (candidate.expiresAt?'<p>Decision deadline · '+esc(new Date(candidate.expiresAt*1000).toLocaleString())+'</p>':'')+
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
function exportControls(record=run){
  if(record.status!=='completed') return '';
  const downloads=(record.approvedBundles||[]).map((item,i)=>'<hr><h3>Reviewed archive</h3>'+
      '<p>'+esc(item.node)+' · '+esc(item.bytes)+' bytes · Approved at '+esc(item.gate)+'</p>'+
      '<p class="mono">'+esc(item.sha256)+'</p>'+button('approvedBundle'+i,'Download reviewed ZIP','primary')).join('');
  return downloads+'<hr><h3 id="runEvidenceHeading">Private evidence</h3><p>Includes the full journal. Keep it out of shared folders.</p>'+
      '<div class="runExports" role="group" aria-labelledby="runEvidenceHeading"><div class="row wrap runExportButtons">'+button('deliver','Save verified copy','primary')+button('proof','Download ZIP')+'</div>'+
      (record.deliveryWarning?'<p class="bad">'+esc(record.deliveryWarning)+'</p>':'')+
      (record.deliveryIds||[]).map((id,i)=>button('checkReceipt'+i,'Recheck copy · '+id.slice(0,12),'item')).join('')+'</div>';
}
async function deliveryDialog(existing){
  const id=run.id,occurrence=existing||crypto.randomUUID().replaceAll('-','');
  if(!existing&&!confirm('Create a new private evidence ZIP under this Studio workspace? It includes all inputs, results, notes and earlier revisions.')) return;
  const group=$('deliver')?.closest('.runExports');
  if(!group||group.getAttribute('aria-busy')==='true') return;
  const buttons=Array.from(group.querySelectorAll('button:enabled'));
  group.setAttribute('aria-busy','true');
  for(const button of buttons) button.disabled=true;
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
  }finally{
    group.removeAttribute('aria-busy');
    for(const button of buttons) button.disabled=false;
  }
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
function forkable(id){
  return snapshot&&run?.forkCheckpoint&&run.status==='completed'&&!acting&&!run.workerWarning&&
    !run.grants.length&&run.states[id]?.status==='completed'&&!id.includes('/')&&
    ['script','check','loop'].includes(node(id,run.graph)?.kind)&&!replayProblem(run);
}
function forkContext(e,id){
  if(!id||!forkable(qualified(id))||$('modal').open) return;
  e.preventDefault();
  if(e.repeat) return;
  select(id);
  $('forkStep')?.focus();
  forkDialog();
}
function forkDialog(){
  if(!forkable(runNode)||$('modal').open) return;
  const source=run,key=runNode,step=node(key,source.graph),editor=snapshot;
  const currentFork=()=>snapshot===editor&&sameReplay(source,run)&&runNode===key&&!acting;
  const edit=step.kind==='script'&&step.config.op==='template';
  modal('Fork from '+step.label+'?',
    '<p>Make a separate local run from this step. It will reuse earlier values and repeat the work that depends on this step. Your original run and editor stay unchanged.</p>'+
    '<p>Approvals and permissions stay with the original. No model calls or automatic exports.</p>'+
    (edit?field('forkText','Template for the new run',step.config.arg,4,true):'')+
    button('reviewFork','Review fork','primary'));
  const review=$('reviewFork');
  click('reviewFork',async()=>{
    if(!currentFork()||review.disabled) return;
    const data={id:source.id,node:key,checkpoint:source.forkCheckpoint,template:edit?$('forkText').value:null};
    review.disabled=true;
    let plan;
    try{plan=await api('fork-preview',data);}
    finally{review.disabled=false;}
    if(!currentFork()||review!==$('reviewFork')||!$('modal').open) return;
    const occurrence=crypto.randomUUID().replaceAll('-','');
    modal('Review local fork',
      '<p>From '+esc(source.graph.name)+' · '+esc(key)+'</p>'+
      '<h3>Reuse recorded values</h3>'+plan.recorded.map(item=>
        '<details><summary>'+esc(item.source)+' · '+esc(item.version.slice(0,12))+'</summary><pre>'+esc(item.value)+'</pre></details>').join('')+
      (edit?'<h3>Template</h3><pre>'+esc(data.template)+'</pre>':'')+
      '<h3>Run again</h3><p>'+esc(plan.rerun.join(', '))+'</p>'+
      (plan.decisions.length?'<p>Ask again for approval at '+esc(plan.decisions.join(', '))+'.</p>':'')+
      '<p>The new run will wait for you to choose Continue.</p>'+button('createFork','Create separate run','primary'));
    const create=$('createFork');
    click('createFork',async()=>{
      if(!currentFork()||create.disabled) return;
      create.disabled=true;
      try{
        const result=await api('fork-stage',{...data,preview:plan.preview,occurrence});
        if(create!==$('createFork')||!$('modal').open||!currentFork()) return;
        if(result.id!==occurrence) throw Error('Check the new run in Runs.');
        await openRun(result.id,()=>create===$('createFork')&&$('modal').open&&currentFork());
        if(run?.id===result.id&&create===$('createFork')) closeModal();
      }catch(error){
        throw Error(error.message+' Check Runs before starting another fork. Retrying here uses the same run ID.');
      }finally{create.disabled=false;}
    });
  });
}

function runPanel(){
  if(!run) return RunInspector.index();
  const info=run.trace?.[runNode];
  const state=run.states[runNode];
  const canReplay=['failed','cancelled','rejected','completed'].includes(run.status);
  const hold=canReplay?replayProblem(run):'';
  const draining=run.status==='paused'&&Object.values(run.states).some(s=>s.status==='running');
  const heading=run.needsRecovery?'interrupted':run.needsBaseline?'unverified':draining?'pausing':run.status;
  const controls=run.needsBaseline||run.needsRecovery?[]:draining?['cancel']:commands(run.status);
  const actions=run.needsBaseline||run.needsRecovery||['completed','cancelled','rejected'].includes(run.status)?[]:decisions(state);
  const ids=Object.keys(run.states).sort((a,b)=>run.trace[a].order-run.trace[b].order);
  const setup=!run.needsBaseline&&!run.needsRecovery&&canReport(state)?button('report','Attach independent report'):'';
  $('panel').innerHTML=`<div class="row"><h2 class="cut">${esc(run.graph.name)}</h2>${badge(heading)}</div>
    <p class="mono runID">${esc(run.id)}</p>${RunInspector.progress()}${budgetSummary()}
    ${run.needsBaseline?'<section role="alert"><h3>Check this older run</h3><p>This journal has no freshness record. Read the events and compare any prior calls or exports with your records. If an effect is unclear, leave this run on hold.</p><p class="mono">'+esc(run.needsBaseline)+'</p>'+button('baseline','Record my check')+'</section>':''}
    ${run.needsRecovery?'<section role="alert"><h3>Interrupted run</h3><p>The worker stopped. Check the log, then mark unfinished work for recovery. An uncertain model call needs a separate decision.</p>'+button('recover','Recover checkpoint')+'</section>':''}
    ${run.forkParent?'<p>Forked from '+esc(run.forkParent.node)+' · '+esc(run.forkParent.id)+'. Earlier values were copied. Approvals start fresh.</p>'+button('showOriginal','Open original run'):''}
    ${run.forkPending?'<p class="stepHelp">Studio will check the original run link on the next refresh.</p>':''}
    ${run.forkWarning?'<p role="alert">'+esc(run.forkWarning)+'</p>':''}
    ${run.hasRoadmap&&!run.needsBaseline?button('runPlanOpen','Inspect work list') : ''}
    ${run.workerWarning?'<p role="alert" class="bad">'+esc(run.workerWarning)+'</p>':''}
    <div class="row wrap runControls">${controls.map(commandButton).join('')}${button('refresh','Refresh')}</div>
    ${canReplay?(hold?'<p class="stepHelp">'+esc(hold)+'</p>':button('runAgain','Edit inputs & run again','raised')):''}
    ${draining?'<p>Pausing after the current steps finish…</p>':run.status==='paused'&&!run.needsRecovery?'<p class="stepHelp">Step starts one ready step or one review criterion. Resume continues all ready branches.</p>':''}
    ${state?`<hr><div class="row"><h3 class="grow stepPath" id="stepPath" tabindex="-1">${esc(runNode)}</h3>${badge(visibleStatus(runNode))}</div>
      ${pinned(current())?nestedButtons():''}
      ${incomingEvidence()}
      ${forkable(runNode)?button('forkStep','Fork from this step…'):''}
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
  if($('forkStep')) click('forkStep',forkDialog);
  if($('showOriginal')) click('showOriginal',()=>openRun(run.forkParent.id));
  if($('runAgain')) click('runAgain',runAgain);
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
    if(!confirm('Download a private archive of this graph, all inputs, outputs, operator notes and decision history? Keep it out of shared folders.')) return;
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
  if(e.target===$('revertField')&&!cmd&&['enter',' ','tab'].includes(k)) return;
  if((!input||cmd&&['s',',','i','k'].includes(k))&&!finishInspectorEdit()){e.preventDefault();return;}
  if(cmd&&k==='s'){e.preventDefault();if(input) e.target.blur();return e.shiftKey?GraphLibrary.duplicate():save();}
  if(cmd&&k==='k'){e.preventDefault();return openCommands();}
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
  if(inGraph&&id&&(k==='contextmenu'||(k==='f10'&&e.shiftKey))){
    if(snapshot) return forkContext(e,id);
    if(!locked) return CycleEditor.actions(e,id);
  }
  if(e.target.closest('[data-return]')&&['backspace','delete','p'].includes(k)){e.preventDefault();return;}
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
    if(Returns.browse(e,sign)) return;
    const entries=[...graph.nodes.map(n=>n.id),...graph.edges.map((_,i)=>i)];
    const start=entries.indexOf(focused);
    if(entries.length) select(entries[start<0?0:(start+sign+entries.length)%entries.length]);
  }else if(snapshot&&graph.nodes.length){
    const index=graph.nodes.findIndex(n=>n.id===focused);
    select(graph.nodes[index<0?0:(index+sign+graph.nodes.length)%graph.nodes.length].id);
  }else if(!locked&&(id||current())){
    selection=id||selection;
    edit(()=>current()[['arrowup','arrowdown'].includes(k)?'y':'x']+=sign*(e.shiftKey?10:1));
  }
  focusSelection();
}
let tutorialGraph=null;
function arrangeGraph(){
  if(locked||CycleEditor.active()||!finishInspectorEdit()||graph.nodes.length<2) return;
  const positions=Arrange.layout(graph);
  edit(()=>graph.nodes.forEach(n=>Object.assign(n,positions.get(n.id))));
  fit();
}
function blankGraph(){
  if(locked||snapshot||parents.length||saving||preparingBuilder||$('send').disabled||!finishInspectorEdit()) return;
  if(hasJsonDraft()){jsonModal();return;}
  if((dirty()||proposal||$('intent').value)&&!confirm('Discard the current edits and open a blank graph?')) return;
  loadGraph(empty(),false,false);
}
function welcome(){
  const hasDraft=()=>!!(dirty()||proposal||$('intent').value||locked||snapshot||parents.length||preparingBuilder||
    $('send').disabled||hasJsonDraft()||CycleEditor.active()||saving);
  return StudioWelcome.show({
    example:tutorialGraph?()=>{if(!hasDraft()) loadGraph(copy(tutorialGraph));}:undefined,
    describe:()=>{globalThis.BuilderDock?.open();$('intent').focus();},library:libraryModal,importFile:jsonModal,blank:blankGraph,
    resume:()=>$(outline?'outlineTab':'stage').focus(),currentName:graph.name,hasDraft
  });
}
function importLegacy(){
  window.openLegacyImport({preview:source=>api('legacy-preview',{source}),
    create:async(source,choices)=>{
      const saved=await api('legacy-create',{source,choices});
      bootstrap().catch(()=>notify('Imported. Reopen Graphs to refresh the list.'));
      return saved;
    }});
}
function openCommands(){
  if(!finishInspectorEdit()||$('modal').open) return;
  StudioCommands.open(()=>{
    const root=!locked&&!parents.length&&!snapshot&&!repair&&!CycleEditor.active();
    const actions=[];
    function add(group,label,run,disabled=false,detail='',shortcut=''){
      actions.push({group,label,run,disabled,detail,shortcut});
    }
    add('Explore','Get started',welcome,!root,'Try a guided example');
    add('Graph','Open graphs',libraryModal,$('library').disabled,'Saved versions and examples');
    add('Graph','New graph',blankGraph,!root);
    add('Graph','Make a copy',()=>GraphLibrary.duplicate(),$('saveAs').disabled,'Keep the original','⇧⌘S');
    add('Explore','Cycle Library',()=>Catalog.open(),!root,'Browse and install packages');
    add('Workspace','Schedules',showSchedules,!root,'View and manage triggers');
    add('Workspace','Import Markdown',importLegacy,!root,'Bring an older Cycle into Studio');
    add('Explore','Try an Agent layout',()=>LayoutTour.show(),!root,'Offline example · no model calls');
    add('Edit','Add node',palette,locked,'','N');
    add('Edit','Go to workflow builder',()=>{globalThis.BuilderDock?.open();$('intent').focus();},locked);
    add('Edit','Arrange graph',arrangeGraph,$('arrange').disabled,'Align nodes by dependency');
    add('Edit','Fit graph',fit,false,'','F');
    add('Graph','Validate',validate);
    if(globalThis.Rehearsal) add('Graph','Try safely',()=>Rehearsal.open(),!Rehearsal.available(),'Local rehearsal without starting a run');
    add('Graph','Run',startDialog,$('start').disabled,'Review inputs and permissions');
    add('Graph','Save',save,$('save').disabled,'','⌘S');
    add('Workspace','Show runs',showRuns);
    add('Workspace','Open Inbox',Inbox.show,false,'Pending decisions','⌘I');
    add('Edit',locked?'View JSON':'Edit JSON',jsonModal);
    add('Workspace','Appearance',()=>$('appearance').click(),!$('appearance'),'Theme, contrast and motion');
    add('Workspace','Settings',providerSettings,!root,'Provider and usage','⌘,');
    add('Explore','Keyboard shortcuts',shortcuts);
    return {actions,nodes:graph.nodes,selectNode:id=>{select(id);focusSelection();}};
  });
}

function shortcuts(){
  modal('Keyboard shortcuts','<pre>⌘ K          Find commands and nodes\n⌘ I          Decision inbox\n⌘ S          Save graph\n⇧ ⌘ S        Save As…\n⌘ ,          Settings\n⌘ Z          Undo\n⇧ ⌘ Z        Redo\nN            Add node\nO            Canvas or outline\nF            Fit graph\n+ / −        Zoom\nArrows       Move node or browse outline\n⇧ Arrows     Move 10 pixels\nShift F10    Step actions or fork a completed local step\nDelete       Remove selection\nEsc          Cancel or deselect</pre><p>Drag the background or scroll to pan. Pinch to zoom. Drag an output onto a node, or use Connect in the inspector. Drag the input end of a selected wire to move it.</p>');
}
window.studioUpdateReadiness=async()=>{
  document.activeElement?.blur();
  if(!finishInspectorEdit()) return 'Correct or revert the inspector field before updating.';
  const {busy}=await api('update-readiness',{});
  if(inspectorDraft) return 'Finish the inspector edit before updating.';
  if(busy!==false||preparingBuilder||pendingWrites||$('send').disabled) return 'Wait for current work to finish, or pause the run before updating.';
  if(hasJsonDraft()) return 'Return to the graph with the JSON draft. Open JSON and apply or discard it before updating.';
  if(saving||window.studioSaveFailed) return 'Confirm the save before updating.';
  if($('modal').open||Inbox.dirty()||CycleEditor.active()) return 'Finish or close the open editor first.';
  return UpdateDraft.readiness();
};
function init(){
  document.querySelectorAll('[data-icon]').forEach(el=>{
    el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon));
    if(el.title) el.setAttribute('aria-label',el.title);
  });
  if($('trySafely')) click('trySafely',()=>Rehearsal.open());
  const handlers={
    commands:openCommands,arrange:arrangeGraph,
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
  $('intent').oninput=builderInput;
  $('intent').onkeydown=e=>{
    if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){
      e.preventDefault();
      if(!e.repeat) $('ask').requestSubmit();
    }
  };
  $('panel').onclick=e=>{Returns.activate(e);};
  $('outline').onclick=e=>{
    if(Returns.activate(e)) return;
    const el=e.target.closest('button');
    if(el?.dataset.node&&CycleEditor.toggle(el.dataset.node)) return;
    if(el){select(el.dataset.node??Number(el.dataset.edge));focusSelection();}
  };
  const stage=$('stage');
  // Assistive activation can send click without pointerdown. A pointer press
  // already replaced the original card, so it cannot bubble from that card.
  stage.onclick=guard(e=>{
    if(!snapshot||drag||outline) return;
    const id=e.target.closest('[data-node]')?.dataset.node;
    if(id&&node(id)){select(id);focusSelection();}
  });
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
  for(const type of ['pointerdown','click','submit']) window.addEventListener(type,guardInspectorAction,true);
  window.addEventListener('keydown',guard(key));
  window.addEventListener('resize',fit);
  window.addEventListener('beforeunload',e=>{
    const root=snapshot||{graph,saved,parents};
    if(inspectorDraft||hasJsonDraft()||Inbox.dirty()||[root,...root.parents].some(c=>!c.locked&&JSON.stringify(c.graph)!==c.saved)){
      e.preventDefault();e.returnValue='';
    }
  });
  Recovery.init();
  render();
  Inbox.init();CycleEditor.init();
  ActivityController.start($('activity'));
  const rev=revision,scope=epoch;
  bootstrap().then(data=>{
    if(scope!==epoch||rev!==revision||jsonDrafts.has(past)||$('intent')?.value?.trim()||proposal) return;
    loadGraph(library[0]||empty(),false,!!library.length);
    if(data.openInbox&&!$('modal').open) return Inbox.show();
  }).catch(error=>notify(error.message));
}
init();
