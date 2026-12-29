'use strict';
// The name is a browsing aid. Opening, pinning and updating always use an
// individual snapshot. Grouping by name never declares a successor.
const GraphLibrary=(()=>{
  let sources=[];
  const titles={file:'Opened file',saved:'My graphs',example:'Examples',pinned:'In this graph'};
  const key=name=>name.normalize('NFKC').toLowerCase().trim();
  const stamp=time=>new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}).format(time);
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
  function index(kind){
    const unique=new Map();
    function add(g,info,i){
      if(unique.has(info.pin)) return;
      const ins=inputs(g),outs=outputs(g),same=ins.length===1&&outs.length===1&&ins[0].out===outs[0].out;
      const entry={...info,g,i,ins,outs,same,stats:features(g)};
      entry.text=key([g.name,g.version,'v'+g.version,info.pin,titles[entry.origin],
        ...g.nodes.flatMap(n=>[n.id,n.label,n.kind,n.out])].join(' '));
      unique.set(info.pin,entry);
    }
    if(kind){
      for(const [pin,g] of Object.entries(graph.packages)) add(g,{pin,origin:'pinned'},unique.size);
    }
    const offset=unique.size;
    library.forEach((g,i)=>add(g,sources[i]||{pin:savedPins[i]||'local-'+i,origin:'saved'},offset+i));
    return [...unique.values()].sort((a,b)=>Number(b.origin==='pinned')-Number(a.origin==='pinned')||
      (b.modified||0)-(a.modified||0)||a.i-b.i);
  }

  function chart(g){
    const side=16, height=102, width=310;
    const xs=g.nodes.map(n=>n.x),ys=g.nodes.map(n=>n.y);
    const x0=Math.min(...xs),y0=Math.min(...ys);
    const dx=Math.max(...xs)-x0,dy=Math.max(...ys)-y0;
    const points=new Map(g.nodes.map(n=>[n.id,{
      x:dx?side+(width-2*side)*(n.x-x0)/dx:width/2,
      y:dy?side+(height-2*side)*(n.y-y0)/dy:height/2
    }]));
    const lines=g.edges.map(e=>{
      const a=points.get(e.from),b=points.get(e.to),middle=(a.x+b.x)/2;
      return `<path d="M${a.x} ${a.y} C${middle} ${a.y} ${middle} ${b.y} ${b.x} ${b.y}"/>`;
    }).join('');
    const scale=Math.min(1,10/Math.max(1,g.nodes.length)),w=10+14*scale,h=w*.68;
    const boxes=g.nodes.map(n=>{
      const p=points.get(n.id);
      return `<rect class="${esc(n.kind)}" x="${p.x-w/2}" y="${p.y-h/2}" width="${w}" height="${h}" rx="3"/>`;
    }).join('');
    return `<svg class="miniGraph" aria-hidden="true" viewBox="0 0 ${width} ${height}">${lines}${boxes}</svg>`;
  }

  async function show(kind=''){
    const before=epoch,rev=revision;
    await bootstrap();
    if(before!==epoch||rev!==revision||snapshot||(!kind&&parents.length)||locked) return;
    const entries=index(kind);
    const repeat=kind==='repeat';
    const title=!kind?'Local graphs':repeat?'Choose a Cycle to loop':'Add a Cycle';
    const primary=!kind?'Open graph':repeat?'Use in loop':'Add Cycle';
    const ids=kind?'child':'graph';
    const origins=['all',...Object.keys(titles).filter(id=>entries.some(a=>a.origin===id))];
    const tabs=origins.map(id=>`<button data-filter="${id}" aria-pressed="${id==='all'}">${titles[id]||'All'}</button>`).join('');
    modal(title,`<div class="row findGraphs"><div class="graphQuery grow">${icon('search',17)}
        <input id="graphSearch" type="search" placeholder="Search by name, version or step…" aria-label="Search graphs" autocomplete="off" spellcheck="false"></div>
        ${kind?button('importChild','Import file…'):button('blank','New graph','raised')}</div>
      <div class="row wrap" id="graphFilters">${tabs}</div>
      ${repeat?'<p class="loopHint">Each pass feeds the result back into one matching input. Only compatible Cycles are shown.</p>':''}
      <div class="graphBrowser">
        <div id="graphRows" role="listbox" aria-label="Graphs"></div>
        <section id="graphPreview" aria-label="Selected graph"></section>
      </div>
      <div class="row graphFooter">${!kind?button('priorProposals','Local proposals','quiet')+button('inspectGraphArchive','Open evidence ZIP','quiet'):''}
        <span class="grow"></span>${!kind?button('copyListed','Make a Copy'):''}${button('openSelected',primary,'primary')}
      </div>`);
    $('modal').classList.add('graphPicker');
    const search=$('graphSearch'),list=$('graphRows'),preview=$('graphPreview');
    let filter='all',groups=[],chosen=null,active=0;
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
      const {g,stats,ins,outs,pin,origin,modified}=chosen;
      const row=list.querySelectorAll('button[role=option]')[active];
      row.querySelector('.entryStats').textContent=stats;
      row.querySelector('.entryOrigin').textContent=titles[origin]+' · '+pin.slice(0,10);
      const self=!!kind&&g.name===graph.name;
      const label=modified?'Saved '+stamp(modified):titles[origin];
      preview.innerHTML=`<h3>${esc(g.name)}</h3><p>${esc(stats)}</p>
        ${chart(g)}
        ${group.length>1?`<label>Choose a saved version<select id="versionPick">${group.map(it=>
          `<option value="${it.i}" ${it===chosen?'selected':''}>v${esc(it.g.version)} · ${it.modified?esc(stamp(it.modified)):titles[it.origin]} · ${esc(it.pin.slice(0,8))}</option>`).join('')}</select></label>`:
          `<div class="row singleVer"><strong>v${esc(g.version)}</strong><small>${esc(label)}</small></div>`}
        ${ports('In',ins)}${ports('Out',outs)}
        <div class="graphID"><span title="${esc(pin)}">ID ${esc(pin.slice(0,12))}</span></div>
        ${self?'<p class="bad">A graph cannot contain itself. Make a separate copy first.</p>':
          kind?'<small>This version stays pinned until you choose to update it.</small>':''}`;
      $('openSelected').disabled=self;
      if($('versionPick')) $('versionPick').onchange=e=>{
        chosen=group.find(it=>it.i===Number(e.target.value));
        renderPreview();
        $('versionPick').focus();
      };
    }
    function selectRow(i,focus=false){
      active=i;
      chosen=groups[i]?.find(it=>it.pin===chosen?.pin)||groups[i]?.[0]||null;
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
        group.sort((a,b)=>versionOrder.compare(b.g.version,a.g.version)||(b.modified||0)-(a.modified||0));
        const {g,pin,i,stats,origin}=group[0];
        return `<button class="item libraryEntry" role="option" id="${ids}${i}">
          <span class="rowBadge ${origin}">${icon(origin==='pinned'?'cycle':'graph',17)}</span>
          <span class="grow"><strong>${esc(g.name)}</strong><small class="entryStats">${esc(stats)}</small><small class="entryOrigin">${titles[origin]} · ${esc(pin.slice(0,10))}</small></span>
          <span class="versionTag">${group.length>1?group.length+' saved':'v'+esc(g.version)}</span></button>`;
      }).join('')||'<div class="noMatches"><h3>No matching graphs</h3><p>Try a different name or filter.</p>'+button('resetFind','Clear search')+'</div>';
      list.scrollTop=0;
      if($('resetFind')) click('resetFind',()=>{search.value='';$('graphFilters').firstElementChild.click();});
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
    search.oninput=draw;
    search.onkeydown=list.onkeydown=guard(async e=>{
      if(e.isComposing||!groups.length)return;
      if(e.key==='Enter'){e.preventDefault();await use();}
      else if(e.key==='ArrowDown'||e.key==='ArrowUp'){
        e.preventDefault();
        const offset=e.target===search&&e.key==='ArrowDown'?0:e.key==='ArrowDown'?1:-1;
        selectRow(Math.min(groups.length-1,Math.max(0,active+offset)),true);
      }
    });
    click('openSelected',use);
    if(kind) click('importChild',()=>pickFile(g=>alive()&&addChild(g,kind)));
    else{
      click('blank',()=>open());
      click('priorProposals',proposalLibrary);
      click('inspectGraphArchive',ArchiveReader.open);
      click('copyListed',()=>{if(chosen)duplicate(chosen.g,true);});
    }
    draw();
    search.focus();
  }

  function duplicate(source=graph,listed=false,fromProposal=false){
    if(snapshot||parents.length||locked||saving||repair) return;
    if(preparingBuilder||$('send').disabled) throw Error('Wait for the proposal before making a copy.');
    const scope=epoch,rev=revision;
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
    modal('Make a Copy',`<p>${message} Your original stays unchanged.</p>
      <div class="copySource"><span class="rowBadge saved">${icon('graph',19)}</span>
        <div class="grow"><strong>${esc(graph.name===original||listed?original:graph.name)}</strong>
        <small>${esc(features(source))}${Object.keys(source.packages).length?' · Keeps all Cycle pins':''}</small></div></div>
      ${field('copyName','New graph name',name)}${field('copyVersion','Starting version',initial)}
      <p class="bad" id="nameNotice" role="status" hidden></p>
      <div class="row"><span class="grow"></span>${button('cancelCopy','Cancel','quiet')}${button('makeCopy','Save & open copy','primary')}</div>`);
    const title=$('copyName'),version=$('copyVersion'),btn=$('makeCopy'),warning=$('nameNotice');
    function update(){
      const value=title.value.trim();
      let issue='';
      if(occupied.has(key(value))) issue='Choose a name that is not already in use.';
      if(!/^(0|[1-9]\d{0,8})(\.(0|[1-9]\d{0,8})){2}$/.test(version.value.trim())) issue='Use a version like 1.0.0.';
      if(Array.from(value).length>120) issue='Keep the name under 121 characters.';
      warning.hidden=!issue;warning.textContent=issue;
      btn.disabled=!!issue||!value||saving;
    }
    title.oninput=version.oninput=update;
    title.onkeydown=version.onkeydown=e=>{
      if(e.key==='Enter'&&!e.isComposing){e.preventDefault();btn.click();}
    };
    click('cancelCopy',()=>listed?show():closeModal());
    click('makeCopy',async()=>{
      if(btn.disabled||scope!==epoch||rev!==revision) return;
      if((listed||fromProposal)&&dirty()&&!confirm('Open the copy and close the current unsaved draft?')) return;
      if(listed&&(proposal||$('intent').value.trim())&&!confirm('Close the current builder draft to open the copy?')) return;
      const text=listed?'':$('intent').value,previous=listed||fromProposal?null:proposal;
      const payload={graph:copy(source),name:title.value.trim(),version:version.value.trim()};
      if(fromProposal) payload.originalName=graph.name;
      saving=btn.disabled=title.disabled=version.disabled=$('cancelCopy').disabled=true;
      try{
        const result=await api('copy-graph',payload);
        const chosen=result.graph;
        CycleEditor.remember(chosen,result.digest);
        if(!btn.isConnected||!$('modal').open||scope!==epoch||rev!==revision){
          notify('Saved the copy in Graphs. The open editor has not changed.');
          return;
        }
        closeModal();
        loadGraph(library[savedPins.indexOf(result.digest)]);
        $('intent').value=text;
        if(previous){
          proposal=copy(previous);
          proposal.name=chosen.name;
          proposal.version=chosen.version;
          messages=[['Studio','The proposal now uses the name and version of this copy. Review the changes before applying.']];
          thread();$('thread').hidden=false;
        }
        notify('Working on '+chosen.name+'. Your original is unchanged.');
      }finally{
        saving=false;
        if(btn.isConnected){title.disabled=version.disabled=$('cancelCopy').disabled=false;update();}
        renderChrome();
      }
    });
    update();title.focus();title.select();
  }
  return {show,duplicate,receive:items=>{sources=items||[];}};
})();
