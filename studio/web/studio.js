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
  dynamic: ['Dynamic Cycle', {goal:'Turn the PRD into a list of folder paths and descriptions.',guidance:'',
    generator:'folders',maxSteps:34,maxIterations:0,allowInference:false,allowScripts:false,allowHalt:false}],
  halt: ['Halt', {mode:'soft',reason:'Stop condition reached.'}],
  api: ['API call', {method:'GET',url:'https://catalog.example.test/items/{item}',headers:{},body:'',auth:'',
    fields:{itemId:{path:'/id',type:'text'}},timeout:30,maxBytes:1048576,mock:true,sample:{status:200,body:{id:'M-42'}}}],
  program: ['Script', {}],
  script: ['Transform values', {op:'upper',arg:''}],
  agent: ['Generate fields', {prompt:'',fields:['text']}],
  review: ['Assess an agent', {criteria:[''],target:''}],
  check: ['Assert a condition', {op:'nonempty',arg:''}],
  loop: ['Repeat a text action', {op:'append',arg:'!',limit:3,until:''}],
  human: ['Wait for approval', {prompt:''}],
  cycle: ['Pinned graph', {pin:''}],
  repeat: ['Repeat a pinned graph', {pin:'',limit:2}]
};
const ops = {
  script:'identity join upper lower trim collect bundle documents dependencies program field contains not_contains equals not_equals equals_input not_equals_input contains_input not_contains_input count fixture template',
  check:'nonempty empty result text_receipt coverage_v1 questions contains not_contains equals not_equals equals_input not_equals_input contains_input not_contains_input sources schema', loop:'upper lower trim append'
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
  api:'M8 7H6a5 5 0 0 0 0 10h2m8-10h2a5 5 0 0 1 0 10h-2M7 12h10M14 9l3 3-3 3',
  dynamic:'M3 5h7v7H3zM14 12h7v7h-7zM6 12v5h8M17 3v6m-3-3h6',
  halt:'M8 3h8l5 5v8l-5 5H8l-5-5V8zM9 9h6v6H9z',
  program:'M3 5h18v14H3zM7 9l3 3-3 3m6 0h4',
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
const sink = g => g.nodes.find(n=>n.kind!=='halt'&&!g.edges.some(e=>e.from===n.id));
const unique = (base,used) => {
  let id=base;
  for(let i=2;used.includes(id);i++) id=base.slice(0,42)+'_'+i;
  return id;
};
const pairOps=['equals_input','not_equals_input','contains_input','not_contains_input'];
const textTests=['contains','not_contains','equals','not_equals'];
function coverageCheck(n){return n.kind==='check'&&n.config.op==='coverage_v1';}
function coveragePort(src){
  if(src?.kind==='human'&&!src.config.form)return 'approved';
  if(src?.kind==='agent')return 'draft';
}
function output(n,input){
  if(coverageCheck(n))return 'object';
  if(['api','agent','review'].includes(n.kind)||(n.kind==='human'&&n.config.form)) return 'object';
  if(n.kind==='halt') return 'none';
  if(n.kind==='program'||n.kind==='dynamic') return n.out;
  if(n.kind==='loop'||n.kind==='check'&&n.config.op==='text_receipt') return 'text';
  if(n.kind==='script'){
    const op=n.config.op;
    if(op==='field'||op==='program') return n.out;
    if(pairOps.includes(op)||textTests.includes(op)) return 'boolean';
    if(op!=='identity') return ({count:'number',collect:'object',bundle:'object',documents:'object',dependencies:'object',fixture:'object'})[op]||'text';
  }
  return input||n.out;
}
function propagate(g){
  for(const n of g.nodes.filter(coverageCheck)){
    const draft=g.edges.find(e=>e.to===n.id&&e.port==='draft');
    if(draft&&node(draft.from,g)?.kind==='agent')n.config.target=draft.from;
    else delete n.config.target;
  }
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
  const op=n.config.op;
  return n.kind==='loop'||(['check','script'].includes(n.kind)&&
    (textTests.includes(op)||op==='contains_input'||op==='not_contains_input'))||
    (n.kind==='script'&&['trim','upper','lower','join','fixture'].includes(op));
}
// Compute both ends before editing. A second review wire also names the first wire.
function connectionPlan(g,from,to,type,previous,outlet){
  if(node(from,g)?.kind==='halt') throw Error('Halt ends the run and has no output.');
  const dest=node(to,g);
  if(!node(from,g)||!dest||dest.kind==='input') throw Error('Choose a valid input.');
  if(dest.config.startOnRun===true) throw Error('Turn off Start on run in the destination Inspector before connecting an input.');
  const edges=g.edges.filter(e=>e!==previous);
  const seen=new Set([to]);
  for(const id of seen) for(const e of edges) if(e.from===id) seen.add(e.to);
  if(seen.has(from)) throw Error('That wire would create a cycle.');
  const attached=edges.filter(e=>e.to===to);
  const used=attached.map(e=>e.port);
  const keep=previous?.to===to;
  const bundle=dest.kind==='script'&&dest.config.op==='bundle';
  let port=previous?.port||(bundle?from:unique(from,used));
  if(dest.kind==='api'&&!keep) port=ApiEditor.nextPort(dest,used,type,port);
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
  const single=dest.kind==='dynamic'||dest.kind==='halt'||dest.kind==='loop'||dest.kind==='check'||(dest.kind==='human'&&!dest.config.form)||
    (dest.kind==='script'&&!['join','collect','bundle','documents','template','program'].includes(op));
  if(coverageCheck(dest)){
    port=coveragePort(node(from,g));
    if(type!=='object'||!port||outlet)throw Error('Connect an object directly from a Person approval or from the authoring Agent.');
    if(attached.length>=2||used.includes(port))throw Error('The '+port+' input is connected. Change its existing wire.');
  }else if(dest.kind==='check'&&op==='text_receipt'){
    if(!['object','text'].includes(type))throw Error('Connect original text and a receipt object.');
    if(attached.some(e=>e.from===from))throw Error('Use a different step for the receipt.');
    if(attached.some(e=>e.type===type))
      throw Error(type==='text'?'The text is connected. Connect the receipt object.':'The receipt is connected. Connect the original text.');
  }else if(pairOps.includes(op)){
    if(attached.length>=2) throw Error('This comparison takes two inputs. Change an existing wire.');
    if(attached.some(e=>e.from===from&&(e.outlet||'')===(outlet||'')))
      throw Error('Compare two different outputs. Choose another source.');
    if(attached.length&&attached[0].type!==type)
      throw Error('Both inputs must have the same type. The current input is '+attached[0].type+' and this output is '+type+'.');
  }else if(single&&attached.length) throw Error('This step takes one input. Change its existing wire instead.');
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
// saved is the comparison baseline, not proof of a file. Only a confirmed
// snapshot identifies a saved graph. Copies and recovered edits have no baseline.
const blankBaseline=JSON.stringify(empty());
let graph=empty(), saved=blankBaseline, selection=null, past=[], future=[], parents=[], locked=false;
let library=[], savedPins=[], runs=[], run=null, snapshot=null, polling, adapter='', runNode='';
let outline=false, tab='inspect', pending='', drag=null, view={x:0,y:0,z:1};
// The native host checks this before closing or replacing the session.
Object.defineProperty(window,'studioSavePending',{get:()=>saving});
let providerChoice={},providerDefault='',composerMode='',preparingBuilder=false;
let savingGraph=null;
let saving=false, messages=[], proposal=null, epoch=0, revision=0, builderEpoch=0, noticeTimer;
const current = () => typeof selection==='string'?node(selection):null;
const edge = () => typeof selection==='number'?graph.edges[selection]:null;
const dirty = () => saved!==JSON.stringify(graph);
const pinned = n => ['cycle','repeat'].includes(n?.kind);
const qualified = id => [...parents.map(p=>p.selection+(p.iteration?':'+p.iteration:'')),id].join('/');
// An accepted read replaces the state table. Index its collapsed branches once,
// including each containing Cycle of a nested repeat (outer/loop:2/check).
const branchHolds=new WeakMap();
function heldInside(key){
  if(!snapshot) return '';
  let index=branchHolds.get(run.states);
  if(!index){
    index=new Map();
    const order=['halted','failed','rejected','uncertain','limited','waiting','running'];
    for(const [child,state] of Object.entries(run.states)){
      const rank=order.indexOf(run.status==='limited'&&run.callHold?.node===child?'limited':state.status);
      if(rank<0) continue;
      for(let end=child.indexOf('/');end>=0;end=child.indexOf('/',end+1)){
        const parent=child.slice(0,end).replace(/:\d+$/,'');
        if(!index.has(parent)||rank<index.get(parent).rank) index.set(parent,{child,rank});
      }
    }
    branchHolds.set(run.states,index);
  }
  return index.get(key)?.child||'';
}
function visibleStatus(key){
  const state=run.states[key];
  if(state?.status==='completed'&&run.trace?.[key]?.verified===false) return 'unverified';
  if(state?.status==='ready'||state?.status==='cancelled'){
    const child=heldInside(key);
    if(child) return run.status==='limited'&&run.callHold?.node===child?'limited':run.states[child].status;
  }
  if(state?.status==='ready'){
    const eligible=run.trace?.[key]?.eligible;
    if(eligible==='blocked') return 'pending';
    if(eligible==='inactive') return 'inactive';
    if(run.callHold?.node===key) return 'limited';
  }
  return state?.status;
}
// The trace marks every input as waiting while the join is ineligible,
// even completed inputs. Use only its immediate dependencies and this read.
function pendingReason(key){
  const info=run.trace?.[key];
  if(run.needsBaseline) return 'Unverified';
  const fallback='Waiting for inputs';
  if(!info||info.eligible!=='blocked') return fallback;
  // A guard is checked before any input. Old versions are not current dependencies.
  const sources=info.guard&&run.states[info.guard]?.status!=='completed'?[info.guard]:
    (info.ports||[]).filter(p=>p.use==='waiting').map(p=>p.source);
  const reasons=new Map();
  let incomplete=false;
  for(const source of new Set(sources)){
    const state=run.states[source],label=run.trace[source]?.label;
    if(!state||!label||source===key){incomplete=true;continue;}
    if(state.status==='skipped'||state.status==='completed'&&run.trace[source].verified!==false) continue;
    let status=visibleStatus(source);
    if(status==='inactive') continue;
    if(status==='running'&&run.needsRecovery) status='interrupted';
    if(!reasons.has(status)) reasons.set(status,[]);
    reasons.get(status).push(label);
  }
  // Emphasize a real hold over an unrelated branch still making progress.
  for(const [status,reason] of [['uncertain','Unknown result'],['unverified','Unverified'],
    ['failed','Upstream failed'],['rejected','Rejected'],['halted','Halted'],
    ['cancelled','Cancelled'],['interrupted','Interrupted'],['limited','Call limit'],['waiting','Needs input']]){
    const names=reasons.get(status);
    if(names) return reason+' · '+names[0];
  }
  const names=[...reasons.values()].flat();
  return !incomplete&&names.length===1?'Waiting for '+names[0]:fallback;
}
function displayState(n){
  if(!snapshot) return;
  const key=qualified(n.id),status=visibleStatus(key);
  const inside=pinned(n)&&status!==run.states[key]?.status;
  if(status==='pending') return {status,inside,reason:pendingReason(key)};
  if(status==='limited'&&canExtendRun()) return {status,inside,resume:limitStep().action};
  return status?{status,inside,verified:status==='completed'&&run.trace?.[key]?.verified===true}:undefined;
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
  const write=body!==undefined&&!['mcp-pending','inbox','inbox-stop-preview','read','updates','update-readiness','status','validate','review-cycle','graph-edit','conversation-list','conversation-open','rehearse','build-check','work-files','route-preview','resource-inventory','attempt-history','attempt-guidance',
    'dashboard-read','dashboard-review','graph-delete-preview','graph-deleted','library-origins','cog-list','cog-read','cog-review','cog-check'].includes(op);
  const wait=op==='rehearse'?globalThis.StudioWait?.start($('tryStatus')):null;
  if(write) pendingWrites++;
  // Saving at the limit is a local write. Its fresh hold belongs in this
  // window. Never queue an extension or lose the new limit decision.
  if(['start','repair-apply','action'].includes(op)&&!body?.inboxStop&&!(op==='repair-apply'&&body?.reviewLimit===true))
    body={...body,whenBusy:'queue'};
  try{
    let reply=await requestStudio(op,body);
    while(body?.whenBusy==='queue'&&Number.isSafeInteger(reply?.queueWarning)){
      const size=(reply.queueWarning/1048576).toFixed(1);
      if(!confirm(`Queue this request? Pending inputs will use at least ${size} MiB of memory. Studio may slow down. Keep Studio open until the queue clears. You can cancel queued work in Inbox.`))
        throw Error('Request left here. You can free memory by removing queued work in Inbox.');
      reply=await requestStudio(op,{...body,queueBytes:reply.queueWarning});
    }
    return reply;
  }
  finally{if(write) pendingWrites--;wait?.stop();}
}
async function requestStudio(op,body){
  let r,data;
  try{
    r=await fetch('/api/'+op,body===undefined?{headers:sessionHeaders}:{
      method:'POST',headers:{...sessionHeaders,'Content-Type':'application/json','X-Clauck':'1'},body:JSON.stringify(body)
    });
    data=await r.json();
  }catch(error){
    if(op==='repair-apply'&&body?.mode==='edit')
      throw Object.assign(Error('Studio lost the edit reply.'),{code:'edit_unconfirmed'});
    if(op!=='build'||body?.mode!=='codex') throw error;
    throw Object.assign(Error('Studio lost the Smith reply.'),{code:'builder_unconfirmed'});
  }
  if(!r.ok){
    const message=data.code?(data.guidance||explain(data.code))+
      (data.attempted?' The turn may have started. Check the run and account usage.':' No turn was sent.'):data.error;
    throw Object.assign(Error(message||r.statusText),{code:data.code,attempted:data.attempted,
      fieldProblem:data.fieldProblem,repair:data.repair,connection:data.connection,status:r.status,providerHold:data.providerHold,existingRun:data.existingRun});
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
  $('modal').classList.remove('reader','designer','decisions','stacked','graphPicker','stepsDialog','cogMode','dashboardDialog');
  $('content').oninput=null;
  $('heading').textContent=title;
  $('content').innerHTML='<p class="bad" id="error" role="alert" hidden></p>'+body;
  if(!$('modal').open) $('modal').showModal();
  else{
    $('heading').tabIndex=-1;
    $('heading').focus();
  }
  globalThis.LongCalls?.place?.();
  $('modal').scrollTop=0;
}
function closeModal(){
  $('content').oninput=null;
  $('modal').close();
  globalThis.LongCalls?.place?.();
  $('content').replaceChildren();
}
function mark(){return {graph:copy(graph),selection,repair:copy(repair)};}
function record(before){
  if(same(before.graph,graph)) return;
  past.push(before);
  if(past.length>100) past.shift();
  future=[];
  revision++;
  globalThis.BuilderSteering?.keep(before.graph);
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
  globalThis.BuilderSteering?.keep(to.at(-1).graph);
  ({graph,selection,repair=null}=from.pop());
  builderUpdate=null;CycleEditor.reset();CycleEditor.refresh();CycleEditor.track();
  proposal=null;
  pending='';
  revision++;
  queueDraftCheck();
  render();
}
function context(){
  globalThis.CanvasRoom?.remember();
  return {graph,saved,selection,past,future,locked,edition,repair,builderUpdate,view:{...view},messages,proposal,builderMode:$('mode').value,intent:$('intent').value};
}
function restore(c){
  ({graph,saved,selection,past,future,locked,edition,repair,builderUpdate,view,messages,proposal}=c);
  $('mode').value=c.builderMode;
  updateComposer();
  $('intent').placeholder=c.builderMode==='local'?'Try “Add a human gate”':'Describe a Cycle or change…';
  $('intent').value=c.intent;
  switchScope();
  globalThis.CanvasRoom?.resume();
}
function switchScope(){
  globalThis.CanvasRoom?.leaveScope();
  epoch++;
  globalThis.BuilderSteering?.sync();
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
function loadGraph(g,readOnly=false,clean=true){
  if(!snapshot&&!parents.some(parent=>parent.past===past)&&jsonDrafts.has(past)&&
      !confirm('Close this graph and discard its JSON draft? Cancel to keep the draft.')){
    jsonModal();
    throw Error('The graph remains open. Apply or discard the JSON draft, or keep it here.');
  }
  if(!parents.length&&!snapshot) confirmedSnapshot(savedPins[library.indexOf(g)]||'');
  graph=copy(g);
  edition=repair=builderUpdate=null;
  saved=clean?JSON.stringify(graph):'';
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
  $('status').textContent=inspectorDraft?.rejected?'Check field':
    savingGraph?.scope===epoch?(savingGraph.value===JSON.stringify(graph)&&!inspectorDraft?'Saving…':'Saving earlier edit…'):repair?'Repair draft':edition?'New version':locked?(snapshot?'Run snapshot':'Pinned'):dirty()?'Cycle unsaved':
    saved===blankBaseline&&!document.body.dataset.savedDigest?'New Cycle':parents.length?'Saved · pin pending':'Cycle saved';
  updateUndo();
  $('add').disabled=locked;
  globalThis.NodeDrawer?.update();
  if($('arrange')) $('arrange').disabled=locked||graph.nodes.length<2||CycleEditor.active();
  $('save').disabled=locked||saving||!!repair;
  $('saveAs').disabled=locked||saving||!!parents.length||!!repair;
  $('start').disabled=locked||!!parents.length||!!repair;
  if($('trySafely')) $('trySafely').disabled=!globalThis.Rehearsal?.available();
  $('library').disabled=snapshot?!!snapshot.parents?.length:!!parents.length;
  $('compose').hidden=locked;
  $('canvasTab').classList.toggle('active',!outline);
  $('outlineTab').classList.toggle('active',outline);
  $('canvasTab').setAttribute('aria-pressed',String(!outline));
  $('outlineTab').setAttribute('aria-pressed',String(outline));
  $('stage').hidden=$('zoom').hidden=outline;
  $('outline').hidden=!outline;
  if(typeof EmptyCanvas!=='undefined') EmptyCanvas.render();
  const counts=graph.nodes.length+' node'+(graph.nodes.length===1?'':'s')+'  ·  '+graph.edges.length+' wire'+(graph.edges.length===1?'':'s');
  if(typeof StudioCommands!=='undefined'&&!StudioCommands.current(selection)) $('backToMatches')?.remove();
  $('hint').textContent=pending?'Select an input · Esc to cancel':counts;
  const back=parents.length;
  const parent=parents.at(-1);
  const linkedCog=parent&&!snapshot&&locked&&globalThis.CogShelf?.known(node(parent.selection,parent.graph)?.config.pin);
  $('crumbs').innerHTML=(back?button('back','‹ '+parents[back-1].graph.name,''):'')+
    (back?'<span class="cut">'+esc(graph.name)+' · '+(edition?'v'+esc(graph.version):locked?'Pinned':'Fork')+
      (parents[back-1].iteration?' · Round '+parents[back-1].iteration:'')+'</span>':'')+
    (back&&!snapshot?(locked&&!parents[back-1].locked?button('editVersion',linkedCog?'Design Cog':'Edit next version','primary')+button('fork','Fork to edit'):!locked&&!edition?button('repin','Pin to parent','primary'):''):'')+
    (repair?'<span class="bad cut" id="repairError">'+esc(repair.error)+'</span>'+button('undoRepair','Undo'):'')+
    (snapshot?button('return','Return to editor')+'<small hidden id="backgroundHint">Inbox will flag decisions and completion.</small>':'');
  if(back){
    $('back').title='Back to '+parent.graph.name;
    $('back').setAttribute('aria-label',$('back').title);
    click('back',leaveChild);
  }
  if($('fork')) click('fork',()=>{locked=false;graph=copy(graph);graph.name=(graph.name.slice(0,96)+' · fork '+crypto.randomUUID().slice(0,6));saved='';switchScope();});
  if($('editVersion')) click('editVersion',CycleEditor.editNext);
  if($('undoRepair')) click('undoRepair',()=>travel(past,future));
  if($('repin')) click('repin',repin);
  if(snapshot) click('return',()=>{
    const back=snapshot?.dashboardReturn;
    const from=run?.id;
    exitRun();
    if(!snapshot&&back&&back.id===from)return back.open();
  });
  if(typeof Recovery!=='undefined') Recovery.refresh();
  globalThis.CanvasRoom?.update();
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
  globalThis.CanvasComments?.position();
  globalThis.CanvasRoom?.position();
}
function bounds(){
  const w=$('stage').clientWidth||$('work').clientWidth;
  const h=globalThis.CanvasRoom?.visibleHeight()??(($('stage').clientHeight||$('work').clientHeight-58)-(locked||globalThis.BuilderDock?.minimized?60:135));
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
    return `<div role="button" tabindex="0" ${locked?'':'aria-haspopup="menu" aria-keyshortcuts="Shift+F10"'} aria-pressed="${selection===n.id}" aria-label="${esc(stepTitle(n)+' '+Steps.label(n)+(n.config.startOnRun===true?' · Start on run':'')+' · '+n.out+(child?' · v'+child.version:'')+(status?' · '+status.label:'')+(update?' · update available':'')+(isMember?' · selected for packaging':'')+Returns.badgeLabel(revisions,n))}" data-node="${esc(n.id)}" class="node ${esc(n.kind)} ${esc(status?.tone||'')} ${selection===n.id?'selected':''} ${isMember?'member':''}" style="left:${Number(n.x)}px;top:${Number(n.y)}px">
      ${renderNodeCard(n,state,child,update,{status,locked,snapshot,condition:n.kind==='halt'?graph.edges.find(e=>e.to===n.id)?.when:null,canOpen:child&&!locked&&!pending&&!CycleEditor.active()})}
      ${Returns.badgeMarkup(revisions,n)}
      ${n.kind!=='input'?'<span class="port in" title="Input"></span>':''}
      ${n.kind==='halt'?'':'<span class="port out '+(pending===n.id?'armed':'')+'" title="Connect output"></span>'}</div>`;
  }).join('');

  if(outline){
    $('outline').innerHTML='<h2>Nodes</h2>'+
      (graph.nodes.length?'':'<p>Add a node or describe a graph below.</p>')+graph.nodes.map(n=>
      `<button class="item ${selection===n.id?'active':''} ${CycleEditor.chosen(n.id)?'member':''}" ${locked?'':'aria-haspopup="menu" aria-keyshortcuts="Shift+F10"'} aria-pressed="${selection===n.id}" data-node="${esc(n.id)}">${tile(n.kind)}<span class="grow cut">${esc(stepTitle(n))}</span><small>${esc(Steps.label(n))} · ${esc(n.out)}${n.config.startOnRun===true?' · Start on run':''}</small>${CycleEditor.next(n)?'<b>Update available</b>':''}${displayState(n)?.resume?'<b>'+esc(displayState(n).resume)+'</b>':displayState(n)?badge(displayState(n).status):''}</button>`
    ).join('')+'<hr><h2>Wires</h2>'+graph.edges.map((e,i)=>
      `<button class="item ${selection===i?'active':''} ${CycleEditor.issuesFor(e)?'brokenWire':''}" aria-pressed="${selection===i}" data-edge="${i}">${esc(e.from+(e.outlet?'.'+e.outlet:'')+' → '+e.to+'.'+CycleEditor.inputLabel(e))}<span class="grow"></span>${esc(e.when)}</button>`
    ).join('')+Returns.outlineMarkup(revisions,selection);
  }
  globalThis.CanvasComments?.sync();
  globalThis.SetupReview?.recheck();
}
function connectField(n,to,arg,type,previous){
  edit(()=>{
    const id=unique('read_'+arg.slice(0,43),graph.nodes.map(a=>a.id));
    const x=Math.round((n.x+node(to).x)/2);
    let y=Math.round((n.y+node(to).y)/2);
    const step=y>0?-160:160;
    while(graph.nodes.some(a=>Math.abs(a.x-x)<222&&Math.abs(a.y-y)<132)) y+=step;
    graph.nodes.push({id,label:'Read '+arg,kind:'script',x,y,out:type,config:{op:'field',arg}});
    const index=graph.edges.indexOf(previous);
    if(previous) graph.edges.splice(index,1);
    connect(graph,n.id,id);
    connect(graph,id,to);
    selection=graph.edges.length-1;
    // A visible reader has its own ID. Prefer a matching free Cycle input
    // named after the API field when several inputs share its type.
    if(n.kind==='api'&&pinned(node(to))&&
       CycleEditor.ports(node(to)).ins.some(p=>p.id===arg&&p.out===type)&&
       !graph.edges.some(e=>e.to===to&&e.port===arg)) graph.edges[selection].port=arg;
    if(previous){
      graph.edges[selection].port=previous.port;
      // A replacement field keeps its role in a comparison.
      if(pairOps.includes(node(to).config.op)){
        graph.edges.splice(index,0,graph.edges.pop());
        selection=index;
        propagate(graph);
      }
    }
  });
}
function wire(from,to,outlet){
  if(node(from)?.kind==='api') return ApiEditor.connectFrom(node(from),to);
  edit(()=>{connect(graph,from,to,outlet);selection=graph.edges.length-1;});
}
// A long, unsent request can cover the card even after it is in the
// viewport. Only explicit command jumps may tuck Smith out of the way.
function selectMatch(id){
  select(id);
  focusSelection();
  if(outline||locked||globalThis.BuilderDock?.minimized) return;
  const card=$('nodes').querySelector('.selected');
  if(!card) return;
  const box=card.getBoundingClientRect(),dock=$('compose').getBoundingClientRect();
  if(!dock.width||box.bottom<=dock.top||box.left>=dock.right||box.right<=dock.left) return;
  const stage=$('stage').getBoundingClientRect();
  const room=dock.top-stage.top;
  if(room>=box.height+4) view.y+=stage.top+(room-box.height)/2-box.top;
  else if(dock.left-stage.left>=box.width+16) view.x+=stage.left+(dock.left-stage.left-box.width)/2-box.left;
  else{
    globalThis.BuilderDock?.makeRoom();
    focusSelection();
    return;
  }
  transform();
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
  // Leave the resume label in the DOM until click, including touch release.
  if(snapshot&&id&&e.target.closest('[data-continue-run]')) return;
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
function newNode(kind,pin='',child=null,placement=null,startLabel=''){
  if(locked||snapshot) return;
  // Keyboard and command additions use the same free lane and reveal as the drawer.
  if(!placement&&globalThis.CanvasRoom?.expanded) placement={};
  const id=unique(kind,graph.nodes.map(n=>n.id));
  // Only the explicit starter in a blank graph includes a matching run input.
  const starter=startLabel&&!graph.nodes.length;
  const first=starter?{id:'title',label:startLabel,kind:'input',out:'text',config:{},...Arrange.initial(graph,'input')}:null;
  const {x,y}=placement?.position||Arrange.initial(first?{nodes:[first]}:graph,kind,selection);
  const n={id,label:child?.name||kind[0].toUpperCase()+kind.slice(1),kind,x,y,out:'text',config:copy(kinds[kind][1])};
  if(kind==='api') n.label='API call';
  if(kind==='dynamic') Object.assign(n,{label:'Dynamic Cycle',out:'array'});
  if(kind==='program') Object.assign(n,LocalScriptEditor.make(),{label:'Script'});
  if(child){n.config.pin=pin;n.out=CycleEditor.outputOf(child);}
  if(kind==='loop')n.label='Text loop';
  if(kind==='review') n.config.target=graph.nodes.find(a=>a.kind==='agent')?.id||'';
  n.out=output(n);
  tab='inspect';
  edit(()=>{
    if(child) graph.packages[pin]=copy(child);
    if(first){
      Object.assign(first,Arrange.initial({nodes:[n]},'input'));
      graph.nodes.push(first);
      graph.edges.push({from:first.id,to:id,port:child.nodes.find(step=>step.kind==='input').id,type:first.out,when:'always'});
    }
    graph.nodes.push(n);
    selection=id;
  });
  if($('modal').open) closeModal();
  if(placement){
    if(first&&!placement.position&&!globalThis.CanvasRoom?.expanded)fit();
    return NodeDrawer.placed(n,placement);
  }
  fit();
  $(kind==='repeat'?'cfg-limit':'label')?.select();
}
const palette=()=>Steps.palette();
const chooseChild=(kind,placement)=>GraphLibrary.show(kind,'',placement);
function nestedStartIssue(g){
  if(!g.nodes.some(n=>n.config?.startOnRun===true))return '';
  return 'Start on run works only at the top level. Open a copy, turn off Start on run and connect an input to each independent step before adding it as a Cycle or Loop.';
}
async function addChild(g,kind,placement,startLabel=''){
  const issue=nestedStartIssue(g);
  if(issue)throw Error(issue);
  const scope=epoch,rev=revision,control=$('openSelected');
  if(g.name===graph.name) throw Error('Make a separate copy before adding this graph to itself.');
  if(!sink(g)) throw Error('A nested Cycle needs an output besides Halt.');
  const {digest}=await api('pin',{graph:g,child:true});
  if(scope!==epoch||rev!==revision||!$('modal').open||control!==$('openSelected')) return;
  if(kind==='repeat'&&(g.nodes.filter(n=>n.kind==='input').length!==1||g.nodes.filter(n=>n.kind!=='halt'&&!g.edges.some(e=>e.from===n.id)).length!==1))
    throw Error('Repeat requires one input and one final node.');
  if(kind==='repeat' && g.nodes.find(n=>n.kind==='input').out!==sink(g).out)
    throw Error('Choose a graph that preserves its input type.');
  newNode(kind,digest,g,placement,startLabel);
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
  if(snapshot||!globalThis.CanvasRoom) focusSelection();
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
          <p>Search Library for each snapshot ID. Choose Make a Copy and fill in Text to find. The original stays unchanged and remains outside this count.</p>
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
  const issue=nestedStartIssue(graph);
  if(issue)throw Error(issue);
  const scope=epoch,rev=revision;
  const {digest}=await api('pin',{graph,child:true});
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
    globalThis.BuilderSteering?.keep(before.graph);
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
  if($('maximizeCanvas')?.contains(target)||$('restoreCanvas')?.contains(target)) return;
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
    globalThis.SetupReview?.invalidate();
  };
  input.onchange=commit;
  input.onblur=()=>{
    if(inspectorDraft?.input===input&&!inspectorDraft.rejected) commit();
  };
}
// A draft can be over budget. Count each pinned definition once, multiply its
// cost per use, and leave structural and permission checks to normal validation.
const passNode=n=>n.kind==='repeat'||n.kind==='loop';
function passNumber(raw){
  if(!/^\d+$/.test(raw)||Number(raw)>256) throw Error('Enter a whole number from 0 to 256. All loops share 256 iterations.');
  return Number(raw);
}
function loopCosts(definition,cache=new Map(),depth=0){
  if(depth>=8) throw Error('Check nested Cycles. The maximum depth is eight.');
  if(cache.has(definition)) return cache.get(definition);
  const total={steps:definition.nodes.length,iterations:0,turns:0,generated:0,generatedPasses:0,rows:[]};
  for(const n of definition.nodes){
    const c=n.config;
    if(n.kind==='dynamic'){
      if(c.generator==='agent') total.turns++;
      total.generated+=c.maxSteps;
      total.generatedPasses+=c.maxIterations;
    }
    if(n.kind==='review') total.turns+=c.criteria.length;
    if(n.kind==='agent'||(n.kind==='human'&&['guided','adaptive'].includes(c.form?.mode))) total.turns++;
    if(!pinned(n)&&!passNode(n)) continue;
    const count=passNode(n)?c.limit:1;
    if(!Number.isInteger(count)||count<0||count>256) throw Error(n.id+' needs a whole pass count from 0 to 256.');
    const child=pinned(n)?definition.packages[c.pin]:null;
    if(pinned(n)&&!child) throw Error('Restore the pinned Cycle for '+n.id+' before checking its passes.');
    const cost=child?loopCosts(child,cache,depth+1):{steps:0,iterations:0,turns:0};
    const row={n,count,steps:cost.steps,iterations:cost.iterations+Number(passNode(n)),turns:cost.turns,
      generated:cost.generated||0,generatedPasses:cost.generatedPasses||0};
    total.rows.push(row);
    for(const key of ['steps','iterations','turns','generated','generatedPasses']){
      total[key]+=count*row[key];
      if(!Number.isSafeInteger(total[key])) throw Error('Expansion is too large to count. Reduce the outer repeats.');
    }
  }
  cache.set(definition,total);
  return total;
}
function loopTotals(total){
  const meter=(value,label)=>value+' / 256 '+label+' ('+(value>256?(value-256)+' over':(256-value)+' left')+')';
  return meter(total.steps+total.generated,'expanded steps')+' · '+meter(total.iterations+total.generatedPasses,'iterations')+
    (total.generated?' Includes generated work at its maximum. Generated calls are extra.':'')+
    ' · '+total.turns+' planned model turns before retries or changes.';
}
function passDetail(total,row){
  const {count,turns,n}=row,steps=row.steps+row.generated,iterations=row.iterations+row.generatedPasses;
  const usage=count*steps+' added steps · '+count*iterations+' iterations · '+count*turns+' model turns.';
  if(!passNode(n)) return 'Pinned Cycle · '+usage;
  const ceiling=Math.min(steps?Math.floor((256-total.steps-total.generated)/steps):Infinity,
                          Math.floor((256-total.iterations-total.generatedPasses)/iterations))+count;
  const fit=ceiling<0?'Reduce another loop first.':'Up to '+ceiling+' passes with the other counts unchanged.';
  return (count>25?'Long loop. More passes can increase time and usage. ':'')+
    (count===0?'No passes. ':'')+usage+' '+fit;
}
function loopButton(id='loopCounts'){
  return graph.nodes.some(n=>passNode(n)||pinned(n))?button(id,'Review loop limits…','item'):'';
}
function reviewLoops(){
  if(!finishInspectorEdit()) return;
  const original=copy(graph),rev=revision,scope=epoch;
  const fixed=locked||!!snapshot;
  const rows=loopCosts(original).rows;
  const editable=!fixed&&rows.some(r=>passNode(r.n));
  modal('Loop limits',
    '<p>'+esc(original.name)+' · '+original.nodes.length+' steps before expansion. Counts show the maximum work if no loop stops early.</p>'+
    (parents.length?'<p>These totals cover this definition. Check the parent again after pinning.</p>':'')+
    (fixed?'<p>Open an editable copy to change counts.</p>':
      rows.some(r=>pinned(r.n))?'<details><summary>Change a loop inside a pinned Cycle</summary><p>Open the Cycle, choose Fork to edit, then Pin to parent.</p></details>':'')+
    '<p id="loopTotal" role="status"></p>'+
    (editable?'<div class="row wrap" style="align-items:end">'+field('sharedPasses','Set all loops','',undefined,true)+
      button('fillPasses','Fill preview')+'</div><p>Adjust each count below. Undo restores all counts together.</p>':'')+
    rows.map(({n,count},i)=>'<section><strong>'+esc(n.label)+' · '+esc(n.id)+'</strong>'+
      (editable&&passNode(n)?field('passes'+i,'Passes for '+n.id+' · currently '+count,count,undefined,true):'')+
      '<p id="passCost'+i+'"></p></section>').join('')+
    '<div class="row wrap">'+button('closePasses',editable?'Cancel':'Close','quiet')+'<span class="grow"></span>'+
    (editable?button('applyPasses','Apply changes','primary'):'')+'</div>');
  const panel=$('loopTotal'),apply=$('applyPasses');
  const active=()=>$('modal').open&&$('loopTotal')===panel;
  const current=()=>rev===revision&&scope===epoch&&same(original,graph)&&!locked&&!snapshot&&!saving;
  let checking=false;
  const inputs=rows.map(({n},i)=>editable&&passNode(n)?$('passes'+i):null);
  function preview(){
    if(apply) apply.disabled=true;
    const candidate=copy(original);
    try{
      const keyed=new Map(candidate.nodes.map(n=>[n.id,n]));
      inputs.forEach((el,i)=>{
        if(!el)return;
        const n=keyed.get(rows[i].n.id);
        const count=passNumber(el.value.trim());
        if(n.kind==='repeat'&&n.config.until&&count===0)
          throw Error(n.label+' needs at least one pass to test its stop condition. Switch to a fixed count to use zero.');
        n.config.limit=count;
      });
      const total=loopCosts(candidate);
      const fits=total.steps+total.generated<=256&&total.iterations+total.generatedPasses<=256;
      const changes=total.rows.filter((r,i)=>r.count!==rows[i].count).length;
      panel.textContent=loopTotals(total)+(fits?'':' Reduce the counts below or simplify a pinned Cycle.')+
        (changes?' '+changes+' changed.':'');
      total.rows.forEach((r,i)=>$('passCost'+i).textContent=passDetail(total,r));
      if(!apply||!changes||!fits||checking) return;
      apply.disabled=false;
      return {candidate,total};
    }catch(error){
      rows.forEach((r,i)=>$('passCost'+i).textContent='');
      panel.textContent=error.message;
    }
  }
  click('closePasses',closeModal);
  preview();
  if(!editable) return;
  inputs.forEach(el=>{if(el) el.oninput=preview;});
  click('fillPasses',()=>{
    const count=passNumber($('sharedPasses').value.trim());
    inputs.forEach(el=>{if(el) el.value=String(count);});
    preview();
  });
  click('applyPasses',async()=>{
    if(!active()||checking) return;
    const draft=preview();
    if(!draft) return;
    if(!current()) throw Error('The graph changed or is saving. Reopen Loop limits.');
    checking=true;
    apply.disabled=true;
    try{
      const {plan}=await api('validate',{graph:draft.candidate});
      if(!active()) return;
      checking=false;
      if(!current()||!same(preview()?.candidate,draft.candidate))
        throw Error('The draft changed. Review the current counts again.');
      if(plan.expanded!==draft.total.steps||plan.turns!==draft.total.turns)
        throw Error('The expansion differs from validation. Recheck the Cycle before applying.');
      edit(()=>{graph=draft.candidate;});
      closeModal();
      notify('Loop limits updated. Undo restores the previous counts.');
    }catch(error){
      if(active()){checking=false;preview();notify(error.message);}
    }
  });
}
function renderPanel(){
  if(inspectorDraft) return; // Background pin updates can refresh the panel after blur.
  if($('smithWriting')) globalThis.SmithWriting?.close?.();
  $('inspectTab').classList.toggle('active',tab==='inspect');
  $('runsTab').classList.toggle('active',tab==='runs');
  $('inspectTab').setAttribute('aria-pressed',String(tab==='inspect'));
  $('runsTab').setAttribute('aria-pressed',String(tab==='runs'));
  const panel=$('panel');
  panel.scrollTop=0;
  if(tab==='runs'){
    runPanel();
    if(snapshot&&typeof StudioCommands!=='undefined') StudioCommands.backLink(panel,selection);
    return;
  }
  if(CycleEditor.panel()) return;
  if(current()){
    inspectNode(current());
    globalThis.SetupReview?.paint();
    if(typeof StudioCommands!=='undefined') StudioCommands.backLink(panel,selection);
  }
  else if(edge()) inspectWire(edge());
  else{
    panel.innerHTML='<h2>Cycle settings</h2>'+field('name','Name',graph.name)+field('version','Version',graph.version)+
      '<hr><h3>Structure</h3><p>'+graph.nodes.length+' Cogs · '+graph.edges.length+' wires · '+Object.keys(graph.packages).length+' packages</p>'+
      loopButton()+'<p>Drag from a colored output to another Cog. Select a wire to edit its input name or branch.</p>';
    if($('loopCounts')) click('loopCounts',reviewLoops);
    live('name',v=>graph.name=v);
    live('version',v=>graph.version=v);
  }
  if(locked) panel.querySelectorAll('input,textarea,select,button.edit').forEach(el=>el.disabled=true);
}
function inspectWire(e){
  const source=node(e.from),issue=CycleEditor.issuesFor(e);
  $('panel').innerHTML='<h2>Connection</h2><p>'+esc(e.type)+' output</p>'+
    (issue?'<p class="bad">'+esc(issue)+'</p>':'')+
    field('from','Source',e.from,graph.nodes.filter(n=>n.kind!=='halt').map(n=>n.id))+CycleEditor.selectOutlet(e)+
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
      if(k==='port'&&node(e.to)?.kind==='api') ApiEditor.renamePort(node(e.to),e.port,v);
      if(k==='port'&&node(e.to)?.kind==='program'){
        const config=node(e.to).config;
        if(config.stdin===e.port) config.stdin=v;
        config.argv=config.argv.map(name=>name===e.port?v:name);
      }
      e[k]=v;
      propagate(graph);
    }
  },true);
  click('remove',remove);
}
function revisionAgents(n){
  if(coverageCheck(n)){
    const author=graph.edges.find(e=>e.to===n.id&&e.port==='draft')?.from;
    return node(author)?.kind==='agent'?[author]:[];
  }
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
  const disabled=review||coverageCheck(n)||(!agents.length&&!stale);
  const attrs=(disabled?' disabled':'')+(stale?' aria-invalid="true"':'')+(hint?' aria-describedby="revisionHelp"':'');
  return `<label>${esc(label)}<select id="cfg-target"${attrs}>
    ${stale?`<option selected disabled value="${esc(id)}">${esc(id)} · unavailable</option>`:''}
    <option value="">${review?'No author connected':'None'}</option>
    ${agents.map(agent=>`<option ${agent===id?'selected':''} value="${esc(agent)}">${esc(agent)}</option>`).join('')}
    </select></label>${hint?`<p id="revisionHelp">${esc(hint)}</p>`:''}`;
}
function dynamicEditor(n){
  const c=n.config,local=c.generator!=='agent',list=c.generator==='checklist',edge=graph.edges.find(e=>e.to===n.id);
  const permissions=[
    ['allowInference','Allow model calls in the plan. These can use more allowance.'],
    ['allowScripts','Allow Scripts to run as you. Approve each script separately.'],
    ['allowHalt','Allow Halt to stop the entire parent run and its other branches.']
  ];
  return '<p>Plan → Review → Run → Inspect</p>'+
    '<p>'+(edge?'Input · '+esc(edge.from)+' ('+esc(edge.type)+')':'Connect one input of any type.')+
    ' Approve the generated plan locally before it runs. The original Cycle stays unchanged.</p>'+
    '<label>Generator<select id="dynamicGenerator">'+
    '<option value="folders"'+(local&&!list?' selected':'')+'>Local · PRD folder plan</option>'+
    '<option value="checklist"'+(list?' selected':'')+'>Local · Review checklist</option>'+
    '<option value="agent"'+(!local?' selected':'')+'>Agent · custom Cycle</option></select></label>'+
    (list?'<p>Connect an object with two text fields, <b>draft</b> and <b>questions</b>. Put each question on a separate line. Approve the plan, then answer each question before the draft can continue. Try the example <b>Review a draft</b>.</p>':
      local?'<p>Start with a PRD title, then headings or bullets. Increase Maximum steps for longer plans. The local generator uses the input only. It returns paths and descriptions in an array. No folders are created.</p>':
      '<p>One model request sends the input, goal and guidance to Codex. Choosing a local generator sets the result type and clears the permissions below.</p>')+
    field('dynamicGoal',local?'Plan goal (required)':'Desired result (required)',c.goal,3)+
    field('dynamicGuidance',local?'Agent guidance (unused locally)':'Agent guidance (optional)',c.guidance,3)+
    '<h3>Generated work per invocation</h3>'+
    field('dynamicSteps','Maximum steps · 1–256',c.maxSteps,undefined,true)+
    field('dynamicIterations','Maximum iterations · 0–256',c.maxIterations,undefined,true)+
    '<p>Both counts share the parent’s limits of 256 steps and 256 iterations.'+
    (list?' Allow three steps plus one per nonblank question. Use zero iterations. The plan returns the original draft as text.':local?' A PRD uses five steps plus one per heading or bullet. Each explicit folder list uses two steps plus one per folder.':'')+'</p>'+
    (!local||permissions.some(([key])=>c[key])?'<h3>Allowed in the plan</h3><p>These choices grant no run permissions.'+
      (local?' Local plans cannot use these effects. Clear any remaining selection.':'')+'</p>'+
      permissions.filter(([key])=>!local||c[key]).map(([key,label])=>
        '<label><input type="checkbox" id="'+key+'"'+(c[key]?' checked':'')+'> '+label+'</label>').join(''):'');
}
function mountDynamic(n){
  if(locked||snapshot) return;
  const c=n.config;
  bind('dynamicGenerator',value=>{
    if(!['agent','folders','checklist'].includes(value)) throw Error('Choose a generator.');
    const listGoal='Return the exact draft after a separate approval for each question.';
    if(value==='checklist'&&c.goal===kinds.dynamic[1].goal)c.goal=listGoal;
    if(value==='folders'&&c.goal===listGoal)c.goal=kinds.dynamic[1].goal;
    c.generator=value;
    if(value!=='agent'){
      n.out=value==='checklist'?'text':'array';
      if(value==='checklist') c.maxIterations=0;
      c.allowInference=c.allowScripts=c.allowHalt=false;
      propagate(graph);
    }
  },true);
  bind('dynamicGoal',value=>{
    if(!value.trim()) throw Error('Enter the result you want.');
    c.goal=value;
  });
  bind('dynamicGuidance',value=>{c.guidance=value;});
  for(const [id,key,low] of [['dynamicSteps','maxSteps',1],['dynamicIterations','maxIterations',0]]){
    $(id).setAttribute('inputmode','numeric');
    bind(id,value=>{
      if(!/^\d+$/.test(value)||Number(value)<low||Number(value)>256)
        throw Error('Enter a whole number from '+low+' to 256.');
      c[key]=Number(value);
    });
  }
  for(const key of ['allowInference','allowScripts','allowHalt']){
    const control=$(key);
    if(control) control.onchange=()=>{
      if(control!==$(key)||current()!==n||locked||snapshot) return;
      edit(()=>{c[key]=control.checked;});
    };
  }
}
// The start condition is a deliberate edit. An absent wire never supplies a value or grants access.
function startProblem(n,prompt=n.config.prompt){
  if(graph.edges.some(e=>e.to===n.id))return 'This step already has an input. Removing a wire never turns on Start on run.';
  if(n.kind==='api')return ApiEditor.startProblem(n.config);
  const {access,needs}=n.config;
  if(!prompt?.trim())return 'Enter self-contained Instructions before choosing Start on run.';
  if(/\{\s*[A-Za-z_][A-Za-z0-9_.-]*\s*\}/.test(prompt))return 'Remove input placeholders from Instructions or connect an input instead.';
  if(Object.values(needs||{}).includes('required'))return 'Review required resources in Choose skills & tools or connect an input instead.';
  if(!access)return 'Select “Use only Instructions” to stop inheriting run tools for this Agent.';
  if(!Array.isArray(access.tools)||!Array.isArray(access.instructions)||access.tools.length||access.instructions.length||Object.keys(access).some(k=>!['tools','instructions'].includes(k)))
    return 'Remove added instructions and tools in Choose skills & tools or connect an input instead.';
  return '';
}
function startHint(n,issue=startProblem(n)){
  const enabled=n.config.startOnRun===true;
  if(issue)return (enabled?'Fix this step or turn off Start on run. ':'')+issue;
  const effect=n.kind==='api'?'Uses the saved offline reply. No request is sent.':
    'Uses only Instructions. Model permission and attempt limits still apply.';
  return (enabled?'Turn this off before connecting an input. ':'Connect an input or start independently. ')+effect;
}
function startMarkup(n){
  if(parents.length||!['api','agent'].includes(n.kind))return '';
  const on=n.config.startOnRun===true;
  if(!on&&(locked||snapshot||graph.edges.some(e=>e.to===n.id)))return '';
  const restrict=n.kind==='agent'&&!n.config.access&&!on;
  return '<section class="resultRequirement">'+
    '<label><input id="startOnRun" type="checkbox" aria-describedby="startHelp" autocomplete="off"'+
    (on?' checked':'')+(locked||snapshot||(!on&&startProblem(n))?' disabled':'')+'>Start on run</label>'+
    '<small id="startHelp" role="status">'+esc(startHint(n))+'</small>'+
    (restrict?button('startInstructions','Use only Instructions','raised edit')+
      '<small>Removes inherited tool access for this Agent. This does not start a run.</small>':'')+'</section>';
}
function bindStart(n){
  const input=$('startOnRun'),owner=graph,scope=epoch;
  if(!input||locked||snapshot||parents.length||!['agent','api'].includes(n.kind))return;
  if(n.config.startOnRun!==true&&graph.edges.some(e=>e.to===n.id))return;
  const active=()=>scope===epoch&&graph===owner&&current()===n&&!parents.length&&!locked&&!snapshot&&
    input===$('startOnRun')&&!$('modal').open;
  function sync(value){
    const issue=startProblem(n,value);
    input.checked=n.config.startOnRun===true;
    input.disabled=!input.checked&&!!issue;
    const hint=$('startHelp'),next=startHint(n,issue);
    if(hint.textContent!==next)hint.textContent=next;
  }
  sync();
  const prompt=n.kind==='agent'&&$('cfg-prompt');
  if(prompt){
    // Check the live text while editing, then recheck the committed configuration.
    const change=prompt.oninput,blur=prompt.onblur;
    prompt.oninput=event=>{
      if(!active())return;
      change.call(prompt,event);
      if(active())sync(prompt.value);
    };
    prompt.onblur=event=>{
      blur.call(prompt,event);
      if(active())sync();
    };
  }
  function ready(){
    if(!active())return false;
    if(proposal||builderUpdate||preparingBuilder||$('send').disabled||saving){
      sync();
      notify('Finish saving or reviewing the Smith draft before changing Start on run.');
      return false;
    }
    if(!finishInspectorEdit()){sync();return false;}
    return active();
  }
  input.onchange=()=>{
    const on=input.checked;
    if(!ready())return;
    if(on&&startProblem(n)){sync();return;}
    edit(()=>{if(on)n.config.startOnRun=true;else delete n.config.startOnRun;});
    $('startOnRun')?.focus();
  };
  if(n.kind==='agent'&&!n.config.access&&$('startInstructions'))click('startInstructions',()=>{
    if(!ready()||n.config.access||graph.edges.some(e=>e.to===n.id))return;
    edit(()=>{n.config.access={tools:[],instructions:[]};});
    ($('startOnRun').disabled?$('cfg-prompt'):$('startOnRun')).focus();
  });
}
function offerResult(n){
  if(locked||snapshot||['input','halt'].includes(n.kind)||
     (n.kind==='check'&&n.config.op==='result')||graph.edges.some(e=>e.from===n.id)||
     (n.config.startOnRun!==true&&!graph.edges.some(e=>e.to===n.id)))return '';
  return unique('result',graph.nodes.map(step=>step.id));
}
// This binding owns one mounted Agent field. Smith receives only the chosen span
// as text. The surrounding value stays here for stale checks and one graph edit.
const bindWriting=n=>{
  const field=$('cfg-prompt'),button=$('smithWrite'),body=$('smithWritingBody');
  const owner=graph,scope=epoch;
  let active,composing=false,clickRange;
  // A dialog can temporarily block actions while the selection remains valid.
  function problem(identityOnly=false){
    if(tab!=='inspect'||locked||snapshot||parents.length||graph!==owner||scope!==epoch||
       current()!==n||n.kind!=='agent'||!field.isConnected||field!==$('cfg-prompt')||
       button!==$('smithWrite')||body!==$('smithWritingBody')||field.disabled||field.readOnly)
      return 'Select the editable Agent Instructions again.';
    if(composing)return 'Finish typing before you ask Smith.';
    if(!identityOnly&&(drag||document.body.inert||document.querySelector?.('dialog[open]')||inspectorDraft))
      return 'Finish the current action before you ask Smith.';
    if(!identityOnly&&(saving||proposal||builderUpdate||preparingBuilder||$('send').disabled))
      return 'Finish saving or reviewing the Smith draft first.';
    if(field.value!==n.config.prompt)
      return 'The displayed Instructions differ from the stored text. Check the line endings before using Smith.';
    return '';
  }
  function invalidate(){
    if(!active)return;
    active=null;
    if(button===$('smithWrite')) globalThis.SmithWriting?.close?.();
  }
  const range=()=>[field.selectionStart,field.selectionEnd,field.selectionDirection];
  const moved=()=>{if(active&&!active.valid())invalidate();};
  const input=field.oninput;
  field.oninput=e=>{clickRange=null;invalidate();input(e);};
  field.oncompositionstart=()=>{composing=true;invalidate();};
  field.oncompositionend=()=>{composing=false;};
  field.onselect=field.onselectionchange=field.onkeyup=field.onpointerup=moved;
  // Preserve the system text menu. Some engines move the caret on right click.
  field.onpointerdown=e=>{
    clickRange=e.button===2||e.ctrlKey?{value:field.value,range:range()}:null;
  };
  field.oncontextmenu=()=>{
    const held=clickRange;
    clickRange=null;
    if(problem())return;
    if(held?.value===field.value)field.setSelectionRange(...held.range);
    button.scrollIntoView?.({block:'nearest'});
  };
  button.setAttribute('aria-controls',body.id);
  field.setAttribute('aria-keyshortcuts','Shift+F10');
  field.onkeydown=e=>{
    clickRange=null;
    if(e.isComposing||composing||e.repeat||!(e.key==='ContextMenu'||e.key==='F10'&&e.shiftKey))return;
    e.preventDefault();
    const why=problem();
    if(why)return notify(why);
    button.focus();
  };
  click('smithWrite',()=>{
    const why=problem();
    if(why)return notify(why);
    // A programmatic click or a Safari button click may not have blurred live().
    if(document.activeElement===field)field.blur();
    const changed=problem();
    if(changed)return notify(changed);
    if(active?.valid())return globalThis.SmithWriting.resume?.();
    invalidate();
    const rev=revision,value=field.value,[start,end,direction]=range();
    if(/[\uD800-\uDFFF]/u.test(value)||[start,end].some(i=>!Number.isInteger(i)||i<0||i>value.length||
       /[\uDC00-\uDFFF]/.test(value.charAt(i)))||start>end)
      return notify('Select complete characters in Instructions before using Smith.');
    const splice=replacement=>value.slice(0,start)+replacement+value.slice(end);
    const bytes=text=>new TextEncoder().encode(JSON.stringify(text)).length;
    let otherBytes;
    const ctx={field,button,body,start,end,direction,text:value.slice(start,end),
      ready:()=>!problem(),
      valid:()=>active===ctx&&revision===rev&&!problem(true)&&field.value===value&&
        field.selectionStart===start&&field.selectionEnd===end&&field.selectionDirection===direction,
      cancel:()=>{if(active===ctx)active=null;},
      problem:replacement=>{
        if(!ctx.valid())return problem()||'The Instructions or selection changed. Select the text again.';
        if(typeof replacement!=='string'||!replacement.trim())return 'Enter replacement text.';
        if(/[\r\0\uD800-\uDFFF]/u.test(replacement))return 'Use complete characters and LF line breaks.';
        if(replacement===ctx.text)return 'Change the selected text before applying.';
        const next=splice(replacement);
        const issue=n.config.startOnRun===true&&startProblem(n,next);
        if(issue)return issue;
        // Local size check only. Studio still validates the graph when saving.
        otherBytes??=bytes(graph)-bytes(value);
        return otherBytes+bytes(next)>2000000?'Shorten the Instructions to keep the Cycle within 2 MB.':'';
      },
      apply:replacement=>{
        if(!ctx.ready()||ctx.problem(replacement))return false;
        const next=splice(replacement);
        active=null;
        edit(()=>{n.config.prompt=next;});
        const updated=$('cfg-prompt');
        if(current()===n&&updated?.value===next){
          updated.focus();
          updated.setSelectionRange(start,start+replacement.length,direction);
        }
        return true;
      }};
    active=ctx;
    return globalThis.SmithWriting.open(ctx);
  });
};
function inspectNode(n){
  const outputID=offerResult(n);
  const k=n.kind,c=n.config;
  const config=['api','dynamic','halt'].includes(k)?[]:Object.keys(kinds[k][1]).filter(f=>!['arg','op'].includes(f)&&!(f==='fields'&&c.contract));
  const isContract=k==='agent'||(k==='check'&&c.op==='schema');
  const optionalTarget=['script','check','human'].includes(k);
  const targets=optionalTarget||k==='review'?revisionAgents(n):[];
  // Keep disconnected targets available for repair. Review always needs an author.
  if(optionalTarget&&(targets.length||Object.hasOwn(c,'target'))) config.push('target');
  if(k==='human') config.push('expiresAfter');
  const names={expiresAfter:'Decision window (seconds)',prompt:'Instructions',fields:'Output fields · one per line',
    criteria:'Criteria · one per line',limit:'Number of passes · 0 to 256',until:'Stop when text contains (optional)',target:k==='review'?'Agent to review':k==='human'?'Revision target':'On failure · return to agent'};
  const links=graph.edges.map((e,i)=>({e,i})).filter(({e})=>[e.from,e.to].includes(n.id));
  const stale=c.target&&!targets.includes(c.target);
  const options={prompt:5,fields:3,criteria:4};
  const writing=k==='agent'&&!locked&&!snapshot&&!parents.length&&globalThis.SmithWriting?.open?
    '<div id="smithWriting">'+button('smithWrite','Write with Smith')+'<div id="smithWritingBody" hidden></div></div>':'';
  const free=k==='input'||(k==='dynamic'&&c.generator==='agent')||(k==='script'&&['field','program'].includes(c.op));
  $('panel').innerHTML=`<div class="row ${esc(k)}">${tile(k)}<div class="cut"><div class="kicker">${esc(Steps.label(n))}</div><h2 class="cut" id="nodeTitle">${esc(stepTitle(n))}</h2></div></div>
    <div id="stepSetup" hidden></div>
    ${globalThis.Smith&&!snapshot?button('askSmith','Ask Smith','raised'):''}
    ${globalThis.Rehearsal?.available()?button('tryStep','Try this step safely','raised tryStepButton'):''}
    ${c.startOnRun===true?'':globalThis.CogShelf?.inspector(n)||''}
    ${CycleEditor.summary(n)}
    ${k==='repeat'?Steps.summary(n)+field('cfg-limit',c.until?'Maximum passes · at least 1':'Repeat this many times · 0 to 256',c.limit)+
      button('openChild','Open loop steps')+
      (locked?'':'<p>Choose <strong>Fork to edit</strong> inside the Cycle. After editing, choose <strong>Pin to parent</strong> to update this loop.</p>'):''}
    ${field('label',CycleEditor.returnValue?.(n)?'Label when used as a Transform':'Label',n.label)}${field('id','Cog ID',n.id)}
    ${k==='api'?ApiEditor.summary(n):''}
    ${k==='dynamic'?dynamicEditor(n):''}
    ${k==='halt'?'':field('out',k==='dynamic'?'Required result type':'Output type',n.out,types)}
    ${k==='input'&&n.out==='text'?`<label><input type="checkbox" id="requireValue"${c.required===true?' checked':''}${locked?' disabled':''}>Require a value</label>`:''}
    ${config.length&&k!=='repeat'?'<hr><div class="caps">Configuration</div>':''}
    ${k==='repeat'?'<details><summary>Cycle pin</summary><pre>'+esc(c.pin)+'</pre>'+button('uses','Find uses of this pin','item')+'</details>':Steps.summary(n)}
    ${config.filter(key=>k!=='repeat'||!['limit','pin'].includes(key)).map(key=>key==='pin'?'<pre>'+esc(c.pin)+'</pre>'+button('openChild','Open pinned graph')+button('uses','Find uses of this pin','item'):
      key==='target'?revisionField(n,names[key],targets,stale):field('cfg-'+key,names[key],Array.isArray(c[key])?c[key].join('\n'):c[key],options[key])+(key==='prompt'?writing:'')).join('')}
    ${passNode(n)?'<p id="passHint" role="status"></p>':''}
    ${passNode(n)||pinned(n)?loopButton():''}
    ${k==='review'&&!stale?'<p>Connect the author first. A second wire can supply evidence derived only from that artifact.</p>':''}
    ${startMarkup(n)}
    ${k==='agent'&&c.startOnRun===true?'<small>Turn off Start on run before changing resources or saving a Cog.</small>':
      k==='agent'&&globalThis.AgentResources?AgentResources.summary(n):''}
    ${isContract?Contracts.summary(n):''}
    ${k==='human'?`<p id="decisionWindowHelp">Enter whole seconds (1–604800). Leave blank for no deadline.
      The timer starts when this step asks for a decision and continues during pauses. If it expires, the step keeps waiting.
      Choose <strong>Renew window</strong> in Inbox before you decide.</p>${Forms.summary(n)}`:''}
    ${stale?'':Returns.inspectorMarkup(Returns.rows(graph),n)}
    ${outputID?'<div class="resultRequirement">'+button('requireResult','Require this result','raised edit')+
      '<small>Add a Check to stop on a skipped or empty result. The new output ID will be <code>'+esc(outputID)+'</code>.</small></div>':''}
    <hr><div class="caps">Connections · ${links.length}</div>
    ${links.map(({e,i})=>button('link'+i,(e.from===n.id?'→ '+e.to:'← '+e.from)+(e.outlet?' · '+e.outlet+' → ':' · ')+CycleEditor.inputLabel(e),CycleEditor.issuesFor(e)?'item bad':'item')).join('')}
    ${locked?'':button('extractCycle','Package branch…','item edit extractLink')}
    ${locked?'':'<div class="row wrap">'+(k==='halt'?'':button('connect','Connect…','raised edit'))+button('remove','Delete Cog','danger edit')+'</div>'}`;
  if($('askSmith')) click('askSmith',()=>Smith.open());
  if(c.startOnRun!==true) globalThis.CogShelf?.bindInspector(n);
  if($('tryStep')) click('tryStep',()=>Rehearsal.open(n.id));
  if(outputID){
    const owner=graph,scope=epoch,control=$('requireResult');
    click('requireResult',()=>{
      if(!control||control!==$('requireResult')||graph!==owner||scope!==epoch||
         current()!==n||!finishInspectorEdit()||outputID!==offerResult(n))return;
      const step={id:outputID,kind:'check',label:'Require a result',out:n.out,
        config:{op:'result',arg:''},...Arrange.initial(graph,'check',n.id)};
      edit(()=>{
        graph.nodes.push(step);
        connect(graph,n.id,outputID);
        selection=outputID;
      });
      focusSelection();
    });
  }
  CycleEditor.mount(n);
  Steps.mount(n);
  if(k==='api'&&!locked) ApiEditor.mount(n);
  if(k==='dynamic') mountDynamic(n);
  if(k!=='halt') $('out').disabled=!free;
  if($('agentChoose')&&c.startOnRun!==true) click('agentChoose',()=>AgentResources.configure(n));
  if(isContract) Contracts.mount(n);
  if(k==='human'){
    $('cfg-expiresAfter').setAttribute('aria-describedby','decisionWindowHelp');
    $('cfg-expiresAfter').setAttribute('inputmode','numeric');
    Forms.mount(n);
  }
  live('label',v=>{n.label=v;$('nodeTitle').textContent=stepTitle(n);});
  bind('id',v=>{if(n.id!==v){rename(graph,n.id,v);selection=v;}},true);
  if(k!=='halt') bind('out',v=>{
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
        if(k==='review'||coverageCheck(n)||(v&&!revisionAgents(n).includes(v))) throw Error('Choose an agent that supplies this step.');
        if(v) c.target=v; else delete c.target;
      }else if(key==='expiresAfter'){
        if(!v) delete c.expiresAfter;
        else if(!/^\d+$/.test(v)||Number(v)<1||Number(v)>604800) throw Error('Enter whole seconds (1–604800). Leave blank for no deadline.');
        else c.expiresAfter=Number(v);
      }else if(key==='limit'){
        const passes=passNumber(v);
        if(k==='repeat'&&c.until&&passes===0) throw Error('Choose at least one pass or switch to a fixed count.');
        c.limit=passes;
      }else c[key]=Array.isArray(c[key])?v.split('\n'):v;
      propagate(graph);
    },key==='target');
  }
  bindStart(n);
  if(writing)bindWriting(n);
  if($('loopCounts')) click('loopCounts',reviewLoops);
  if(passNode(n)){
    const input=$('cfg-limit'),changed=input.oninput;
    const hint=()=>{
      try{
        const draft=copy(graph);
        node(n.id,draft).config.limit=passNumber(input.value);
        const total=loopCosts(draft);
        $('passHint').textContent=passDetail(total,total.rows.find(r=>r.n.id===n.id))+' '+loopTotals(total);
      }catch(error){$('passHint').textContent=error.message;}
    };
    input.oninput=()=>{changed();hint();};
    hint();
  }
  links.forEach(({i})=>click('link'+i,()=>select(i)));
  if(locked) return;
  click('remove',remove);
  if(k==='halt') return;
  click('connect',()=>{
    if(k==='api') return ApiEditor.connectFrom(n);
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
        connectField(n,to,arg,'text',previous);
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
    const wait=globalThis.StudioWait?.start($('workWait'),'Reading graph file…');
    try{
      raw=await file.text();
      if(!valid()) return;
      wait?.stage('Checking Cycle JSON…');
      g=await api('parse',{raw});
    }catch(error){
      if(valid()) throw error;
      return;
    }finally{wait?.stop();}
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
  control.title=pending?'Return to your unapplied JSON draft':'Cycle JSON';
  control.setAttribute('aria-label',control.title);
  control.lastChild.textContent=pending?'JSON · Draft':'JSON';
}
// A reviewed handoff has its own digest and a new edit history. Keep it
// separate from ordinary JSON repair, which can intentionally alter a graph.
function reviewWindowFree(){
  return !(locked||snapshot||parents.length||saving||preparingBuilder||$('send').disabled||
    dirty()||hasJsonDraft()||inspectorDraft||edition||repair||messages.length||proposal||
    builderUpdate||$('intent').value||CycleEditor.active()||Inbox.dirty());
}
function requireReviewWindow(){
  if(!reviewWindowFree()) throw Error(
    'Your work is still here. Finish the current edits and conversation or use a fresh Studio window to review the Cycle.');
}
async function checkCycleFile(raw,expected,valid){
  const first=await api('review-cycle',{raw,expected});
  if(!valid()) return;
  // Recheck the definition as the editor will send it. No repair fallback.
  const actual=JSON.stringify(first.graph);
  const next=await api('review-cycle',{raw:actual,expected});
  if(!valid()) return;
  if(first.report.digest!==expected||next.report.digest!==expected||JSON.stringify(next.graph)!==actual)
    throw Error('The definition changed in the editor. Keep the original and check its digest.');
  return next;
}
function showReviewedCycle({graph:g,report},opened){
  const {plan,resources}=report;
  const required=resources.flatMap(row=>Object.keys(row.levels)
    .filter(k=>row.levels[k]==='required').map(k=>row.node+' · '+k.replaceAll('_',' ')));
  const count=(n,word)=>n+' '+word+(n===1?'':'s');
  const details=[count(plan.expanded,'step'),count(plan.gates.length,'decision step'),
    count(Object.keys(g.packages).length,'pinned Cycle')].join(' · ');
  const access=report.access.filter(row=>row.instructions.length||row.servers.length||row.originals.length||row.runTools);
  const mayNeed=[plan.calls.length||report.effects.includes('inference')?'model access':'',
    report.needsOriginals?'selected originals':'',plan.programs.length?'local scripts':'',
    plan.apis?.length?'API access':'',...report.effects.filter(x=>x!=='inference')].filter(Boolean);
  modal(opened?'Cycle ready for review':'Review this Cycle',
    '<h3>'+esc(g.name)+' · '+esc(g.version)+'</h3><p>'+esc(details)+'</p>'+
    '<p class="good">The definition matches the reviewed digest.</p>'+
    '<pre id="cycleDigest">'+esc(report.digest)+'</pre>'+
    (report.blocker?'<p class="bad">Before running · '+esc(report.blocker)+'</p>':'')+
    (mayNeed.length?'<p>May require '+esc(mayNeed.join(', '))+'. Check access before running.</p>':'')+
    (access.length?'<details><summary>Agent access to review · '+access.length+'</summary><ul>'+
      access.map(row=>'<li>'+esc(row.node)+' · '+esc(row.route)+' · '+esc([
        row.originals.length?'original files':'',row.instructions.length?'instructions '+row.instructions.join(', '):'',
        row.servers.length?'MCP '+row.servers.join(', '):'',row.runTools?'run tools':''].filter(Boolean).join(' · '))+'</li>').join('')+
      '</ul><p>Check local instructions and connections before running. Their availability is unknown.</p></details>':'')+
    (required.length?'<details><summary>Required tools · '+required.length+'</summary><ul>'+
      required.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul></details>':'')+
    '<details><summary>Steps and embedded Cycles</summary><ol>'+
      g.nodes.map(n=>'<li>'+esc(n.label)+'</li>').join('')+'</ol>'+
      Object.keys(g.packages).map(pin=>'<p>'+esc(g.packages[pin].name)+'</p><pre>'+esc(pin)+'</pre>').join('')+
    '</details><p>'+(opened?'This draft is open for editing.':'Open a new, unsaved draft in this window.')+
    ' Nothing has run or received access. Check each step before saving.</p>'+
    '<div class="row wrap">'+button('adoptCycle',opened?'View on canvas':'Open as new draft','primary')+
    (opened?'':button('cancelCycle','Cancel'))+'</div>');
  const control=$('adoptCycle'),scope=epoch,rev=revision;
  click('adoptCycle',()=>{
    if(control!==$('adoptCycle')||!$('modal').open) return;
    if(scope!==epoch||rev!==revision) throw Error('The editor changed. Start the review again.');
    if(!opened){
      requireReviewWindow();
      loadGraph(g,false,false);
    }
    closeModal();
    $(outline?'outlineTab':'stage').focus();
  });
  if(!opened) click('cancelCycle',closeModal);
}
function reviewCycleFile(){
  requireReviewWindow();
  modal('Review a Cycle',
    '<p>Choose the JSON file and paste the full digest that came with it. Studio checks both locally before changing the canvas.</p>'+
    '<label>Cycle file<input type="file" id="cycleFile" accept=".json,application/json"></label>'+
    field('expectedCycle','Reviewed digest','',3)+
    '<p id="cycleMatch" role="status">Use the 64 characters from the separate handoff.</p>'+
    '<div class="row wrap">'+button('matchCycle','Check file','primary')+button('returnJSON','Back to JSON')+'</div>');
  const ctrl=$('matchCycle'),file=$('cycleFile'),pin=$('expectedCycle'),state=$('cycleMatch');
  const scope=epoch,rev=revision;
  pin.spellcheck=false;
  pin.className='mono';
  pin.setAttribute('autocapitalize','none');
  let serial=0;
  const update=()=>{
    serial++;
    state.className='';
    ctrl.disabled=!file.files[0]||!/^[0-9a-f]{64}$/.test(pin.value.trim());
    state.textContent=ctrl.disabled?'Choose a file and enter the full lowercase digest.':'Ready to check locally.';
  };
  pin.oninput=file.onchange=update;
  update();
  click('returnJSON',jsonModal);
  click('matchCycle',async()=>{
    if(ctrl.disabled) return;
    requireReviewWindow();
    const selected=file.files[0],expected=pin.value.trim(),token=++serial;
    const active=()=>token===serial&&ctrl===$('matchCycle')&&$('modal').open;
    const valid=()=>{
      if(!active()||file.files[0]!==selected||expected!==pin.value.trim()) return false;
      if(scope!==epoch||rev!==revision) throw Error('The editor changed. Start the review again.');
      requireReviewWindow();
      return true;
    };
    ctrl.disabled=true;
    state.textContent='Checking the Cycle and its embedded definitions…';
    try{
      if(selected.size>2000000) throw Error('Choose a Cycle file up to 2 MB.');
      const raw=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await selected.arrayBuffer());
      if(!valid()) return;
      const receipt=await checkCycleFile(raw,expected,valid);
      if(receipt&&valid()) showReviewedCycle(receipt,false);
    }catch(error){
      if(active()){
        state.textContent=error.message+' The canvas is unchanged.';
        state.className='bad';
      }
    }finally{
      if(active()) ctrl.disabled=false;
    }
  });
}
function jsonModal(){
  const key=past,scope=epoch,base=json(graph);
  const draft=locked?null:jsonDrafts.get(key);
  const original=draft?.base??base;
  const changed=()=>json(graph)!==original;
  modal('Cycle JSON','<p id="jsonState" role="status"></p>'+
    '<div id="jsonBody">'+field('source','Graph and pinned packages',draft?.raw??base,16)+'</div>'+
    '<div class="row wrap">'+button('export','Download JSON')+(locked?'':button('import','Import file')+button('reviewCycle','Review a Cycle…')+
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
      const wait=globalThis.StudioWait?.start($('jsonState'),op==='parse'?'Checking JSON…':'Validating graph…');
      try{return await api(op,data);}
      catch(error){if(valid()) throw error;}
      finally{wait?.stop();}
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
  click('reviewCycle',reviewCycleFile);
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
    let issue;
    try{await request('validate',{graph:g});}
    catch(error){
      if(!error.fieldProblem||!valid()||locked) throw error;
      // A readable older graph may need a field change before a new run.
      // Keep the text and canvas intact unless the user elects to open it.
      await request('pin',{graph:g});
      if(!valid()||locked||!confirm(error.message+'\n\nReplace the canvas and open this draft for repair? Nothing will run.')) return;
      issue=error;
    }
    if(!valid()||locked) return;
    // JSON validation checks a standalone graph. Keep a fork or next version pinnable.
    if(parents.length){
      const problem=nestedStartIssue(g);
      if(problem)throw Error(problem);
    }
    tab='inspect';
    edit(()=>{graph=g;selection=null;});
    jsonDrafts.delete(key);
    jsonBadge();
    closeModal();
    fit();
    if(issue&&!offerField(issue)) notify(issue.message);
  });
}
async function bootstrap(){
  const stamp=RunInspector.beginRead?.();
  const data=await api('bootstrap');
  window.StudioAppearance?.load(data.appearance,api);
  Contracts.route(data.route);
  tutorialGraph=data.graphs.find((g,i)=>(data.graphSources?.[i]?.origin==='example'||data.graphSources?.[i]?.builtin===true)&&g.name==='Clean text');
  Steps.documentNames(data.documentNames);
  GraphLibrary.receive(data.graphSources);
  providerChoice={...data.provider,hold:data.providerHold};
  if(!providerDefault) providerDefault=providerChoice.configured?'codex':'local';
  library=data.graphs;savedPins=data.savedPins||[];RunInspector.receive(data,stamp);adapter=providerChoice.label||data.codex;
  updateComposer();
  if(data.warnings?.length) notify(data.warnings.join(' · '));
  return data;
}
const libraryModal=()=>{
  if(snapshot){if(acting||snapshot.parents?.length) return;exitRun();}
  return GraphLibrary.show();
};
async function save(){
  if(!finishInspectorEdit()) return;
  if(typeof EmptyCanvas!=='undefined'&&EmptyCanvas.guide('save')) return;
  if(locked||$('save').disabled) return;
  if(edition&&jsonDrafts.has(past)){
    jsonModal();
    throw Error('Saving this version closes its editor. Apply or discard the JSON draft first.');
  }
  // A response describes exactly the submitted bytes. The user may edit
  // the graph in place while the save is waiting for disk.
  const scope=epoch,value=JSON.stringify(graph),submitted=JSON.parse(value);
  saving=true;
  savingGraph={value,scope};
  let wait;
  try{
    renderChrome();
    wait=globalThis.StudioWait?.start($('workWait'),'Saving graph locally…');
    const prior=edition, parent=parents.at(-1);
    const history=past,originalName=pendingCopyNames.get(history);
    const {digest}=prior?await api('version-save',{graph:submitted,previous:prior}):
      originalName!==undefined?await api('copy-graph',{graph:submitted,name:submitted.name,version:submitted.version,originalName}):
      await api('save',{graph:submitted});
    pendingCopyNames.delete(history);
    if(epoch===scope){
      saved=value;
      if(prior){
        if(value!==JSON.stringify(graph)) throw Error('Saved the earlier revision. Your later edits remain unsaved.');
        CycleEditor.changedVersion(graph,digest,node(parent.selection,parent.graph).config.pin);
        window.studioSaveFailed=false;
        return;
      }
      CycleEditor.remember(submitted,digest);
      window.studioSaveFailed=false;
      if(!parents.length&&!snapshot) confirmedSnapshot(digest);
      notify(value!==JSON.stringify(graph)||inspectorDraft?'Saved the earlier graph. Your later edits are still unsaved.':
        jsonDrafts.has(past)?'Saved the graph. The separate JSON draft remains in this window.':'Saved locally · '+digest.slice(0,12));
    }
  }catch(error){
    if(epoch===scope) window.studioSaveFailed=true;
    throw error;
  }finally{wait?.stop();savingGraph=null;saving=false;renderChrome();}
}
// Only change the editable graph that produced this local diagnosis.
// Never rewrite an embedded Cycle, a saved run, or a connected output type.
function offerField(error,trial=null){
  const p=error.fieldProblem;
  if(!p||locked||snapshot||repair||!Array.isArray(p.path)) return false;
  const rev=revision,scope=epoch,step=node(p.path[0]||p.node),source=node(p.source);
  if(!step) return false;
  const nested=p.path.length>0;
  if(!nested&&(!source||step.kind!=='script'||step.config.op!=='field'||step.out!==p.output||
     !graph.edges.some(e=>e.from===source.id&&e.to===step.id&&e.port===p.port))) return false;
  const label=n=>'<strong>'+esc(n.label)+'</strong> <code>('+esc(n.id)+')</code>';
  const name=n=>'<code>'+esc(n)+'</code>';
  const canEdit=!nested&&!proposal&&!builderUpdate&&!CycleEditor.active();
  const keys=canEdit?Object.keys(p.fields).filter(k=>slug.test(k)&&p.fields[k]===step.out):[];
  const type=canEdit&&types.includes(p.expected)&&!graph.edges.some(e=>e.from===step.id);
  const title=nested?'Check the pinned Cycle':p.expected?'Check the output type':'Choose a field';
  const problem=nested?label(step)+' · '+esc(error.message):
    label(step)+' reads '+name(step.config.arg)+' from '+label(source)+'. '+
      (p.expected?'That field returns '+name(p.expected)+'. This step expects '+name(step.out)+'.':
        'The source has no field with that name.');
  const note=nested?'Open the Cycle and check the named step. Its pinned definition is unchanged.':
    !canEdit?'Finish the pending edit before changing this step.':
    p.expected&&!type?'Review connected steps before changing the output type.':
    !keys.length&&!type?'This source has no matching '+step.out+' fields. Check the connection and output type.':
    'You can undo this edit. It won’t start a run or save the graph.';
  const choices=keys.length>1?'<label>Matching fields · '+esc(step.out)+'<select id="fieldChoice">'+
    '<option value="">Choose a field…</option>'+keys.map(k=>'<option>'+esc(k)+'</option>').join('')+'</select></label>':'';
  const body='<section id="fieldIssuePanel">'+(trial?'<h3>'+title+'</h3>':'')+'<p>'+problem+'</p>'+
    '<p class="muted">'+esc(note)+'</p>'+choices+'<div class="row wrap">'+
    (keys.length?button('useField',keys.length>1?'Use field':'Use '+keys[0],type?'raised':'primary'):'')+
    (type?button('useFieldType','Use '+p.expected+' output','primary'):'')+
    (trial?'':button('inspectField','Inspect step')+button('keepField','Keep editing','plain'))+'</div></section>';
  if(trial){
    trial.host.innerHTML=body;
    trial.host.hidden=false;
    trial.host.focus();
    trial.host.scrollIntoView({block:'start'});
  }else modal(title,body);
  const panel=$('fieldIssuePanel'),choice=$('fieldChoice'),use=$('useField');
  const current=()=>panel===$('fieldIssuePanel')&&$('modal').open&&scope===epoch&&rev===revision&&
    !locked&&!snapshot&&!repair&&node(step.id)===step&&(!trial||trial.current());
  if(!trial){
    $('keepField').onclick=closeModal;
    $('inspectField').onclick=()=>{if(current()){closeModal();selectMatch(step.id);}};
  }
  function apply(key){
    if(!current()||!canEdit||proposal||builderUpdate||CycleEditor.active()) return;
    if(key===null?!type:!keys.includes(key)) return;
    edit(()=>{
      if(key===null) step.out=p.expected;
      else step.config.arg=key;
      selection=step.id;
      tab='inspect';
    });
    if(trial) return trial.changed();
    closeModal();
    selectMatch(step.id);
    notify('Updated one step. Validate again to check the graph.');
  }
  if(choice){
    use.disabled=true;
    choice.onchange=()=>{use.disabled=!keys.includes(choice.value);};
  }
  if(use) use.onclick=()=>apply(choice?choice.value:keys[0]);
  if(type) $('useFieldType').onclick=()=>apply(null);
  return true;
}
async function validate(){
  if(!finishInspectorEdit()) return;
  if(typeof EmptyCanvas!=='undefined'&&EmptyCanvas.guide('validate')) return;
  const rev=revision,scope=epoch;
  let result;
  const wait=globalThis.StudioWait?.start($('workWait'),'Validating graph…');
  try{result=await api('validate',{graph});}
  catch(error){
    if(scope===epoch&&rev===revision&&!$('modal').open){
      if(offerField(error)) return;
      modal('Check this graph','<pre class="bad">'+esc(error.message)+'</pre>'+CycleEditor.aliasSummary()+loopButton('validatedLoops'));
      if($('validatedLoops')) click('validatedLoops',reviewLoops);
    }
    return;
  }finally{wait?.stop();}
  const {effects,digest,plan}=result;
  if(scope!==epoch||rev!==revision||$('modal').open) return;
  const definition=graph,still=()=>scope===epoch&&rev===revision&&definition===graph&&!inspectorDraft;
  let setup=null,setupNotice='';
  if(globalThis.SetupReview){
    try{setup=await SetupReview.review(definition,digest);}
    catch(e){setupNotice='<p>Could not review setup. Check the tools, inputs and connections before starting.</p>';}
    if(!still()||$('modal').open)return;
    if(setup)SetupReview.install(definition,setup);
  }
  const canFix=!!setup&&SetupReview.canEdit();
  const scripts=plan.programs?.length?
    '<p class="scriptWarning">Scripts run as your Mac user. Review and approve each attempt in Studio. Validation does not execute code.</p>':'';
  const apis=plan.apis?.length?
    '<p>Studio asks before sending each live API request. Validation uses no network.</p>':'';
  const results=plan.resultRoutes||[];
  const unavailable=!setup?results.map(r=>'<p>'+esc(r.message+' '+r.fix)+'</p>').join(''):'';
  modal(results.some(r=>r.blocked)?'Check required results':plan.destinations?.length?'Structure valid · Check delivery':
    setup?.rows.length||setup?.versions.length||setupNotice?'Structure valid · Review setup':'Graph is valid',
    setupNotice+unavailable+(setup?SetupReview.overview(setup,canFix):'')+
    (plan.destinations?.length&&!setup?ScriptReview.notice(plan,graph):'')+
    CycleEditor.aliasSummary(plan.inputAliases,digest)+planSummary(plan)+scripts+apis+loopButton('validatedLoops')+
    '<h3>Run grants</h3><p>'+esc(effects.join(', ')||'None')+'</p><h3>SHA-256</h3><pre>'+esc(digest)+'</pre>');
  if(setup)SetupReview.bind(setup,still,canFix);
  if($('validatedLoops')) click('validatedLoops',reviewLoops);
}
// Compare execution consequences even when the model summary omits them.
function pinChanges(before,after){
  const changes=[];
  function visit(left,right,path){
    for(const n of left.nodes){
      if(!pinned(n)||changes.length>=256) continue;
      const next=right.nodes.find(m=>m.id===n.id);
      if(!pinned(next)||next.config.pin===n.config.pin) continue;
      const a=left.packages[n.config.pin],b=right.packages[next.config.pin];
      if(!a||!b) continue;
      const trail=[...path,n.id];
      changes.push(`<details><summary>${esc(trail.join(' → '))} · ${esc(a.name+' '+a.version)} → ${esc((a.name===b.name?'':b.name+' ')+b.version)}</summary>
        ${diff({...a,packages:{}},{...b,packages:{}})}</details>`);
      visit(a,b,trail);
    }
  }
  visit(before,after,[]);
  return changes.length?'<h3>Changed pins</h3>'+changes.join(''):'';
}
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
        if(n.kind==='dynamic'){
          if(c.generator==='agent') calls++;
          stops.set(key,{mode:'Generated plan approval',config:c,out:n.out});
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
  return pinChanges(before,after)+`<div class="plan proposalPlan"><strong>Model turns per pass · ${a.calls} → ${b.calls}</strong>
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
     '<p>No local proposals yet. Use Codex with Smith to create one.</p>'));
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
      checkTaskReply(data,data.source,data.taskOnly);
      const unchanged=()=>data.taskOnly?ProposalEdits.equal(data.source,graph):same(data.source,graph);
      const label=unchanged()?(data.question?'Continue question':'Preview revision'):'Open original & preview';
      modal('Review proposal',`<p class="caps">Request</p><div class="document">${esc(data.intent)}</div>
        <p class="caps">Proposal</p><div class="document">${esc(data.summary)}</div>
        ${data.taskOnly?`<p>Agent instructions only · ${esc(data.taskOnly)}</p>`:''}
        ${data.question?`<p>${esc(data.question)}</p>`:''}
        ${data.sameInstructions?'':'<p class="bad">Smith instructions have changed since this proposal was made.</p>'}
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
        const changed=!unchanged();
        if((changed&&dirty()||proposal||messages.length||builderUpdate||$('intent').value)&&
           !confirm(changed?'Close the current draft and conversation to open the original graph and its saved reply?':
             'Replace the current conversation, proposal and request with this saved reply? The graph stays open.')) return;
        closeModal();
        if(changed) loadGraph(data.source,false,false);
        builderEpoch++;
        messages=[['You',data.intent],['Studio',data.summary]];
        if(data.question) messages.push(['Question',data.question,data.intent,null,data.attachment,revision,'codex',data.taskOnly]);
        builderUpdate=data.question&&data.update?copy(data.update):null;
        proposal=data.question||same(graph,data.graph)&&!data.resourceSuggestions?.length?null:data.graph;
        if(proposal)globalThis.BuilderResources?.remember(data);
        $('intent').value='';textRevision++;
        $('mode').value='codex';updateComposer();
        $('intent').placeholder='Describe a workflow or change…';
        globalThis.BuilderDock?.open();
        $('thread').hidden=false;showBuilderReply(data.taskOnly);
      });
    });
  });
}
function updateComposer(recheck=true){
  globalThis.BuilderDock?.sync();
  composerMode=$('mode').value;
  const use=composerMode==='codex',btn=$('send');
  if(!use&&(builderUpdate||pendingQuestion()||pendingTask())) endContinuation();
  if(recheck) queueDraftCheck();
  const onHold=['prior_attempt','trial_stopped','trial_storage'].includes(providerChoice.hold);
  const held=use&&onHold;
  $('providerLine').hidden=!use&&!onHold;
  btn.hidden=held;
  $('reviewSend').hidden=!use||held;
  $('reviewSend').title='Edit one Agent, choose a Cycle or review sharing';
  $('reviewSend').setAttribute('aria-label',$('reviewSend').title);
  $('providerSettings').textContent=onHold?'Review hold':'Settings';
  $('intent').placeholder=use?'Describe a workflow or change…':'Try “Add a human gate”';
  btn.title=use?'Send one turn to Codex':'Propose a local revision';
  btn.setAttribute('aria-label',btn.title);
  $('sendScope').textContent=onHold?'Codex on hold · '+(providerChoice.credits?'Credits allowed':(providerChoice.reserve||0)+'% reserve · Credits off'):
    !use?'':
    providerChoice.reason?explain(providerChoice.reason):
    providerChoice.manualOnly?'New work only · Credits off':
    providerChoice.credits?'Credits allowed after included usage':
    providerChoice.reserve?providerChoice.reserve+'% reserve · Credits off':'Included usage only';
  globalThis.BuilderComposer?.sync(use,onHold,providerChoice);
  globalThis.BuilderFixes?.sync(use,onHold,providerChoice);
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
      <p>When drafting a Cycle, Smith sends your request, labels, wires and Cycle interfaces. Use the sliders beside Send to inspect the prompt or include settings. Runs send only the inputs and instructions for each model step.</p>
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
      'This choice applies to Smith and new runs. Earlier runs keep their original permissions.':
      'Studio checks before each turn. A turn already in progress or shared usage can still cross the limit and use credits.';
    const held=review?.status==='pending';
    const stale=held&&p.remembered&&review.revision!==undefined&&review.revision!==p.revision;
    const local=held&&!stale&&review.canSetReserve===true&&p.remembered&&!p.credits;
    const locked=!review||review.status!=='clear';
    const manual=review?.manualPhase==='enabled';
    if(manual){
      form.disabled=true;
      if(saveButton) saveButton.hidden=true;
      if($('forgetChoice')) $('forgetChoice').hidden=true;
    }
    credit.disabled=locked;
    if($('forgetChoice')) $('forgetChoice').disabled=locked;
    if($('testCodex')) $('testCodex').disabled=locked&&!manual;
    if(manual) $('usageNote').textContent='Only your reviewed account is available. Credit use and scheduled model requests stay off.';
    else if(stale) $('usageNote').textContent='These settings changed in another window. Reopen Studio to load them.';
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
    p.manualOnly=review?.manualPhase==='enabled';
    p.hold=p.manualOnly?'':review?.status==='pending'?'prior_attempt':review?.status==='stopped'?'trial_stopped':review?.reason;
    if(typeof updateComposer==='function') updateComposer(false);
    update();
  }
  const reviewed=fresh=>{
    review=fresh?.manualPhase==='enabled'?fresh:{status:'clear'};
    syncHold();
    if(fresh?.manualPhase==='enabled'&&typeof run!=='undefined'&&run&&typeof refreshRun==='function') refreshRun();
  };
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
      const wait=globalThis.StudioWait?.start(status);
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
          if(data.available && typeof run!=='undefined' && run?.providerHold && !acting){
            const id=run.id;
            await refreshRun();
            if(status.isConnected && run?.id===id) status.textContent+=run.providerHold?
              ' This run has a separate restriction. Open its failed step to check it.':
              ' This run is available. Open the failed step to continue.';
          }
        }
      }catch(error){status.textContent=error.message;}
      finally{
        wait?.stop();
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
// Preserve the exact draft for the comparison and avoid storing instructions in chat messages.
const taskChanges=new WeakMap();
function checkTaskReply(data,source,requested){
  const mismatch=()=>{throw Error('The reply does not match this selection. Nothing was applied.');};
  if(data.taskOnly!==requested) mismatch();
  if(!requested) return;
  const expected=copy(source);
  const before=expected.nodes.find(n=>n.id===requested&&n.kind==='agent');
  const after=data.graph?.nodes?.find(n=>n.id===requested&&n.kind==='agent');
  if(!before||!after||typeof after.config?.prompt!=='string') mismatch();
  const old=before.config.prompt,next=after.config.prompt;
  if(!data.question){
    if(!next.trim()||old.trim()===next.trim()) mismatch();
    before.config.prompt=next;
  }
  if(!ProposalEdits.equal(expected,data.graph)) mismatch();
  // Keep local property order for dirty-state checks and undo.
  data.graph=expected;
  if(!data.question)taskChanges.set(expected,{source,label:before.label,old,next});
}
function taskCompare(task){
  if(!task)return '';
  const earlier=ProposalEdits.equal(task.source,graph)?'':
    '<p>This proposal includes earlier changes. Review them under Exact changes.</p>';
  return '<section id="taskCompare">'+earlier+
    '<details open><summary>Instructions · '+esc(task.label)+'</summary>'+
    '<small>Before</small><pre tabindex="0">'+esc(task.old)+'</pre>'+
    '<small>Proposed</small><pre tabindex="0">'+esc(task.next)+'</pre></details>'+
    '<small>Review checks below, then apply or discard this proposal.</small></section>';
}
function showBuilderReply(task){
  thread();
  const log=$('thread'),review=task&&$('taskCompare');
  if(review)log.scrollTop+=review.getBoundingClientRect().top-log.getBoundingClientRect().top-12;
  else log.scrollTop=log.scrollHeight;
}
// A follow-up never silently becomes a whole-workflow request.
function pendingTask(){
  const last=messages.at(-1);
  return last?.[0]==='Question'?last[7]:last?.[3]?.taskOnly;
}
function staleTask(){
  const last=messages.at(-1);
  const origin=last?.[0]==='Question'?last[5]:last?.[3]?.revision;
  return pendingTask()&&origin!==revision;
}
function endContinuation(){
  builderUpdate=null;
  messages.push(['Studio',pendingTask()?'The next request is separate. Select an Agent again to edit only its instructions.':
    'The next request will omit the previous question and Cycle update.']);
}
function builderInterruption(error){
  if(error.code==='cancelled')
    return error.attempted===false?'Smith stopped before sending. No turn was sent.':
      'Smith stopped. This request may have used your allowance. Review usage and any hold before sending again. Studio did not retry.';
  if(error.code==='timeout'&&error.attempted===false)
    return 'Smith timed out before sending. No turn was sent. Check Codex access in Settings.';
  if(error.code==='timeout'||error.code==='builder_unconfirmed')
    return (error.code==='timeout'?'Smith timed out. ':'Studio lost the Smith reply. ')+
      'The turn may have started. Check Codex usage and any hold in Settings before sending again. Studio did not retry.';
  return '';
}
function thread(){
  if(typeof Recovery!=='undefined') Recovery.refresh();
  if(typeof EmptyCanvas!=='undefined') EmptyCanvas.render();
  const last=messages.at(-1),issue=last?.[3],question=pendingQuestion();
  const failed=last?.[0]==='Error'||last?.[0]==='Needs a fix'||issue?.stopped;
  const selected=proposal,scope=epoch,rev=revision,generation=builderEpoch;
  const task=selected&&taskChanges.get(selected);
  const busy=$('send').disabled;
  const canCopy=!parents.length&&!snapshot&&!locked&&!repair;
  const followup=!busy&&$('mode').value==='codex'&&(question||builderUpdate||pendingTask());
  const heading=issue?.stopped?'Earlier proposal · Your latest request stopped.':failed?'Earlier proposal · Your latest request failed.':question?
    'Earlier proposal · The latest reply asks a question.':'Review the proposed changes.';
  $('thread').innerHTML='<div class="row"><h3>Revisions</h3><span class="grow"></span>'+
    (parents.length||snapshot?'':button('pastProposals','Local proposals','quiet'))+button('collapse','Hide','')+'</div>'+
    (messages.length?messages.map(([who,msg])=>'<div class="caps">'+esc(who)+'</div><p class="messageBody '+(who==='Error'?'error':'')+'">'+esc(msg)+'</p>').join(''):'<p>Describe a change. Review the proposal before applying it.</p>')+
    (failed&&!busy?(issue?.interrupted?
      '<p>Nothing was applied. '+(issue.restored?'Your request is back in Smith. Use Drafts to keep it before closing Studio.':
        'Your new text is unchanged. Open Drafts for the previous request while this window is open.')+'</p>'+
      '<div class="row wrap">'+
      (issue.stopped&&issue.restored&&$('mode').value==='codex'?
        button('reviewStopped',$('send').hidden?'Review hold':'Review request…','raised'):'')+
      (canCopy&&typeof Recovery!=='undefined'&&!edition?button('interruptedDrafts','Drafts…','raised'):'')+
      (canCopy&&!issue.stopped?button('showStressTest','Preview the local stress test','raised')+
        '<small>No model call</small>':'')+'</div>':
      '<p>Nothing was applied. Edit your request or keep working on the graph.</p>'):'')+
    (issue?.category&&!busy&&issue.revision===revision&&issue.typed===textRevision?
      '<div class="row wrap">'+(issue.connection?button('chooseWire','Choose source…','primary')+'<small>No model call</small>':'')+
      (issue.connection&&issue.repeated?button('editWireRequest','Edit request','raised'):
        button('repairProposal',issue.connection?'Ask Smith again':'Try another repair',issue.connection?'raised':'primary')+
        (issue.category==='settings'||issue.previewFailed?button('reviewRepair','Review sharing…','raised'):'')+
        '<small>One turn · '+(globalThis.BuilderFixes?.summary()||'local fixes only')+'</small>')+'</div>':'')+
    (followup?'<div class="row wrap"><small>'+(question?'Your next reply includes the previous request and question. ':'')+
      (staleTask()?'The workflow changed. Start a separate request to choose an Agent again.':
        pendingTask()?'Agent instructions only · '+esc(pendingTask()):'')+
      (builderUpdate?'Cycle update · '+esc(builderUpdate.id)+' · '+esc(builderUpdate.pin.slice(0,12)):'')+'</small>'+
      button('dismissQuestion','Start a separate request','quiet')+'</div>':'')+
    '<div id="earlierReply"></div>'+
    (selected?'<p><strong>'+heading+'</strong></p>'+taskCompare(task)+'<details><summary id="reviewEdits">Exact changes</summary>'+diff(graph,selected)+'</details>'+
      effectChanges(graph,selected)+'<div id="evBuilder"></div><div id="resBuilder"></div><div id="decisionChanges"></div><div id="proposalRoute" role="status"></div><div class="row wrap">'+button('apply','Apply to draft','primary')+
      (canCopy?button('copyProposal','Save as new Cycle…'):'')+button('discard','Discard proposal')+'</div>':'');
  if(selected&&globalThis.SourcePlan)SourcePlan.checkBuilder($('evBuilder'),selected);
  const anchor=$('collapse');
  const active=()=>anchor===$('collapse')&&scope===epoch&&rev===revision&&generation===builderEpoch&&
    selected===proposal&&last===messages.at(-1)&&!locked&&!snapshot&&!saving&&!preparingBuilder&&!$('send').disabled;
  click('collapse',()=>$('thread').hidden=true);
  if($('pastProposals')) click('pastProposals',proposalLibrary);
  if($('interruptedDrafts')) click('interruptedDrafts',()=>{if(active()) Recovery.show();});
  if($('reviewStopped')) click('reviewStopped',e=>{
    if(!active()||$('mode').value!=='codex') return;
    if($('send').hidden) return providerSettings();
    return build(e,true);
  });
  if($('showStressTest')) click('showStressTest',()=>{
    if(active()&&!parents.length&&!repair) return GraphLibrary.show('','Stress test');
  });
  if($('dismissQuestion')) click('dismissQuestion',()=>{
    if(!active()) return;
    endContinuation();queueDraftCheck();thread();
  });
  if($('reviewRepair')) click('reviewRepair',e=>{
    if(active()&&issue.typed===textRevision&&issue.text===$('intent').value&&$('mode').value==='codex')
      return build(e,true,issue);
  });
  if($('editWireRequest')) click('editWireRequest',()=>{if(active()) $('intent').focus();});
  if($('chooseWire')) click('chooseWire',()=>{
    const current=()=>active()&&issue.revision===revision&&issue.typed===textRevision&&
      $('intent').value===issue.text&&$('mode').value==='codex'&&same(issue.settings.graph,proposal||graph);
    BuilderFixes.chooseSource(issue,current,data=>{
      proposal=data.graph;
      globalThis.BuilderSteering?.supersede();
      globalThis.BuilderResources?.remember(data);
      messages.push(['Studio',data.summary]);
      if(data.receipt) messages.push(['Local proposal',data.receipt.slice(0,12)]);
      $('intent').value='';$('intent').style.height='';
      queueDraftCheck();thread();
      $('reviewEdits')?.focus();
    });
  });
  if($('repairProposal')) click('repairProposal',e=>{
    if(!active()) return;
    if(issue.revision!==revision||issue.typed!==textRevision||$('mode').value!=='codex'||
       $('intent').value!==issue.text||!same(issue.update,builderUpdate))
      throw Error('The draft changed. Review your current request before sending.');
    return build(e,false,issue);
  });
  globalThis.BuilderSteering?.review($('earlierReply'),active);
  if(!selected) return;
  if(globalThis.BuilderResources)BuilderResources.mount($('resBuilder'),graph,selected,active,(replacement,summary)=>{
    if(!active())return;
    proposal=replacement;
    messages.push(['Studio',summary]);
    queueDraftCheck();thread();
    $('resBuilder')?.scrollIntoView({block:'nearest'});
  });
  $('apply').disabled=$('discard').disabled=busy;
  if($('copyProposal'))$('copyProposal').disabled=busy;
  const reviewed=globalThis.BuilderSteering?.confirmChanges($('decisionChanges'),selected,active)||(()=>true);
  if($('copyProposal')){
    click('copyProposal',()=>{
      if(active()&&reviewed()&&!parents.length&&!repair) GraphLibrary.duplicate(selected,false,true);
    });
  }
  click('discard',()=>{
    if(!active()) return;
    proposal=null;builderUpdate=null;
    messages.push(['Studio','Proposal discarded. Your graph is unchanged.']);
    queueDraftCheck();thread();
  });
  click('apply',()=>{
    if(!active()||!reviewed()) return;
    const keepView=globalThis.BuilderSteering?.combined(selected)||task&&ProposalEdits.equal(task.source,graph);
    messages.push(['Studio','Applied to the draft. Save the graph to keep these changes.']);
    edit(()=>{
      graph=selected;
      if(!keepView||typeof selection!=='string'||!node(selection))selection=null;
      proposal=null;builderUpdate=null;
    });
    if(!keepView)fit();
    $('thread').hidden=true;
  });
}
// Rank locally. A name match opens review, never adds anything to the request.
function builderChoices(request){
  const targets=[], snapshots=[], seen=new Set();
  const text=request.intent.toLowerCase();
  const words=new Set(text.match(/[\p{L}\p{N}]+/gu));
  function score(value){
    const name=value.toLowerCase();
    if(name.length>=3&&text.includes(name)) return 10;
    return (name.match(/[\p{L}\p{N}]{4,}/gu)||[]).filter(w=>words.has(w)).length;
  }
  function visit(g,path){
    for(const n of g.nodes){
      if(!pinned(n)) continue;
      if(targets.length>=256||path.length>=7) return;
      const child=g.packages[n.config.pin];
      if(!child) continue;
      const next=[...path,n.id];
      const match=score(child.name)+score(n.label)+score(n.id);
      targets.push({path:next,match,label:next.join(' → ')+' · '+child.name+' '+child.version});
      visit(child,next);
    }
  }
  if(!request.update){
    visit(request.graph,[]);
    library.forEach((g,i)=>{
      const pin=savedPins[i];
      if(!pin||seen.has(pin)||g.name===request.graph.name||
          g.nodes?.some(n=>n.config?.startOnRun===true)) return;
      seen.add(pin);
      snapshots.push({pin,match:score(g.name),label:g.name+' '+g.version+' · '+pin.slice(0,12)});
    });
  }
  const rank=(a,b)=>b.match-a.match;
  const tasks=request.update||request.repair?[]:request.graph.nodes.filter(n=>n.kind==='agent')
    .map(n=>({id:n.id,label:n.label+' · '+n.id,match:score(n.label)+score(n.id),prompt:n.config.prompt})).sort(rank);
  return {targets:targets.sort(rank),snapshots:snapshots.sort(rank),tasks};
}
function builderSelection(request,{targets,snapshots}){
  const options=items=>items.map((item,i)=>'<option value="'+i+'">'+
    (item.match?'Match · ':'')+esc(item.label)+'</option>').join('');
  return (targets.length?`<label>Where should Smith edit?
    <select id="editPath" required><option value="">Choose the root or a nested Cycle…</option>
    <option value="root">Root only · ${esc(request.graph.name)}</option>${options(targets)}</select></label>
    <small>${targets[0].match?'Possible match · '+esc(targets[0].label):'A nested edit forks one path. Other instances keep their pins.'}</small>`:'')+
    (snapshots.length?`<label>Reuse a saved Cycle
    <select id="reusePin"><option value="">None</option>${options(snapshots)}</select></label>
    <small>${snapshots[0].match?'Possible match · '+esc(snapshots[0].label):'Choose one snapshot to pin in this proposal.'}</small>`:'')+
    '<p id="editScope" role="status"></p>';
}
// Count Unicode code points like Python. Include any linked question or repair.
function longRequestCount(text){
  if(text.length<=6000) return 0;
  let count=0;
  for(const character of text) count++;
  return count>6000?count:0;
}
function reviewLocalRequest(request,send,count){
  modal('Keep the full request?',`<p>${count.toLocaleString()} characters · Local Smith reads simple commands.
    A longer request can be harder to match. No model will be contacted.</p>
    <pre id="reviewedIntent" tabindex="0"></pre>
    <div class="row wrap" id="builderActions"><button id="dontSend">Keep editing</button>
    <span class="grow"></span><button id="continueLocal" class="primary">Try the full request</button></div>`);
  $('reviewedIntent').textContent=request.intent;
  click('dontSend',closeModal);
  const proceed=$('continueLocal');
  click('continueLocal',async()=>{
    if(proceed.disabled||proceed!==$('continueLocal')||!$('modal').open) return;
    proceed.disabled=true;
    closeModal();
    await send({...request,longRequest:true});
  });
}
function reviewBuilderRequest(request,send,choices,prior=null){
  const count=longRequestCount(request.intent);
  const {targets,snapshots,tasks=[]}=choices;
  modal('Review your Codex request',`<p id="workflowTerms">${globalThis.BuilderFixes?.summary()||'Local fixes only'}. Studio validates the proposal and can send the same request again with the checks that failed. Nothing is applied automatically.</p><h3>Your request</h3><pre id="reviewedIntent" tabindex="0"></pre>
    ${count?`<p>${count.toLocaleString()} request characters · Longer turns may take more time and use more allowance.
      Each turn includes the full request.</p>
      <label><input type="checkbox" id="acceptLongRequest">Use the full request for each approved turn</label>`:''}
    ${tasks.length?`<label>What can Smith change?
      <select id="editTask"><option value="">Workflow</option>
        <optgroup label="Agent instructions only">${tasks.map(t=>`<option value="${esc(t.id)}">${esc(t.label)}</option>`).join('')}</optgroup>
      </select></label>
      <section id="taskBrief" hidden>
        <strong>Instructions only · One turn · No automatic retry</strong>
        <p>Codex gets your request and this Agent’s label, instructions, ports, output fields and access summary. Other steps and skill files stay here.</p>
        <details><summary>Current instructions to send</summary><pre id="taskText" tabindex="0"></pre></details>
        <small>Studio checks the workflow locally. You decide whether to apply the edit.</small>
      </section>`:''}
    <div id="workflowContext">
    ${builderSelection(request,choices)}
    <label><input type="checkbox" id="shareConfig">Include editable node settings</label>
    <small>Share prompts, rules and forms up to 1,024 bytes each.</small>
    <label id="largeChoice" hidden><input type="checkbox" id="shareLarge">Also include larger settings in full</label>
    </div>
    <label><input type="checkbox" id="keepReply">Keep a private proposal receipt</label>
    <small>Saves the request, full graph, any selected Cycle and reply as plain text on this Mac.</small>
    <p id="builderAccessContext" hidden></p><p role="status" id="outboundInfo"></p>
    <details><summary>Exact prompt and output schema</summary>
      <pre tabindex="0" id="outbound"></pre><pre tabindex="0" id="outSchema"></pre>
    </details>
    <p class="runtime">${esc(adapter)}. A preview never runs the graph.</p>
    <div class="row wrap" id="builderActions"><button id="dontSend">Cancel</button><span class="grow"></span>
      <button id="confirmSend" class="primary" disabled>Send request</button></div>`);
  const confirm=$('confirmSend'),share=$('shareConfig'),keep=$('keepReply'),info=$('outboundInfo');
  $('reviewedIntent').textContent=request.intent;
  const accept=count?$('acceptLongRequest'):null;
  const path=$('editPath'),reuse=$('reusePin'),large=$('shareLarge');
  const task=tasks.length?$('editTask'):null;
  const fixed=request.taskOnly;
  if(fixed){
    if(staleTask()||!task||!tasks.some(t=>t.id===fixed)){
      confirm.disabled=true;
      info.textContent='The workflow changed. Cancel, unlink this request and select the Agent again.';
      click('dontSend',closeModal);
      return;
    }
    task.value=fixed;
    task.disabled=true;
  }
  if(prior){
    share.checked=!!prior.share;
    large.checked=!!prior.shareLarge;
    keep.checked=!!prior.keep;
    if(path) path.value=prior.path?String(targets.findIndex(t=>same(t.path,prior.path))):'root';
    if(reuse&&prior.reuse){
      const index=snapshots.findIndex(t=>t.pin===prior.reuse);
      if(index<0){
        info.textContent='That saved Cycle is no longer available. Review your request again.';
        click('dontSend',closeModal);
        return;
      }
      reuse.value=String(index);
    }
  }
  const selected=(field,items)=>field&&/^\d+$/.test(field.value)?items[field.value]:null;
  let seq=0,checked=null;
  if(accept) accept.onchange=()=>{confirm.disabled=!checked||!accept.checked;};
  async function preview(){
    const current=++seq;
    checked=null;
    confirm.disabled=true;
    if(accept) accept.checked=false;
    info.textContent='Preparing a local preview…';
    $('outbound').textContent=$('outSchema').textContent='';
    const one=tasks.find(t=>t.id===task?.value);
    if(task){
      $('workflowContext').hidden=$('workflowTerms').hidden=!!one;
      $('taskBrief').hidden=!one;
      $('taskText').textContent=one?.prompt||'';
      $('builderAccessContext').hidden=true;
      if(one){
        share.checked=false;
        if(path) path.value='';
        if(reuse) reuse.value='';
      }
    }
    $('largeChoice').hidden=!share.checked;
    if(!share.checked) large.checked=false;
    const options={...request,share:share.checked,keep:keep.checked,shareLarge:large.checked};
    if(one) options.taskOnly=one.id;
    const target=selected(path,targets),snapshot=selected(reuse,snapshots);
    if(target) options.path=target.path;
    if(snapshot) options.reuse=snapshot.pin;
    if(!one&&path&&!path.value){
      $('editScope').textContent='Select where to edit before sending. Each request covers one path.';
      info.textContent='';
      return;
    }
    if(!one) $('editScope').textContent=(target?'Fork '+target.label+'. Only this path changes. ':'Edit the root only. ')+
      'Codex receives your request, '+(target?'path, ':'')+'layout, labels, wires and package summaries.'+
      (snapshot?' For '+snapshot.label+', share only the name, version, pin, ports and permissions.':'');
    const wait=globalThis.StudioWait?.start(info);
    try{
      const data=await api('build-preview',options);
      if(current!==seq||confirm!==$('confirmSend')||!$('modal').open) return;
      if(data.taskOnly!==options.taskOnly) throw Error('This preview does not match your selection. Reopen Smith.');
      const extended=globalThis.BuilderFixes?.large(data);
      confirm.textContent=one?'Send Agent request':extended?'Send full request':'Send request';
      info.textContent=(extended?'This request or a repair can exceed 64 KiB. Each turn can use more time and allowance. ':'')+
        data.bytes.toLocaleString()+' prompt bytes · '+data.packages+
        (data.packages===1?' package':' packages')+' · '+data.retained.length+
        (data.retained.length===1?' setting kept local':' settings kept local');
      if(one) info.textContent=data.bytes.toLocaleString()+' prompt bytes · One Agent'+
        (extended?' · A long request may use more allowance.':'');
      $('builderAccessContext').hidden=!data.capabilityContext;
      $('builderAccessContext').textContent='Includes Agent access modes, built-in file tools, counts of skills, instructions and connected tools, document input options and review counts. Studio adds no catalog entries, private guidance, run data or approvals. Verify availability in Run.';
      $('outbound').textContent=data.prompt;
      $('outSchema').textContent=json(data.schema);
      checked={...options,ticket:data.ticket,material:data.material,confirmed:true};
      confirm.disabled=!!accept&&!accept.checked;
    }catch(error){
      if(current===seq) info.textContent=error.message;
    }finally{wait?.stop();}
  }
  if(task) task.onchange=preview;
  share.onchange=keep.onchange=large.onchange=preview;
  if(path) path.onchange=()=>{share.checked=false;preview();};
  if(reuse) reuse.onchange=preview;
  click('dontSend',closeModal);
  click('confirmSend',async()=>{
    if(!checked||confirm.disabled||(accept&&!accept.checked)||(!checked.taskOnly&&path&&!path.value)||
       checked.taskOnly!==(task?.value||undefined)||(fixed&&fixed!==checked.taskOnly)||
       checked.share!==share.checked||checked.keep!==keep.checked||
       checked.shareLarge!==large.checked||
       checked.path!==selected(path,targets)?.path||checked.reuse!==selected(reuse,snapshots)?.pin) return;
    confirm.disabled=true;
    closeModal();
    await send(accept?{...checked,longRequest:true}:checked);
  });
  preview();
}
// Keep the pin, thread, version and all other messages out of the request.
let commentDraft=null;
globalThis.draftCommentChange=async({mode,thread,version,pin,anchor,label,text,current})=>{
  const input=$('intent');
  if(!current()||locked||snapshot) throw Error('The graph changed. Reopen the comment.');
  if(input.value||proposal||pendingQuestion()||pendingTask()||builderUpdate||preparingBuilder||$('send').disabled)
    throw Error('Finish or save your current Smith draft first. Your comment is still here.');
  if($('mode').value!=='codex')
    throw Error('To send a comment, choose Codex in Smith options. Your note stays local until you send it.');
  const action=mode==='question'
    ?'Answer my question in the summary. Return the current graph unchanged. Do not propose edits.'
    :'Propose a change for this selection. Preserve unrelated steps, approvals and permissions.';
  const target=anchor.kind==='node'?'Node '+anchor.id:'Wire '+anchor.from+
    (anchor.outlet?'.'+anchor.outlet:'')+' → '+anchor.to+' ('+anchor.port+', '+anchor.when+')';
  const request=action+'\n'+target+'\n'+text;
  BuilderDock.open();
  input.value=request;
  input.dispatchEvent(new Event('input',{bubbles:true}));
  commentDraft={mode,thread,version,pin,request,epoch,revision,builderEpoch,typed:textRevision};
  input.focus();
  input.setSelectionRange(input.value.length,input.value.length);
  notify('Review the selected comment in Smith. Nothing has been sent.');
  return true;
};
function activeComment(intent,retry){
  const d=commentDraft;
  if(!d||retry||d.typed!==textRevision||d.request!==intent) return null;
  if(d.epoch!==epoch||d.revision!==revision||d.builderEpoch!==builderEpoch||proposal)
    throw Error('The Cycle or Smith context changed. Clear this draft and reopen the comment.');
  return d;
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
  if(mode==='codex'&&pendingTask()) payload.taskOnly=pendingTask();
  if(mode==='codex'&&globalThis.BuilderFixes) payload.fullPrompt=true;
  if(retry) payload.repair=retry.settings?.repair||retry.category;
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
  globalThis.BuilderSteering?.editing();
  if(!e.target.value.trim()&&(builderUpdate||pendingQuestion()||pendingTask())){
    endContinuation();thread();
  }else if($('repairProposal')) thread();
  queueDraftCheck();
  e.target.style.height='auto';
  e.target.style.height=e.target.scrollHeight+'px';
}
function queueDraftCheck(){
  const serial=resetDraftCheck();
  if(locked||$('send').disabled||!$('intent').value.trim()) return;
  if($('mode').value!=='codex'){
    const count=longRequestCount($('intent').value);
    if(count){
      $('draftLine').hidden=false;
      $('draftLine').classList.toggle('issue',false);
      $('locateIssue').hidden=true;
      $('draftInfo').textContent=count.toLocaleString()+' characters · Review before trying the full local command.';
    }
    return;
  }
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
  const linked=payload.taskOnly?'Review instructions only · '+payload.taskOnly:payload.update?'Updating '+payload.update.id+' · '+payload.update.pin.slice(0,12):
    pendingQuestion()?'Replying to the previous question':'';
  const count=longRequestCount(payload.intent);
  const notice=problem?'':globalThis.BuilderFixes?.large(result)?
    'Review the full request before sending. This request or a fix can exceed 64 KiB.':
    count?count.toLocaleString()+' characters · Review this longer request before sending.':'';
  line.hidden=!problem&&!files&&!linked&&!notice;
  line.classList.toggle('issue',!!problem);
  if(problem) editor.setAttribute('aria-invalid','true');
  globalThis.BuilderDock?.sync();
  const detail=problem||(!files?'':files+(files===1?' ZIP file name':' ZIP file names')+
    ' checked locally. Studio will keep your exact list.');
  $('draftInfo').textContent=[linked,notice,detail].filter(Boolean).join(' · ');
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
  const automatic=mode==='codex'?globalThis.BuilderFixes?.budget()||0:0;
  const linked=typeof activeComment==='function'?activeComment(intent,retry):null;
  const payload=builderRequest(intent,mode,retry),request=payload.intent;
  const question=pendingQuestion();
  let wait;
  async function send(approved){
    if(locked||rev!==revision||scope!==epoch||generation!==builderEpoch||typed!==textRevision||
       intent!==$('intent').value||mode!==$('mode').value||!same(payload,builderRequest(intent,mode,retry))||$('send').disabled)
      throw Error('The draft changed. Review it again.');
    resetDraftCheck();
    builderUpdate=null;
    messages.push(['You',retry?'Fix the validation issue':intent]);
    $('intent').value='';$('intent').style.height='';
    $('send').disabled=true;
    const turn=globalThis.BuilderSteering?.begin(intent);
    let reviewTask=false;
    $('thread').hidden=false;
    thread();$('thread').scrollTop=$('thread').scrollHeight;
    const label=mode==='codex'?'Waiting for the Codex proposal…':'Preparing local proposal…';
    if(wait) wait.stage(label);
    else wait=globalThis.StudioWait?.start($('sendStatus'),label);
    try{
      const account=JSON.stringify(providerChoice);
      const current=()=>scope===epoch&&generation===builderEpoch&&rev===revision&&typed===textRevision&&
        !locked&&mode===$('mode').value&&account===JSON.stringify(providerChoice)&&!$('intent').value&&
        same(payload.graph,proposal||graph);
      const data=mode==='codex'&&globalThis.BuilderFixes?
        await BuilderFixes.submit(approved,approved.taskOnly?0:Math.min(automatic,BuilderFixes.budget()),current,api,wait,
          !approved.taskOnly&&!linked&&!parents.length&&!repair&&!edition&&!approved.update&&!approved.reuse&&!approved.path):await api('build',approved);
      checkTaskReply(data,payload.graph,approved.taskOnly);
      if(scope!==epoch||generation!==builderEpoch) return;
      if(rev!==revision){
        const captured=globalThis.BuilderSteering?.remember(turn,data,
          !linked&&!payload.update&&!approved.path&&!approved.reuse&&!parents.length&&!edition&&!repair);
        if(captured){
          globalThis.BuilderResources?.remember(data);
        }else{
          if(typed===textRevision&&!$('intent').value) $('intent').value=intent;
          messages.push(['Studio','The graph changed. Review your draft before sending again.']);
        }
        return;
      }
      if(data.fixTurns) messages.push(['Studio','Checked the proposal after '+data.fixTurns+
        ' automatic repair '+(data.fixTurns===1?'turn.':'turns.')]);
      if(linked){
        const questionOnly=linked.mode==='question';
        const answer=data.question||data.summary;
        if(answer) messages.push([data.question?'Smith asks':'Smith',answer]);
        if(data.receipt) messages.push(['Local proposal',data.receipt.slice(0,12)]);
        if(!questionOnly&&!data.question&&data.graph&&(!same(graph,data.graph)||data.resourceSuggestions?.length)){
          globalThis.BuilderSteering?.supersede();
          proposal=data.graph;globalThis.BuilderResources?.remember(data);
        }
        if(questionOnly&&data.graph&&!same(graph,data.graph))
          messages.push(['Studio','The reply included a change. It was discarded because you asked a question.']);
        if(commentDraft===linked) commentDraft=null;
        const attached=answer&&await globalThis.CanvasComments?.reply({...linked,text:answer});
        if(scope===epoch&&generation===builderEpoch&&!attached)
          messages.push(['Studio','The reply remains here. Check the original thread before copying it there.']);
        return;
      }
      if(!data.question){
        proposal=data.graph&&(!same(graph,data.graph)||data.resourceSuggestions?.length)?data.graph:null;
        if(proposal){
          globalThis.BuilderSteering?.supersede();
          globalThis.BuilderResources?.remember(data);
          reviewTask=!!data.taskOnly;
        }
      }
      if(data.summary) messages.push(['Studio',data.summary]);
      if(data.receipt) messages.push(['Local proposal',data.receipt.slice(0,12)]);
      if(data.question){
        messages.push(['Question',data.question,request,null,data.attachment,revision,mode,data.taskOnly]);
        if(typed===textRevision) builderUpdate=payload.update||null;
        else if(mode==='codex') endContinuation();
      }else if(!proposal) messages.push(['Studio','No changes to review. Try a more specific request.']);
    }catch(error){
      const sameEditor=scope===epoch&&generation===builderEpoch;
      const restore=sameEditor&&typed===textRevision&&!$('intent').value;
      const interruption=mode==='codex'&&builderInterruption(error);
      if(!restore&&interruption&&typeof Recovery!=='undefined')
        Recovery.preserve(payload.graph.name,intent);
      const hold=error.providerHold||error.code;
      if(mode==='codex'&&['prior_attempt','trial_stopped','trial_storage'].includes(hold)&&
         generation===builderEpoch){
        providerChoice.hold=hold;
        updateComposer(false);
      }
      if(sameEditor){
        if(restore) $('intent').value=intent;
        if(interruption) $('thread').hidden=false;
        const issue={interrupted:!!interruption,restored:restore,stopped:error.code==='cancelled'};
        if(restore&&rev===revision){
          builderUpdate=payload.update||null;
          Object.assign(issue,{revision:rev,typed,text:intent,request,taskOnly:approved.taskOnly,category:error.repair,update:builderUpdate,question,
            settings:error.settings,connection:error.connection,repeated:error.repeated,
            fixTurns:error.fixTurns||0,previewFailed:error.previewFailed});
        }
        const remaining=issue.category?'Smith could not validate this proposal'+
          (issue.fixTurns?' after '+issue.fixTurns+' automatic '+(issue.fixTurns===1?'fix':'fixes'):'')+'. ':'';
        const wire=issue.connection;
        const recovery=wire?wire.label+' needs a '+wire.type+' source for “'+wire.port+'”. There is no step named “'+wire.missing+
          '”. Choose a source to check this reply locally.'+(error.repeated?' Another repair would repeat the same request.':'')+
          (issue.previewFailed?' No further turn was sent. '+error.message:''):issue.previewFailed?'No further turn was sent. '+error.message:issue.category==='settings'?
          'Smith could not keep the private settings intact. You can retry with the same privacy choices or select the settings to share.':
          error.message;
        messages.push([issue.stopped?'Stopped':issue.category?'Needs a fix':'Error',interruption||remaining+recovery,null,issue]);
      }
    }finally{
      wait?.stop();
      $('send').disabled=false;
      globalThis.BuilderSteering?.finish(turn);
      if($('intent').value){
        $('intent').style.height='auto';
        $('intent').style.height=$('intent').scrollHeight+'px';
      }
      queueDraftCheck();
      showBuilderReply(reviewTask);
    }
  }
  const count=longRequestCount(request);
  if(mode!=='codex') return count?reviewLocalRequest(payload,send,count):send(payload);
  async function prepare(action,reviewed=payload){
    if(preparingBuilder) return;
    preparingBuilder=true;
    wait=globalThis.StudioWait?.start($('sendStatus'),'Checking your draft locally…');
    try{
      // Check the exact current request before even looking up an account.
      // A delayed typing check never grants permission to send.
      if(!await checkDraft(reviewed,resetDraftCheck())) return;
      if(providerChoice.reason) throw Error(explain(providerChoice.reason));
      if(providerChoice.canSelect){
        wait?.stage('Checking included allowance…');
        await chooseProvider('codex');
      }
      if(locked||rev!==revision||scope!==epoch||generation!==builderEpoch||typed!==textRevision||
         intent!==$('intent').value||!same(payload.graph,proposal||graph))
        throw Error('The draft changed. Send the current version when ready.');
      wait?.stage('Preparing the Codex request locally…');
      await action();
    }catch(error){
      if(scope===epoch&&generation===builderEpoch){
        // A failed preview did not consume the clarification or its file list.
        const keep=rev===revision&&typed===textRevision&&question===pendingQuestion();
        messages.push(['Error',error.message,null,keep?{question,revision:rev,taskOnly:reviewed.taskOnly}:null]);
        $('thread').hidden=false;thread();$('thread').scrollTop=$('thread').scrollHeight;
      }
    }finally{wait?.stop();preparingBuilder=false;updateComposer(false);}
  }
  const choices=builderChoices(payload);
  if(linked||question?.[4]) choices.tasks=[];
  const prior=retry?.settings&&same(payload.graph,retry.settings.graph)&&payload.intent===retry.settings.intent?
    retry.settings:null;
  const reviewFirst=()=>reviewBuilderRequest(payload,async approved=>{
    if(providerChoice.canSelect){
      // Binding the account invalidates preview tickets. Recreate and compare
      // the material before using the user's exact approval.
      await prepare(async()=>{
        const fresh=await api('build-preview',approved);
        if(fresh.material!==approved.material) throw Error('Request changed. Review the current prompt.');
        await send({...approved,ticket:fresh.ticket});
      },approved);
    }else await send(approved);
  },choices,prior);
  const mentionsTask=choices.tasks[0]?.match&&/\b(prompt|instructions?)\b/i.test(request);
  if(count||linked||review||payload.taskOnly||mentionsTask||globalThis.BuilderSteering?.needsReview()||prior?.share||prior?.keep||prior?.path||prior?.reuse||
     choices.targets.length||choices.snapshots[0]?.match||
     (choices.snapshots.length&&/\b(reuse|library|saved|existing)\b/i.test(request)))
    return reviewFirst();
  await prepare(async()=>{
    const options={...payload,share:false,keep:false};
    const preview=await api('build-preview',options);
    if(globalThis.BuilderFixes?.large(preview,automatic)) return reviewFirst();
    if($('modal').open) throw Error('Close the dialog before sending.');
    await send({...options,confirmed:true,ticket:preview.ticket,material:preview.material});
  });
}
// Preserve the exact submitted text until the server has checked duplicate keys.
function inputFields(inputs,collections,value,replay={},offset=0){
  return inputs.map((n,index)=>{
    const i=index+offset;
    return Sources.controls(n,i,collections,replay[n.id])+
    '<div id="fileInput'+i+'">'+field('value'+i,n.label+' · '+({boolean:'Yes or no',number:'Number',array:'List',object:'Named fields'}[n.out]||n.out)+
      (n.out==='text'?(n.config?.required===true?' · Required':' · Optional'):''),value(n),n.out==='text'?3:2,true)+
    (n.out==='text'&&n.config?.required===true?'<p id="requiredError'+i+'" class="bad" hidden></p>':'')+
    '<div class="loadFile">'+
      '<input id="file'+i+'" type="file" hidden accept=".txt,.md,.json">'+
      '<button id="loadFile'+i+'" type="button" class="raised" aria-describedby="fileName'+i+' fileError'+i+'">Load file…</button>'+
      (globalThis.ApprovedInputs?.slot(n,i,collections)||'')+
      '<span id="fileName'+i+'" role="status" class="fileOrigin"></span>'+
      '<button id="keepValue'+i+'" type="button" hidden>Keep current value</button></div>'+
    '<p id="fileError'+i+'" role="status" hidden></p></div>';
  }).join('');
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

function attachInputs(inputs,refresh,replay={},approvedOptions=null){
  const fields=[],blocked=new Set(),required=[];
  const missingText='Enter a value. Spaces alone do not count.';
  let submitting=false,ready=false,firstMissing=-1;
  const update=()=>{if(ready&&!submitting) refresh();};
  function bindInput(entry,i){
    const field=$('value'+i);
    const editor=['array','object'].includes(entry.out)?
      ValueEditor.mount(field,{type:entry.out,label:entry.label}):
      ['number','boolean'].includes(entry.out)?globalThis.ValueEditor?.mountScalar?.(field,{type:entry.out,label:entry.label}):null;
    const file=bindLocalFile(entry,i,fields,blocked,update,editor,approvedOptions);
    const source=$('capture'+i)?Sources.bind(i,fields,update,file,replay[entry.id]):null;
    const warning=entry.out==='text'&&entry.config?.required===true?$('requiredError'+i):null;
    if(warning){
      warning.textContent=missingText;
      field.required=true;
      field.setAttribute('aria-describedby','requiredError'+i);
      required.push({field,warning,file,i});
    }
    const focus=()=>{
      if(file.approved?.problem())return file.approved.focus();
      if(source?.active()) return source.focus();
      if(blocked.has(i)) return $('loadFile'+i).focus();
      if(!field.hidden) return field.focus();
      if(editor?.focus) return editor.focus();
      $('fileInput'+i).querySelector('[aria-invalid=true],.ve-toolbar button:not(:disabled)')?.focus();
    };
    let lastText,lastProblem;
    function problem(){
      if(file.approved?.problem())return file.approved.problem();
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
    return {entry,source,editor,focus,problem,approved:file.approved,raw:()=>source?.active()?source.raw():file.raw()};
  }
  const bindings=inputs.map(bindInput);
  // Keep the existing editors, file inputs, original line endings and caret in place.
  markBusy.extend=entry=>{
    const span=fields.length,index=bindings.length;
    ready=false;
    let extra;
    try{
      extra=bindInput(entry,index);
      bindings.push(extra);
    }catch(error){fields.length=span;throw error;}
    finally{ready=true;}
    return ()=>{
      if(submitting||bindings.at(-1)!==extra)throw Error('Review the current setup first.');
      bindings.pop();
      fields.length=span;
      blocked.delete(index);
    };
  };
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
  markBusy.hasSelection=i=>bindings[i]?.source?.hasSelection()||!!bindings[i]?.approved?.selection();
  markBusy.approved=()=>Object.fromEntries(bindings.filter(b=>b.approved?.selection())
    .map(b=>[b.entry.id,b.approved.selection()]));
  markBusy.raw=()=>Object.fromEntries(bindings.map(({entry,raw})=>[entry.id,raw()]));
  markBusy.replaceVersions=(id,result)=>bindings.find(b=>b.entry.id===id)?.source?.replaceVersions(result);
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
function bindLocalFile(entry,i,fields,blocked,update,editor,approvedOptions=null){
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
  const approved=globalThis.ApprovedInputs?.bind(i,entry,{
    raw,stopReading(){if(reading)cancel();},
    accept(text){
      name='';
      field.value=text;
      field.setSelectionRange?.(0,0);
      field.scrollTop=0;
      loaded={text,display:field.value};
      $('error').hidden=true;
      cancel();
    }
  },approvedOptions,fields,update);
  choose.onclick=()=>{
    approved?.close();
    update();
    if(reading) return cancel();
    picker.click();
  };
  keep.onclick=()=>{cancel();choose.focus();};
  describe();
  field.oninput=()=>{
    approved?.clear();
    loaded=null;
    cancel();
    if(field.isConnected) $('error').hidden=true;
  };
  picker.onchange=async()=>{
    const file=picker.files[0];
    if(!file||picker.disabled||field.disabled) return;
    approved?.close();
    const id=++generation;
    const active=()=>id===generation&&field.isConnected&&$('modal').open;
    picker.value='';
    status('Reading file…',true);
    const wait=globalThis.StudioWait?.start(message);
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
    }finally{wait?.stop();}
    const pending=['object','array'].includes(entry.out)&&editor?.problem();
    if((pending||(field.value&&raw()!==text))&&!confirm('Replace the current value with this file?')){
      if(active()) cancel();
      return;
    }
    if(!active()) return;
    approved?.clear();
    field.value=text;
    loaded={text,display:field.value};
    // The input contains a copy. Never display a picker path or include a filename in raw().
    name=(file.name||'').split(/[\\/]/).pop().replace(/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g,'').trim()||'local file';
    editor?.sync(true);
    $('error').hidden=true;
    cancel();
    if(!field.hidden) field.focus();
  };
  return {cancel,raw,approved};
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
  const labels=new Map(),seen=new Set(),duplicates=new Set(),returns=[],dynamic=[];
  const item=(name,detail)=>'<li><strong>'+esc(name)+'</strong><small>'+esc(detail)+'</small></li>';
  const group=(title,rows)=>rows.length?'<details><summary>'+title+'</summary><ul>'+rows.join('')+'</ul></details>':'';

  // Keep the server totals. Resolve only the labels of expanded steps in this graph.
  function describe(scope,prefix,path){
    for(const n of scope.nodes){
      const key=prefix+n.id,name=path+(n.label||n.id);
      if(n.kind==='dynamic') dynamic.push({name,c:n.config,out:n.out,key});
      if(['dynamic','agent','review','human','program','api'].includes(n.kind)){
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
        returns.push(item(name,n.config.until?'Up to '+count(rounds,'round')+' · Stop after a pass when '+Steps.stopLabel(n.config.until)+'. No match fails the loop.':rounds?count(rounds,'round')+' · Returns the last result.':
          'Zero rounds · Passes the input through unchanged.'));
        for(let i=1;i<=rounds;i++) describe(child,key+':'+i+'/',name+' · round '+i+' of '+rounds+' › ');
      }
    }
  }
  function generatedWork(){
    if(!dynamic.length) return '';
    const {generated:reserved,generatedPasses:rounds,iterations}=loopCosts(definition);
    const maxSteps=plan.expanded+reserved,maxIterations=iterations+rounds;
    return '<h3>Dynamic Cycles · '+count(dynamic.length,'plan approval')+'</h3>'+
      '<p>Before each generated Cycle runs, review and approve its plan locally. The original definition stays unchanged.</p>'+
      '<p>Generated work adds up to '+count(reserved,'step')+' and '+count(rounds,'iteration')+
      '. Worst case with the parent · '+maxSteps+' / 256 steps · '+maxIterations+' / 256 iterations.</p>'+
      (maxSteps>256||maxIterations>256?'<p class="bad">Reduce the generated limits or repeat count to fit the parent.</p>':'')+
      (dynamic.some(({c})=>c.allowInference)?'<p>Generated model calls are additional. They share the run’s attempt limit and can use your allowance.</p>':'')+
      (dynamic.some(({c})=>c.allowScripts)?'<p>Review each generated Script separately. It can change files or use the network as you.</p>':'')+
      (dynamic.some(({c})=>c.allowHalt)?'<p>A generated Halt can stop the entire parent run, including other branches.</p>':'')+
      group('Review generated limits',dynamic.map(({name,c,out})=>item(name,
        (c.generator==='folders'?'Local folder plan · no folder writes':c.generator==='checklist'?'Local checklist · one additional decision per question':'Agent · one generation turn included')+
        ' · '+out+' · up to '+c.maxSteps+' steps and '+c.maxIterations+' iterations · '+c.goal)));
  }
  describe(definition,'','');
  const label=key=>duplicates.has(labels.get(key))?labels.get(key)+' · '+key:labels.get(key)||key;
  const calls=plan.calls.map(c=>{
    const mode=gates.get(c.node);
    const action=c.kind==='canvas'?(['guided','adaptive'].includes(mode)?modes.get(mode):'Agent form design'):
      c.kind==='review'?'Review · one turn per criterion':c.kind==='agent'?'Agent':c.kind==='dynamic'?'Plan generation':c.kind;
    return item(label(c.node),action+' · '+c.turns+(c.turns===1?' turn':' turns'));
  });
  const decisions=plan.gates.map(g=>item(label(g.node)+' · '+(modes.get(g.mode)||g.mode),g.prompt));
  const designed=plan.calls.some(c=>c.kind==='canvas');
  const revisions=plan.calls.some(c=>c.kind==='agent')?
    ' Up to '+count(plan.revisions,'revision')+' per target agent. A revision can rerun later steps.':'';
  const totals=[count(plan.expanded,'step')];
  const decisionsCount=plan.gates.length+dynamic.filter(d=>!gates.has(d.key)).length;
  if(!runSource||decisionsCount) totals.push(count(decisionsCount,'human decision'));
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
    generatedWork()+
    (plan.halts?.length?HaltUI.plan(plan.halts):'')+
    (plan.apis?.length?'<p><strong>'+count(plan.apis.length,'live API call')+'</strong> · Review each request before it sends data or changes anything at the service.</p>'+
      group('Review API calls',plan.apis.map(key=>item(label(key),key))):'')+
    (plan.programs?.length?'<p><strong>'+count(plan.programs.length,'Script')+'</strong> · Studio asks before each one runs as you. HOME and the working folder are temporary. Code can change files and use the network.</p>'+
      group('Review Script steps',plan.programs.map(key=>item(label(key),key))):'')+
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
  if(source.recoveryReview?.separateHold) return 'The original result is permanently unknown. Keep this run as evidence.';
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
  if(source.grants.includes('inference')&&!['','busy'].includes(source.providerHold))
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
  if(typeof DynamicReview!=='undefined'&&await DynamicReview.startCopy()) return;
  return showRunSheet(graph);
}
// Use the reviewed plan. A call count describes work, never a price.
// Show the validated run definition, including a Run to here subset. Never
// infer permission from an unwired step or use a different editor draft.
function runStarts(definition){
  const wired=new Set((definition.edges||[]).map(edge=>edge.to));
  return definition.nodes.filter(n=>!wired.has(n.id)&&(n.kind==='input'||
    (n.config?.startOnRun===true&&(n.kind==='agent'||n.kind==='api'&&n.config.mock===true))));
}
function runStartPreview(definition){
  const starts=runStarts(definition);
  if(!starts.length)return '';
  const labels={input:'Supplied Input',agent:'Agent · may call Codex after approval',api:'Offline API sample · no request'};
  const rows=starts.map(n=>'<li>'+labels[n.kind]+' · <strong><bdi>'+esc(n.label)+
    '</bdi></strong> <small>(<bdi>'+esc(n.id)+'</bdi>)</small></li>');
  const supplied=starts.some(n=>n.kind==='input');
  const hint=!supplied?'No Input required.':starts.some(n=>n.kind!=='input')?
    'Independent steps start without receiving these Inputs.':'';
  return '<h3 id="runStartsTitle">Starting steps</h3>'+(hint?'<p>'+hint+'</p>':'')+
    '<ul>'+rows.join('')+'</ul>';
}
function runScopeSummary(plan,definition,effects,digest,target,limit,credits){
  const inference=effects.includes('inference'),api=plan.apis?.length,program=plan.programs?.length;
  const stop=effects.includes('haltParent');
  const sample=definition.nodes.some(n=>n.kind==='api'&&n.config.mock);
  const count=runStarts(definition).length;
  const headline=['Real run',target];
  if(count)headline.push(count+' starting step'+(count===1?'':'s'));
  if(inference){
    headline.push(plan.turns?plan.turns+' planned call'+(plan.turns===1?'':'s'):'calls possible',
      limit===null?'check limit':'attempt limit '+limit,credits?'credits possible':'credits off');
  }else headline.push('no model calls');
  if(api)headline.push('live API');
  if(program)headline.push('local Script');
  if(sample)headline.push('sample API');
  if(stop)headline.push('parent can stop');
  const detail=[
    'Real run · v'+definition.version+' · '+digest.slice(0,12)+'. Studio saves inputs and progress locally.',
    'Step once starts at most one ready step or review criterion.',
    inference?(limit===0?'At limit 0 only work without a model can proceed.':
      'Codex may receive prompts, inputs and earlier results. Branches can change the count. Failed attempts and retries count toward the limit. No price estimate.'):'',
    program?'Scripts can run locally with the access you approve.':'',
    sample?'Sample API steps use saved examples offline.':'',
    api?'A live API can send data outside Studio after review. No price estimate.':'',
    stop?'A nested Halt can stop every branch of the parent run.':'',
    plan.gates?.length?'The run can pause for your decision.':''
  ].filter(Boolean).join(' ');
  return {label:headline.join(' · '),detail};
}
async function showRunSheet(definition,prior=null,through=null,fromCopy=false,listed=null){
  const scope=epoch,draft=snapshot;
  let rev=revision;
  const currentSheet=()=>scope===epoch&&rev===revision&&
    (!through||(through.current()&&!parents.length&&!repair))&&
    (!prior||(snapshot===draft&&(fromCopy?!snapshot:sameReplay(prior,run))&&!acting));
  let result;
  try{
    result=through?await api('run-to-plan',{graph:definition,target:through.id}):
      await api('validate',{graph:definition});
  }catch(error){
    if(!currentSheet()||listed&&!listed.current()) return;
    if(!listed&&!prior&&!$('modal').open&&same(definition,graph)&&offerField(error)) return;
    throw error;
  }
  const {effects}=result;
  let digest=result.digest,plan=result.plan;
  if(!currentSheet()||(listed?!listed.current():$('modal')?.open)) return;
  if(listed){
    // Validate the displayed version while its preview still owns the dialog.
    // Once the run sheet takes over, the editor remains an independent draft.
    if(!listed.pin||digest!==listed.pin)throw Error('This snapshot changed. Reopen Library to review it.');
    closeModal();
  }
  if(prior&&!fromCopy&&digest!==prior.digest) throw Error('The saved Cycle could not be verified. No run started.');
  if(through){
    if(result.target!==through.id||!result.graph?.nodes?.some(n=>n.id===through.id))
      throw Error('Could not verify the selected step. No run started.');
    definition=result.graph;
  }
  if(plan.resultRoutes?.some(row=>row.blocked)){
    const editable=!listed&&!prior&&!through&&SetupReview.canEdit()&&same(definition,graph);
    return SetupReview.blocked(plan,definition,digest,editable,currentSheet);
  }
  if(plan.destinations?.some(row=>row.blocked)){
    const editable=!listed&&!prior&&!through&&!locked&&!snapshot&&!CycleEditor.active()&&!parents.length&&!repair&&same(definition,graph);
    return ScriptReview.blocked(plan,definition,editable,currentSheet);
  }
  const inputs=definition.nodes.filter(n=>n.kind==='input');
  const correction=!fromCopy&&prior?.setupCorrection===true&&prior.status==='cancelled';
  const sample=!through&&!prior&&!effects.length&&GraphLibrary.sample?.(digest);
  const value=n=>!sample?'':n.out==='text'?sample.inputs[n.id]:JSON.stringify(sample.inputs[n.id]);
  const replay=Object.create(null);
  const copied=prior?inputs.filter(n=>{
    if(fromCopy&&!prior.graph.nodes.some(old=>old.kind==='input'&&old.id===n.id&&old.out===n.out)) return false;
    if(!Object.hasOwn(prior.replayInputs,n.id)||typeof prior.replayInputs[n.id]!=='string') return false;
    if(!Object.hasOwn(plan.collections,n.id)) return true;
    const saved=prior.replayCollections?.[n.id];
    if(!['local','documents','prepared'].includes(saved?.kind)) return false;
    replay[n.id]={...saved,raw:prior.replayInputs[n.id]};
    return true;
  }):[];
  const omitted=inputs.filter(n=>!copied.includes(n));
  const scoped=globalThis.AgentResources?.has(definition);
  const notebook=globalThis.AgentTools?.available(definition);
  const inference=effects.includes('inference');
  const credits=inference&&providerChoice.credits;
  const policy=p=>JSON.stringify([p.revision,p.canSelect,p.credits,p.reserve,p.configured,p.reason]);
  let reviewed=policy(providerChoice);
  const permissions=effects.map((name,i)=>({
    id:'grant'+i,name,label:name==='haltParent'?'Allow nested Halts to stop the entire parent run and all other branches':
      name==='inference'?(notebook?'Allow Codex and the selected tools for this run':'Allow Codex requests for this run'):'Allow '+name+' for this run'
  }));
  if(credits) permissions.push({id:'grantCredits',name:'usageCredits',label:'Allow Codex credit use after included usage runs out'});
  modal(through?'Run to here · '+node(through.id,definition).label:(prior?'Run again · ':'Run ')+definition.name,
    '<div id="runSheet"><div id="runBody">'+
    (listed?'<section class="replayNotice"><strong>From '+(listed.dashboard?'My dashboard':'Library')+' · v'+esc(definition.version)+' · '+esc(digest.slice(0,12))+
      '</strong><p>Review the inputs and access before you start. Your open draft stays in the editor.</p>'+
      (listed.dashboard?button('dashboardBack','Back to dashboard','quiet'):'')+'</section>':'')+
    (plan.destinations?.length?ScriptReview.notice(plan,definition):'')+
    '<div id="runSetup" hidden></div>'+
    (through?.textOnly?'<section class="replayNotice"><strong>Source text only</strong>'+
      '<p>This run · '+ScriptReview.counts(plan)+'</p><p>Full Cycle · '+through.originalCounts+'</p>'+
      '<small>This run ends before the writer. Saving a .txt copy does not complete the original workflow.</small></section>':'')+
    (through?'<section class="replayNotice"><strong>New run through '+esc(through.id)+'</strong>'+
      '<p>Only this step and its dependencies are included. Earlier results are not reused. Conditions can still skip steps.</p>'+
      '<small>Source Cycle · '+esc(result.originalDigest.slice(0,12))+'</small></section>':'')+
    (prior?'<section class="replayNotice"><strong>New run from '+esc(prior.id)+'</strong>'+
      (correction?'<p>The original run is stopped. Review the recorded inputs and attempt limit. Choose permissions again before starting.</p>'+
        (notebook&&!prior.workTools?'<p>Earlier tool settings are unavailable. Tools are off until you select them.</p>':''):
      fromCopy?'<p>Review these inputs for the edited copy. Starting can repeat earlier work and use more allowance. Check permissions again.</p>':
      '<p>Edit the recorded inputs below. The previous run and your draft stay unchanged. Review the files and grant permissions for this run.</p>')+
      (omitted.length?'<p>Supply again · '+esc(omitted.map(n=>n.label).join(', '))+'</p>':'')+
      (inference&&!fromCopy&&!correction?'<p>Starting again can repeat earlier Codex requests and use more allowance.</p>':'')+'</section>':'')+
    '<section class="runSection" id="runStarts" aria-labelledby="runStartsTitle">'+runStartPreview(definition)+'</section>'+
    (inputs.length?'<section class="runSection" id="runInputs"><h3>Inputs</h3>'+
      (sample?'<p>Offline example · '+esc(sample.summary)+' Edit these values or use them as shown.</p>':'')+
      inputFields(inputs,plan.collections,value,replay)+'</section>':'')+
    (inference?'<section class="runSection" id="runGuidance" hidden tabindex="-1"></section>':'')+
    (globalThis.RoutePreview?'<section class="runSection">'+button('runRoutes','Test routes locally')+
      '<small> Change a sample choice to compare branches and attempts. No model calls or saved decisions.</small></section>':'')+
    '<section class="runSection" id="runPlanSummary">'+planSummary(plan,definition,
      (through?'Included steps':fromCopy?'Edited copy':prior?'Recorded Cycle':listed?.dashboard?'Pinned Cycle':listed?'Library snapshot':'Current Cycle')+' · '+digest.slice(0,12))+'</section>'+
    (inference?'<section class="runSection">'+field('callLimit','Maximum model attempts for this run',String(correction?prior.callBudget.maximum:plan.turns))+
      '<label id="attemptReview" class="runGrant" hidden><input type="checkbox" id="acceptAttempts"><span id="attemptMessage"></span></label>'+
      '<p>Retries, revisions and failed attempts count. Set 0 to stop before a model step. Local steps can still run. You can add attempts later or cancel.</p></section>':'')+
    (scoped?AgentResources.sheet():'')+
    (notebook?(correction?AgentTools.correctionSheet(prior):AgentTools.sheet(definition)):'')+
    (inference?'<section id="evLaunch" class="runSection" aria-live="polite"></section>':'')+
    '<section class="runSection">'+(permissions.length?'<h3>Permissions for this run</h3>':'')+
    (inference?'<p>Codex may receive inputs, prompts, answers, review evidence, revision requests and details of earlier decisions. Studio does not send approval notes to Codex. The private evidence ZIP includes them.</p>'+
      '<p>'+esc(adapter)+(prior&&providerChoice.canSelect?' · Select Codex in Settings before starting a new model run.':providerChoice.canSelect?' · With a positive attempt limit, both actions check access and save Codex as this workspace’s provider.':'')+'</p>'+
      button('preflight','Check Codex access')+'<p id="eligibility" role="status"></p><div id="runHold" hidden></div>':'')+
    (permissions.length?permissions.map(p=>'<label class="runGrant"><input type="checkbox" id="'+p.id+'"><span>'+esc(p.label)+'</span></label>').join(''):
      '<p>No Codex requests. Studio saves the run and inputs locally.</p>')+
    '<p>Step once starts a real run with at most one ready step or one review criterion.</p></section></div>'+
    '<footer class="runFooter"><details id="runScope"><summary id="runScopeLabel"></summary><div id="runScopeDetail"></div></details><p id="runStatus" role="status" aria-atomic="true"></p>'+button('runFix','Show me')+
    '<div class="runActions">'+(inference?'<button class="raised" id="runAdviceJump" hidden></button>':'')+
    button('begin','Start run','primary')+button('backgroundStart','Run in background')+
    button('step','Step once')+'</div></footer></div>');

  const occurrence=crypto.randomUUID().replaceAll('-','');
  const start=$('begin'),stepButton=$('step'),status=$('runStatus'),fix=$('runFix');
  const limit=$('callLimit'),preflight=$('preflight');
  const controls=[limit,$('acceptAttempts'),preflight,...permissions.map(p=>$(p.id))].filter(Boolean);
  const active=()=>$('modal').open&&$('begin')===start;
  let previewing=false,added=null,lastField=null;
  const form=$('runBody');
  form.addEventListener('focusin',event=>{
    if(event.target.matches('#runInputs textarea,#runInputs input:not([type=file]),#callLimit'))lastField=event.target;
  });
  function inputEditable(){
    return !listed&&!prior&&!through&&!fromCopy&&!edition&&SetupReview.canEdit()&&
      !proposal&&!builderUpdate&&!jsonDrafts.has(past)&&!pendingCopyNames.has(past)&&
      same(graph,definition)&&!!$('runInputs');
  }
  function canRepairInput(){
    return active()&&currentSheet()&&inputEditable()&&!existing&&!checking&&!submitting&&
      !drift&&(!inference||policy(providerChoice)===reviewed)&&(!guidance||guidance.canEditInputs());
  }
  function restoreField(field,position){
    form.scrollTop=position;
    const target=field?.isConnected?field:$('value0');
    if(!target||!target.getClientRects().length)return;
    target.focus({preventScroll:true});
    target.scrollIntoView({block:'nearest'});
  }
  function replaceSetup(next){
    definition=graph;
    digest=next.digest;
    plan=next.plan;
    rev=revision;
    // A different graph cannot reuse an Agent ticket or provider consent.
    for(const permission of permissions)if(permission.name==='inference')$(permission.id).checked=false;
    resources?.change(definition,digest,Object.values(plan.collections).some(pin=>!pin));
    updateRecipients?.(definition);
    guidance?.inputChanged();
    $('runStarts').innerHTML=runStartPreview(definition);
    $('runPlanSummary').innerHTML=planSummary(plan,definition,'Current draft · '+digest.slice(0,12));
    reviewSetup();
    edited();
  }
  function showInputChange(change,live,trigger){
    const {draft:next,checked,source,explanation}=change;
    if(previewing||!live()||added)return;
    if(!same(checked.effects,effects)||checked.plan.turns!==plan.turns||
       checked.plan.collections[source.id]!==''||checked.plan.resultRoutes?.some(r=>r.blocked))
      throw Error('This would change the run requirements. Review it in Validate.');
    const before={digest,plan},field=lastField||trigger,position=form.scrollTop;
    const preview=document.createElement('section'),sheet=$('runSheet'),dialog=$('modal');
    const footer=sheet.querySelector('.runFooter');
    preview.id='runInputPreview';
    preview.innerHTML='<div class="setupReview"><h3 tabindex="-1">Add a file input to this draft?</h3>'+
      explanation+'<p>Keep your inputs and attempt limit. Review access again after applying.</p>'+
      '<small>Undo here before entering new material, or later in the editor.</small></div>'+
      '<footer class="runFooter">'+button('runInputBack','Back','quiet')+button('runInputApply','Apply to draft','primary')+'</footer>';
    const back=()=>{
      if(!preview.isConnected)return;
      preview.remove();
      previewing=false;
      form.hidden=footer.hidden=false;
      cleanup();
      dialog.removeEventListener('close',cleanup);
    };
    const dismiss=$('close');
    const cleanup=()=>{
      dialog.removeEventListener('cancel',escape,true);
      dismiss.removeEventListener('click',escape,true);
    };
    const cancel=()=>{back();if(active()){refresh();restoreField(field,position);}};
    const escape=e=>{
      if(!active()||!preview.isConnected){cleanup();return;}
      e.preventDefault();e.stopImmediatePropagation();cancel();
    };
    dialog.addEventListener('cancel',escape,true);
    dismiss.addEventListener('click',escape,true);
    dialog.addEventListener('close',cleanup,{once:true});
    previewing=true;
    form.hidden=footer.hidden=true;
    sheet.append(preview);
    preview.querySelector('h3').focus();
    updateStatus();
    click('runInputBack',cancel);
    click('runInputApply',()=>{
      if(!preview.isConnected)return;
      if(!live()||!same(before.plan,plan)||digest!==before.digest){
        cancel();
        throw Error('The setup changed. Preview the file input again.');
      }
      const extra=document.createElement('div');
      extra.id='newFileInput';
      extra.innerHTML='<div class="inputReceipt" role="status">File input added to the draft. Review files and access before starting.</div>'+
        button('undoFileInput','Undo file input')+inputFields([source],checked.plan.collections,()=>'',{},inputs.length);
      $('runInputs').append(extra);
      let remove;
      try{
        remove=markBusy.extend(source);
        edit(()=>{graph=next;});
      }catch(error){remove?.();extra.remove();cancel();throw error;}
      inputs.push(source);
      const marker=past.at(-1);
      added=marker;
      back();
      replaceSetup(checked);
      restoreField(field,position);
      click('undoFileInput',()=>{
        if(!extra.isConnected)return;
        if(!canRepairInput()||past.at(-1)!==marker||digest!==checked.digest)
          throw Error('Undo later changes first or close Run and review the draft.');
        const i=inputs.length-1;
        if(markBusy.hasSelection(i)||$('file'+i)?.files?.length||$('value'+i)?.value.trim())
          throw Error('This input has changed. Keep it here or close Run and undo the draft change in the editor.');
        remove();
        extra.remove();inputs.pop();added=null;
        travel(past,future);
        replaceSetup(before);
        restoreField(field,position);
      });
    });
  }
  let roleView;
  function showRoles(el,work,live,candidates){
    if(!inference||!globalThis.AgentRoles?.mount)return;
    // Index navigation within this particular version of the sheet. Never
    // press the destination button, pick files, or confirm on the user's behalf.
    const add=new Map(candidates.map((row,i)=>[row.key,$('runAddFiles'+i)]));
    const originals=Object.entries(work.plan.collections||{}).filter(([,pin])=>pin==='');
    const locations=originals.map(([key])=>inputs.findIndex(n=>n.id===key)).filter(i=>i!==-1);
    const read=()=>{
      const refs=markBusy.references();
      const files=locations.find(i=>inputs[i].id===refs?.input)??locations[0];
      const readers=new Map();
      for(const item of $('runGuidance').querySelectorAll('[data-reader-route]')){
        const fix=item.closest('.resWhy')?.querySelector('[id^="fixReader"]');
        if(fix)readers.set(item.dataset.readerRoute,fix);
      }
      let cap=null;
      try{cap=attemptCount('callLimit',0);}catch{/* Let the standard form report the problem. */}
      return {web:notebook?AgentTools.runChoices():null,files:files!==undefined,
        count:refs?.selected.length||0,limit:cap,
        pending:!!resources?.issue(refs,()=>true,sourceCheck?.readersSkipped?.()),
        permission:$(permissions.find(p=>p.name==='inference').id).checked,
        target(kind,key){
          if(kind==='reader')return readers.get(key);
          if(kind==='input')return add.get(key);
          if(kind==='files')return $('modeInput'+files);
          if(kind==='search'&&notebook)return AgentTools.searchControl(key);
        }};
    };
    roleView=AgentRoles.mount(el,work,read,live);
    roleView();
  }
  function reviewSetup(){
    roleView?.dispose?.();
    roleView=null;
    const el=$('runSetup'),key=digest;
    if(!el||!globalThis.SetupReview)return;
    el.hidden=true;el.replaceChildren();
    SetupReview.mount(el,definition,key,()=>key===digest&&active()&&currentSheet(),{
      editable:inputEditable(),current:canRepairInput,show:showInputChange,roles:showRoles,
      reason:'This view cannot edit the whole draft. Keep the setup here or use Make a Copy in the editor. Reselect files in a new run.'
    });
  }
  reviewSetup();
  const hold=()=>inference&&['prior_attempt','trial_storage','trial_stopped'].includes(providerChoice.hold)?
    'Codex on hold. '+explain(providerChoice.hold)+' Choose Check Codex access to review it.':'';
  let checking=false,submitting=false,held='',failure='',drift=false,existing='';
  if(hold())$('eligibility').textContent=hold();
  inputs.forEach((n,i)=>{
    if(!copied.includes(n)||replay[n.id]?.kind==='local') return;
    const field=$('value'+i),text=prior.replayInputs[n.id];
    field.value=text;
    recordedText.set(field,{text,display:field.value});
  });
  let guidance;
  const resources=scoped?AgentResources.bindSheet(definition,digest,edited,
    Object.values(plan.collections).some(pin=>!pin),through?null:()=>guidance?.reviewResources()):null;
  let sourceCheck,updateRecipients;
  const markBusy=attachInputs(inputs,edited,replay,{
    destination:()=>({digest,occurrence}),
    changed:()=>{for(const permission of permissions) $(permission.id).checked=false;}
  });
  if(inference&&globalThis.SourcePlan){
    sourceCheck=SourcePlan.mount($('evLaunch'),()=>{
      const tools=notebook?AgentTools.value():null;
      const research=tools&&AgentTools.reviewedResearch();
      return {graph:definition,...(research?{research}:{}),inputs:markBusy.raw(),reference:!!markBusy.references(),
        grants:permissions.filter(p=>$(p.id)?.checked).map(p=>p.name),policy:tools?.policy||null,
        terms:tools?AgentTools.reviewedCount():0,budget:{maximum:Math.max(0,Number(limit.value)||0),used:0}};
    },rows=>guidance?.passages(rows),()=>{if(active())updateStatus();});
  }
  if($('runRoutes'))click('runRoutes',()=>{
    if(!active()||submitting)return;
    const cap=limit&&Number(limit.value);
    const supplied=markBusy.raw(), indexed=markBusy.references()?.input;
    // A local reference field holds an owner request, not JSON. Never pass a
    // picker token or read documents just to simulate a route.
    if(indexed)delete supplied[indexed];
    return RoutePreview.open(definition,supplied,Number.isSafeInteger(cap)&&cap>=0?cap:null,indexed);
  });
  if(inference&&globalThis.RunGuidance){
    guidance=RunGuidance.mount({active,refresh:edited,
      get(){
        const refs=markBusy.references();
        const inputs=markBusy.raw();
        return {definition,digest,refs,inputs,question:refs?inputs[refs.input]:'',
          policy:notebook?{...AgentTools.value().policy,web:!!AgentTools.reviewedResearch()||AgentTools.reviewedCount()>0,
            agentSearch:AgentTools.reviewedResearch()?.agents}:null,turns:plan.turns,limit:Number(limit.value),
          busy:submitting||!!existing||!currentSheet(),locked:!!through||!!listed,
          plan,canSave:!listed&&!prior&&!through&&!locked&&!edition&&!repair&&!parents.length&&!saving&&
            !proposal&&!builderUpdate&&!jsonDrafts.has(past)&&!pendingCopyNames.has(past)&&
            !dirty()&&same(graph,definition),reload:refs?result=>markBusy.replaceVersions(refs.input,result):null};
      },
      revise(change){
        if(listed||!active()||!currentSheet()||submitting)return;
        definition=change.definition;
        digest=change.digest;
        plan=change.plan||plan;
        if(change.saved||change.restoreSaved){
          const before=mark();
          graph=copy(definition);
          record(before);
          rev=revision;
          saved=JSON.stringify(graph);
          CycleEditor.remember(graph,digest);
          confirmedSnapshot(digest);
          render();
        }
        reviewSetup();
        $('runStarts').innerHTML=runStartPreview(definition);
        $('runPlanSummary').innerHTML=planSummary(plan,definition,
          (change.saved||change.restoreSaved?'Saved Cycle':'Run copy')+' · '+digest.slice(0,12));
        // The picker approves the same files. The graph ticket and provider approval cover recipients.
        for(const permission of permissions)if(permission.name==='inference')$(permission.id).checked=false;
        resources?.change(definition,digest);
        updateRecipients?.(definition);
      }});
  }
  if(notebook){
    updateRecipients=AgentTools.changed(()=>{
      $(permissions.find(p=>p.name==='inference').id).checked=false;
      edited();
    });
  }
  const point=(message,el)=>({message,focus:()=>{
    el.focus();
    el.scrollIntoView({block:'center'});
  }});
  function blocker(){
    if(previewing)return {message:'Finish the file input preview first.'};
    if(existing) return {message:failure,focus:()=>{closeModal();return openRun(existing);}};
    if(!currentSheet()) return point('The Cycle changed. Close this window and open Run again.',$('close'));
    if(inference&&(drift||policy(providerChoice)!==reviewed))
      return point('Codex settings changed. Close this window and open Run to review them.',$('close'));
    const pending=guidance?.problem(point);
    if(pending) return pending;
    const input=markBusy.problem();
    if(input) return input;
    let count;
    if(limit){
      try{count=attemptCount('callLimit',0);}
      catch(error){return point('Model attempts · '+error.message,limit);}
      if(attemptNotice(count)&&!$('acceptAttempts').checked)
        return point('Review the higher attempt limit for this run.',$('acceptAttempts'));
    }
    if(prior&&inference&&providerChoice.reason) return point(explain(providerChoice.reason),$('close'));
    if(prior&&inference&&count&&providerChoice.canSelect)
      return point('Select Codex in Settings first. Then reopen this run.',$('close'));
    if(checking) return {message:'Checking Codex access…'};
    if(count&&(held||hold())) return point(held||hold(),$('runHold')?.querySelector?.('input:not(:disabled)')||preflight);
    if(resources){
      const problem=resources.issue(markBusy.references(),point,sourceCheck?.readersSkipped?.());
      if(problem) return problem;
    }
    if(notebook){
      const issue=AgentTools.problem(point);
      if(issue) return issue;
    }
    const requirement=sourceCheck?.required?.();
    if(requirement)return requirement;
    for(const p of permissions){
      if(!$(p.id).checked) return point('Review the permission “'+p.label+'”.',$(p.id));
    }
    return null;
  }
  function refresh(){
    if(!active()) return;
    guidance?.update();
    roleView?.();
    sourceCheck?.update();
    updateStatus();
  }
  function updateStatus(){
    const issue=submitting?{message:'Starting the run…'}:blocker();
    const target=through?'Through '+through.id:prior?'Run again':'Full run';
    const scopeView=$('runScope');
    if(scopeView&&$('runScopeLabel')&&$('runScopeDetail')){
      let cap=null;
      if(inference)try{cap=attemptCount('callLimit',0);}catch{}
      const {label,detail}=runScopeSummary(plan,definition,effects,digest,target,cap,credits);
      if($('runScopeLabel').textContent!==label)$('runScopeLabel').textContent=label;
      if($('runScopeDetail').textContent!==detail)$('runScopeDetail').textContent=detail;
    }
    const ready=!inference?(plan.apis?.length?'Review each live request before sending.':'Ready for a local run.'):Number(limit.value)===0?
      'Steps without a model can run. Model attempts are capped at zero.':'Codex checks usage before each request. Busy requests queue while Studio stays open.';
    const research=!issue&&!failure&&Number(limit?.value)>0&&sourceCheck?.advisory?.();
    // A sample can demonstrate a failed check intentionally. Warn without changing its input contract.
    const emptyHint=sample?.emptyHint&&inputs.length===1&&!/[^\p{White_Space}\u001c-\u001f]/u.test($('value0')?.value??'')?sample.emptyHint:'';
    const text=issue?.message||failure||research||emptyHint||ready;
    if(status.textContent!==text) status.textContent=text;
    status.dataset.state=(issue&&!submitting)||failure||research||emptyHint?'attention':'ready';
    start.disabled=stepButton.disabled=!!issue;
    if($('backgroundStart')) $('backgroundStart').disabled=!!issue;
    fix.textContent=existing?'Open existing run':research?'Review sources':'Show me';
    fix.hidden=!issue?.focus&&!research;
  }
  click('runFix',()=>{if(!submitting){
    const issue=blocker();
    if(issue)issue.focus?.();else sourceCheck?.focus?.();
  }});
  function edited(){if(!existing) failure='';refresh();}
  if(limit){
    const confirm=$('acceptAttempts');
    confirm.onchange=edited;
    limit.oninput=()=>{
      confirm.checked=false;
      let message='';
      try{message=attemptNotice(attemptCount('callLimit',0));}catch{/* Show the range error in the run status. */}
      $('attemptReview').hidden=!message;
      $('attemptMessage').textContent=message?'Allow up to '+limit.value.trim()+' attempts. '+message:'';
      edited();
    };
    limit.oninput();
  }
  for(const permission of permissions) $(permission.id).onchange=edited;
  if(preflight) click('preflight',async()=>{
    if(checking||submitting||!active()) return;
    const info=$('eligibility');
    checking=preflight.disabled=true;
    failure='';
    info.textContent='Checking sign-in and allowance without sending a prompt…';
    refresh();
    try{
      const state=providerChoice, initial=state.hold;
      const check=await api('status',{});
      if(!active()) return;
      if(check.available&&state===providerChoice&&state.hold===initial&&hold()){
        state.hold='';
        if(typeof updateComposer==='function')updateComposer(false);
      }
      held=check.available||check.reason==='busy'?'':'Codex unavailable. '+explain(check.reason);
      info.textContent=hold()&&(check.reason==='busy'||check.available)?hold():check.reason==='busy'?'Codex is busy. You can queue this run. Studio checks access when it starts.':held||'Available · '+check.model+' · '+check.effort+' effort · '+(check.creditsAllowed?'Credits allowed':check.reservePercent?'Keep '+check.reservePercent+'% available':'Included usage')+'.';
      if(check.reason==='prior_attempt'&&window.ProviderHold){
        const local=await window.ProviderHold.mount($('runHold'),fresh=>{
          if(!active()) return;
          if(fresh?.manualPhase==='enabled'){
            providerChoice.hold='';
            providerChoice.manualOnly=true;
            if(typeof updateComposer==='function') updateComposer(false);
          }
          for(const permission of permissions) $(permission.id).checked=false;
          info.textContent=held='Review recorded. Check Codex access again.';
          refresh();
          preflight.focus();
        });
        if(active()&&local?.manualPhase==='sending')
          info.textContent=held='Review the interrupted request below. Your inputs stay here.';
      }
    }catch(error){
      if(active()) info.textContent=held='Could not check access. '+error.message;
    }finally{
      checking=preflight.disabled=false;
      refresh();
    }
  });
  async function begin(step,background=false){
    if(!active()||submitting) return;
    if(blocker()){refresh();return;}
    const grants=permissions.map(p=>p.name);
    const callLimit=limit?attemptCount('callLimit',0):undefined;
    const rawInputs=markBusy.raw(),references=markBusy.references();
    const approvedText=markBusy.approved?.()||{};
    const workTools=notebook?AgentTools.value():undefined;
    const evidence=guidance?.proof();
    const unchanged=()=>active()&&currentSheet()&&(!callLimit||!hold())&&same(approvedText,markBusy.approved?.()||{})
      &&(!notebook||same(workTools,AgentTools.value()))&&permissions.every(p=>$(p.id).checked)
      &&(!limit||(attemptCount('callLimit',0)===callLimit&&(!attemptNotice(callLimit)||$('acceptAttempts').checked)));
    submitting=true;
    failure='';
    refresh();
    let id,queued=false,busy=false,submitted=false;
    try{
      resources?.busy(true);
      markBusy(true);
      busy=true;
      controls.concat(notebook?AgentTools.controls():[]).forEach(control=>control.disabled=true);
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
      const sources=sourceCheck?await sourceCheck.confirm():{};
      if(!unchanged()||!same(rawInputs,markBusy.raw())||!same(references,markBusy.references()))return;
      const payload={graph:definition,rawInputs,grants,step,occurrence,callLimit,references,...sources};
      if(listed?.dashboard)payload.dashboard={pin:digest,revision:listed.dashboard};
      if(Object.keys(approvedText).length)payload.approvedText=approvedText;
      if(evidence){
        if(!references||guidance.proof()!==evidence) throw Error('The selection changed. Check the originals again.');
        payload.references={...references,evidenceProof:evidence};
      }
      if(workTools) payload.workTools=workTools;
      if(resources) payload.accessConsent=resources.consent();
      submitted=true;
      ({id,queued}=await api('start',payload));
      resources?.started();
    }catch(error){
      if(active()){
        failure=error.message||'Could not confirm the start. Check Runs before trying again.';
        if(error.existingRun===occurrence) existing=occurrence;
        // A local evidence warning cannot have consumed a review ticket.
        if(submitted)resources?.reset(failure+' Review Agent access again before retrying.');
        if(references&&failure.startsWith('Cannot verify the selected references.'))
          failure='Studio could not verify these files. Check for moved or changed files, then choose the sources again.';
      }
      return;
    }finally{
      submitting=false;
      if(active()){
        resources?.busy(false);
        if(busy) markBusy(false);
        controls.concat(notebook?AgentTools.controls():[]).forEach(control=>control.disabled=false);
        refresh();
      }
    }
    if(!active()||!currentSheet()){notify((queued?'Queued run ':'Started run ')+id);return;}
    closeModal();
    if(queued||background){
      if(snapshot) exitRun();
      Inbox.background?.(queued?'Run queued':'Run started',id);
      return;
    }
    try{
      await openRun(id,data=>(!prior&&!listed)||(currentSheet()&&!$('modal').open&&data.id===id&&data.digest===digest));
      if(run?.id===id){
        if(listed?.dashboard&&snapshot)snapshot.dashboardReturn={id,open:listed.back};
        Inbox.follow(id);
      }
      else if(prior||listed) notify('Started run '+id+'. Open Runs to check it.');
    }catch(error){notify('Started run '+id+'. Open Runs to check it. '+error.message);}
  }
  if(listed?.dashboard){
    const back=$('dashboardBack');
    controls.push(back);
    click('dashboardBack',()=>{
      if(!active()||!currentSheet()||submitting)return;
      closeModal();
      return listed.back();
    });
  }
  click('begin',()=>begin(false));
  if($('backgroundStart')) click('backgroundStart',()=>begin(false,true));
  click('step',()=>begin(true));
  refresh();
}
let readSequence=0,acting=false,openingSequence=null;
function exitRun(){
  if(!snapshot||acting) return;
  if(typeof Inbox!=='undefined') Inbox.unfollow?.();
  clearTimeout(polling);
  polling=null;readFailures=0;readSequence++;
  const editor=snapshot;
  snapshot=null;run=null;runNode='';
  if(typeof RunPulse!=='undefined') RunPulse.stop();
  parents=editor.parents;
  restore(editor);
  if(editor.intentRange&&editor.intent&&$('intent')?.value===editor.intent)
    $('intent').setSelectionRange?.(...editor.intentRange);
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
    const generated=current()?.kind==='dynamic'&&run.dynamic?.[qualified(id)];
    if(generated?.approved){
      parents.push(context());
      loadGraph(generated.graph,true);
    }else{
      if(!pinned(current())) break;
      enterChild(round?Number(round):undefined,true);
    }
  }
  runNode=path;
  selection=node(parts[parts.length-1])?.id??null;
  tab='runs';
  render();
  focusSelection();
}
async function openRun(id,mayOpen=()=>true){
  const seq=++readSequence;
  // An old run's timer or Refresh action must not invalidate this navigation.
  openingSequence=seq;
  globalThis.CanvasRoom?.reading();
  clearTimeout(polling);polling=null;
  try{
    const data=await api('read',{id,display:true});
    if(seq!==readSequence||!mayOpen(data)) return;
    if(!snapshot){
      const field=$('intent');
      snapshot={...context(),parents,intentRange:field?[field.selectionStart,field.selectionEnd,field.selectionDirection]:null};
    }
    run=data;
    if(typeof Inbox!=='undefined') Inbox.observeRun?.(data);
    globalThis.AgentResources?.observe?.(data);
    readFailures=0;
    globalThis.CanvasRoom?.reading(false);
    if(typeof StudioMotion!=='undefined') StudioMotion.stale(false);
    if(typeof RunPulse!=='undefined') RunPulse.seen(run);
    RunInspector.start();
    runNode=RunInspector.focus(data);
    if(runNode) RunInspector.move(runNode);
    else{parents=[];loadGraph(run.graph,true);}
  }finally{
    if(openingSequence===seq){
      openingSequence=null;
      globalThis.CanvasRoom?.reading();
    }
    // A refused or failed open leaves the previous run visible.
    if(seq===readSequence) schedule();
  }
}
let readFailures=0;
function schedule(force=false){
  clearTimeout(polling);polling=null;
  if(!run) return;
  const working=run.status==='halted'?run.halt?.pending?.length>0:
    run.workerSettling||['ready','running'].includes(run.status)||Object.values(run.states).some(s=>s.status==='running');
  if(force||(!run.needsRecovery&&!run.needsBaseline&&working)){
    const id=run.id;
    polling=setTimeout(async()=>{
      if(run?.id!==id) return;
      polling=null;
      if(acting){schedule(force);return;}
      const expected=readSequence+1;
      try{await refreshRun();}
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
  if(!run||openingSequence===readSequence) return;
  const seq=++readSequence;
  let data;
  try{data=await api('read',{id:run.id,display:true,since:run.frame});}
  catch(error){
    // A manual refresh may have superseded the only pending poll.
    if(seq===readSequence){
      if(typeof StudioMotion!=='undefined') StudioMotion.stale(true);
      if(typeof RunPulse!=='undefined') RunPulse.lost();
      globalThis.CanvasRoom?.reading(true);
      schedule();
    }
    throw error;
  }
  if(seq!==readSequence) return;
  const reconnected=readFailures>0;
  readFailures=0;
  if(typeof StudioMotion!=='undefined') StudioMotion.stale(false);
  if(typeof RunPulse!=='undefined') RunPulse.seen(data.unchanged?run:data);
  const changed=!data.unchanged&&!same(run,data);
  if(!changed) globalThis.CanvasRoom?.reading(false);
  if($('liveAlert')) $('liveAlert').textContent='';
  if(changed){
    const previous=run;
    const surface=$(outline?'outline':'nodes');
    const card=surface.contains(document.activeElement)?document.activeElement.closest('[data-node]'):null;
    // A keyboard user may have tabbed to another card without activating it.
    const focus=card&&card.dataset.node!==selection?null:RunInspector.next(data);
    run=data;
    globalThis.CanvasRoom?.reading(false);
    if(typeof Inbox!=='undefined') Inbox.observeRun?.(data);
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
    if(typeof StudioMotion!=='undefined') StudioMotion.frame(previous,data,graph,qualified,!!(outline||drag||reconnected||!snapshot));
    if(typeof RunRepair!=='undefined') RunRepair.follow(previous,data,focus);
  }
  schedule();
}
function attemptCount(id,low,high=Number.MAX_SAFE_INTEGER){
  const text=$(id).value.trim(), count=Number(text);
  if(!/^(0|[1-9][0-9]*)$/.test(text)||!Number.isSafeInteger(count)||count<low||count>high)
    throw Error('Enter a whole number from '+low+' to '+high+'.'+
      (id==='sc-quiet'?'':' Above '+Number.MAX_SAFE_INTEGER+' total attempts, the browser can round the count.'));
  return count;
}
function attemptNotice(count,scheduled=false){
  if(!Number.isSafeInteger(count)||count<=100000) return '';
  return 'Above 100,000 attempts. '+(scheduled?'Each scheduled run gets this limit, including downstream steps. Usage can repeat on every trigger.':
    'This limit covers the whole run, including downstream steps. Other runs keep their limits.')+
    ' Calls can use included allowance or cost credits if separately authorized.'+
    (count===Number.MAX_SAFE_INTEGER?' This is the largest safe integer in the browser. Larger counts can round.':'');
}
function commands(status){
  if(typeof run!=='undefined'&&run?.blockedReady&&['ready','paused','limited'].includes(status)) return ['cancel'];
  if(status==='limited') return Number.isSafeInteger(run.callBudget?.maximum)&&run.callBudget.maximum<Number.MAX_SAFE_INTEGER?['extend','cancel']:['cancel'];
  if(status==='ready') return ['continue','pause','cancel'];
  if(status==='running') return ['pause','cancel'];
  if(status==='paused'&&typeof run!=='undefined'&&run?.providerHold&&run.events?.at(-1)?.reason==='provider_hold')
    return ['cancel'];
  if(status==='paused') return ['step','resume','cancel'];
  if(['waiting','failed','uncertain'].includes(status)) return ['cancel'];
  return [];
}
function decisions(state){
  if(typeof run!=='undefined'&&run?.status==='halted') return [];
  if(!state||!current()||qualified(current().id)!==runNode) return [];
  if(current().kind==='dynamic') return [];
  if(state.status==='failed'&&!state.denied&&typeof run!=='undefined'&&run?.trace?.[runNode]?.missingResult) return [];
  // Retrying only the loop return would test the same stored value again.
  if(current().kind==='repeat'&&current().config.until&&state.status==='failed') return [];
  if(['program','api'].includes(current()?.kind)){
    if(state.inputIssue) return [];
    if(state.status==='waiting'&&state.token)
      return ['waiting','failed'].includes(run.status)?[current().kind==='api'?'api':'script']:[];
  }
  if(state.status==='waiting'&&state.token){
    if(state.expiresAt && Date.now()>=1000*state.expiresAt) return ['refresh'];
    if(current()?.config.form) return ['respond','reject'];
    return current()?.config.target?['approve','revise','reject']:['approve','reject'];
  }
  if(typeof run!=='undefined'&&run?.replayBlocked?.includes(runNode)) return [];
  if(state.status==='uncertain'&&globalThis.CallRetry&&run?.retryReview?.node===runNode) return [];
  if(state.denied) return ['revise'];
  if(state.status==='failed'&&typeof run!=='undefined'&&run?.extraRetries?.includes(runNode)) return ['retry-once'];
  if(typeof run!=='undefined'&&Number.isInteger(run?.retryLimit)&&state.retries>=run.retryLimit&&!run.trace?.[runNode]?.usesModel) return [];
  if(['failed','uncertain'].includes(state.status)) return ['retry'];
  return [];
}
function canExtendRun(){
  return run?.status==='limited'&&!!run.callHold?.token&&!run.needsBaseline&&!run.needsRecovery&&
    !run.recoveryReview?.separateHold&&commands(run.status).includes('extend');
}
function limitStep(){
  const key=run.callHold.node,info=run.trace?.[key],state=run.states?.[key];
  const label=info?.label||key,review=info?.kind==='review'&&Number.isSafeInteger(info.criteria);
  const pending=state?.recheck?.remaining;
  const count=review?info.criteria:1;
  const remaining=review?(pending?.length||count-(state?.reviews?.length||0)):1;
  const saved=count-remaining;
  const next=pending?.length?pending[0]+1:saved+1;
  const action=review?'Continue review…':'Continue run…';
  const summary=review?saved+' of '+count+' checks saved. Next up is check '+next+'.':
    'The next step needs a model call. Completed work is saved.';
  return {key,label,review,action,summary,remaining:Math.max(1,remaining)};
}
function reviewAllowance(step,immediate){
  // Only the original hold immediately after a saved edit can cover sibling reviews.
  const checks=run.savedReviewChecks===undefined?immediate:run.savedReviewChecks;
  const {used,maximum}=run.callBudget;
  if(!step.review||!Number.isSafeInteger(checks)||checks<=step.remaining||
     checks>Number.MAX_SAFE_INTEGER-maximum||used!==maximum||run.grants?.includes('usageCredits')||
     run.queuedWork||run.workerActive||run.workerSettling||run.workerWarning||
     (run.providerHold&&run.providerHold!=='busy')) return step.remaining;
  const state=run.states[step.key],last=run.events.at(-1),edit=run.events.at(-2);
  if(state?.status!=='ready'||state.recheck||state.reviews?.length||
     edit?.event!=='amend'||!edit.node||edit.node!==run.trace[step.key].returnTo||
     last.event!=='limited'||last.node!==step.key||last.maximum!==maximum||last.seq!==edit.seq+1)
    return step.remaining;
  return checks;
}
function limitCard(){
  const step=limitStep();
  return '<section class="limitCard" aria-label="Attempt limit reached">'+
    '<h3>Paused at '+esc(step.label)+'</h3><p>'+esc(step.summary)+'</p>'+
    '<small>'+run.callBudget.used+' of '+run.callBudget.maximum+' attempts used</small>'+
    commandButton('extend')+(globalThis.AttemptHistory?.link(run)||'')+'</section>';
}
function continueCard(id){
  if(!snapshot||!id||!canExtendRun()||!node(id)||displayState(node(id))?.status!=='limited') return false;
  if(!acting&&!$('modal').open) actionDialog('extend',false);
  return true;
}
function commandButton(cmd){
  if(cmd==='api') return button('cmd-api','Review API call…','primary');
  if(cmd==='script') return button('cmd-script','Review Script…','primary');
  return button('cmd-'+cmd,cmd==='cancel'?'Stop':cmd==='retry-once'?'Retry once more…':cmd==='extend'?limitStep().action:cmd==='refresh'?'Renew decision window':cmd==='respond'?'Answer questions':cmd[0].toUpperCase()+cmd.slice(1),
    ['cancel','reject'].includes(cmd)?'danger':['approve','resume','respond','extend'].includes(cmd)?'primary':'raised');
}
function stopRunWarning(){
  return '<p>Stop this run and keep its journal. An in-flight request may finish. Studio will discard its result. You can read your note in Log under Whole run. Stopped runs have no evidence ZIP.</p>';
}
function actionDialog(command,atNode,reviewChecks,editSetup=false){
  const setup=editSetup?run:null;
  if(setup&&(command!=='cancel'||atNode||setup.status!=='waiting'||setup.setupCorrection!==true)) return;
  const id=run.id,target=atNode?runNode:'',state=run.states[target];
  const revision=['retry','retry-once'].includes(command)&&run.trace?.[target]?.revisionBytes;
  if(globalThis.AgentResources?.disconnected(run)&&!['pause','reject','cancel'].includes(command)){
    const seq=run.events.at(-1).seq;
    return AgentResources.reconnect(run,revision?()=>{
      const retry=$('cmd-'+command);
      if(id===run?.id&&runNode===target&&run.events.at(-1).seq===seq&&
         run.trace?.[target]?.revisionBytes===revision&&retry&&!retry.disabled) retry.click();
    }:undefined);
  }
  const token=command==='extend'?run.callHold?.token:state?.token||'';
  if(command==='api'||command==='script') return ScriptReview.review({id,node:target,token,mode:command==='api'?'api':'program'});
  const liveApi=atNode&&run.trace?.[target]?.kind==='api'&&!current()?.config.mock;
  const localScript=atNode&&run.trace?.[target]?.kind==='program';
  const needsNote=['retry','retry-once'].includes(command)&&(state?.status==='uncertain'||
    (state?.status==='failed'&&['trial_stopped','prior_attempt'].includes(state.error)&&
      run.events.some(e=>e.node===target&&e.status==='uncertain')));
  const expected=['step','resume','retry','retry-once','continue','extend','cancel'].includes(command)?run.events.at(-1).seq:undefined;
  const confirmAction=['cancel','approve','revise','reject','retry','retry-once','extend'].includes(command);
  if(command==='revise'&&state?.denied&&typeof RunRepair!=='undefined'&&run.trace?.[run.trace[target]?.returnTo]?.editable)
    return RunRepair.open(target);
  if(command==='extend'){
    if(!canExtendRun()) return;
    const {maximum}=run.callBudget,step=limitStep();
    const checks=reviewAllowance(step,reviewChecks),frame=run.frame;
    const suggested=Math.min(Number.MAX_SAFE_INTEGER-maximum,checks);
    modal(step.review?'Continue this review?':'Continue this run?',
      '<p><strong>'+esc(step.label)+'</strong></p><p>'+esc(step.summary)+'</p>'+
      (checks>step.remaining?'<p>The saved edit needs '+checks+' checks across the affected reviews, including this one.</p>':
        step.review?'<p>'+step.remaining+(step.remaining===1?' check remains':' checks remain')+
        ' at one attempt per check. Saved checks will stay in place.</p>':'')+
      field('extraAttempts','Additional model attempts',String(suggested))+
      '<p id="newTotal" aria-live="polite"></p>'+
      '<p>These attempts are shared across the run. Other branches and retries can use them. '+
      (run.grants?.includes('usageCredits')?'Your existing credit permission applies. Calls can cost credits.':
        'Calls can use your included allowance. This does not enable credits.')+'</p>'+
      '<div class="row wrap">'+button('keepLimited','Stay paused','quiet')+
      '<span class="grow"></span>'+button('confirmAction','Add and continue','primary')+'</div>');
    click('keepLimited',()=>{if(!acting) closeModal();});
    const more=()=>attemptCount('extraAttempts',1,Number.MAX_SAFE_INTEGER-maximum);
    const update=()=>{
      try{
        const delta=more(),total=maximum+delta;
        $('newTotal').textContent='Run limit · '+maximum+' → '+total+
          (delta<step.remaining?' · Expect another pause before this review finishes.':
            delta<checks?' · The affected reviews need more attempts.':
            delta>step.remaining?' · Other steps may start automatically.':'')+' '+attemptNotice(total);
        $('confirmAction').textContent='Add '+delta+' & continue';
        $('confirmAction').disabled=false;
      }catch(error){
        $('newTotal').textContent=error.message;
        $('confirmAction').disabled=true;
      }
    };
    $('extraAttempts').oninput=update;update();
    const confirmation=$('confirmAction');
    click('confirmAction',()=>{
      if(!$('modal').open||confirmation!==$('confirmAction')) return;
      if(!canExtendRun()||run.id!==id||run.frame!==frame||run.callHold.token!==token||
          run.callHold.node!==step.key||run.events.at(-1)?.seq!==expected||run.callBudget.maximum!==maximum)
        throw Error('This run changed. Close this window and refresh the attempt limit.');
      return submit('',more());
    });
    return;
  }
  if(state?.status==='waiting' && ['approve','revise','reject','respond','refresh'].includes(command))
    return Inbox.open({id,node:target,token},command);
  if(confirmAction){
    const extra=command==='retry-once';
    const send=run.status==='paused'?'Queue full revision':'Send full revision';
    modal(setup?'Stop this run and edit setup?':revision?send+'?':extra?'Retry '+target+' once more?':command[0].toUpperCase()+command.slice(1)+' '+(target||'run')+'?',
      (extra?'<p>You have retried this step '+state.retries+' times. The usual limit is '+run.retryLimit+
        '. This allows one more attempt with the same inputs. Earlier effects could happen again.</p><p>'+
        (run.trace[target]?.usesModel?'This step can use more of your Codex allowance.':
          'The same input may cause the same error. You can edit the input instead.')+
        ' The run can continue downstream. Your model attempt limit stays the same.</p>':'')+
      (setup?'<p>Studio will stop this run and keep its history. You can edit the recorded inputs and review who gets access. Nothing starts until you start a new run.</p>':
        command==='cancel'?stopRunWarning():'')+
      (revision?'<p><strong>'+esc(run.trace[target].label)+'</strong> · '+revision.toLocaleString()+' bytes</p>'+
        '<p>Studio will use the original inputs, draft and failed checks. The earlier size check stopped this attempt locally. No edits are needed.</p>'+
        '<p>'+(run.status==='paused'?'The run will stay paused until you resume it. ':'The run can continue to the next checks. ')+
        'This uses the existing attempt limit. '+(run.grants?.includes('usageCredits')?'Credit permission still applies.':'The request can use your included allowance.')+'</p>':
        liveApi&&['retry','retry-once'].includes(command)?
        '<p>The service may already have processed this request. Check there first to avoid repeating a change. Studio will ask before sending again.</p>':
        localScript&&['retry','retry-once'].includes(command)?
        '<p>The Script may already have changed files or contacted a service. You will review the code and inputs again before it runs.</p>':
        command==='retry'?'<p>Retrying can repeat previous effects. Check the evidence first.</p>':'')+
      (revision?'<details><summary>Saved draft and findings</summary>'+showData(run.trace[target].revisionPreview)+'</details>':
        state?(state.reviews?assessments(state.reviews):showData(state)):'')+
      field('note',command==='revise'?'Revision instructions':
        needsNote?(localScript||liveApi?'How did you check for prior changes? (required)':'Acknowledgment of possible duplicate cost (required)'):'Note (optional)','',3)+
      button('confirmAction',setup?'Stop & edit setup':revision?send:extra?'Retry once more':'Confirm '+command,'primary'));
    click('confirmAction',()=>submit($('note').value));
    return;
  }
  return submit('');
  async function submit(note,add){
    if(acting||id!==run?.id) return;
    if(setup&&(!sameReplay(setup,run)||run.setupCorrection!==true||run.status!=='waiting'))
      throw Error('This run changed. Close this window and refresh the run.');
    if(command==='revise'&&!note.trim()) throw Error('Describe the revision.');
    if(needsNote&&!note.trim()) throw Error(localScript||liveApi?'Explain how you checked for prior changes and accept the risk of repeating them.':'Explain how you checked for previous effects and accept the risk of a repeated call.');
    const original=$('confirmAction');
    acting=true;
    clearTimeout(polling);
    readSequence++;
    try{
      const result=await api('action',{id,command,node:target,token,note,add,expected,
        ...(command==='retry-once'?{confirmed:true}:{})});
      if(confirmAction&&original&&$('confirmAction')===original) closeModal();
      if(id!==run?.id) return;
      if(result.queued){
        Inbox.background?.('Request queued',id);
        schedule(true);
        return;
      }
      if(setup&&result.id!==id) throw Error('Could not confirm the stop. Refresh this run before continuing.');
      if(result.id!==id) await openRun(result.id);
      else{
        if(['step','resume','continue','extend'].includes(command)) RunInspector.start();
        await refreshRun();
        if(['retry','retry-once','resume','continue','revise','extend'].includes(command)) Inbox.follow(id);
        if(!['ready','running'].includes(run?.status)) schedule(true);
      }
    }catch(error){
      if(run?.id===id) schedule(true);
      throw error;
    }finally{acting=false;}
    if(setup&&run?.id===id){
      if(run.digest!==setup.digest||run.status!=='cancelled'||run.setupCorrection!==true||
          run.events.at(-1)?.seq!==expected+1||run.events.at(-1)?.event!=='cancel')
        throw Error('Could not confirm the stopped setup. Refresh this run before continuing.');
      await runAgain();
    }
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
    if(n.config.until){
      const result=run.trace?.[runNode]?.loopResult;
      html+='<p>Repeat until '+esc(Steps.stopLabel(n.config.until))+'. Up to '+esc(n.config.limit)+' passes.</p>';
      if(result)html+='<p>'+(result.matched?'Condition met on pass ':'Last result on pass ')+esc(result.number)+
        '. See Inputs for the recorded value.</p>';
    }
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
      (Object.values(record.states||{}).some(s=>s.reviewException)?
        '<p class="bad">Includes failed checks you chose to keep. Verification checks file integrity only.</p>':'')+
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
      '</p>'+(receipt.copies.local==='verified'?button('findEvidence','Show in Finder','raised'):'')+
      '<pre>'+esc(result.path)+'</pre><h3>SHA-256</h3><pre>'+esc(receipt.sha256)+'</pre>'+
      '<details><summary>Delivery receipt</summary>'+showData(receipt)+'</details>');
    if($('findEvidence')) click('findEvidence',async()=>{
      const found=await api('reveal-evidence',{id,occurrence});
      if(!found.shown) notify('Open the path below to inspect the private copy.');
    });
    if(run?.id===id) await refreshRun();
  }catch(error){
    notify('Check the exports folder before retrying · '+occurrence+' · '+error.message);
  }finally{
    group.removeAttribute('aria-busy');
    for(const button of buttons) button.disabled=false;
  }
}

function budgetSummary(){
  const history=globalThis.AttemptHistory?.link(run)||'';
  if(!run.callBudget) return history;
  const {used,maximum}=run.callBudget;
  return '<p><strong>'+used+' of '+maximum+'</strong> model attempts used '+history+'</p>'+
    (run.status==='limited'?'<p role="status">Stopped before <strong>'+esc(run.callHold.node)+
      '</strong>. Other available local steps have finished.'+(maximum>=Number.MAX_SAFE_INTEGER?' This is the largest safe integer in the browser. Larger counts can round.':'')+'</p>':'');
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
  const controls=run.needsBaseline||run.needsRecovery||run.recoveryReview?.separateHold?[]:draining?['cancel']:commands(run.status);
  const actions=run.needsBaseline||run.needsRecovery||['completed','cancelled','rejected','halted'].includes(run.status)?[]:decisions(state);
  const ids=Object.keys(run.states).sort((a,b)=>run.trace[a].order-run.trace[b].order);
  const setup=!run.needsBaseline&&!run.needsRecovery&&canReport(state)?button('report','Attach independent report'):'';
  const bar=`<div class="row wrap runControls">${typeof RunOutputs!=='undefined'?RunOutputs.actions(run):''}${controls.filter(cmd=>cmd!=='extend').map(commandButton).join('')}${button('refresh','Refresh')}</div>`;
  const result=typeof RunOutputs!=='undefined'&&RunOutputs.lead?.(run);
  $('panel').innerHTML=`<div class="row"><h2 class="cut">${esc(run.graph.name)}</h2>${badge(heading)}</div>
    ${result?result+bar:''}
    ${controls.includes('extend')?limitCard():''}
    ${run.status==='halted'?HaltUI.banner(run):''}
    ${globalThis.AgentResources?.banner(run)||''}
    ${globalThis.SourceDesk?.banner(run)||''}
    ${globalThis.AgentTools?.banner(run)||''}
    ${typeof RunRepair!=='undefined'?RunRepair.banner(run):''}
    <p class="mono runID">${esc(run.id)}</p>${RunInspector.progress()}${controls.includes('extend')?'':budgetSummary()}
    ${typeof DynamicReview!=='undefined'?DynamicReview.panel(run):''}
    ${run.needsBaseline?'<section role="alert"><h3>Check this older run</h3><p>This journal has no freshness record. Read the events and compare any prior calls or exports with your records. If an effect is unclear, leave this run on hold.</p><p class="mono">'+esc(run.needsBaseline)+'</p>'+button('baseline','Record my check')+'</section>':''}
    ${run.needsRecovery?'<section role="alert"><h3>Interrupted run</h3><p>The worker stopped. Check the log, then mark unfinished work for recovery. An uncertain model call needs a separate decision.</p>'+button('recover','Recover checkpoint')+'</section>':''}
    ${run.forkParent?.changed?'<p>Correction of <span class="mono">'+esc(run.forkParent.id.slice(0,10))+
      '</span> · Changed '+esc(run.forkParent.changed.join(', '))+'. Original approvals stay with the original.</p>'+
      button('compareInputs','Compare inputs')+button('showOriginal','Open original run','link')+
      (['failed','rejected'].includes(run.status)&&!hold&&!acting?button('reviseInputs','Revise correction…'):''):
      run.forkParent?'<p>Forked from '+esc(run.forkParent.node)+' · '+esc(run.forkParent.id)+'. Earlier values were copied. Approvals start fresh.</p>'+button('showOriginal','Open original run'):''}
    ${run.forkPending?'<p class="stepHelp">Studio will check the original run link on the next refresh.</p>':''}
    ${run.forkWarning?'<p role="alert">'+esc(run.forkWarning)+'</p>':''}
    ${run.hasRoadmap&&!run.needsBaseline?button('runPlanOpen','Inspect work list') : ''}
    ${run.workerWarning?'<p role="alert" class="bad">'+esc(run.workerWarning)+'</p>':''}
    ${result?'':bar}
    ${!run.recoveryReview?.separateHold&&run.inputs&&Object.keys(run.inputs).length?button('recordedInputs','Starting inputs','quiet'):''}
    ${run.setupCorrection===true&&run.status==='waiting'&&!run.workerWarning&&!acting?button('editSetup','Stop & edit setup…','raised'):''}
    ${run.correctInputs&&!hold&&!acting&&!run.workerWarning?button('correctInputs','Correct inputs…'):''}
    ${canReplay?(hold?'<p class="stepHelp">'+esc(hold)+'</p>':button('runAgain','Edit inputs & run again','raised')):''}
    ${draining?'<p>Pausing after the current steps finish…</p>':run.status==='paused'&&!run.needsRecovery?'<p class="stepHelp">Step starts one ready step or one review criterion. Resume continues all ready branches.</p>':''}
    ${state?`<hr><div class="row"><h3 class="grow stepPath" id="stepPath" tabindex="-1">${esc(runNode)}</h3>${badge(visibleStatus(runNode))}</div>
      ${visibleStatus(runNode)==='pending'?'<p class="stepHelp" id="stepWait">'+esc(pendingReason(runNode))+'</p>':''}
      ${pinned(current())?nestedButtons():''}
      ${incomingEvidence()}
      ${forkable(runNode)?button('forkStep','Fork from this step…'):''}
      ${state.error?'<pre class="bad">'+esc(typeof state.error==='string'?explain(state.error):json(state.error))+'</pre>':''}
      <div class="row wrap runControls">${actions.map(commandButton).join('')}</div>
      ${typeof RunRepair!=='undefined'?RunRepair.choices(run,runNode):''}
      ${globalThis.Smith&&state.status==='failed'?button('askSmith','Ask Smith','raised'):''}
      ${state.inputIssue?'<p>Nothing ran. Edit an earlier result or use Edit inputs &amp; run again. To change the code, return to the editor.</p>':''}
      ${info?RunInspector.view(state,info):''}
      ${setup}<details id="stateData"><summary>Cog evidence</summary>${showData(state)}</details>`:''}
    <hr><div class="caps">Execution</div><div class="executionList">
    ${ids.map((id,i)=>`<button class="item ${runNode===id?'active':''}" id="state${i}" title="${esc(id)}"><span class="grow cut">${esc(run.trace[id].label)}<br><small>${esc(id)}</small></span>${badge(visibleStatus(id))}</button>`).join('')}
    </div><hr><details id="events"><summary>Events · ${run.events.length}</summary>${showData(run.events)}</details>
    <details id="inputs"><summary>Inputs and grants</summary>${showData({inputs:run.inputs,grants:run.grants})}</details>
    ${exportControls()}
    ${button('allRuns','All runs')}`;
  if(run.status==='halted') HaltUI.bindRun(run);
  if($('agentReconnect')) click('agentReconnect',()=>AgentResources.reconnect(run));
  if($('mcpDisconnect')) click('mcpDisconnect',()=>AgentResources.disconnect(run));
  RunInspector.bind(info);
  if($('askSmith')) click('askSmith',()=>Smith.open());
  globalThis.AttemptHistory?.bind(run,runNode);
  globalThis.AgentTools?.bind(run);
  globalThis.SourceDesk?.bind(run);
  if(typeof DynamicReview!=='undefined') DynamicReview.bindPanel(run);
  if(typeof RunRepair!=='undefined') RunRepair.bind(run,runNode);
  if(typeof RunOutputs!=='undefined') RunOutputs.bind(run);
  if($('forkStep')) click('forkStep',forkDialog);
  if($('showOriginal')) click('showOriginal',()=>openRun(run.forkParent.id));
  if($('correctInputs')) click('correctInputs',()=>RunLookup.correct());
  if($('compareInputs')) click('compareInputs',()=>RunLookup.correct(true));
  if($('reviseInputs')) click('reviseInputs',()=>RunLookup.correct(true,true));
  if($('runAgain')) click('runAgain',runAgain);
  if($('editSetup')) click('editSetup',()=>actionDialog('cancel',false,undefined,true));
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
  tab='runs';
  if(snapshot||!$('runRows')) renderPanel();
  if(!snapshot){
    const list=$('runRows'),stamp=RunInspector.beginRead();
    const refresh=$('reload');
    refresh.setAttribute('aria-busy','true');
    refresh.textContent='Checking…';
    refresh.request=stamp;
    try{
      const pending=await api('inbox',{});
      if(tab==='runs'&&!snapshot&&list===$('runRows')) RunInspector.receive(pending,stamp);
    }catch(error){
      if(tab!=='runs'||snapshot||list!==$('runRows')||refresh.request!==stamp) return;
      $('runWarning').textContent='Unable to refresh. The list may be out of date.';
      throw error;
    }finally{
      if(refresh.request===stamp){
        refresh.removeAttribute('aria-busy');
        refresh.textContent='Refresh';
      }
    }
  }
}
function mode(list){
  if(list) globalThis.CanvasRoom?.leaveScope();
  outline=list;
  render();
  focusSelection();
}
function key(e){
  if(document.body.inert){e.preventDefault();return;}
  if($('modal').open||$('sourcePanel')?.open||drag&&e.key!=='Escape') return;
  const cmd=e.metaKey||e.ctrlKey,k=e.key.toLowerCase();
  const input=e.target.matches('input,textarea,select');
  if(!cmd&&!e.altKey&&!e.isComposing&&globalThis.CanvasRoom?.key(e,k,input)) return;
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
  if(inGraph&&!locked&&index!==undefined&&(k==='contextmenu'||(k==='f10'&&e.shiftKey)))
    return CycleEditor.actions(e,null,Number(index));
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
  if((k==='enter'||k===' ')&&globalThis.CanvasRoom?.expanded&&inGraph&&typeof focused==='number'){
    e.preventDefault();
    return CanvasRoom.inspect(focused);
  }
  if((k==='enter'||k===' ')&&id&&!outline){
    e.preventDefault();
    if(snapshot&&continueCard(id)) return;
    select(id);
    if(globalThis.CanvasRoom?.expanded) return CanvasRoom.inspect(id);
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
  if((dirty()||GraphLibrary.hasBuilderDraft())&&!confirm('Discard the current edits and open a blank graph?')) return;
  loadGraph(empty());
  $('intent').focus();
}
function welcome(){
  const hasDraft=()=>!!(dirty()||GraphLibrary.hasBuilderDraft()||locked||snapshot||parents.length||preparingBuilder||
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
      bootstrap().catch(()=>notify('Imported. Reopen Library to refresh the list.'));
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
    add('Cycle','Open Library',libraryModal,$('library').disabled,'Saved Cycles, Cogs and examples');
    if(globalThis.StudioDashboard)add('Cycle','Open my dashboard',()=>StudioDashboard.show(),!root||preparingBuilder||$('send').disabled,'Pinned Cycles and run updates');
    add('Cycle','New Cycle',blankGraph,!root);
    add('Cycle','Make a copy',()=>GraphLibrary.duplicate(),$('saveAs').disabled,'Keep the original','⇧⌘S');
    add('Explore','Package sources',()=>Catalog.open(),!root,'Studio starters and private catalogs');
    add('Explore','Store preview',()=>Catalog.open({storeOnly:true}),!root,'Browse offline packages');
    add('Workspace','Schedules',showSchedules,!root,'View and manage triggers');
    add('Workspace','Imported Cycles and history',()=>ImportedCycles.show(),!root,'Inspect archived files and inactive schedules');
    add('Workspace','Import Markdown',importLegacy,!root,'Bring an older Cycle into Studio');
    add('Explore','Try an Agent layout',()=>LayoutTour.show(),!root,'Offline example · no model calls');
    add('Edit','Add Cog',palette,locked,'','N');
    actions.push({group:'Edit',label:'Add Script',detail:'Bash or Python · runs as your Mac user',
      keywords:['bash','python','shell','program'],run:()=>newNode('program'),
      disabled:locked||!!snapshot||saving||CycleEditor.active()});
    actions.push({group:'Edit',label:'Add API call',detail:'Map an HTTPS request and try a sample response',
      keywords:['http','GET','POST','endpoint','rest','request','webhook'],run:()=>newNode('api'),
      disabled:locked||!!snapshot||saving||CycleEditor.active()});
    actions.push({group:'Edit',label:'Add Dynamic Cycle',detail:'Review a new plan for each input',
      keywords:['folder','PRD','generator'],run:()=>newNode('dynamic'),
      disabled:locked||!!snapshot||saving||CycleEditor.active()});
    actions.push({group:'Edit',label:'Add Halt',detail:'Stop the entire run, even from a nested Cycle',
      keywords:['stop','soft','hard','end'],run:()=>newNode('halt'),
      disabled:locked||!!snapshot||saving||CycleEditor.active()});
    add('Edit','Add Loop',()=>chooseChild('repeat'),locked||saving||CycleEditor.active(),'Repeat a Cycle with its previous result');
    if(globalThis.Smith&&$('askSmith')) add('Explore','Ask Smith',()=>Smith.open(),false,'Explain the selected Cog');
    add('Edit','Go to Smith',()=>{globalThis.BuilderDock?.open();$('intent').focus();},locked);
    add('Edit','Arrange Cycle',arrangeGraph,$('arrange').disabled,'Align Cogs by dependency');
    if(globalThis.CanvasRoom?.available()) add('Edit',CanvasRoom.expanded?'Restore workspace':'Maximize canvas',CanvasRoom.toggle,false,'','M');
    add('Edit','Fit Cycle',fit,false,'','F');
    if(loopButton()) add('Cycle','Review loop limits',reviewLoops,false,'Expanded steps, iterations and model turns');
    add('Cycle','Validate',validate);
    if(globalThis.Rehearsal) add('Cycle','Try safely',()=>Rehearsal.open(),!Rehearsal.available(),'Local rehearsal without starting a run');
    add('Cycle','Run',startDialog,$('start').disabled,'Review inputs and permissions');
    add('Cycle','Save',save,$('save').disabled,'','⌘S');
    add('Workspace','Show runs',showRuns);
    add('Workspace','Open Inbox',Inbox.show,false,'Pending decisions','⌘I');
    add('Edit',locked?'View JSON':'Edit JSON',jsonModal);
    add('Workspace','Appearance',()=>$('appearance').click(),!$('appearance'),'Theme, contrast and motion');
    add('Workspace','Settings',providerSettings,!root,'Provider and usage','⌘,');
    add('Explore','Keyboard shortcuts',shortcuts);
    return {actions,nodes:graph.nodes,selectNode:selectMatch};
  });
}

function shortcuts(){
  modal('Keyboard shortcuts','<pre>⌘ K          Find commands and Cogs\n⌘ I          Decision inbox\n⌘ S          Save Cycle\n⇧ ⌘ S        Save As…\n⌘ ,          Settings\n⌘ Z          Undo\n⇧ ⌘ Z        Redo\nN            Add Cog\nO            Canvas or outline\nM            Maximize canvas or restore workspace\nF            Fit Cycle\n+ / −        Zoom\nArrows       Move Cog or browse outline\n⇧ Arrows     Move 10 pixels\nShift F10    Step actions or fork a completed local step\nDelete       Remove selection\nEsc          Close floating panel, cancel or deselect</pre><p>Drag the background or scroll to pan. Pinch to zoom. Drag an output onto a Cog, or use Connect in the inspector. Drag the input end of a selected wire to move it.</p>');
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
  globalThis.NodeDrawer?.init();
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
    if(composerMode===$('mode').value)return;
    if($('send').disabled||((proposal||builderUpdate||globalThis.BuilderSteering?.has())&&
      !confirm('Switch Smith and discard this discussion and pending proposal? Your draft and unsent text will stay. Cancel to keep a conversation copy first.'))){
      $('mode').value=composerMode;
      return;
    }
    builderEpoch++;builderUpdate=null;
    providerDefault=$('mode').value;
    updateComposer();
    messages=[];proposal=null;thread();$('thread').hidden=true;
    globalThis.BuilderSteering?.sync();
  };
  $('ask').onsubmit=guard(build);
  click('reviewSend',e=>build(e,true));
  click('providerSettings',providerSettings);
  $('intent').oninput=builderInput;
  $('intent').onkeydown=e=>{
    if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){
      e.preventDefault();
      if(!e.repeat&&!globalThis.BuilderSteering?.enter()) $('ask').requestSubmit();
    }
  };
  $('panel').onclick=e=>{Returns.activate(e);};
  $('outline').onclick=e=>{
    if(Returns.activate(e)) return;
    const el=e.target.closest('button');
    if(snapshot&&el?.dataset.node&&continueCard(el.dataset.node)) return;
    if(el?.dataset.node&&CycleEditor.toggle(el.dataset.node)) return;
    if(el){select(el.dataset.node??Number(el.dataset.edge));focusSelection();}
  };
  const stage=$('stage');
  // Assistive activation can send click without pointerdown. A pointer press
  // already replaced the original card, so it cannot bubble from that card.
  stage.onclick=guard(e=>{
    if(!snapshot||drag||outline) return;
    const id=e.target.closest('[data-node]')?.dataset.node;
    if((e.detail===0||e.target.closest('[data-continue-run]'))&&continueCard(id)) return;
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
  if(!globalThis.CanvasRoom) window.addEventListener('resize',fit);
  window.addEventListener('beforeunload',e=>{
    const root=snapshot||{graph,saved,parents};
    if(inspectorDraft||hasJsonDraft()||Inbox.dirty()||[root,...root.parents].some(c=>!c.locked&&JSON.stringify(c.graph)!==c.saved)){
      e.preventDefault();e.returnValue='';
    }
  });
  Recovery.init();
  globalThis.BuilderComposer?.init();
  render();
  Inbox.init();CycleEditor.init();
  globalThis.CanvasRoom?.init();
  ActivityController.start($('activity'));
  const rev=revision,scope=epoch;
  bootstrap().then(async data=>{
    if(data.hasCogShelf) await globalThis.CogShelf?.reload();
    if(scope!==epoch||rev!==revision||jsonDrafts.has(past)||$('intent')?.value?.trim()||proposal) return;
    if(data.reviewDigest){
      const valid=()=>scope===epoch&&rev===revision&&!$('modal').open&&reviewWindowFree();
      const receipt=valid()&&await checkCycleFile(JSON.stringify(data.graphs[0]),data.reviewDigest,valid);
      if(!receipt||!valid()) return notify('The Cycle did not open. Keep this work and review the file in a fresh window.');
      loadGraph(receipt.graph,false,false);
      showReviewedCycle(receipt,true);
      return;
    }
    loadGraph(library[0]||empty());
    if(data.openInbox&&!$('modal').open) return Inbox.show();
  }).catch(error=>notify(error.message));
}
init();
