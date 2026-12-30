'use strict';
// The name is a browsing aid. Opening, pinning and updating always use an
// individual snapshot. Grouping by name never declares a successor.
const GraphLibrary=(()=>{
  let sources=[];
  const titles={unknown:'Source unavailable',file:'Opened file',saved:'My graphs',example:'Examples',pinned:'In this graph'};
  const key=name=>name.normalize('NFKC').toLowerCase().trim();
  const localTime={year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',second:'2-digit'};
  const seconds=new Intl.DateTimeFormat(undefined,localTime);
  const milliseconds=new Intl.DateTimeFormat(undefined,{...localTime,fractionalSecondDigits:3});
  const stamp=t=>(t%1000?milliseconds:seconds).format(t);
  const singular=(count,term)=>count+' '+term+(count===1?'':'s');
  const versionOrder=new Intl.Collator('en',{numeric:true});
  const inputs=g=>g.nodes.filter(n=>n.kind==='input');
  const outputs=g=>g.nodes.filter(n=>!g.edges.some(e=>e.from===n.id));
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
  function index(kind){
    const unique=new Map();
    function add(g,info,i){
      if(unique.has(info.pin)) return;
      const ins=inputs(g),outs=outputs(g),same=ins.length===1&&outs.length===1&&ins[0].out===outs[0].out;
      const missing=missingSearch(g);
      const entry={...info,g,i,ins,outs,same,missing,stats:features(g)+(missing?' · Needs search text':'')};
      entry.text=key([g.name,g.version,'v'+g.version,contentID(entry),titles[entry.origin],info.origin==='example'?info.sample?.summary:'',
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
    return source+' · '+(id?'ID '+id.slice(0,12):'ID unavailable');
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
    const versionKey=it=>JSON.stringify([it.g.name,it.g.version]);
    for(let i=entries.length-1;i>=0;){
      const end=i,time=timeKey(entries[i]);
      while(i>=0&&timeKey(entries[i])===time) i--;
      if(time===unknownTime) continue;
      for(let j=end;j>i;j--){
        const item=entries[j];
        earlier.set(item,versions.get(versionKey(item))||names.get(item.g.name));
      }
      for(let j=end;j>i;j--){
        const item=entries[j];
        versions.set(versionKey(item),item);
        names.set(item.g.name,item);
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
    return digest?sources.find(it=>it?.origin==='example'&&it.pin===digest)?.sample||null:null;
  }

  async function show(kind=''){
    const before=epoch,rev=revision;
    // Ignore a late response if another dialog replaced this one.
    const previousContent=$('content').firstElementChild,wasOpen=$('modal').open;
    await bootstrap();
    if(previousContent!==$('content').firstElementChild||wasOpen!==$('modal').open) return;
    if(before!==epoch||rev!==revision||snapshot||(!kind&&parents.length)||locked) return;
    const entries=index(kind),history=historyFor(entries);
    const repeat=kind==='repeat';
    const title=!kind?'Local graphs':repeat?'Choose a Cycle to loop':'Add a Cycle';
    const primary=!kind?'Open graph':repeat?'Use in loop':'Add Cycle';
    const ids=kind?'child':'graph';
    const origins=['all',...Object.keys(titles).filter(id=>entries.some(a=>a.origin===id))];
    const tabs=origins.map(id=>`<button data-filter="${id}" aria-pressed="${id==='all'}">${titles[id]||'All'}</button>`).join('');
    modal(title,`<div class="row findGraphs"><div class="graphQuery grow">${icon('search',17)}
        <input id="graphSearch" type="search" placeholder="Search by name, version, step or ID…" aria-label="Search graphs" autocomplete="off" spellcheck="false"></div>
        ${kind?button('importChild','Import graph JSON…'):button('browseCatalog','Cycle Library…','quiet')+button('blank','New graph','raised')}</div>
      <div class="row wrap" id="graphFilters">${tabs}</div>
      ${repeat?'<p class="loopHint">A loop needs one input and one final output of the same type. Each pass uses the previous result.</p>':''}
      <div class="graphBrowser">
        <div class="graphResults">
          <p id="graphStatus" role="status" aria-atomic="true"></p>
          <div id="graphRows" role="listbox" aria-label="Graphs"></div>
          ${button('resetFind','Clear search and filters')}
        </div>
        <section id="graphPreview" tabindex="0" aria-label="Selected graph"></section>
      </div>
      <div class="row graphFooter">${!kind?button('priorProposals','Local proposals','quiet')+button('inspectGraphArchive','Open evidence ZIP','quiet'):''}
        <span class="grow"></span>${!kind?button('copyListed','Make a Copy'):''}${button('openSelected',primary,'primary')}
      </div>`);
    $('modal').classList.add('graphPicker');
    const search=$('graphSearch'),list=$('graphRows'),preview=$('graphPreview');
    let filter='all',groups=[],chosen=null,active=0;
    const selections=new Map();
    function selected(group){
      if(!group) return null;
      const pin=selections.get(key(group[0].g.name));
      return group.find(it=>it.pin===pin)||group[0];
    }
    const status=$('graphStatus'),reset=$('resetFind');
    const compatible=entries.some(entry=>!repeat||entry.same);
    const alive=()=>search.isConnected&&$('modal').open&&before===epoch&&rev===revision;
    function ports(label,nodes){
      return `<div class="portList"><b>${label}</b><div>${nodes.slice(0,4).map(n=>
        `<span title="${esc(n.label)}">${esc(n.id)} <em>${esc(n.out)}</em></span>`).join('')}
        ${nodes.length>4?' +'+(nodes.length-4)+' more':''}</div></div>`;
    }
    function renderPreview(){
      const group=groups[active];
      $('openSelected').disabled=!chosen;
      if($('copyListed')) $('copyListed').disabled=!chosen;
      if(!chosen){preview.innerHTML='';return;}
      const {g,stats,ins,outs,origin,missing}=chosen;
      const row=list.querySelectorAll('button[role=option]')[active];
      row.querySelector('.entryStats').textContent=stats;
      const choices=!kind&&snapshotChoices(chosen,group,history);
      const originText=choices&&modifiedLabel(chosen)?
        titles.saved+' · '+modifiedLabel(chosen)+' · #'+(group.indexOf(chosen)+1):sourceLabel(chosen);
      row.querySelector('.entryOrigin').textContent=originText;
      row.querySelector('strong').textContent=g.name;
      const badge=row.querySelector('.rowBadge');
      badge.className='rowBadge '+origin;
      badge.innerHTML=icon(origin==='pinned'?'cycle':'graph',17);
      const self=!!kind&&g.name===graph.name;
      status.textContent=singular(groups.length,'result')+'. Selected '+g.name+' v'+g.version+
        ', '+originText+(missing?'. Needs search text.':'')+(self?'. Choose a different graph name.':'');
      preview.innerHTML=`<h3>${esc(g.name)}</h3><p>${esc(stats)}</p>
        ${origin==='example'&&chosen.sample?.summary?`<p class="sampleSummary">${esc(chosen.sample.summary)}</p>`:''}
        ${missing?`<p class="bad">Fill in Text to find for “${esc(missing.label)}” before running.
          ${kind?'Open Graphs to repair this version before adding it.':'Choose Make a Copy to fix it without changing the original.'}</p>`:''}
        ${choices||''}
        ${chart(g)}
        ${choices?'':provenance(chosen,group,history)}
        ${ports('In',ins)}${ports('Out',outs)}
        ${self?'<p class="bad">This name matches the open graph. Choose another graph or make a copy with a different name.</p>':
          kind?'<small>This version stays pinned until you choose to update it.</small>':''}`;
      $('openSelected').disabled=self||!!(kind&&missing);
      function choose(e){
        const id=e.target.id;
        if($(id)!==e.target||!alive()) return;
        const next=group.find(it=>String(it.i)===String(e.target.value));
        if(!next) return;
        chosen=next;
        selections.set(key(chosen.g.name),chosen.pin);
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
      if(kind) return addChild(g,kind);
      open(g);
    }
    function open(g){
      if(!alive()) return;
      if((dirty()||proposal||$('intent').value.trim())&&!confirm('Close this draft and its builder changes? Saved graphs stay in your library.')) return;
      closeModal();loadGraph(g||empty(),false,!!g);
    }
    function draw(){
      const tokens=key(search.value).split(/\s+/).filter(Boolean),found=new Map();
      for(const entry of entries){
        if((filter!=='all'&&entry.origin!==filter)||(repeat&&!entry.same)||!tokens.every(t=>entry.text.includes(t))) continue;
        const family=key(entry.g.name);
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
          <span class="grow"><strong>${esc(g.name)}</strong><small class="entryStats">${esc(stats)}</small><small class="entryOrigin">${esc(sourceLabel(item))}</small></span>
          <span class="versionTag">${group.length>1?group.length+' snapshots':'v'+esc(g.version)}</span></button>`;
      }).join('');
      list.scrollTop=preview.scrollTop=0;
      list.hidden=!groups.length;
      reset.hidden=!!groups.length||!compatible;
      if(!groups.length){
        status.textContent=compatible?'No matches. Try a different search or clear the filters.':
          repeat?'No compatible Cycles. Import a graph with one input and one final output of the same type.':
          kind?'No Cycles available. Import a graph JSON file.':'No graphs available. Choose New graph to start.';
      }
      list.querySelectorAll('button[role=option]').forEach((row,i)=>{
        row.onclick=()=>{if(i!==active)selectRow(i);};
        row.ondblclick=guard(use);
      });
      selectRow(0);
    }
    $('graphFilters').querySelectorAll('button').forEach(btn=>btn.onclick=()=>{
      filter=btn.dataset.filter;
      for(const other of btn.parentNode.children) other.setAttribute('aria-pressed',String(other===btn));
      draw();search.focus();
    });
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
    if(kind) click('importChild',()=>pickFile(g=>alive()&&addChild(g,kind)));
    else{
      click('blank',()=>open());
      if($('browseCatalog')) click('browseCatalog',()=>{if(alive()&&!locked&&!snapshot&&!parents.length) return Catalog.open();});
      click('priorProposals',proposalLibrary);
      click('inspectGraphArchive',ArchiveReader.open);
      click('copyListed',()=>{if(alive()&&chosen)duplicate(chosen.g,true);});
    }
    draw();
    search.focus();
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
    const message=fromProposal?'Save the proposed changes in a new graph.':proposal&&!listed?
      'Your proposal will use the new name and version. You can review it on the copy.':'Create an independent, editable graph.';
    const action=missing?'Open unsaved copy':'Save & open copy';
    const guidance=missing?'This graph needs a search phrase. Enter text in each empty Contains text step before saving the copy.':message;
    modal(missing?'Repair a Copy':'Make a Copy',`<p>${guidance} Your original stays unchanged.</p>
      <div class="copySource"><span class="rowBadge saved">${icon('graph',19)}</span>
        <div class="grow"><strong>${esc(graph.name===original||listed?original:graph.name)}</strong>
        <small>v${esc(source.version)}${sourcePin?' · ID '+esc(sourcePin.slice(0,12)):''}</small>
        <small>${esc(features(source))}${Object.keys(source.packages).length?' · Keeps all Cycle pins':''}</small></div></div>
      ${field('copyName','New graph name',name)}${field('copyVersion','Starting version',initial)}
      <p class="bad" id="nameNotice" role="status" hidden></p>
      <div class="row"><span class="grow"></span>${button('cancelCopy','Cancel','quiet')}${button('makeCopy',action,'primary')}</div>`);
    const title=$('copyName'),version=$('copyVersion'),btn=$('makeCopy'),warning=$('nameNotice');
    title.setAttribute('aria-describedby','nameNotice');
    version.setAttribute('aria-describedby','nameNotice');
    function update(){
      const value=title.value.trim();
      const nameError=!value?'Enter a graph name.':Array.from(value).length>120?'Use up to 120 characters for the name.':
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
        warning.textContent='The graph changed. Cancel and choose Make a Copy again.';
        warning.hidden=false;
        return;
      }
      update();
      if(btn.disabled) return;
      if((listed||fromProposal)&&dirty()&&!confirm('Open the copy and close the current unsaved draft?')) return;
      if(listed&&(proposal||$('intent').value.trim())&&!confirm('Close the current builder draft to open the copy?')) return;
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
            notify('Saved the copy in Graphs. The open editor has not changed.');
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
  return {show,duplicate,sample,receive:items=>{sources=items||[];}};
})();
