'use strict';
// The name is a browsing aid. Opening, pinning and updating always use an
// individual snapshot. Grouping by name never declares a successor.
const GraphLibrary=(()=>{
  let sources=[];
  const titles={unknown:'Source unavailable',file:'Opened file',saved:'Saved here',example:'Examples',pinned:'In this graph'};
  const key=name=>name.normalize('NFKC').toLowerCase().trim();
  const localTime={year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',second:'2-digit'};
  const seconds=new Intl.DateTimeFormat(undefined,localTime);
  const milliseconds=new Intl.DateTimeFormat(undefined,{...localTime,fractionalSecondDigits:3});
  const stamp=t=>(t%1000?milliseconds:seconds).format(t);
  const singular=(count,term)=>count+' '+term+(count===1?'':'s');
  const versionOrder=new Intl.Collator('en',{numeric:true});
  const inputs=g=>g.nodes.filter(n=>n.kind==='input');
  const outputs=g=>g.nodes.filter(n=>n.kind!=='halt'&&!g.edges.some(e=>e.from===n.id));
  function usesModel(g){
    return g.nodes.some(n=>n.kind==='agent'||n.kind==='review'||
      (n.kind==='dynamic'&&(n.config.generator==='agent'||n.config.allowInference))||
      (n.kind==='human'&&['guided','adaptive'].includes(n.config.form?.mode))||
      (pinned(n)&&n.config.limit!==0&&g.packages[n.config.pin]&&usesModel(g.packages[n.config.pin])));
  }
  // A normal editable, pinned Cycle. This never creates a separate library record.
  function checklist(){
    const names=new Set([graph.name,...parents.map(p=>p.graph.name),...library.map(g=>g.name),
      ...Object.values(graph.packages).map(g=>g.name)]);
    let name='Add a checklist item';
    for(let i=2;names.has(name);i++)name='Add a checklist item '+i;
    return {...empty(),name,nodes:[
      {id:'list',label:'Current checklist',kind:'input',x:60,y:160,out:'text',config:{}},
      {id:'updated',label:'Add a blank item',kind:'script',x:380,y:160,out:'text',
        config:{op:'template',arg:'{list}\n- [ ]'}}
    ],edges:[{from:'list',to:'updated',port:'list',type:'text',when:'always'}]};
  }
  function features(g){
    let agents=0,gates=0,reviews=0;
    function walk(g){
      for(const n of g.nodes){
        if(n.kind==='human') gates++;
        if(n.kind==='agent') agents++;
        if(n.kind==='review') reviews++;
        if(pinned(n)&&n.config.limit!==0) walk(g.packages[n.config.pin]);
      }
    }
    walk(g);
    return [singular(g.nodes.length,'node'),agents?singular(agents,'agent'):'',
      reviews?singular(reviews,'review'):'',gates?singular(gates,'gate'):''].filter(Boolean).join(' · ');
  }
  function sourceAt(i){
    const pin=savedPins[i],info=sources[i];
    if(info&&contentID(info)&&(pin?pin===info.pin:info.origin!=='saved')) return info;
    // A partial source list can shift later entries. Only trust a saved pin match.
    if(pin&&contentID({pin})){
      const saved=sources.find(row=>row?.origin==='saved'&&row.pin===pin);
      if(saved) return saved;
    }
    return {pin:pin||'local-'+i,origin:'unknown'};
  }
  const unknownTime=-8640000000000001; // Below the earliest valid Date.
  function timeKey(entry){
    const t=entry.modified;
    return entry.origin==='saved'&&contentID(entry)&&Number.isSafeInteger(t)&&Math.abs(t)<=8640000000000000?
      t:unknownTime;
  }
  function missingSearch(g){
    // Match saved_graphs' narrow legacy exception and Python str.strip().
    // A failed write or a different validation error must never open a draft.
    return g.nodes.find(n=>
      ['script','check'].includes(n.kind)&&n.config?.op==='contains'&&
      typeof n.config.arg==='string'&&!/[^\p{White_Space}\u001c-\u001f]/u.test(n.config.arg));
  }
  // The drawer and Library share the validated Cog index. A saved Cycle with
  // the same name, or a package that calls itself a Cog, has no drawer powers.
  async function localIndex(data){
    const shelf=globalThis.CogShelf;
    const byPin=new Map(),warnings=[];
    if(!shelf?.metadata)return {byPin,warnings};
    const packages=api('library-origins',{}).catch(()=>null);
    if(data?.hasCogShelf||shelf.metadata().items.size)await shelf.reload();
    const local=shelf.metadata();
    if(local.error)warnings.push(local.error);
    const result=await packages;
    if(!result||result.unavailable)warnings.push('Some package sources could not be checked. Saved copies are still listed.');
    for(const info of result?.items||[]){
      if(!contentID(info))continue;
      if(!byPin.has(info.pin))byPin.set(info.pin,[]);
      byPin.get(info.pin).push(info);
    }
    return {byPin,warnings,cogs:local.items};
  }
  const isExample=entry=>entry?.origin==='example'||entry?.builtin===true;
  function description(item){
    return [item.source,item.registry,item.sourceID?.slice(0,12),item.namespace,item.name,'v'+item.version].filter(Boolean).join(' · ');
  }
  function originDetails(items){
    if(!items.length)return '';
    return '<details class="libOrigins"><summary>'+esc(items[0].source)+
      (items.length>1?' +'+(items.length-1):'')+' · Package source</summary>'+
      '<p>Local records only. Check the source for updates.</p>'+
      items.map(item=>'<p><bdi>'+esc(description(item))+'</bdi>'+
        (item.sourceID?'<br>Source ID <code>'+esc(item.sourceID)+'</code>':'')+
        '<br>Package ID <code>'+esc(item.digest)+'</code></p>').join('')+'</details>';
  }
  function scope(g){
    const effects=new Set(),pins=[];
    let count=0;
    function inspect(item,nested){
      for(const n of item.nodes){
        count++;
        const c=n.config||{};
        if(n.kind==='program')effects.add('Local Script');
        if(n.kind==='api')effects.add(c.mock?'Sample API':'Live API');
        if(n.kind==='human')effects.add('Your decision');
        if(n.kind==='dynamic')effects.add('Generated plan');
        if(n.kind==='halt'&&nested||n.kind==='dynamic'&&c.allowHalt)effects.add('Can stop parent');
        if(!pinned(n))continue;
        const child=item.packages?.[c.pin];
        pins.push({label:n.label,child,pin:c.pin});
        if(child&&c.limit!==0)inspect(child,true);
      }
    }
    inspect(g,false);
    if(usesModel(g))effects.add('Model access');
    return {effects:[...effects].join(' · ')||'No model calls',pins,count};
  }
  function overview(entry){
    const {g,packages,cog,storeCog,sample}=entry;
    const {effects,pins,count}=scope(g);
    const example=isExample(entry)&&sample;
    const output=example&&typeof sample.expected==='string'&&sample.inputs;
    const spec=cog?{step:g.nodes.find(n=>n.kind===cog.kind),inputs:g.edges.map(e=>({
      port:e.port,type:e.type,when:e.when,required:!!g.nodes.find(n=>n.id===e.from)?.config.required}))}:null;
    const uses=pins.length?'<details class="libPins"><summary>'+g.nodes.length+' visible steps · '+count+
      ' including nested steps</summary><small>Each definition counts once per use, before repeats.</small>'+
      '<div id="libPinList"></div></details>':'';
    const demo=output?'<div class="libExample"><strong>Example input</strong><code>'+esc(JSON.stringify(Object.values(sample.inputs)[0]))+
      '</code><strong>Expected result</strong><samp>'+esc(sample.expected)+'</samp></div>':'';
    const resources=cog?'<div class="libResources"><strong>Inputs and result</strong><pre>'+esc(CogShelf.describe(spec))+
      '</pre><strong>Setup</strong><pre>'+esc(CogShelf.requirements(spec))+
      '</pre></div>':'';
    const setup=storeCog&&!cog?'<p>This package opens as a Cycle. To reuse it, add it as a pinned Cycle.</p>':'';
    function bindPins(){
      const list=$('libPinList');
      if(!list)return;
      const details=list.parentNode;
      details.ontoggle=()=>{
        list.innerHTML=details.open?pins.map(({label,child,pin})=>'<p>'+esc(label)+' · '+
          (child?esc(child.name+' v'+child.version):'Missing')+'<br><code>'+esc(pin)+'</code></p>').join(''):'';
      };
    }
    return {spec,bindPins,effects,html:demo+uses+
      (example&&example.help?'<p>'+esc(example.help)+'</p>':'')+resources+originDetails(packages)+setup};
  }
  function index(kind,meta={byPin:new Map()}){
    const unique=new Map();
    function add(g,info,i){
      if(unique.has(info.pin)) return;
      const ins=inputs(g),outs=outputs(g),same=ins.length===1&&outs.length===1&&ins[0].out===outs[0].out;
      const missing=missingSearch(g);
      const packages=meta.byPin.get(info.pin)||[];
      const candidate=info.origin==='saved'&&meta.cogs?.get(info.pin);
      const cog=candidate&&candidate.name===g.name&&candidate.version===g.version&&g.nodes.some(n=>n.kind===candidate.kind)
        ?candidate:null;
      const storeCog=packages.some(row=>row.kind==='cog');
      const section=cog||storeCog?'cog':info.origin;
      const family=JSON.stringify([section==='cog'?(cog?.kind||'package'):'cycle',key(g.name)]);
      const role=cog?CogShelf.category(cog.kind)+' Cog':storeCog?'Packaged Cog':'';
      const entry={...info,g,i,ins,outs,same,missing,packages,cog,storeCog,section,family,role,
        stats:role||features(g)+(missing?' · Needs search text':'')};
      entry.text=key([g.name,cog?CogShelf.terms(cog):role||'Cycle',...packages.flatMap(row=>[description(row),row.digest,row.sourceID]),g.version,'v'+g.version,contentID(entry),titles[entry.origin],isExample(info)?info.sample?.summary:'',
        ...g.nodes.flatMap(n=>[n.id,n.label,n.kind,n.out])].join(' '));
      unique.set(info.pin,entry);
    }
    if(kind){
      for(const [pin,g] of Object.entries(graph.packages)) add(g,{pin,origin:'pinned'},unique.size);
    }
    const offset=unique.size;
    library.forEach((g,i)=>add(g,sourceAt(i),offset+i));
    return [...unique.values()].sort((a,b)=>Number(b.origin==='pinned')-Number(a.origin==='pinned')||
      timeKey(b)-timeKey(a)||a.i-b.i);
  }

  function chart(g){
    const frame=(label,body)=>`<svg class="miniGraph" role="img" aria-label="${label}" viewBox="0 0 310 102">${body}</svg>`;
    const note=message=>frame(message,`<text x="155" y="55" text-anchor="middle">${message}</text>`);
    const unavailable=()=>note('Preview unavailable');
    if(!Array.isArray(g?.nodes)||!Array.isArray(g.edges)) return unavailable();
    const {nodes,edges}=g;
    if(!nodes.length) return edges.length?unavailable():note('No steps');
    const counts=nodes.length+' '+(nodes.length===1?'step':'steps')+' · '+
      edges.length+' '+(edges.length===1?'connection':'connections');
    // Use counts instead of showing an incomplete graph.
    if(nodes.length>18||edges.length>24) return note(counts);
    const points=new Map();
    for(const n of nodes){
      if(typeof n?.id!=='string'||!n.id||points.has(n.id)) return unavailable();
      points.set(n.id,{parents:[],input:n.kind==='input',final:true});
    }
    for(const e of edges){
      const a=points.get(e?.from),b=points.get(e?.to);
      if(!a||!b) return unavailable();
      a.final=false;
      b.parents.push(a);
    }
    // Place steps by dependency, even when their canvas positions coincide.
    const pending=new Set(points.values()),columns=[];
    while(pending.size){
      const ready=[...pending].filter(p=>p.parents.every(a=>!pending.has(a)));
      if(!ready.length) return unavailable();
      if(ready.length>6||columns.length>=12) return note(counts);
      columns.push(ready);
      for(const p of ready) pending.delete(p);
    }
    const gap=Math.min(86,272/Math.max(1,columns.length-1));
    const pitch=Math.min(27,84/Math.max(...columns.map(c=>c.length)));
    const w=Math.floor(Math.min(24,gap*.56,pitch)),h=Math.round(w*.64);
    columns.forEach((column,i)=>column.forEach((p,j)=>{
      p.x=Math.round(155+gap*(i-(columns.length-1)/2));
      p.y=Math.round(54+pitch*(j-(column.length-1)/2));
    }));
    const skips=edges.filter(e=>points.get(e.to).x-points.get(e.from).x>gap+1);
    if(skips.length>2) return note(counts);
    const wires=edges.map(e=>{
      const a=points.get(e.from),b=points.get(e.to),mid=(a.x+b.x)/2;
      // Route long connections outside the intermediate steps.
      const route=b.x-a.x>gap+1
        ?`H${a.x+w/2+4} V${skips[0]===e?6:99} H${b.x-w/2-4} V${b.y} H${b.x}`
        :`C${mid} ${a.y} ${mid} ${b.y} ${b.x} ${b.y}`;
      return `<path d="M${a.x} ${a.y} ${route}"/>`;
    }).join('');
    const boxes=[...points.values()].map(p=>
      `<rect class="${p.final?'terminal':'step'}" x="${p.x-w/2}" y="${p.y-h/2}" width="${w}" height="${h}" rx="${p.input?h/2:3}"/>`).join('');
    return frame(counts,wires+boxes);
  }

  function contentID({pin}){
    return typeof pin==='string'&&/^[0-9a-f]{64}$/.test(pin)?pin:'';
  }
  function sourceLabel(entry){
    const {origin}=entry,id=contentID(entry);
    const known=typeof origin==='string'&&Object.prototype.hasOwnProperty.call(titles,origin);
    const source=known&&(id||origin!=='saved')?titles[origin]:'Source unavailable';
    return (entry.packages?.[0]?.source||source)+' · '+(id?'ID '+id.slice(0,12):'ID unavailable');
  }
  function modifiedLabel(entry){
    const time=timeKey(entry);
    return time!==unknownTime?'Modified '+stamp(time):'';
  }
  // Compare visible graph structure only. Never print labels, prompts or settings.
  function changes(before,after,inspectChild=true){
    const old=new Map(before.nodes.map(n=>[n.id,n])),parts=[],fields=new Set();
    const settings=(step,skip)=>Object.fromEntries(Object.entries(step.config||{}).filter(([k])=>k!=='pin'&&k!==skip));
    let added=0,pins=0,childChange;
    for(const n of after.nodes){
      const prior=old.get(n.id);
      if(!prior){added++;continue;}
      old.delete(n.id);
      if(n.kind!==prior.kind||n.out!==prior.out) fields.add('Step types');
      if(n.label!==prior.label) fields.add('Labels');
      if(n.x!==prior.x||n.y!==prior.y) fields.add('Layout');
      if(pinned(n)&&pinned(prior)&&n.config.pin!==prior.config.pin){
        pins++;
        const a=before.packages?.[prior.config.pin],b=after.packages?.[n.config.pin];
        if(inspectChild&&pins===1&&a&&b){
          if(a.name!==b.name) childChange='Different Cycle name';
          else{
            const category=changes(a,b,false)[0];
            childChange=category==='Pinned Cycle changed'?'Nested pin':category?.replace(/ changed$/,'');
          }
        }
      }
      if(n.kind===prior.kind){
        const search=['check','script'].includes(n.kind)&&n.config.op==='contains'&&prior.config.op==='contains';
        const skip=n.kind==='review'?'criteria':search?'arg':null;
        if(skip&&!equal(n.config[skip],prior.config[skip])) fields.add(search?'Search text':'Review criteria');
        if(!equal(settings(n,skip),settings(prior,skip))) fields.add('Step settings');
      }
    }
    if(added) parts.push(singular(added,'step')+' added');
    if(old.size) parts.push(singular(old.size,'step')+' removed');
    if(!equal(before.edges,after.edges)){
      const byPort=g=>new Map(g.edges.map(e=>[JSON.stringify([e.to,e.port]),e]));
      const a=byPort(before),b=byPort(after);
      const reordered=a.size===b.size&&[...a].every(([k,e])=>equal(e,b.get(k)));
      fields.add(reordered?'Connection order':'Connections');
    }
    if(!added&&!old.size&&before.nodes.some((n,i)=>n.id!==after.nodes[i].id)) fields.add('Step order');
    if(before.version!==after.version) fields.add('Version');
    if(pins) parts.unshift(pins===1?'Pinned Cycle changed'+(childChange?' ('+childChange+')':''):
      'Pinned Cycles changed in '+singular(pins,'step'));
    for(const field of fields) parts.push(field+' changed');
    return parts;
  }
  function summary(parts){
    if(!parts.length) return 'Different snapshot IDs';
    return parts.slice(0,2).join(' · ')+(parts.length>2?' · +'+(parts.length-2)+' more':'');
  }
  function equal(a,b){
    if(a===b) return true;
    if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b)) return false;
    return Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>
      Object.prototype.hasOwnProperty.call(b,k)&&equal(a[k],b[k]));
  }
  // Work from the full, newest-first library, independently of search. Only
  // compare with strictly older file times. Neither names nor times prove lineage.
  function historyFor(entries){
    const earlier=new Map(),names=new Map(),versions=new Map(),cache=new Map();
    const nameKey=it=>JSON.stringify([it.family,it.g.name]);
    const versionKey=it=>JSON.stringify([nameKey(it),it.g.version]);
    for(let i=entries.length-1;i>=0;){
      const end=i,time=timeKey(entries[i]);
      while(i>=0&&timeKey(entries[i])===time) i--;
      if(time===unknownTime) continue;
      for(let j=end;j>i;j--){
        const item=entries[j];
        earlier.set(item,versions.get(versionKey(item))||names.get(nameKey(item)));
      }
      for(let j=end;j>i;j--){
        const item=entries[j];
        versions.set(versionKey(item),item);
        names.set(nameKey(item),item);
      }
    }
    return entry=>{
      const base=earlier.get(entry);
      if(!base) return null;
      if(!cache.has(entry)) cache.set(entry,{base,text:summary(changes(base.g,entry.g))});
      return cache.get(entry);
    };
  }
  // Use one native radio group for the whole result set when a menu would
  // conceal close saves. A time tie says nothing about which was saved first.
  function snapshotChoices(entry,group,history){
    if(group.length<2) return '';
    const minutes=new Set(),times=new Map();
    let collision=false;
    for(const item of group){
      if(timeKey(item)===unknownTime) continue;
      const minute=JSON.stringify([item.g.name,item.g.version,Math.floor(item.modified/60000)]);
      if(minutes.has(minute)) collision=true;
      minutes.add(minute);
      times.set(item.modified,(times.get(item.modified)||0)+1);
    }
    if(!collision) return '';
    const choice=(it,i)=>{
      const dated=timeKey(it)!==unknownTime;
      const title=[it.g.name===entry.g.name?'':it.g.name,'v'+it.g.version,
        it.origin==='saved'&&dated?stamp(it.modified):titles[it.origin]||titles.unknown].filter(Boolean).join(' · ');
      const change=history(it);
      const notes=[it.missing?'Needs search text':'',
        dated&&times.get(it.modified)>1?'Same time, order unknown':'',
        change?.base.g.version===it.g.version?change.text:''].filter(Boolean);
      return '<label><input type="radio" name="savedSnapshot" id="snapshotChoice'+i+
        '" value="'+it.i+'"'+(it===entry?' checked':'')+'><span><strong>#'+(i+1)+'</strong> · '+
        esc(title)+(notes.length?'<small>'+esc(notes.join(' · '))+'</small>':'')+'</span></label>';
    };
    const comparison=history(entry);
    const other=comparison?.base||group.find(it=>it!==entry&&it.g.name===entry.g.name&&it.g.version===entry.g.version);
    const details=it=>'<code>'+esc(contentID(it))+'</code>'+
      (timeKey(it)!==unknownTime?'<small>'+esc(new Date(it.modified).toISOString())+'</small>':'');
    const number=it=>'#'+(group.indexOf(it)+1);
    const reference=it=>group.includes(it)?number(it):'v'+esc(it.g.version)+' · '+esc(stamp(it.modified));
    return '<fieldset class="snapshotChoices"><legend>Choose a snapshot</legend><div id="snapshotOptions">'+
      group.map(choice).join('')+'</div></fieldset>'+
      (comparison?'<div class="snapshotChange">'+esc(comparison.text)+
        '<small>'+number(entry)+' compared with '+reference(other)+'</small></div>':'')+
      (contentID(entry)?'<details class="graphID"><summary>Full snapshot ID'+(other?'s':'')+'</summary>'+
        '<strong>Selected · '+number(entry)+'</strong>'+details(entry)+
        (other&&contentID(other)?'<strong>'+(comparison?'Compared with · ':'')+reference(other)+'</strong>'+details(other):'')+
        '</details>':'');
  }
  function provenance(entry,group,history){
    const id=contentID(entry),date=modifiedLabel(entry),comparison=history(entry);
    const option=it=>{
      const change=history(it);
      const label=['v'+it.g.version,it.missing?'Needs search text':'',
        change?.base.g.version===it.g.version?change.text:'',
        timeKey(it)!==unknownTime?stamp(it.modified):'',sourceLabel(it)].filter(Boolean).join(' · ');
      return '<option value="'+esc(it.i)+'" '+(it===entry?'selected':'')+'>'+esc(label)+'</option>';
    };
    const version=group.length>1?
      '<label>Choose a snapshot<select id="versionPick">'+group.map(option).join('')+'</select></label>':
      '<div class="singleVer"><strong>v'+esc(entry.g.version)+'</strong><small>'+esc(sourceLabel(entry))+'</small></div>';
    const base=comparison?.base;
    const details=it=>'<code>'+esc(contentID(it))+'</code>'+
      (timeKey(it)!==unknownTime?'<small>'+esc(new Date(it.modified).toISOString())+'</small>':'');
    return version+(date?'<small>'+esc(date)+'</small>':'')+
      (base?'<div class="snapshotChange">'+esc(comparison.text)+'<small>Compared with v'+esc(base.g.version)+
        ' · '+esc(stamp(base.modified))+' · ID '+esc(base.pin.slice(0,12))+'</small></div>':'')+
      (id?'<details class="graphID"><summary>Full snapshot ID'+(base?'s':'')+'</summary>'+
        (base?'<strong>Selected</strong>':'')+details(entry)+(base?'<strong>Compared with</strong>'+details(base):'')+
        '</details>':'');
  }

  function sample(digest){
    return digest?sources.find(it=>isExample(it)&&it.pin===digest)?.sample||null:null;
  }

  const hasBuilderDraft=()=>proposal||$('intent').value.trim()||
    (typeof builderUpdate!=='undefined'&&builderUpdate)||
    (typeof messages!=='undefined'&&(messages.length||globalThis.BuilderSteering?.has(messages)));

  async function show(kind='',exampleQuery='',placement,drawer=null){
    const before=epoch,rev=revision;
    // Ignore a late response if another dialog replaced this one.
    const previousContent=$('content').firstElementChild,wasOpen=$('modal').open;
    const data=await bootstrap();
    let meta=kind?{byPin:new Map(),warnings:[]}:await localIndex(data);
    if(previousContent!==$('content').firstElementChild||wasOpen!==$('modal').open) return;
    if(before!==epoch||rev!==revision||snapshot||(!kind&&parents.length)||locked) return;
    let entries=index(kind,meta),history=historyFor(entries);
    const removal=!kind&&globalThis.LibraryTrash;
    const repeat=kind==='repeat';
    const title=!kind?'Library':repeat?'Loop a Cycle':'Add a Cycle';
    const primary=!kind?'Edit Cycle':repeat?'Loop selected Cycle':'Add Cycle';
    const ids=kind?'child':'graph';
    const origins=kind?['all',...Object.keys(titles).filter(id=>entries.some(a=>a.origin===id))]:
      ['all','saved','cog','example',...['file','unknown'].filter(id=>entries.some(a=>a.origin===id))];
    const labels=kind?titles:{...titles,saved:'Cycles',cog:'Cogs'};
    let filter=drawer?'cog':exampleQuery&&!kind?'example':'all';
    const tabs=origins.map(id=>`<button data-filter="${id}" aria-pressed="${id===filter}">${labels[id]||'All'}</button>`).join('');
    modal(title,`<div class="row findGraphs"><div class="graphQuery grow">${icon('search',17)}
        <input id="graphSearch" type="search" placeholder="Name, version, step or ID…" aria-label="${kind?'Search Cycles':'Search Library'}" autocomplete="off" spellcheck="false"></div>
        ${kind?button('importChild','Import graph JSON…'):button('browseStore','Store…','quiet')+button('browseCatalog','Package sources…','quiet')+button('blank','New Cycle','raised')}</div>
      <div class="row graphSourcesBar"><div class="row wrap" id="graphFilters">${tabs}</div>
        ${!kind?'<label id="favoritesOnly"><input id="libFavorites" type="checkbox"> Favorite Cogs</label>':''}
        ${!kind&&!drawer&&globalThis.StudioDashboard?button('libraryDashboard','My dashboard','quiet'):''}
        ${removal?button('deletedGraphs','Deleted graphs','quiet'):''}</div>
      ${meta.warnings.length?'<p class="bad" role="status">'+esc(meta.warnings.join(' '))+'</p>':''}
      ${repeat?`<div class="loopHint">
        <p>Choose a Cycle with one input and one output of the same type. Start with 2 passes. In the Inspector, choose a fixed count or a stop condition for supported outputs.</p>
        <div class="row wrap">${button('loopStarter','Add checklist loop')}
          <small>Editable local example · Add one blank checkbox per pass. ${graph.nodes.length?'Connect a text value to start.':'Includes a title input.'}</small></div>
        </div>`:''}
      <div class="graphBrowser">
        <div class="graphResults">
          <p id="graphStatus" role="status" aria-atomic="true"></p>
          <div id="graphRows" role="listbox" aria-label="Library results"></div>
          ${button('resetFind','Clear search and filters')}
        </div>
        <section id="graphPreview" tabindex="0" aria-label="Selected graph"></section>
      </div>
      ${removal?'<div id="graphReceipt" hidden></div>':''}
      <div class="row graphFooter">${repeat?button('loopAction','Repeat a text action instead','quiet'):''}${!kind?button('pastCycles','Imports','quiet')+button('priorProposals','Local proposals','quiet')+button('inspectGraphArchive','Open evidence ZIP','quiet'):''}
        <span class="grow"></span>${removal?button('deleteGraph','Delete graph…','danger'):''}${!kind?button('copyListed','Make a Copy'):''}${button('openSelected',primary,kind?'primary':'raised')}
      </div>`);
    $('modal').classList.add('graphPicker');
    if(!kind&&!drawer&&globalThis.StudioDashboard&&$('libraryDashboard')){
      const owner=$('libraryDashboard');
      click('libraryDashboard',()=>{
        if(owner===$('libraryDashboard')&&$('modal').open)return StudioDashboard.show({fromLibrary:true});
      });
    }
    const search=$('graphSearch'),list=$('graphRows'),preview=$('graphPreview');
    let groups=[],chosen=null,active=0;
    const selections=new Map();
    function selected(group){
      if(!group) return null;
      const pin=selections.get(group[0].family);
      return group.find(it=>it.pin===pin)||group[0];
    }
    const status=$('graphStatus'),reset=$('resetFind');
    let compatible=entries.some(entry=>!repeat||entry.same);
    const alive=()=>search.isConnected&&$('modal').open&&before===epoch&&rev===revision;
    // Only the most recent choice in this selection can replace the dialog or edit the graph.
    let action=0;
    function begin(){
      const token=++action;
      return ()=>token===action&&alive()&&!$('content').querySelector?.('dialog[open]');
    }
    function ports(label,nodes){
      return `<div class="portList"><b>${label}</b><div>${nodes.slice(0,4).map(n=>
        `<span title="${esc(n.label)}">${esc(n.id)} <em>${esc(n.out)}</em></span>`).join('')}
        ${nodes.length>4?' +'+(nodes.length-4)+' more':''}</div></div>`;
    }
    function renderPreview(){
      ++action;
      const group=groups[active];
      const subject=chosen;
      const id=subject&&contentID(subject);
      const detail=subject&&!kind?overview(subject):null;
      const live=()=>alive()&&subject===chosen&&!!id&&!saving&&!locked&&!snapshot&&!parents.length;
      function claim(){
        const current=begin();
        return ()=>current()&&live();
      }
      $('openSelected').disabled=!chosen;
      if($('copyListed')) $('copyListed').disabled=!chosen;
      if(removal) $('deleteGraph').hidden=!!chosen?.cog||chosen?.origin!=='saved'||!contentID(chosen);
      if(!kind){
        $('openSelected').textContent=subject?.cog?'Design Cog':primary;
        if($('copyListed'))$('copyListed').hidden=!!subject?.cog;
      }
      if(!chosen){
        preview.innerHTML=!kind&&filter==='cog'&&!$('libFavorites')?.checked&&!search.value.trim()?
          '<p>Save an Agent or Transform from the Inspector, or design one here.</p>'+button('emptyCog','New Cog…','raised'):'';
        if($('emptyCog'))click('emptyCog',()=>alive()&&CogShelf.newDraft());
        return;
      }
      const {g,stats,ins,outs,origin,missing}=chosen;
      const row=list.querySelectorAll('button[role=option]')[active];
      row.querySelector('.entryStats').textContent=(chosen.cog?.favorite?'★ ':'')+stats;
      const choices=!kind&&snapshotChoices(chosen,group,history);
      const originText=choices&&modifiedLabel(chosen)?
        titles.saved+' · '+modifiedLabel(chosen)+' · #'+(group.indexOf(chosen)+1):sourceLabel(chosen);
      row.querySelector('.entryOrigin').textContent=originText;
      row.querySelector('strong').textContent=g.name;
      const badge=row.querySelector('.rowBadge');
      badge.className='rowBadge '+origin;
      badge.innerHTML=icon(origin==='pinned'?'cycle':'graph',17);
      const self=!!kind&&g.name===graph.name;
      const startIssue=kind?nestedStartIssue(g):'';
      status.textContent=singular(groups.length,'result')+'. Selected '+g.name+' v'+g.version+
        ', '+originText+(missing?'. Needs search text.':'')+(self?'. Choose a different graph name.':'')+(startIssue?' '+startIssue:'');
      preview.innerHTML=`<div class="libHeading"><h3>${esc(g.name)}</h3>${chosen.cog?
        '<button id="libStar" aria-label="Favorite this version" aria-pressed="'+chosen.cog.favorite+'">'+(chosen.cog.favorite?'★':'☆')+'</button>':''}</div>
        <p class="libScope">${esc(stats)}${detail?' · v'+esc(g.version)+' · '+esc(detail.effects):''}</p>
        ${chosen.cog?'<small id="libReadiness" role="status"></small>':''}
        ${group.length>1?choices||provenance(chosen,group,history):''}
        ${!kind&&id?'<div class="row wrap libActions">'+(chosen.cog?
          button('libInsert','Insert pinned Cog','primary')+button('libCopy','Add editable copy','raised')+button('libCreate','New Cog…','quiet'):
          missing?'':button('libRun','Prepare run…','primary'))+button('libHistory','View runs','quiet')+'</div>':''}
        ${chosen.cog?'<p class="libNote">A pin keeps this version. Changes to an editable copy stay in your Cycle.</p>':''}
        ${startIssue?'<p class="bad">'+esc(startIssue)+'</p>':repeat?`<p>Each pass sends <bdi>${esc(outs[0].label)}</bdi> back to <bdi>${esc(ins[0].label)}</bdi> for the next pass. The last output becomes the result.</p>
          ${usesModel(g)?'<p><strong>Each pass can use model allowance.</strong></p>':''}`:''}
        ${isExample(chosen)&&chosen.sample?.summary?`<p class="sampleSummary">${esc(chosen.sample.summary)}</p>`:''}
        ${missing?`<p class="bad">Fill in Text to find for “${esc(missing.label)}” before running.
          ${kind?'Open Library to repair this version before adding it.':'Choose Make a Copy to fix it without changing the original.'}</p>`:''}
        ${detail?.html||''}
        ${group.length===1?provenance(chosen,group,history):''}
        ${chosen.cog?'':chart(g)}
        ${kind?globalThis.HaltUI?.notice(g)||'':''}
        ${kind&&!outs.length?'<p class="bad">A nested Cycle needs an output besides Halt.</p>':''}
        ${chosen.cog?'':ports('In',ins)+ports('Out',outs)}
        ${self?'<p class="bad">This name matches the open graph. Choose another graph or make a copy with a different name.</p>':
          kind&&!startIssue?'<small>This version stays pinned until you choose to update it.</small>':''}`;
      $('openSelected').disabled=self||!!startIssue||!!(kind&&(missing||!outs.length));
      if(!kind&&id){
        detail.bindPins();
        const ready=()=>live()&&finishInspectorEdit()&&live();
        if($('libRun'))click('libRun',async()=>{
          const button=$('libRun');
          if(!ready()||button.disabled)return;
          const owns=claim();
          button.disabled=true;
          try{
            await showRunSheet(copy(g),null,null,false,{pin:id,current:()=>owns()&&button===$('libRun')});
          }finally{button.disabled=false;}
        });
        if($('libHistory'))click('libHistory',()=>{
          if(!ready())return;
          closeModal();
          return RunInspector.forVersion(id,g.name,g.version);
        });
        if(subject.cog){
          if($('libCreate'))click('libCreate',()=>live()&&CogShelf.newDraft());
          CogShelf.readiness(detail.spec,$('libReadiness'));
          click('libInsert',()=>live()&&CogShelf.useSaved(id,'starts',claim(),g));
          click('libCopy',()=>live()&&CogShelf.useSaved(id,'edit',claim(),g));
          click('libStar',async()=>{
            const star=$('libStar');
            if(!live()||star.disabled)return;
            star.disabled=true;
            try{
              const row=await CogShelf.favorite(id,!subject.cog.favorite);
              if(!alive())return;
              meta.cogs.set(id,row);
              const entry=entries.find(item=>item.pin===id);
              if(entry)entry.cog=row;
              if(!live())return;
              if($('libFavorites').checked&&!row.favorite){draw();search.focus();}
              else{renderPreview();$('libStar')?.focus();}
            }finally{star.disabled=false;}
          });
        }
      }
      function choose(e){
        const id=e.target.id;
        if($(id)!==e.target||!alive()) return;
        const next=group.find(it=>String(it.i)===String(e.target.value));
        if(!next) return;
        chosen=next;
        selections.set(chosen.family,chosen.pin);
        renderPreview();
        $(id).focus();
      }
      if(choices){
        const options=$('snapshotOptions');
        for(const input of options.querySelectorAll('input')) input.onchange=choose;
        const selectedInput=$('snapshotChoice'+group.indexOf(chosen));
        options.scrollTop=Math.max(0,selectedInput.offsetTop-options.clientHeight/2);
      }else if($('versionPick')) $('versionPick').onchange=choose;
    }
    function selectRow(i,focus=false){
      if(active!==i) preview.scrollTop=0;
      active=i;
      chosen=selected(groups[i]);
      const rows=[...list.querySelectorAll('button[role=option]')];
      rows.forEach((row,pos)=>{
        row.setAttribute('aria-selected',String(i===pos));
        row.tabIndex=i===pos?0:-1;
      });
      if(focus)rows[i]?.focus();
      renderPreview();
    }
    async function use(){
      if(!alive()||!chosen||$('openSelected').disabled) return;
      const {g}=chosen;
      if(kind) return addChild(g,kind,placement);
      if(chosen.cog){
        const subject=chosen;
        const current=begin();
        return CogShelf.useSaved(subject.pin,'design',()=>current()&&chosen===subject,g);
      }
      open(g);
    }
    function open(g){
      if(!alive()) return;
      ++action;
      if((typeof preparingBuilder!=='undefined'&&preparingBuilder)||$('send')?.disabled)
        throw Error('Wait for the proposal before opening a Cycle.');
      if((dirty()||hasBuilderDraft())&&!confirm('Close this draft and the conversation with Smith? Saved graphs stay in your library.')) return;
      closeModal();loadGraph(g||empty());
      if(!g)$('intent').focus();
    }
    function draw(){
      const tokens=key(search.value).split(/\s+/).filter(Boolean),found=new Map();
      for(const entry of entries){
        if((filter!=='all'&&entry.section!==filter&&!(filter==='example'&&isExample(entry)))||(!kind&&$('libFavorites')?.checked&&!entry.cog?.favorite)||
          (repeat&&!entry.same)||!tokens.every(t=>entry.text.includes(t))) continue;
        const family=entry.family;
        if(!found.has(family)) found.set(family,[]);
        found.get(family).push(entry);
      }
      const query=key(search.value);
      const rank=([entry])=>{
        const name=key(entry.g.name);
        return name===query?0:name.startsWith(query)?1:name.includes(query)?2:3;
      };
      groups=[...found.values()].sort((a,b)=>rank(a)-rank(b));
      list.innerHTML=groups.map(group=>{
        group.sort((a,b)=>versionOrder.compare(b.g.version,a.g.version)||timeKey(b)-timeKey(a));
        const item=selected(group),{g,stats,origin}=item,i=group[0].i;
        return `<button class="item libraryEntry" role="option" id="${ids}${i}">
          <span class="rowBadge ${origin}">${icon(origin==='pinned'?'cycle':'graph',17)}</span>
          <span class="grow"><strong>${esc(g.name)}</strong><small class="entryStats">${item.cog?.favorite?'★ ':''}${esc(stats)}</small><small class="entryOrigin">${esc(sourceLabel(item))}</small></span>
          <span class="versionTag">${group.length>1?group.length+' snapshots':'v'+esc(g.version)}</span></button>`;
      }).join('');
      list.scrollTop=preview.scrollTop=0;
      list.hidden=!groups.length;
      reset.hidden=!!groups.length||!compatible;
      if(!groups.length){
        status.textContent=compatible?'No matches. Try a different search or clear the filters.':
          repeat?'No compatible Cycles. Add the checklist loop or import a Cycle.':
          kind?'No Cycles available. Import a graph JSON file.':'No Cycles available. Choose New Cycle to start.';
      }
      list.querySelectorAll('button[role=option]').forEach((row,i)=>{
        row.onclick=()=>{if(i!==active)selectRow(i);};
        row.ondblclick=guard(use);
      });
      selectRow(0);
    }
    $('graphFilters').querySelectorAll('button').forEach(btn=>btn.onclick=()=>{
      filter=btn.dataset.filter;
      if($('libFavorites')&&filter!=='cog')$('libFavorites').checked=false;
      for(const other of btn.parentNode.children) other.setAttribute('aria-pressed',String(other===btn));
      draw();search.focus();
    });
    if($('libFavorites')){
      $('libFavorites').checked=!!drawer?.favorites;
      $('libFavorites').onchange=()=>{
        if($('libFavorites').checked){
          [...$('graphFilters').querySelectorAll('button')].find(b=>b.dataset.filter==='cog').click();
          $('libFavorites').focus();
        }else draw();
      };
    }
    click('resetFind',()=>{search.value='';$('graphFilters').firstElementChild.click();});
    search.oninput=draw;
    search.onkeydown=list.onkeydown=guard(async e=>{
      if(e.defaultPrevented||e.isComposing||e.metaKey||e.ctrlKey||e.altKey||e.shiftKey) return;
      const typing=e.target===search;
      if(e.key==='Escape'){
        if(typing&&!search.value) return;
        e.preventDefault();
        if(typing){search.value='';draw();}
        else search.focus();
        return;
      }
      if(!groups.length) return;
      if(e.key==='Enter'){
        e.preventDefault();
        if(!e.repeat) await use();
        return;
      }
      let next;
      if(e.key==='ArrowDown') next=typing?active:Math.min(active+1,groups.length-1);
      else if(e.key==='ArrowUp') next=Math.max(0,active-1);
      else if(!typing&&e.key==='Home') next=0;
      else if(!typing&&e.key==='End') next=groups.length-1;
      else return;
      e.preventDefault();
      selectRow(next,true);
    });
    click('openSelected',use);
    if(repeat){
      click('loopStarter',()=>alive()&&addChild(checklist(),'repeat',placement,graph.nodes.length?'':'Checklist title'));
      click('loopAction',()=>alive()&&newNode('loop','',null,placement));
    }
    if(kind) click('importChild',()=>pickFile(g=>alive()&&addChild(g,kind,placement)));
    else{
      for(const id of ['browseStore','browseCatalog','pastCycles','priorProposals','inspectGraphArchive','copyListed'])
        $(id)?.addEventListener?.('click',()=>++action,true);
      click('blank',()=>open());
      if($('browseStore')) click('browseStore',()=>{if(alive()&&!locked&&!snapshot&&!parents.length)return Catalog.open({storeOnly:true});});
      if($('browseCatalog')) click('browseCatalog',()=>{if(alive()&&!locked&&!snapshot&&!parents.length) return Catalog.open();});
      if($('pastCycles')) click('pastCycles',()=>ImportedCycles.show());
      click('priorProposals',proposalLibrary);
      click('inspectGraphArchive',ArchiveReader.open);
      click('copyListed',()=>{if(alive()&&chosen)duplicate(chosen.g,true);});
    }
    if(removal) removal.attach({
      alive,begin,current:()=>({chosen,group:groups[active]}),
      async refresh(subject,pin){
        const data=await bootstrap();
        if(!alive()) return;
        const updated=await localIndex(data);
        if(!alive())return;
        meta=updated;
        const y=list.scrollTop,scroll=$('modal').scrollTop,pos=active;
        if(chosen!==subject){subject=chosen;pin=null;}
        entries=index(kind,meta);
        compatible=!!entries.length;
        history=historyFor(entries);
        const savedRows=entries.filter(e=>e.origin==='saved');
        const wanted=savedRows.find(e=>e.pin===pin)||subject;
        if(wanted) selections.set(wanted.family,wanted.pin);
        draw();
        const keep=groups.findIndex(group=>group.some(e=>e.pin===wanted?.pin));
        const family=subject?groups.findIndex(group=>key(group[0].g.name)===key(subject.g.name)):-1;
        if(groups.length) selectRow(keep>=0?keep:family>=0?family:Math.min(pos,groups.length-1));
        list.scrollTop=y;
        $('modal').scrollTop=scroll;
        const current=list.querySelector('[aria-selected="true"]');
        if(current){
          const r=current.getBoundingClientRect(),bounds=list.getBoundingClientRect();
          if(r.top<bounds.top) list.scrollTop+=r.top-bounds.top;
          else if(r.bottom>bounds.bottom) list.scrollTop+=r.bottom-bounds.bottom;
        }
        if(data.warnings?.some(w=>/saved Cycle|snapshot/i.test(w))) throw Error('Local library incomplete');
        return new Set(savedRows.map(e=>e.pin));
      }
    });
    if(drawer)search.value=drawer.search;
    else if(exampleQuery&&!kind) search.value=exampleQuery;
    draw();
    (repeat&&!compatible?$('loopStarter'):search).focus();
  }

  function duplicate(source=graph,listed=false,fromProposal=false){
    const blocked=()=>snapshot||parents.length||locked||saving||repair||inspectorDraft||CycleEditor.active();
    if(blocked()) return;
    if(preparingBuilder||$('send').disabled) throw Error('Wait for the proposal before making a copy.');
    const scope=epoch,rev=revision;
    const missing=!fromProposal&&missingSearch(source);
    const sourcePin=listed?contentID(sourceAt(library.indexOf(source))):null;
    const original=source.name, occupied=new Set(library.map(g=>key(g.name)));
    occupied.add(key(graph.name));
    if(!fromProposal) occupied.add(key(original));
    const candidate=fromProposal&&!occupied.has(key(original));
    let name=original;
    if(!candidate){
      for(let i=1;;i++){
        const suffix=' copy'+(i===1?'':' '+i);
        name=Array.from(original).slice(0,120-suffix.length).join('').trimEnd()+suffix;
        if(!occupied.has(key(name))) break;
      }
    }
    const initial=candidate?source.version:'1.0.0';
    const message=fromProposal?'Save the proposed changes in a new Cycle.':proposal&&!listed?
      'Your proposal will use the new name and version. You can review it on the copy.':'Create an independent, editable Cycle.';
    const action=missing?'Open unsaved copy':'Save & open copy';
    const guidance=missing?'This Cycle needs a search phrase. Enter text in each empty Contains text step before saving the copy.':message;
    modal(missing?'Repair a Copy':'Make a Copy',`<p>${guidance} Your original stays unchanged.</p>
      <div class="copySource"><span class="rowBadge saved">${icon('graph',19)}</span>
        <div class="grow"><strong>${esc(graph.name===original||listed?original:graph.name)}</strong>
        <small>v${esc(source.version)}${sourcePin?' · ID '+esc(sourcePin.slice(0,12)):''}</small>
        <small>${esc(features(source))}${Object.keys(source.packages).length?' · Keeps all Cycle pins':''}</small></div></div>
      ${field('copyName','New Cycle name',name)}${field('copyVersion','Starting version',initial)}
      <p class="bad" id="nameNotice" role="status" hidden></p>
      <div class="row"><span class="grow"></span>${button('cancelCopy','Cancel','quiet')}${button('makeCopy',action,'primary')}</div>`);
    const title=$('copyName'),version=$('copyVersion'),btn=$('makeCopy'),warning=$('nameNotice');
    title.setAttribute('aria-describedby','nameNotice');
    version.setAttribute('aria-describedby','nameNotice');
    function update(){
      const value=title.value.trim();
      const nameError=!value?'Enter a Cycle name.':Array.from(value).length>120?'Use up to 120 characters for the name.':
        occupied.has(key(value))?'Choose a name that is not already in use.':'';
      let issue=nameError;
      title.setAttribute('aria-invalid',String(!!nameError));
      const validVersion=/^(0|[1-9]\d{0,8})(\.(0|[1-9]\d{0,8})){2}$/.test(version.value.trim());
      version.setAttribute('aria-invalid',String(!validVersion));
      if(!issue&&!validVersion) issue='Use three numbers, such as 1.0.0. Omit leading zeros.';
      warning.hidden=!issue;warning.textContent=issue;
      btn.disabled=!!issue||!value||saving;
    }
    title.oninput=version.oninput=update;
    title.onkeydown=version.onkeydown=e=>{
      if(e.key==='Enter'&&!e.isComposing){e.preventDefault();btn.click();}
    };
    click('cancelCopy',()=>listed?show():closeModal());
    click('makeCopy',async()=>{
      if(btn.disabled||!btn.isConnected||!$('modal').open||blocked()||preparingBuilder||$('send').disabled) return;
      if(scope!==epoch||rev!==revision||
          listed&&(!library.includes(source)||sourcePin!==contentID(sourceAt(library.indexOf(source))))){
        warning.textContent='The Cycle changed. Cancel and choose Make a Copy again.';
        warning.hidden=false;
        return;
      }
      update();
      if(btn.disabled) return;
      if((listed||fromProposal)&&dirty()&&!confirm('Open the copy and close the current unsaved draft?')) return;
      if(listed&&hasBuilderDraft()&&!confirm('Close the current Smith draft to open the copy?')) return;
      const text=listed?'':$('intent').value,previous=listed||fromProposal?null:proposal;
      const payload={graph:copy(source),name:title.value.trim(),version:version.value.trim()};
      if(fromProposal) payload.originalName=graph.name;
      saving=btn.disabled=title.disabled=version.disabled=$('cancelCopy').disabled=true;
      try{
        let chosen;
        if(missing){
          chosen={...payload.graph,name:payload.name,version:payload.version};
          closeModal();
          loadGraph(chosen,false,false);
          pendingCopyNames.set(past,original);
          select(missing.id);
          $('cfg-arg')?.focus();
        }else{
          const result=await api('copy-graph',payload);
          chosen=result.graph;
          CycleEditor.remember(chosen,result.digest);
          if(!btn.isConnected||!$('modal').open||scope!==epoch||rev!==revision){
            notify('Saved the copy in Library. The open editor has not changed.');
            return;
          }
          closeModal();
          loadGraph(library[savedPins.indexOf(result.digest)]);
        }
        $('intent').value=text;
        if(previous){
          proposal=copy(previous);
          proposal.name=chosen.name;
          proposal.version=chosen.version;
          messages=[['Studio','The proposal now uses the name and version of this copy. Review the changes before applying.']];
          thread();$('thread').hidden=false;
        }
        notify(missing?'Unsaved copy. Fill in Text to find, then save.':'Saved and opened '+chosen.name+' v'+chosen.version+'. Your original is unchanged.');
      }finally{
        saving=false;
        if(btn.isConnected){title.disabled=version.disabled=$('cancelCopy').disabled=false;update();}
        renderChrome();
      }
    });
    update();title.focus();title.select();
  }
  async function dashboardEntries(){
    const data=await bootstrap();
    const meta=await localIndex(data);
    if(library!==data.graphs)throw Error('Library changed. Refresh the dashboard.');
    const entries=index('',meta).filter(x=>x.section==='saved'&&!x.missing&&savedPins[x.i]===x.pin);
    return {rows:entries.map(({pin,g})=>({pin,name:g.name,version:g.version})),warnings:meta.warnings};
  }
  return {show,duplicate,dashboardEntries,sample,usesModel,hasBuilderDraft,receive:items=>{sources=items||[];}};
})();
