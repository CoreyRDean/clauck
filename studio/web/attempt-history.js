'use strict';
// A run snapshot answers what happened, independent of today's tool settings.
globalThis.AttemptHistory=(()=>{
  const roles={agent:'Agent',review:'Review',dynamic:'Dynamic Cycle',human:'Form'};
  const kinds={first:'First attempt',check:'Review',retry:'Retry',revision:'Revision',
    repeat:'Repeat',recheck:'Recheck',comparison:'Compare with history'};
  const outcomes={reply:'Reply recorded',passed:'Check passed',failed:'Check failed',uncertain:'Result uncertain',
    resources:'Resource check failed',stopped:'Stopped',started:'No reply recorded'};
  const qty=(n,s,plural=s+'s')=>(n||0)+' '+(n===1?s:plural);
  const join=words=>words.filter(Boolean).join(' · ');
  const item=(title,body)=>'<div class="attemptLine"><strong>'+esc(title)+'</strong><div>'+body+'</div></div>';
  const note=s=>'<small>'+esc(s)+'</small>';
  const literal=s=>'<bdi>'+esc(s)+'</bdi>';
  function tools(c){
    const requests=['list_files','search_files','read_file','write_file','search_web','list_sources','search_sources','read_source']
      .reduce((sum,key)=>sum+(c[key]||0),0);
    return join([qty(requests,'built-in request'),qty(c.originals,'original read'),qty(c.files,'working file read'),
      c.list_files&&qty(c.list_files,'folder listing'),qty(c.searches,'web reply','web replies'),
      c.returns&&qty(c.returns,'approved MCP result'),c.failed&&qty(c.failed,'failed or unconfirmed tool request')]);
  }
  function details(row,access,checked,r){
    const c=row.calls,web=row.webEnabled;
    const webText=!web?'Web off':row.agentSearchLimit?'Agent can choose up to '+row.agentSearchLimit+' searches':
      row.publicSearchCount==null?'Web on · exact count unknown':qty(row.publicSearchCount,'exact search','exact searches')+' approved';
    const selected=access?ResourcePlan.names(access):'List files, search text and read files';
    const extras=access?.instructions||[],servers=access?.mcp||[];
    const hasTools=access&&!!(access.tools.length||servers.length);
    const mode=access?.runTools?'Pinned guidance with run tools':access?(hasTools?'Selected tools only':'No tools selected'):(row.role==='agent'?'Run defaults':'No working folder or built-in web search');
    let body=item('At start',esc(join([mode,(!access||access.runTools)&&row.role==='agent'&&
      (web===undefined?'No built-in folder or web access recorded':
        join([row.folderEnabled?'Working folder on':'Working folder off',webText]))])));
    if(access){
      const current=['completed','cancelled','rejected','halted'].includes(r.status)?'':
        r.accessConnected?' This run has approval. Studio checks the selected resources again before use.':
        ' Review and reconnect access in Runs before continuing.';
      body+=note((access.runTools?'Working files and search need separate approval.':'Run defaults cannot add working files or web search to this selection.')+current);
    }
    if(extras.length){
      const status=!row.selectionRecorded?'Selected · no request receipt':
        checked?'Included in the request · record checked':'Selection recorded with the reply';
      body+=item('Guidance',esc(status)+extras.map(p=>'<small>'+literal(p.id)+' · '+esc(p.digest.slice(0,10))+'</small>').join('')+
        (row.selectionRecorded?note('Check the output to see whether the Agent followed the instructions.'):'')+
        '<button type="button" class="raised" data-pin-step="'+esc(row.node)+'">Check local versions</button>'+
        '<small role="status">Reads only these instruction files on this Mac. No access changes.</small>');
    }
    if(row.reader||access?.tools.length||c.list_sources||c.search_sources||c.read_source){
      body+=item('Originals',esc(row.reader?selected:'No reader setting recorded')+
        note(join([qty(c.list_sources,'list request'),qty(c.search_sources,'text search','text searches'),
          qty(c.read_source,'read request'),qty(c.originals,'reply with bytes','replies with bytes')])));
    }
    if(row.folderEnabled||c.list_files||c.search_files||c.read_file||c.write_file){
      body+=item('Folder requests',esc(join([qty(c.list_files,'listing'),qty(c.search_files,'search','searches'),
        qty(c.read_file,'read'),qty(c.write_file,'write')]))+note(qty(c.files,'file read with bytes','file reads with bytes')+
          '. Listing a folder does not read its files.'));
    }
    if(web||c.search_web){
      body+=item('Web',esc(join([qty(c.search_web,'request'),qty(c.searches,'reply','replies'),
        c.blocked&&c.blocked+' blocked locally',c.unconfirmed&&c.unconfirmed+' unconfirmed']))+
        note(row.closedWeb?'Web closed before the private assignment.':'Excerpts cannot confirm a full page read.'));
    }
    if(servers.length){
      const entries=servers.flatMap(s=>s.tools.map(t=>s.server+' / '+t.name));
      body+=item('Connected tools',entries.map((name,i)=>'<div>'+literal(name)+' · '+
        (row.returns?qty(row.returns[i],'approved result'):'No result receipt')+'</div>').join('')+
        note('Only results approved for return are counted. Check for other effects before retrying.'));
    }
    if(c.failed)body+='<p class="bad">'+qty(c.failed,'failed or unconfirmed request')+'. Check the Log for details.</p>';
    if(row.outcome==='resources')body='<p class="bad">Studio stopped before contacting the model. Check the selected resources before trying again.</p>'+body;
    else if(!row.received)body+=note('No confirmed reply. Check for activity before you retry.');
    return body;
  }
  function box(r,report,row,open){
    const key=row.node,step=r.trace[key],role=roles[row.role],kind=kinds[row.kind];
    const access=row.role==='agent'?globalThis.ResourcePlan?.target(r.graph,key.replace(/:\d+\//g,'/'))?.n.config.access:null;
    const important=['stopped','resources','uncertain','failed'].includes(row.outcome);
    const headline=join([row.kind!=='first'&&kind,row.check&&'Check '+row.check,row.simulated&&'Simulated']);
    const pins=access?.instructions||[];
    const c=row.calls,returned=row.returns?.reduce((sum,n)=>sum+n,0);
    const receipt=join([pins.length&&qty(pins.length,'instruction set')+(row.selectionRecorded?' recorded':' selected'),
      c.originals&&qty(c.originals,'original read'),c.files&&qty(c.files,'working file read'),
      c.list_files&&qty(c.list_files,'folder listing'),c.searches&&qty(c.searches,'web reply','web replies'),
      returned&&qty(returned,'MCP result'),c.failed&&qty(c.failed,'request without a confirmed reply','requests without a confirmed reply')]);
    return '<details class="attemptRow"'+(open?' open':'')+'><summary>'+
      '<span class="attemptName">'+literal(step.label||key)+'</span> <span class="'+(important?'bad':'muted')+'">'+
      esc(outcomes[row.outcome])+'</span>'+note(join([role===kind?null:role,headline,'Attempt '+row.attempt,'#'+row.start]))+
      (receipt?note(receipt):'')+'</summary><div class="attemptDetail">'+details(row,access,report.checked,r)+
      '<div class="row wrap"><button type="button" class="raised" data-attempt-node="'+esc(key)+'">View step</button>'+
      '<small>'+literal(key)+'</small></div></div></details>';
  }
  function totals(report,maximum){
    const rolesUsed=Object.entries(roles).filter(([kind])=>report.roles[kind]).map(([kind,label])=>
      qty(report.roles[kind],label+(kind==='review'?' check':' attempt')));
    const repeat=['revision','retry','recheck','comparison','repeat'].filter(k=>report.kinds[k]).map(k=>
      k==='retry'?qty(report.kinds[k],'retry','retries'):qty(report.kinds[k],k));
    const counter=maximum?report.used+' of '+maximum+(maximum===1?' attempt':' attempts'):qty(report.used,'model attempt');
    return '<div class="attemptTotals"><h3>'+esc(counter)+'</h3>'+note(join(rolesUsed))+
      (repeat.length?note('Includes '+join(repeat)):'')+'</div><p>'+esc(join([qty(report.received,'model reply','model replies'),
      report.simulated&&qty(report.simulated,'simulated attempt')]))+'</p><p>'+esc(tools(report.tools))+'</p>'+
      note((report.roles.review?'Each review check counts separately. ':'')+
        'A step can use an attempt before setup finishes. Tool requests count separately. Check your provider for charges.');
  }
  async function checkVersions(button,r,report){
    const node=button.dataset.pinStep,status=button.nextElementSibling;
    const pins=ResourcePlan.target(r.graph,node.replace(/:\d+\//g,'/'))?.n.config.access?.instructions;
    if(!pins?.length||button.disabled)return;
    button.disabled=true;
    status.textContent='Checking local versions…';
    try{
      const answer=await api('attempt-guidance',{id:r.id,seq:report.seq,digest:r.digest,node});
      if(!button.isConnected)return;
      if(answer.node!==node||answer.seq!==report.seq||answer.matches.length!==pins.length||
        !answer.matches.every(v=>typeof v==='boolean'))throw Error('Could not check the selected instructions.');
      const changed=pins.filter((p,i)=>!answer.matches[i]);
      status.textContent=changed.length?'Changed or unavailable · '+changed.map(p=>p.id).join(', ')+
        '. Restore the selected version or choose new guidance in a new run.':
        'All selected versions match now. This check does not approve access.';
      status.classList.toggle('bad',!!changed.length);
    }catch(error){
      if(button.isConnected)status.textContent=error.message;
    }finally{button.disabled=false;}
  }
  function show(root,r,report,key){
    const labels=new Map();
    for(const row of report.attempts)labels.set(row.node,r.trace[row.node].label||row.node);
    root.innerHTML=totals(report,r.callBudget?.maximum)+
      '<div class="attemptFilters"'+(labels.size<2?' hidden':'')+'><label for="attemptPick">Show attempts</label><select id="attemptPick"><option value="">All steps</option>'+
      [...labels].map(([id,title])=>'<option value="'+esc(id)+'">'+esc(title+' · '+id)+'</option>').join('')+
      '</select></div><div id="attemptFacts" role="status"></div><div id="attemptRows"></div>';
    const picker=root.querySelector('#attemptPick'),host=root.querySelector('#attemptRows');
    function render(){
      const filter=picker.value;
      const rows=report.attempts.filter(a=>!filter||a.node===filter).reverse();
      root.querySelector('#attemptFacts').textContent=join([qty(rows.length,'attempt'),'Newest first','Through event #'+report.seq]);
      host.replaceChildren();
      let offset=0;
      const more=document.createElement('button');
      more.type='button';
      more.className='raised';
      more.textContent='Show earlier attempts';
      more.id='earlierAttempts';
      function append(){
        const page=document.createElement('div');
        page.className='attemptPage';
        const batch=rows.slice(offset,offset+20);
        page.innerHTML=batch.map((a,i)=>box(r,report,a,!offset&&!i&&(!!filter||rows.length===1))).join('');
        page.querySelectorAll('[data-pin-step]').forEach(button=>button.onclick=()=>checkVersions(button,r,report));
        page.querySelectorAll('[data-attempt-node]').forEach(button=>button.onclick=()=>{
          const node=button.dataset.attemptNode;
          if(!root.isConnected||run?.id!==r.id||run.digest!==r.digest||!Object.hasOwn(run.states,node))return;
          closeModal();
          RunInspector.manual(true);
          seekRun(node);
          RunInspector.showStep();
        });
        host.insertBefore(page,more.isConnected?more:null);
        if(offset)page.querySelector('summary').focus();
        offset+=batch.length;
        if(offset<rows.length)host.append(more);
        else more.remove();
      }
      more.onclick=append;
      append();
    }
    if(key&&labels.has(key))picker.value=key;
    picker.onchange=render;
    render();
  }
  async function open(r,step){
    if($('modal').open||r!==run||acting)return;
    const id=r.id,seq=r.events.at(-1).seq,digest=r.digest;
    modal('Model attempts · '+r.graph.name,'<section id="attemptHistory"><p role="status">Checking the run record…</p></section>');
    const root=$('attemptHistory');
    const active=()=>root===$('attemptHistory')&&$('modal').open;
    try{
      const report=await api('attempt-history',{id,seq,digest});
      if(!active())return;
      if(report.id!==id||report.seq!==seq||report.digest!==digest||run?.id!==id||
        report.attempts.some(a=>!Object.hasOwn(r.trace,a.node)))throw Error('Run changed. Refresh and open Model attempts again.');
      show(root,r,report,step);
    }catch(error){
      if(active())root.textContent=error.message;
    }
  }
  function link(r,key=''){
    if(!r?.grants?.includes('inference')||r.needsBaseline)return '';
    if(key){
      if(!r.trace?.[key]?.usesModel||!r.states[key]?.attempts)return '';
    }else if(!(r.callBudget?.used??Object.keys(r.trace||{}).some(k=>r.trace[k].usesModel&&r.states[k]?.attempts)))return '';
    return button(key?'attemptForStep':'attemptForRun',key?'Attempts and tools':'See breakdown','link');
  }
  function bind(r,key){
    if($('attemptForRun'))click('attemptForRun',()=>open(r));
    if($('attemptForStep'))click('attemptForStep',()=>open(r,key));
  }
  return {link,bind,totals,box};
})();
