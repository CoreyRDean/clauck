'use strict';
// The graph holds pins and tool names. Only a per-run review can grant access.
globalThis.AgentResources=(()=>{
  const user='user/AGENTS.md';
  const tools={list_sources:'List files',search_sources:'Search text',read_source:'Read files'};
  const names=ids=>ids.map(id=>tools[id]).join(', ')||'No original file tools';
  const defaults='Run defaults · Review working files in Run. For Exa, approve one public topic or enter exact searches. Selected originals have separate read-only tools.';
  const boundary='These limits apply only to this Agent. Other Agents and Review steps can still use approved references. Connected steps can pass file content to each other.';
  const warning='Codex receives the selected instructions. Results can repeat private text. Check the output before sharing.';
  const pin=row=>({id:row.id,digest:row.digest});
  const short=row=>row.id+' · '+row.digest.slice(0,10);
  function has(g){
    return g.nodes.some(n=>n.config?.access||
      (['cycle','repeat'].includes(n.kind)&&(n.config.limit??1)>0&&has(g.packages[n.config.pin])));
  }
  const extras='No skills or AGENTS.md selected';
  function scopeText(a){
    if(!a)return defaults;
    const selected=a.tools.length||a.mcp?.length||a.runTools;
    return (!selected?'No tools selected for this Agent':
      names(a.tools)+(a.runTools?' · Working files and web search if approved in Run':' · No working files or Exa'));
  }
  function summary(n){
    const a=n.config.access;
    return '<section class="agentBox"><h3>Agent resources</h3><p>'+
      'The task comes from Instructions above.<br>'+esc(scopeText(a))+
      (a?'<br>'+esc(a.instructions.length?'Added · '+a.instructions.map(i=>i.id).join(' · '):extras):'')+
      (a?.mcp?.length?'<br>MCP · '+esc(a.mcp.map(s=>s.server+' ('+s.tools.length+')').join(', ')):'')+
      (n.config.needs&&globalThis.AgentNeeds?'<br>'+esc(AgentNeeds.describe(n.config.needs)):'')+
      '</p>'+(locked?'':button('agentChoose','Choose skills & tools…','raised edit'))+'</section>';
  }
  function configure(n){
    if(locked||current()!==n) return;
    const at=revision,old=n.config.access;
    let pins=(old?.instructions||[]).map(pin), selected=new Set(old?.tools||[]);
    let entries=[],ready=false,serial=0,adding=false;
    modal('Resources · '+n.label,`
      <div id="agentEditor" class="agentBox">
        <details><summary>Task instructions</summary><pre tabindex="0">${esc(n.config.prompt||'Enter a prompt in the inspector.')}</pre></details>
        <p>Skills and AGENTS.md add to this task. You can keep the task without any extras.</p>
        <div class="row wrap" id="agentJump">
          ${button('openSkills','Skills & AGENTS.md','quiet')}
          ${button('openServers','MCP servers','quiet')}
          ${button('openFiles','File tools','quiet')}
        </div>
        ${globalThis.AgentNeeds?.editor('jobNeed-',n.config.needs,true)||''}
        <section id="agentInstructions">
          <div class="row wrap"><h3 class="grow">Extra instructions</h3><span id="agentCount"></span>
            ${button('agentReload','Reload catalog')}</div>
          <p id="agentStatus" role="status"></p>
          <div id="agentPins"></div>
          <label class="agentRow" id="agentRunChoice" hidden>
            <input type="checkbox" id="agentRunTools">
            <span><strong>Use run tools with these instructions</strong>
              <small id="agentRunHint"></small></span>
          </label>
          <div id="agentUser"></div>
          <label>Find a skill<input type="search" id="agentSearch" placeholder="Search by name or source" autocomplete="off"></label>
          <div class="agentList" id="agentList"></div>
          <div id="agentPreview" role="status"></div>
          <details id="agentAdd"><summary>Add a local skill</summary>
            <p>Save a private text copy in Studio. This does not install code. Removing it from this Agent keeps the copy.</p>
            <label>Skill name<input id="agentName" maxlength="64" placeholder="weekly-summary"></label>
            <label>Instruction file · UTF-8, up to 64 KiB<input id="agentFile" type="file" accept=".txt,.md,text/plain,text/markdown"></label>
            <p id="agentFileStatus" role="status"></p>
            ${button('agentSaveFile','Save skill to Studio')}
          </details>
        </section>
        <section id="agentFiles">
          <div class="row wrap"><h3 class="grow">Local source tools</h3>${button('agentAll','Select all')}</div>
          <p>Approve files under Local references when you start a run.</p>
          <details><summary>How to enable Local references</summary>
            <p>Connect an object input to a Verify source files check. Leave Inventory SHA-256 empty.</p>
          </details>
          ${Object.entries(tools).map(([id,title])=>`<label class="agentRow"><input type="checkbox" id="agent-${id}">${title}<small>${id}</small></label>`).join('')}
          <p>${boundary}</p>
        </section>
        <details id="mcpDirectory"><summary id="agentServerTitle">Codex MCP servers</summary>
          <div id="mcpSelected"></div>
          <p>Review a local command or public HTTPS server to choose its tools. Use included usage. Studio cannot import sign-ins or secrets.</p>
          <details id="mcpSets"><summary>Saved tool sets on this Mac</summary>
            <p>Studio rechecks the server and tools before use. Saving a set grants no access.</p>
            <div id="mcpBookmarks"></div>
            <div class="row wrap">${button('mcpRefreshSets','Reload saved tools','quiet')}<small id="mcpSetsStatus" role="status"></small></div>
          </details>
          <label>Find a server or tool<input type="search" id="agentServerSearch" autocomplete="off"></label>
          <div id="agentServers" class="agentList"></div><div id="mcpPicker"></div>
        </details>
        <div class="agentSave"><p><span id="agentScope"></span><span id="mcpScope"></span></p><div class="row wrap">
          ${button('agentDefault','Use run defaults')}${button('agentApply','Apply to Agent','primary')}
        </div></div>
      </div>`);
    const host=$('agentEditor');
    for(const [key,id] of [['Skills','agentInstructions'],['Servers','mcpDirectory'],['Files','agentFiles']]){
      click('open'+key,()=>{
        const section=$(id);
        if(id==='mcpDirectory') section.open=true;
        section.scrollIntoView?.({block:'start'});
        ({Skills:$('agentSearch'),Servers:$('agentServerSearch'),Files:$('agentAll')})[key].focus?.({preventScroll:true});
      });
    }
    const active=()=>host.isConnected&&$('modal').open&&current()===n&&at===revision&&!locked;
    function saveNeeds(needs){
      if(needs)n.config.needs=needs;else delete n.config.needs;
    }
    if(globalThis.AgentNeeds){
      AgentNeeds.bind('jobNeed-',n.config.needs,()=>{});
      click('jobNeed-Only',()=>{
        if(!active()||adding)return;
        const needs=AgentNeeds.read('jobNeed-');
        closeModal();
        edit(()=>saveNeeds(needs));
      });
    }
    const find=(id,digest)=>entries.find(row=>row.id===id&&row.digest===digest)||entries.find(row=>row.id===id);
    const chosen=id=>pins.find(row=>row.id===id);
    let servers=[];
    let serversSelected=!!old?.mcp?.length;
    const runChoice=$('agentRunTools');
    runChoice.checked=old?.runTools===true;
    runChoice.onchange=scope;
    const mcp=AgentMcp.editor(typeof qualified==='function'?qualified(n.id):n.id,old?.mcp,host,active,count=>{serversSelected=count>0;scope();});
    if(old?.mcp?.length) $('mcpDirectory').open=true;
    function renderServers(){
      const query=$('agentServerSearch').value.trim().toLowerCase();
      const found=servers.filter(s=>[s.name,...s.tools].join(' ').toLowerCase().includes(query));
      $('agentServerTitle').textContent='Codex MCP servers · '+servers.length+' registered';
      $('openServers').textContent='MCP servers'+(servers.length?' · '+servers.length:'');
      $('agentServers').innerHTML=found.map((s,i)=>'<div class="agentRow"><span class="grow"><strong>'+esc(s.name)+'</strong><small>'+
        esc((s.transport==='https'?'HTTPS':'Local')+' · '+(s.notice||s.tools.join(', ')||'Review to list tools'))+'</small></span>'+
        button('mcpCheck'+i,s.transport==='https'?'Review connection':'Review launch')+'</div>').join('')||
        (servers.length?'No matches.':'No readable registrations.');
      mcp.bind(found);
    }
    function toggle(row){
      if(!active()) return;
      const selected=chosen(row.id);
      if(selected?.digest===row.digest) pins=pins.filter(p=>p.id!==row.id);
      else if(selected) pins[pins.indexOf(selected)]=pin(row);
      else pins.push(pin(row));
      render();
    }
    async function preview(row){
      const index=++serial;
      const target=$('agentPreview');
      target.textContent='Reading selected instructions…';
      try{
        const data=await api('agent-preview',pin(row));
        if(!active()||serial!==index) return;
        if(data.id!==row.id||data.digest!==row.digest) throw Error('The file changed. Reload the catalog.');
        target.innerHTML='<strong>'+esc(short(row))+'</strong><pre tabindex="0">'+esc(data.text)+'</pre>';
      }catch(e){if(active()&&serial===index) target.textContent=e.message;}
    }
    function rows(data,root,prefix){
      root.innerHTML=data.map((row,i)=>`<div class="agentRow">
        <label><input type="checkbox" id="${prefix}${i}"${chosen(row.id)?.digest===row.digest?' checked':''}>
          <span>${esc(row.name)}<small>${row.id===user?'~/.codex/AGENTS.md':esc(row.source)}</small></span>
        </label>${button(prefix+'view'+i,'Preview','quiet')}</div>`).join('');
      data.forEach((row,i)=>{
        $(prefix+i).onchange=()=>{toggle(row);$(prefix+i)?.focus({preventScroll:true});};
        click(prefix+'view'+i,()=>preview(row));
      });
    }
    function search(){
      const q=$('agentSearch').value.trim().toLowerCase();
      const items=entries.filter(row=>row.id!==user&&(row.id+' '+row.source).toLowerCase().includes(q));
      rows(items,$('agentList'),'agentSkill');
      if(!items.length) $('agentList').textContent=ready?'No matching skills.':'Catalog unavailable.';
    }
    function render(){
      $('agentCount').textContent=pins.length+' selected';
      $('agentPins').innerHTML=pins.map((p,i)=>{
        const row=find(p.id,p.digest),changed=row&&row.digest!==p.digest;
        return '<div class="agentRow"><span class="grow">'+(i+1)+'. '+esc(short(p))+
          (!row?' · Unavailable':changed?' · Changed':'')+'</span>'+
          (changed&&entries.filter(x=>x.id===p.id).length===1?button('agentUpdate'+i,'Use new version'):changed?'<small>Preview and select a version below.</small>':'')+button('agentRemove'+i,'Remove','quiet')+'</div>';
      }).join('');
      pins.forEach((p,i)=>{
        click('agentRemove'+i,()=>toggle(p));
        if($('agentUpdate'+i)) click('agentUpdate'+i,()=>{pins[i]=pin(find(p.id));render();});
      });
      if(find(user)) rows([find(user)],$('agentUser'),'agentUserFile');
      else $('agentUser').innerHTML='<label class="agentRow"><input type="checkbox" disabled>User AGENTS.md unavailable</label>'+
        '<small>Check ~/.codex/AGENTS.md and reload the catalog.</small>';
      search();
      const all=Object.keys(tools).every(id=>selected.has(id));
      $('agentAll').textContent=all?'Clear all':'Select all';
      for(const id of Object.keys(tools)) $('agent-'+id).checked=selected.has(id);
      scope();
    }
    function scope(){
      if(!pins.length)runChoice.checked=false;
      $('agentRunChoice').hidden=!pins.length;
      runChoice.disabled=!pins.length||(serversSelected&&!runChoice.checked);
      const conflict=serversSelected&&runChoice.checked;
      $('agentRunHint').textContent=serversSelected?
        'Choose either MCP tools or run tools for this Agent. Remove the MCP selection to use run tools.':
        'In Run, approve working files or public web search separately. Choose original file tools below.';
      $('agentScope').textContent=names([...selected])+' · '+pins.length+' extra instruction'+(pins.length===1?'':'s')+
        (conflict?' · Remove MCP or turn off run tools':runChoice.checked?' · Run tools if approved':' · No working files or Exa');
      $('agentApply').disabled=adding||conflict||pins.some(p=>find(p.id,p.digest)?.digest!==p.digest);
      $('agentDefault').disabled=adding;
    }
    async function reload(){
      const index=++serial;
      $('agentPreview').textContent='';
      $('agentStatus').textContent='Checking local instructions…';
      $('agentReload').disabled=true;
      entries=[];servers=[];ready=false;
      render();renderServers();
      try{
        const result=await api('agent-catalog',{});
        if(!active()||index!==serial) return;
        entries=result.instructions;
        servers=result.servers;
        ready=true;
        $('agentStatus').textContent=result.warnings.join(' ');
      }catch(e){if(active()) $('agentStatus').textContent=e.message;}
      finally{if(active()){$('agentReload').disabled=false;render();renderServers();}}
    }
    $('agentSearch').oninput=search;
    $('agentServerSearch').oninput=renderServers;
    click('agentReload',reload);
    for(const id of Object.keys(tools)) $('agent-'+id).onchange=event=>{
      if(event.target.checked) selected.add(id);else selected.delete(id);
      render();
    };
    click('agentAll',()=>{
      selected=new Set(selected.size===3?[]:Object.keys(tools));
      render();
    });
    click('agentSaveFile',async()=>{
      if(!active()||adding) return;
      const field=$('agentFile'),file=field.files[0],name=$('agentName').value.trim();
      const status=$('agentFileStatus');
      if(!name||!file||!file.size||file.size>65536){
        status.textContent='Enter a name and choose a nonempty UTF-8 file up to 64 KiB.';return;
      }
      adding=true;
      $('agentSaveFile').disabled=true;
      render();
      try{
        let text;
        try{text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());}
        catch{throw Error('Cannot read this file as UTF-8. Choose a text or Markdown file.');}
        if(!active()||file!==field.files[0]||name!==$('agentName').value.trim()) return;
        const row=await api('agent-add',{name,text});
        if(!active()) return;
        status.textContent='Saved '+row.name+'. Select the skill above to include it.';
        $('agentSearch').value=row.name;
        field.value='';$('agentName').value='';
        await reload();
      }catch(e){if(active()) status.textContent=e.message;}
      finally{if(active()){adding=false;$('agentSaveFile').disabled=false;render();}}
    });
    function apply(useDefault){
      if(!active()||adding) return;
      if(!useDefault&&$('agentApply').disabled) return;
      if(useDefault&&!confirm('Remove added instructions and MCP tools? This Agent can then use all approved original file tools, working files and web search when granted in Run.')) return;
      const extra=mcp.save(useDefault);
      const needs=globalThis.AgentNeeds?.read('jobNeed-');
      closeModal();
      edit(()=>{
        if(needs!==undefined)saveNeeds(needs);
        if(useDefault) delete n.config.access;
        else n.config.access={instructions:pins.map(pin),tools:[...selected],...(pins.length&&runChoice.checked?{runTools:true}:{}),...extra};
      });
    }
    click('agentDefault',()=>apply(true));
    click('agentApply',()=>apply(false));
    return reload();
  }

  function reviewMarkup(data){
    if(!data.ticket||!data.agents?.length||data.agents.some(a=>a.tools.some(id=>!Object.hasOwn(tools,id)))) throw Error('Review Agent access again.');
    return '<p>Each Agent keeps its task instructions. '+warning+'</p>'+data.agents.map(a=>`<section>
      <strong>Agent · <bdi>${esc(a.node)}</bdi></strong>
      <p>${esc(scopeText(a))}</p>
      ${a.runTools?'<p>This Agent can use working files and web search if you approve them. When the Agent chooses searches, Studio sends these instructions after search closes.</p>':''}
      ${a.tools.length?'<small>'+esc(a.tools.join(' · '))+'</small>':''}
      ${a.instructions.map(row=>`<details open><summary>${esc(short(row))}</summary>
        <pre tabindex="0">${esc(row.text)}</pre></details>`).join('')||'<p>'+extras+'.</p>'}
      </section>`).join('')+'<small>'+boundary+'</small>'+AgentMcp.review(data);
  }
  function sheet(){
    return '<section class="runSection agentBox"><h3>Agent resources</h3>'+
      '<p>Review the instructions and tools for each step. Approval expires in five minutes.</p>'+
      button('agentReview','Review Agent access')+'<div id="agentReviewText"></div></section>';
  }
  function bindSheet(definition,digest,refresh,canChoose=true,reviewResources=null){
    const load=$('agentReview'),body=$('agentReviewText');
    let review=null,expires=0,connections=null;
    function pinned(g){
      return g.nodes.some(n=>n.config?.access?.instructions?.length||
        (['cycle','repeat'].includes(n.kind)&&(n.config.limit??1)>0&&pinned(g.packages[n.config.pin])));
    }
    function reset(message='',repair=false){
      review=null;
      body.textContent=message;
      load.textContent='Review Agent access';
      if(repair&&reviewResources&&pinned(definition)){
        const open=document.createElement('button');
        open.type='button';
        open.id='agentRepairGuidance';
        open.className='raised';
        open.textContent='Review resources here';
        open.onclick=()=>{if(open.isConnected&&!load.disabled)reviewResources();};
        body.append(open);
      }
    }
    click('agentReview',async()=>{
      if(load.disabled) return;
      load.disabled=true;
      reset('Checking instruction versions…');
      refresh();
      const until=Date.now()+300000;
      try{
        const data=await api('agent-review',{graph:definition});
        if(!load.isConnected||!$('modal').open) return;
        if(data.digest!==digest) throw Error('The graph changed. Reopen Run.');
        body.innerHTML=reviewMarkup(data)+
          '<label class="runGrant"><input type="checkbox" id="agentConsent"><span>Allow these Agent resources for this run</span></label>';
        const consent=$('agentConsent');
        consent.onchange=refresh;
        review=data;
        connections=AgentMcp.prepare(data,()=>review===data,()=>{consent.disabled=false;refresh();});
        consent.disabled=!!connections;
        expires=until;
        load.textContent='Refresh review';
      }catch(error){
        if(load.isConnected)reset(error.message+(reviewResources&&pinned(definition)?
          ' Check the local catalog for changed or missing guidance. Your inputs stay here. ':
          ' If a file changed, reselect it on the Agent and start a new run.'),true);
      }finally{if(load.isConnected){load.disabled=false;refresh();}}
    });
    return {
      issue(references,point,readersSkipped=false){
        if(!review) return point('Review Agent access before starting.',load);
        if(Date.now()>=expires) return point('Agent review expired. Refresh the review.',load);
        if(connections&&!connections.ready) return point('Review each MCP connection.', $('mcpLaunch')||$('mcpUse')||load);
        if(!references&&!readersSkipped&&review.agents.some(a=>a.tools.length))
          return point(canChoose?'Choose Local references and approve files in Inputs, or remove source tools from the Agent.':
            'This graph needs a Verify source files check with an unpinned input. Add it or remove source tools from the Agent.',load);
        if(!$('agentConsent').checked) return point('Confirm the reviewed Agent resources.',$('agentConsent'));
        return null;
      },
      consent(){
        if(!review||(connections&&!connections.ready)||Date.now()>=expires||!$('agentConsent').checked)
          throw Error('Review Agent access again.');
        return {ticket:review.ticket,confirmed:true};
      },
      change(next,checksum,choose=canChoose){
        canChoose=choose;
        definition=next;
        digest=checksum;
        reset('The workflow changed. Review Agent access again.');
      },
      started(){if(connections?.ready) AgentMcp.watch();},
      busy(value){
        load.disabled=value;
        if(review) $('agentConsent').disabled=value;
      },
      reset:message=>reset(message,true)
    };
  }
  function disconnected(r){
    return r?.accessConnected===false&&!['completed','cancelled','rejected','halted'].includes(r.status);
  }
  function banner(r){
    if(r.accessConnected===true&&r.graph&&AgentMcp.has(r.graph)&&!['completed','cancelled','rejected','halted'].includes(r.status))
      return button('mcpDisconnect','Disconnect MCP tools','quiet');
    if(!disconnected(r)) return '';
    return '<section class="agentBox"><h3>Reconnect Agent resources</h3>'+
      '<p>Review this saved run’s instructions and tools before continuing. Reconnecting does not start work or clear other holds.</p>'+
      button('agentReconnect','Review Agent access…')+'</section>';
  }
  async function reconnect(source,after){
    if($('modal').open||run!==source||!disconnected(source)||acting) return;
    const {id,digest}=source;
    const valid=()=>run?.id===id&&run.digest===digest&&disconnected(run)&&!acting;
    modal('Reconnect Agent resources','<div id="agentReconnectReview" class="agentBox" role="status">Checking this run…</div>');
    const host=$('agentReconnectReview');
    const active=()=>host.isConnected&&$('modal').open;
    try{
      const result=await api('agent-review',{id});
      if(!active()) return;
      if(!valid()||result.digest!==digest) throw Error('The run changed. Refresh and try again.');
      host.innerHTML='<p>Saved run · '+esc(id)+'</p>'+reviewMarkup(result)+
        '<p>Reconnect these resources for this run only. Nothing starts until you choose a separate action.</p>'+
        button('agentConfirm','Reconnect for this run','primary');
      const confirm=$('agentConfirm');
      const connections=AgentMcp.prepare(result,valid,()=>{confirm.disabled=false;});
      confirm.disabled=!!connections;
      click('agentConfirm',async()=>{
        if(confirm.disabled||!active()||(connections&&!connections.ready)) return;
        if(!valid()) throw Error('Refresh the current run before reconnecting.');
        confirm.disabled=true;
        try{
          const reply=await api('agent-reconnect',{id,accessConsent:{ticket:result.ticket,confirmed:true}});
          if(reply.id!==id||reply.connected!==true) throw Error('Check the saved run before continuing.');
        }catch(error){
          if(active()) host.textContent=error.message+' Close this dialog and review access again.';
          return;
        }
        if(connections) AgentMcp.watch();
        const proceed=active();
        if(proceed) closeModal();
        if(run?.id===id) await refreshRun();
        if(proceed&&run?.id===id&&run.accessConnected===true&&!$('modal').open&&typeof after==='function') after();
      });
    }catch(error){
      if(active()) host.textContent=error.message+' If an instruction changed, update the Agent in an editable copy and review a new run.';
    }
  }
  function observe(r){
    if(r.accessConnected===true&&r.graph&&AgentMcp.has(r.graph)) AgentMcp.watch();
  }
  async function disconnect(r){
    if(run!==r||!confirm('Stop the MCP servers for this run? This cannot undo a tool call. Review the saved tools again before continuing.')) return;
    const reply=await api('mcp-close',{id:r.id});
    if(!reply.ok) throw Error('Could not confirm disconnection. Check the run.');
    AgentMcp.watch();
    if(run?.id===r.id) await refreshRun();
  }
  return {summary,configure,has,sheet,bindSheet,banner,reconnect,disconnected,observe,disconnect};
})();

// Registration names alone cannot grant a connection. Only window tickets launch a process.
const AgentMcp=(()=>{
  const order=(a,b)=>a<b?-1:a>b?1:0;
  const compare=(a,b)=>order(a.server,b.server);
  const format=value=>esc(JSON.stringify(value,null,2).replace(/[\u202a-\u202e\u2066-\u2069]/g,c=>'\\u'+c.charCodeAt(0).toString(16)));
  const pinList=selection=>selection.tools.map(t=>t.name).join(', ');
  const matches=(left,right)=>left?.server===right.server&&left.registration===right.registration&&
    left.tools?.length===right.tools.length&&right.tools.every((t,i)=>left.tools[i].name===t.name&&left.tools[i].digest===t.digest);
  const active=(host)=>host.isConnected&&$('modal').open;
  const changed='The registration or tool definitions changed. Select the tools again in an editable Agent and review a new run.';
  async function close(ticket){
    if(!ticket) return;
    try{await api('mcp-close',{ticket});}
    catch{notify('Could not confirm disconnection. Check the server before connecting again.');}
  }
  function onDismiss(host,cleanup){
    if(typeof MutationObserver==='undefined') return;
    const observer=new MutationObserver(()=>{
      if(!active(host)){observer.disconnect();cleanup();}
    });
    observer.observe($('modal'),{childList:true,subtree:true,attributes:true,attributeFilter:['open']});
  }

  // One temporary launch at a time. A successful choice hands its ticket to the run review.
  async function connect(host,node,server,pinned,valid,done){
    let ticket,ended=false;
    const current=()=>!ended&&active(host)&&valid();
    function drop(){
      ended=true;
      const previous=ticket;
      ticket=null;
      return close(previous);
    }
    onDismiss(host,drop);
    function fail(error){
      if(active(host)){
        host.textContent=error.message||'Check the MCP registration.';
        host.setAttribute('role','alert');
        host.scrollIntoView?.({block:'center'});
      }
      return drop();
    }
    function submit(id,fn){
      const control=$(id);
      click(id,async()=>{
        if(!current()||!control.isConnected||control.disabled) return;
        control.disabled=true;
        try{await fn();}catch(error){await fail(error);}
      });
    }
    host.textContent='Reading the Codex registration…';
    try{
      const p=await api('mcp-preview',{node,server,...(pinned?{selection:pinned}:{})});
      ticket=p.ticket;
      if(!current()) return drop();
      if(p.server!==server||p.node!==node||!p.registration||(pinned&&p.registration!==pinned.registration)) throw Error(changed);
      if(p.connected===true&&pinned){
        ended=true;
        return done(pinned,null);
      }
      const remote=p.transport==='https';
      if(!ticket||!p.files||(remote?!p.endpoint:!p.command||!Array.isArray(p.args))) throw Error('Cannot verify this registration.');
      host.innerHTML=`<h3>${remote?'Connect to':'Launch'} ${esc(server)} for ${esc(node)}?</h3>
        ${remote?'<strong>Public endpoint · No sign-in</strong><pre tabindex="0">'+esc(p.endpoint)+'</pre>':
          '<strong>Command and arguments</strong><pre tabindex="0">'+format([p.command,...p.args])+'</pre>'}
        <p>${esc(p.warning)}</p>
        <small>Studio checks account and administrator policy first. No model request. Unused connections expire in five minutes.</small>
        <details><summary>Registration and file digests</summary><pre tabindex="0">${format({registration:p.registration,files:p.files})}</pre></details>
        <div class="row wrap">${button('mcpBack','Cancel')}${button('mcpLaunch',remote?'Connect without signing in':'Launch & list tools','primary')}</div>`;
      host.scrollIntoView?.({block:'start'});
      if(pinned&&host.closest?.('#agentEditor')){
        $('mcpBack').focus({preventScroll:true});
        $('mcpBack').scrollIntoView({block:'nearest'});
      }
      submit('mcpBack',async()=>{host.textContent='Canceled. Review the registration again to connect.';await drop();});
      submit('mcpLaunch',async()=>{
        host.textContent='Waiting for the server…';
        const live=await api('mcp-launch',{ticket,confirmed:true});
        if(!current()) return close(live.ticket);
        if(live.ticket!==ticket||live.server!==server||live.node!==node||live.registration!==p.registration) throw Error(changed);
        const list=live.tools;
        if(!list?.length) throw Error('This server offered no eligible tools.');
        const eligible=new Map(list.map(t=>[t.name,t]));
        if(eligible.size!==list.length||pinned?.tools.some(t=>eligible.get(t.name)?.digest!==t.digest)) throw Error(changed);
        const rows=pinned?pinned.tools.map(t=>eligible.get(t.name)):list;
        host.innerHTML=`<h3>${esc(server)} · ${esc(node)}</h3>
          <p>${pinned?'These tools match the saved selection.':'Choose tools for this Agent only.'} Codex receives their names, descriptions and input formats. Review each call and result. The service may charge separately.</p>
          ${pinned?'':button('mcpAll','Full access to these tools')}
          <div class="mcpTools">${rows.map((tool,i)=>`<section>
            <label class="agentRow">${pinned?'':'<input type="checkbox" id="mcpTool'+i+'">'}<bdi>${esc(tool.name)}</bdi></label>
            <p>${esc(tool.description)}</p>
            <details><summary>Input schema and digest</summary><pre tabindex="0">${format(tool.inputSchema)}</pre><small>${esc(tool.digest)}</small></details>
          </section>`).join('')}</div>
          <div class="row wrap">${button('mcpStop',remote?'Disconnect':'Stop server')}${button('mcpUse',pinned?'Connect saved tools':'Use selected tools','primary')}</div>`;
        host.scrollIntoView?.({block:'start'});
        const picks=()=>rows.filter((t,i)=>pinned||$('mcpTool'+i).checked);
        if(!pinned){
          function update(){
            const count=picks().length;
            $('mcpAll').textContent=count===rows.length?'Clear all':'Full access to these tools';
            $('mcpUse').disabled=!count;
            $('mcpUse').textContent='Use selected tools · '+count;
          }
          rows.forEach((_,i)=>$('mcpTool'+i).onchange=update);
          click('mcpAll',()=>{
            const checked=picks().length!==rows.length;
            rows.forEach((_,i)=>$('mcpTool'+i).checked=checked);
            update();
          });
          update();
        }
        submit('mcpStop',async()=>{host.textContent='Disconnecting…';await drop();host.textContent='Review the registration again to connect.';});
        submit('mcpUse',async()=>{
          const tools=picks().map(({name,digest})=>({name,digest})).sort((a,b)=>order(a.name,b.name));
          if(!tools.length) throw Error('Select at least one tool.');
          host.textContent='Checking the selected tools…';
          const result=await api('mcp-select',{ticket,tools:tools.map(t=>t.name)});
          if(!current()) return drop();
          if(result.node!==node||!matches(result.selection,{server,registration:p.registration,tools})) throw Error(changed);
          ended=true;
          const retained=ticket;
          ticket=null;
          done(result.selection,retained);
        });
      });
    }catch(error){await fail(error);}
  }

  // Tickets stay in this window. Removing a saved choice can also stop an unbound process.
  const retained=new Map();
  const keyOf=(node,server)=>JSON.stringify([node,server]);
  function stopStaged(node,server){
    const key=keyOf(node,server),ticket=retained.get(key);
    retained.delete(key);
    if(ticket) close(ticket);
  }
  function editor(node,saved,host,valid,onCount){
    let selected=[...(saved||[])],committed=false;
    const staged=new Map();
    function discard(server){
      staged.delete(server);
      stopStaged(node,server);
    }
    onDismiss(host,()=>{if(!committed) for(const server of staged.keys()) discard(server);});
    const savedPanel=$('mcpSets'),bookmarks=$('mcpBookmarks'),notice=$('mcpSetsStatus');
    let serial=0,known=[];
    const named=s=>known.find(item=>matches(item.selection,s))?.label;
    const canKeep=s=>staged.has(s.server)&&!named(s);
    const same=(a,b)=>a.key===b.key&&a.label===b.label&&matches(a.selection,b.selection);
    function begin(){
      const box=$('mcpPicker');
      box.innerHTML='<section id="mcpSetup"></section>';
      return $('mcpSetup');
    }
    function review(server,pin=null){
      if(!valid()) return;
      const part=begin();
      return connect(part,node,server,pin,valid,(selection,ticket)=>{
        selected=selected.filter(entry=>entry.server!==server);
        selected.push(selection);selected.sort(compare);
        if(ticket){
          staged.set(server,ticket);
          retained.set(keyOf(node,server),ticket);
        }
        part.textContent='Selected for this Agent. Choose Apply to Agent to save the tool versions.';
        render();
        const focus=canKeep(selection)?$('mcpKeep'+selected.indexOf(selection)):$('agentApply');
        focus?.focus?.();
      });
    }
    async function refresh(message=''){
      const seq=++serial;
      if(!valid()||!savedPanel.open)return;
      bookmarks.textContent='Looking for saved tools…';
      notice.textContent='';
      try{
        const {items,skipped}=await api('mcp-sets',{action:'list'});
        if(!valid()||seq!==serial||!savedPanel.open)return;
        known=items;
        render();
        bookmarks.innerHTML=items.map(({label,selection:s},i)=>
          '<div class="agentRow"><span><strong>'+esc(label)+'</strong><small>'+
          esc(s.server+' · '+pinList(s))+'</small></span><div class="row wrap">'+
          button('mcpUseSet'+i,'Review setup')+button('mcpForget'+i,'Forget…','quiet')+'</div></div>').join('')||
          '<p>Choose a registered server below, select its tools and choose <strong>Keep setup…</strong>.</p>';
        notice.textContent=[message,skipped?'Some saved tools could not be verified.':''].filter(Boolean).join(' ');
        items.forEach((item,i)=>{
          const {key,selection:s}=item;
          const current=()=>valid()&&seq===serial&&savedPanel.open;
          click('mcpUseSet'+i,async()=>{
            if(!current())return;
            const host=begin();
            host.textContent='Checking the saved selection…';
            try{
              const row=await api('mcp-sets',{action:'read',key});
              if(!valid()||!host.isConnected)return;
              if(!current()){host.textContent='Selection unchanged.';return;}
              if(!same(row,item))throw Error('Saved tools changed. Reload and choose again.');
              const previous=selected.find(entry=>entry.server===s.server);
              if(previous&&!matches(previous,s)&&!confirm('Replace '+pinList(previous)+' with '+pinList(s)+' for '+node+' after review? Other Agents keep their tools.')){
                host.textContent='Selection unchanged.';
                return;
              }
              await review(s.server,s);
            }catch(e){
              if(current()&&host.isConnected){
                host.textContent='';
                notice.textContent=e.message;
                $('mcpRefreshSets').focus?.();
              }
            }
          });
          click('mcpForget'+i,async()=>{
            if(!current()||!confirm('Forget “'+item.label+'” for '+s.server+' on this Mac? Existing graphs, registrations and running sessions stay unchanged.'))return;
            try{
              const reply=await api('mcp-sets',{action:'forget',key});
              if(!current())return;
              if(reply.forgot!==key)throw Error('Reload to check which tools were removed.');
              await refresh('Forgot '+item.label+'.');
              if(valid())$('mcpRefreshSets').focus?.();
            }catch(e){if(current())notice.textContent=e.message;}
          });
        });
      }catch(e){if(valid()&&seq===serial)bookmarks.textContent=e.message;}
    }
    savedPanel.ontoggle=()=>{
      if(savedPanel.open)return refresh();
      serial++;
    };
    click('mcpRefreshSets',()=>refresh());
    function keep(selection,ticket){
      if(!valid()||!ticket)return;
      const part=begin();
      part.innerHTML='<h3>Keep these tools on this Mac?</h3><p>'+esc(selection.server+' · '+pinList(selection))+
        '</p><label>Name for this tool set<input id="mcpSetName" autocomplete="off" maxlength="64"></label>'+
        '<p>Leave out account details. Only the name, server and pinned tools stay here. This saves separately from your edits.</p>'+
        '<small id="mcpSetError" role="alert"></small><div class="row wrap">'+button('mcpKeepCancel','Cancel')+
        button('mcpKeepSave','Save tool set','primary')+'</div>';
      const input=$('mcpSetName'),save=$('mcpKeepSave'),cancel=$('mcpKeepCancel');
      input.value=selection.server;
      input.focus?.();input.select?.();
      click('mcpKeepCancel',()=>{
        if(!valid()||!part.isConnected||cancel.disabled)return;
        part.textContent='No tool set saved.';
        $('mcpKeep'+selected.indexOf(selection))?.focus?.();
      });
      input.onkeydown=event=>{
        if(event.isComposing||event.repeat||!['Enter','Escape'].includes(event.key))return;
        event.preventDefault();
        event.stopPropagation();
        (event.key==='Enter'?save:cancel).click();
      };
      click('mcpKeepSave',async()=>{
        if(!valid()||!part.isConnected||save.disabled)return;
        save.disabled=cancel.disabled=input.disabled=true;
        const label=input.value.trim();
        try{
          const result=await api('mcp-sets',{action:'keep',ticket,label,selection,node});
          if(!valid()||!part.isConnected)return;
          if(result.label!==label||!matches(result.selection,selection))throw Error('Reload to verify the saved tools.');
          part.textContent='Saved on this Mac. Choose Apply to Agent to keep the changes to this Agent.';
          if(savedPanel.open)await refresh();
          else savedPanel.open=true;
          if(valid()&&part.isConnected&&savedPanel.open)savedPanel.querySelector?.('summary')?.focus();
        }catch(e){
          if(!valid()||!part.isConnected)return;
          save.disabled=cancel.disabled=input.disabled=false;
          $('mcpSetError').textContent=e.message;
          input.focus?.();
        }
      });
    }
    function render(){
      const count=selected.reduce((sum,item)=>sum+item.tools.length,0);
      onCount?.(count);
      $('mcpScope').textContent=count?' · '+count+' MCP tool'+(count===1?'':'s'):'';
      $('mcpSelected').innerHTML=selected.map((s,i)=>`<div class="agentRow"><span class="grow">
        <strong>${esc(s.server)}</strong><small>${esc(pinList(s))}</small>
        ${named(s)?'<small class="localSet">Saved · '+esc(named(s))+'</small>':''}</span>
        ${canKeep(s)?button('mcpKeep'+i,'Keep setup…'):''}${button('mcpRemove'+i,'Remove','quiet')}</div>`).join('');
      selected.forEach((s,i)=>{if(canKeep(s))click('mcpKeep'+i,()=>keep(s,staged.get(s.server)));});
      selected.forEach((s,i)=>click('mcpRemove'+i,()=>{
        if(!valid()) return;
        $('mcpPicker').textContent='';
        discard(s.server);
        selected.splice(i,1);
        render();
      }));
    }
    render();
    return {
      bind(servers){
        servers.forEach((s,i)=>click('mcpCheck'+i,()=>review(s.name)));
      },
      save(clear){
        if(clear) for(const row of selected) discard(row.server);
        committed=true;
        return selected.length?{mcp:selected}:{};
      }
    };
  }

  function entries(data){
    return data.agents.flatMap(agent=>(agent.mcp||[]).map(selection=>({node:agent.node,selection})));
  }
  function review(data){
    const steps=entries(data);
    return steps.length?`<section><h3>MCP connections</h3>
      <p>You decide on each tool call and again before its result goes to Codex.</p>
      ${steps.map(({node,selection},i)=>`<details><summary><bdi>${esc(node)} · ${esc(selection.server)}</bdi> · <span id="mcpState${i}">Waiting</span></summary>
        <pre tabindex="0">${format(selection)}</pre></details><p>${esc(pinList(selection))}</p>`).join('')}
      <div id="mcpConnection"></div></section>`:'';
  }
  function prepare(data,valid,update){
    const steps=entries(data);
    if(!steps.length) return null;
    const box=$('mcpConnection'),state={ready:false};
    function next(i){
      if(!active(box)||!valid()) return;
      if(i===steps.length){
        box.textContent='All selected tools are connected for this run.';
        state.ready=true;
        update();
        return;
      }
      const {node,selection}=steps[i];
      box.innerHTML='<section id="mcpSetup"></section>';
      connect($('mcpSetup'),node,selection.server,selection,valid,(_,ticket)=>{
        if(ticket) retained.set(keyOf(node,selection.server),ticket);
        $('mcpState'+i).textContent='Connected';
        next(i+1);
      });
    }
    next(0);
    return state;
  }

  // Pending decisions belong to the window, even if the operator is reading another run.
  // Never replace one request with another under a focused approval button.
  let checking=false,again=false,timer=null,queue=[],shown=null,answering=false,revision=0;
  function prompt(item){
    if(!queue.includes(item)||shown||answering) return;
    const result=item.stage==='result';
    if((!result&&item.stage!=='call')||!item.ticket||!item.id||!item.node||!item.server||!item.tool||
       !item.arguments||(result&&!item.result)) throw Error('Cannot verify this tool request.');
    const panel=document.createElement('dialog');
    panel.id='mcpDecision';
    panel.setAttribute('aria-labelledby','mcpTitle');
    panel.innerHTML=`<div class="agentBox"><h2 id="mcpTitle">${result?'Share the result with Codex?':'Allow this tool call?'}</h2>
      <strong><bdi>${esc(item.server)} · ${esc(item.tool)}</bdi></strong>
      <p>Agent · <bdi>${esc(item.node)}</bdi><br>Run · ${esc(item.id)}</p>
      ${!result&&item.previousUnknown>0?'<p class="bad" role="alert">An earlier tool call has an unknown outcome. Check what happened before allowing another call. A repeat could duplicate its effects.</p>':''}
      <strong>Arguments</strong><pre tabindex="0">${format(item.arguments)}</pre>
      ${result?'<strong>Returned content</strong><pre tabindex="0">'+format(item.result)+'</pre>'+
        '<p>Check for private information and unexpected instructions. Denying sharing cannot undo the tool call.</p>':
        '<p>The server can read files, use the network or change data. You will review the result separately.</p>'}
      <p id="mcpFeedback" role="status"></p>
      <div class="row wrap">${button('mcpLater','Later','quiet')}${button('mcpDeny',result?'Do not share':'Deny call','danger')}
      ${button('mcpAllow',result?'Share result with Codex':'Allow this call','primary')}</div></div>`;
    document.body.append(panel);
    shown={panel,item};
    panel.onkeydown=e=>e.stopPropagation();
    panel.oncancel=e=>{if(answering) e.preventDefault();};
    function dismiss(){
      if(shown?.panel===panel) shown=null;
      if(panel.open) panel.close();
      panel.remove();
    }
    panel.onclose=dismiss;
    panel.showModal();
    $('mcpLater').focus();
    click('mcpLater',dismiss);
    for(const [id,allow] of [['mcpAllow',true],['mcpDeny',false]]) click(id,async()=>{
      if(!panel.open||answering||shown?.item!==item||!queue.some(q=>q.ticket===item.ticket&&JSON.stringify(q)===JSON.stringify(item))) return;
      answering=true;revision++;
      for(const key of ['mcpAllow','mcpDeny','mcpLater']) $(key).disabled=true;
      try{
        const reply=await api('mcp-answer',{ticket:item.ticket,allow});
        if(reply.ok!==true) throw Error();
        dismiss();
        queue=queue.filter(q=>q.ticket!==item.ticket);
        display();
      }catch{
        $('mcpFeedback').textContent='Decision not confirmed. Close this window and check the run. No automatic retry.';
        $('mcpLater').disabled=false;
        $('mcpLater').textContent='Close';
      }finally{answering=false;watch();}
    });
  }
  function display(error=false){
    let dock=$('mcpWaiting');
    if(!queue.length&&!error){dock?.remove();return;}
    if(!dock){
      dock=document.createElement('div');dock.id='mcpWaiting';
      dock.setAttribute('role','status');
      dock.innerHTML='<strong id="mcpWaitingText"></strong>'+button('mcpOpen','Review','primary');
      document.body.append(dock);
      click('mcpOpen',()=>queue.length?prompt(queue[0]):watch());
    }
    const parent=$('modal')?.open?$('modal'):document.body;
    if(dock.parentNode!==parent) parent.prepend(dock);
    $('mcpWaitingText').textContent=error?'Cannot check pending tool requests.':
      (queue[0].stage==='result'?'Tool result':'Tool call')+' waiting · '+queue[0].tool+
      (queue.length>1?' · '+queue.length+' decisions':'');
    $('mcpOpen').textContent=error?'Check again':'Review';
  }
  async function watch(){
    if(checking){again=true;return;}
    clearTimeout(timer);
    checking=true;
    let more=false;
    try{
      const at=revision;
      const reply=await api('mcp-pending',{});
      if(at!==revision) return;
      queue=reply.items;
      more=reply.active.length>0||queue.length>0;
      if(!answering){
        if(shown&&!queue.some(q=>q.ticket===shown.item.ticket&&JSON.stringify(q)===JSON.stringify(shown.item)))
          shown.panel.close();
        display();
      }
    }catch{
      if(!answering){queue=[];shown?.panel.close();display(true);}
    }finally{
      checking=false;
      if(again||more) timer=setTimeout(watch,again?20:1200);
      again=false;
    }
  }
  function has(g){
    return g.nodes.some(n=>n.config?.access?.mcp?.length||
      (['cycle','repeat'].includes(n.kind)&&(n.config.limit??1)>0&&has(g.packages[n.config.pin])));
  }
  return {editor,review,prepare,watch,has,entries};
})();
