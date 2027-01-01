'use strict';
// A saved Cog uses the same pin, history, execution and update path as a one-step Cycle.
globalThis.CogShelf=(()=>{
  let rows=[],drawer,bind,serial=0,error='',active=false;
  const known=pin=>rows.some(r=>r.pin===pin);
  const available=()=>!locked&&!snapshot&&!saving&&!drag&&!CycleEditor.active();
  const usable=()=>available()&&finishInspectorEdit();
  const category=k=>k==='agent'?'Agent':'Transform';
  const toolNames={list_sources:'List files',search_sources:'Search text',read_source:'Read files'};
  const version=r=>'v'+r.version+' · '+r.pin.slice(0,9);
  const openKey=()=>({owner:graph,rev:revision,scope:epoch});
  const valid=key=>available()&&key.owner===graph&&key.rev===revision&&key.scope===epoch;
  const describe=(s)=>s.inputs.map(row=>row.port+' · '+row.type+(row.required?' · required':'')+
    (row.when==='always'?'':' · '+row.when)).join('\n')+'\n→ '+s.step.id+' · '+s.step.out+
    (s.step.kind==='agent'?'\n'+s.step.config.fields.join(', '):'');
  function requirements(s){
    if(s.step.kind!=='agent')return 'Local Transform · no Agent resources';
    const {access,needs}=s.step.config;
    const required=needs&&globalThis.AgentNeeds?AgentNeeds.describe(needs)+'\n':'';
    if(!access)return required+'Run defaults · working files, web and selected originals depend on run approval';
    return required+[access.runTools?'Run tools if approved':'No working files or web',
      access.tools.map(id=>toolNames[id]).join(', ')||'No original file tools',
      ...access.instructions.map(pin=>pin.id+' · '+pin.digest.slice(0,10)),
      ...(access.mcp||[]).map(m=>'Local MCP · '+m.server+' · '+m.tools.length+' tools')].join('\n');
  }
  function notices(spec,catalog){
    const a=spec.step.config.access;
    const result=[];
    if(spec.step.kind!=='agent')return result;
    if(globalThis.CogPlan&&globalThis.AgentNeeds)result.push(...CogPlan.gaps(spec.step.config));
    else if(globalThis.AgentNeeds){
      const needs=spec.step.config.needs;
      for(const name of ['browser','images','commands']){
        if(needs?.[name]==='required'){
          const issue=AgentNeeds.issue(name,'unsupported');
          result.push(issue.name+'. '+issue.reason);
        }
      }
    }
    if(!a||a.runTools)result.push('Review working files and public search in Run.');
    if(a?.tools.length)result.push('Choose the originals in Run.');
    for(const pin of a?.instructions||[]){
      const offered=catalog?.instructions?.filter(item=>item.id===pin.id)||[];
      if(!offered.some(item=>item.digest===pin.digest))result.push(pin.id+' · '+
        (!catalog?'check availability':offered.length?'different version available':'missing on this Mac'));
    }
    return result;
  }
  const normalize=text=>text.normalize('NFKC').toLowerCase().trim();
  const terms=r=>normalize([r.name,category(r.kind),'Cog',r.version,'v'+r.version,r.type,r.pin].join(' '));
  function metadata(){
    return {items:new Map(rows.map(row=>[row.pin,row])),error};
  }
  async function favorite(pin,desired){
    if(!available()||!known(pin))throw Error('Reopen this Cog before changing its favorite.');
    const updated=await api('cog-favorite',{pin,favorite:desired});
    if(updated.pin!==pin||updated.favorite!==desired)throw Error('Reload saved Cogs to check this favorite.');
    rows=rows.map(r=>r.pin===pin?updated:r);
    if(active)list(drawer);
    return updated;
  }
  async function reload(){
    const id=++serial;
    try{
      const data=await api('cog-list',{});
      if(id!==serial)return;
      rows=data.items;
      error=data.skipped?data.skipped+' local records unavailable. Check the saved versions.':'';
    }catch(e){
      if(id!==serial)return;
      rows=[];
      error='Could not open the local Cog drawer. '+e.message;
    }
    if(!drawer)return;
    $('cogToggle').title='Saved Cogs · '+rows.length;
    $('cogCount').textContent=rows.length||'';
    if(active)list($('cogPane'));
    if(current()?.kind==='cycle'&&!snapshot&&!locked&&!$('modal').open&&!$('panel').contains(document.activeElement)){
      draw();renderPanel();
    }
  }
  function pane(inDialog){
    return `<div class="cogShelfBody">
      <div class="row"><button type="button" class="raised grow" data-create>+ New Cog</button>
        <button type="button" data-reload title="Reload saved Cogs" aria-label="Reload saved Cogs">↻</button></div>
      <input class="cogSearch" type="search" placeholder="Find a Cog" aria-label="Search saved Cogs">
      <label class="cogOnly"><input type="checkbox" data-only> Favorites</label>
      <button type="button" class="quiet" data-library>Open Library</button>
      <small data-hint>${inDialog?'Choose a name to insert a pinned Cog.':'Click or drag a pin. Open ••• for options.'}</small>
      <div class="cogRows"></div></div>`;
  }
  function wirePane(root){
    root.querySelector('[data-create]').onclick=guard(()=>newDraft());
    const libraryLink=root.querySelector('[data-library]');
    libraryLink.hidden=!!parents.length;
    libraryLink.onclick=guard(()=>{
      if(!usable()||parents.length)return;
      return GraphLibrary.show('','',null,{search:root.querySelector('.cogSearch').value,
        favorites:root.querySelector('[data-only]').checked});
    });
    root.querySelector('[data-reload]').onclick=guard(async()=>{await reload();if(root.isConnected)list(root);});
    root.querySelector('.cogSearch').oninput=()=>list(root);
    root.querySelector('[data-only]').onchange=()=>list(root);
    list(root);
  }
  function list(root){
    if(!root?.isConnected)return;
    root.querySelector('[data-library]').hidden=!!parents.length;
    const saved=root.querySelector('.cogRows'), tokens=normalize(root.querySelector('.cogSearch').value).split(/\s+/);
    const matches=rows.filter(r=>tokens.every(word=>terms(r).includes(word))&&
       (!root.querySelector('[data-only]').checked||r.favorite));
    saved.innerHTML=(error?'<p class="bad">'+esc(error)+'</p>':'')+
      (!matches.length?'<p class="muted">'+(rows.length?'No matching Cogs.':'Save an Agent or Transform from its Inspector, or start a new Cog.')+'</p>':'')+
      ['agent','script'].map(kind=>{
        const group=matches.filter(r=>r.kind===kind).sort((a,b)=>Number(b.favorite)-Number(a.favorite)||
          a.name.localeCompare(b.name)||b.version.localeCompare(a.version,undefined,{numeric:true}));
        return group.length?`<h3>${category(kind)}</h3>`+group.map(r=>{
          const label=esc(r.name+' '+r.version+' · '+r.pin.slice(0,9));
          return `<div class="cogEntry" data-key="${r.pin}">
            <button type="button" data-insert="cog" data-cog="${r.pin}" title="Insert pinned Cog · ${label}" aria-label="Insert pinned Cog ${label}">
              <span class="insertName">${esc(r.name)}<small>${esc(version(r))}</small></span></button>
            <button type="button" data-star aria-pressed="${r.favorite}" title="Favorite" aria-label="Favorite ${label}">${r.favorite?'★':'☆'}</button>
            <button type="button" data-options aria-label="Cog options for ${label}" title="Design or copy">•••</button></div>`;
        }).join(''):'';
      }).join('');
    const buttons=[...saved.querySelectorAll('[data-insert]')];
    buttons.forEach((b,i)=>{
      const pin=b.dataset.cog,entry=b.parentNode,star=entry.querySelector('[data-star]');
      if(root===drawer)bind(b,buttons,i);
      else b.onclick=guard(()=>insert(pin));
      star.onclick=guard(async()=>{
        if(!available())return;
        const desired=star.getAttribute('aria-pressed')!=='true';
        star.disabled=true;
        try{
          await favorite(pin,desired);
          if(root.isConnected){
            if(root!==drawer)list(root);
            (root.querySelector('[data-key="'+pin+'"] [data-star]')||root.querySelector('.cogSearch')).focus();
          }
        }finally{star.disabled=false;}
      });
      entry.querySelector('[data-options]').onclick=guard(()=>inspect(pin));
    });
    if(root===drawer)NodeDrawer.update();
  }
  function toggle(value){
    if(!drawer)return;
    active=value;
    const root=drawer.parentNode;
    root.querySelector('.insertList').hidden=active;
    root.querySelector('.insertHelp').hidden=active;
    drawer.hidden=!value;
    $('cogToggle').setAttribute('aria-pressed',String(value));
    $('cogCaption').textContent=value?'Built-in':'Saved';
    $('cogCount').hidden=value;
    $('cogToggle').setAttribute('aria-label',value?'Show built-in Cogs':'Show saved Cogs');
    if(value){
      list(drawer);
      drawer.querySelector('.cogSearch').focus();
    }
  }
  function mount(root,connectButton){
    bind=connectButton;
    root.querySelector('.insertHead').insertAdjacentHTML('afterend',`
      <button id="cogToggle" aria-label="Show saved Cogs" aria-pressed="false" type="button">
        ${icon('cycle',16)}<span id="cogCaption">Saved</span><small id="cogCount"></small></button>
      <div id="cogPane" hidden>${pane(false)}</div>`);
    drawer=$('cogPane');
    wirePane(drawer);
    click('cogToggle',()=>{
      if(!available())return;
      if(active)return toggle(false);
      if(root.classList.contains('compact')||root.clientWidth<145||root.clientHeight<200)return show();
      toggle(true);
    });
    $('drawerSize').addEventListener('click',()=>{if(active)toggle(false);});
    globalThis.addEventListener('resize',()=>{
      if(active&&(root.clientWidth<145||root.clientHeight<200))toggle(false);
    });
  }
  function show(){
    if(!usable())return;
    modal('Cogs',`<section id="cogMobile">${pane(true)}</section>`);
    wirePane($('cogMobile'));
    $('cogMobile').querySelector('.cogSearch').focus();
  }
  function newDraft(){
    if(!usable())return;
    modal('New Cog',`<p>Choose a Cog type. Define its inputs before you use it in a Cycle.</p>
      <div class="grid stepPalette"><button id="createAgentCog" class="item">${tile('agent')}<span><strong>Agent</strong>
        <small>Describe the job to Smith or connect skills and tools by hand.</small></span></button>
        <button id="createScriptCog" class="item">${tile('script')}<span><strong>Transform</strong>
        <small>Process an input locally.</small></span></button></div>`);
    for(const [id,kind] of [['createAgentCog','agent'],['createScriptCog','script']])
      click(id,()=>CogDesigner.open({kind,key:openKey()}));
  }
  function specOf(n){
    const inputs=graph.edges.filter(e=>e.to===n.id).map(e=>({
      port:e.port,type:e.type,when:e.when,required:!!(node(e.from)?.kind==='input'&&node(e.from).config.required)
    }));
    const id=inputs.some(row=>row.port===n.id)?unique('result',inputs.map(row=>row.port)):n.id;
    return {name:n.label,version:'1.0.0',inputs,step:{id,label:n.label,kind:n.kind,out:n.out,config:copy(n.config)}};
  }
  function design(n,quick){
    if(!usable()||current()!==n)return;
    if(Object.hasOwn(n.config,'target'))throw Error('Package this branch as a Cycle to keep its revision target.');
    return CogDesigner.open({kind:n.kind,key:openKey(),original:n,quick});
  }
  async function openSaved(pin){
    if(!usable())return;
    const key=openKey(),origin=$('modal').open?$('content').lastElementChild:null,anchor=current();
    const saved=await api('cog-read',{pin});
    if(valid(key)&&current()===anchor&&anchor?.config?.pin===pin&&
       (origin?$('modal').open&&origin===$('content').lastElementChild:!$('modal').open))
      CogDesigner.open({kind:saved.spec.step.kind,key,saved});
  }
  function addStarts(n,spec,pinned){
    const existing=graph.edges.filter(e=>e.to===n.id);
    for(const row of spec.inputs){
      if(existing.some(e=>e.port===row.port||spec.inputs.length===1))continue;
      const id=unique(row.port,graph.nodes.map(step=>step.id));
      graph.nodes.push({id,label:row.port,kind:'input',out:row.type,config:row.required?{required:true}:{},
        ...Arrange.initial(graph,'input',n.id)});
      graph.edges.push({from:id,to:n.id,port:row.port,type:row.type,when:pinned?'always':row.when});
    }
  }
  async function useSaved(pin,action,live,expected){
    if(!usable()||!live())return;
    const key=openKey();
    let saved;
    try{saved=await api('cog-read',{pin});}
    catch(error){if(valid(key)&&live())throw error;return;}
    if(!valid(key)||!live())return;
    if(saved.pin!==pin||!same(saved.graph,expected))throw Error('This Cog changed. Reopen Library to inspect it.');
    if(action==='design')return CogDesigner.open({kind:saved.spec.step.kind,key,saved});
    return insert(pin,null,action,saved);
  }
  async function insert(pin,placement=null,mode='pin',checked=null){
    if(!usable())return;
    const key=openKey(),origin=$('modal').open?$('content').lastElementChild:null;
    const {spec,graph:child}=checked||await api('cog-read',{pin});
    if(!valid(key)||(origin?(!$('modal').open||origin!==$('content').lastElementChild):$('modal').open))return;
    if((proposal||builderUpdate)&&!confirm('Insert this Cog and discard the pending proposal from Smith?'))return;
    const editable=mode==='edit', starts=editable||!graph.nodes.length||mode==='starts';
    if(!editable&&graph.name===spec.name)throw Error('Choose a different workflow before inserting this Cog.');
    if(!editable&&Object.entries(graph.packages).some(([p,g])=>p!==pin&&g.name===child.name&&g.version===child.version))
      throw Error('The workflow already has a different definition with this name and version.');
    const kind=editable?spec.step.kind:'cycle', id=unique(editable?spec.step.id:'cog',graph.nodes.map(n=>n.id));
    const placed={...copy(spec.step),kind,id,...(placement?.position||Arrange.initial(graph,kind,selection))};
    if(!editable)Object.assign(placed,{label:spec.name,config:{pin}});
    tab='inspect';
    edit(()=>{
      if(!editable)graph.packages[pin]=copy(child);
      graph.nodes.push(placed);
      if(starts)addStarts(placed,spec,!editable);
      selection=id;
    });
    if(origin)closeModal();
    if(starts&&!placement?.position)fit();
    if(placement)NodeDrawer.placed(placed,placement);
    if(!starts)notify('Pinned '+spec.name+'. Connect the named inputs or add them in the Inspector.');
    else if(editable)notify('Added a separate '+category(kind)+' with its own inputs. Your saved Cog is unchanged.');
  }
  async function inspect(pin){
    if(!usable())return;
    const key=openKey();
    modal('Cog details','<div id="cogDetail">Checking this version…</div>');
    const root=$('cogDetail'),item=await api('cog-read',{pin}),s=item.spec;
    if(!valid(key)||root!==$('cogDetail'))return;
    $('heading').textContent=s.name+' · v'+s.version;
    root.innerHTML=`<p>${category(s.step.kind)} · saved on this Mac</p><pre>${esc(describe(s))}</pre>
      <strong>Resources</strong><pre>${esc(requirements(s))}</pre><p id="cogReadiness" role="status"></p>
      <details><summary>Version and contents</summary><pre>${esc(pin+'\n'+json(item.graph))}</pre></details>
      <div class="row wrap">${button('designSavedCog','Design Cog')}${button('cogEditCopy','Add editable copy')}</div>
      <p>An editable copy adds a separate step and its own inputs. A pinned instance follows this exact version until you review an update.</p>
      <div class="row wrap">${button('cogPinnedStarts','Insert with inputs','primary')}
       ${graph.nodes.length?button('cogPinOnly','Insert pin only'):''}</div>`;
    click('designSavedCog',()=>CogDesigner.open({kind:s.step.kind,key,saved:item}));
    click('cogEditCopy',()=>insert(pin,null,'edit'));
    click('cogPinnedStarts',()=>insert(pin,null,'starts'));
    if($('cogPinOnly'))click('cogPinOnly',()=>insert(pin));
    await readiness(s,$('cogReadiness'));
  }
  async function readiness(s,el){
    if(s.step.kind!=='agent')return;
    const catalog=s.step.config.access?.instructions.length?await api('agent-catalog',{}).catch(()=>null):null;
    if(el.isConnected)el.textContent=notices(s,catalog).join(' ');
  }
  function inspector(n){
    if(!available())return '';
    if(['agent','script'].includes(n.kind)&&!CycleEditor.returnValue?.(n)){
      if(Object.hasOwn(n.config,'target'))return '<small>Use Package branch to keep the revision target.</small>';
      return '<div class="cogActions row wrap">'+button('saveCog','Save as Cog…','raised edit')+
        button('designCog','Design Cog','edit')+'</div>';
    }
    if(n.kind==='cycle'&&known(n.config.pin)){
      const child=graph.packages[n.config.pin];
      if(!child)return '';
      const missing=child.nodes.filter(s=>s.kind==='input').length>graph.edges.filter(e=>e.to===n.id).length;
      return `<div class="cogActions"><div class="row wrap">${button('cogInfo','Cog details','raised edit')}
        ${button('cogDesignPin','Design Cog','edit')}${missing?button('cogInputs','Add missing inputs','edit'):''}</div>
        <small id="cogNeeds" role="status"></small></div>`;
    }
    return '';
  }
  function bindInspector(n){
    if($('saveCog')){
      click('saveCog',()=>design(n,true));
      click('designCog',()=>design(n,false));
    }
    if(!$('cogInfo'))return;
    const pin=n.config.pin;
    click('cogInfo',()=>inspect(pin));
    click('cogDesignPin',()=>openSaved(pin));
    if($('cogInputs'))click('cogInputs',async()=>{
      if(!usable()||current()!==n)return;
      const key=openKey();
      const {spec}=await api('cog-read',{pin});
      if(!valid(key)||current()!==n||$('modal').open)return;
      edit(()=>addStarts(n,spec,true));
      fit();
    });
    const step=graph.packages[pin].nodes.find(s=>s.kind!=='input');
    if(step)readiness({step},$('cogNeeds'));
  }
  return {known,toolNames,category,describe,requirements,notices,specOf,valid,
    metadata,terms,favorite,useSaved,readiness,newDraft,
    mount,show,insert,inspector,bindInspector,reload,toggle,openSaved};
})();
