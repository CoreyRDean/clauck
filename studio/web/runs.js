'use strict';
// Keep navigation local. Only the existing action controls can affect a run.
const RunInspector=(()=>{
  let filter='all',pane='auto',following=true,allEvents=false,limit=30,query='',jumping=false;
  const ended=s=>['completed','cancelled','rejected'].includes(s);
  const live=r=>!r.recovery&&!r.baseline&&!ended(r.status)&&(r.status==='running'||r.active>0);
  const group=r=>ended(r.status)?'history':live(r)?'active':'held';
  const time=(stamp,short=false)=>new Date(stamp*1000).toLocaleString(undefined,short?
    {hour:'numeric',minute:'2-digit',second:'2-digit'}:{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
  const tabs=[['all','All'],['active','Active'],['held','On hold'],['history','History']];
  const cls=(id,sel)=>id===sel?'active':'';
  function counts(data){
    const count=data.filter(live).length,active=$('activeRuns');
    active.hidden=!count;
    active.textContent=String(count);
    $('runsTab').setAttribute('aria-label','Runs · '+count+' active');
    $('runsTab').title=count?count+' active · View runs':'Open local runs';
  }
  function list(){
    const q=query.trim().toLocaleLowerCase();
    const rows=runs.map((r,i)=>({r,i})).filter(({r})=>(filter==='all'||filter===group(r))&&
      (!q||[r.name,r.id,r.digest,r.status,r.recovery?'interrupted':'',r.baseline?'unverified':''].join(' ').toLocaleLowerCase().includes(q)));
    $('runRows').innerHTML=rows.map(({r,i})=>`<button id="run${i}" class="item runRow" data-run="${esc(r.id)}">
      <span class="row"><strong class="cut grow">${esc(r.name)}</strong>${badge(r.recovery?'interrupted':r.baseline?'unverified':r.status)}</span>
      <span class="row"><small>${esc(time(r.when))}</small><span class="grow"></span><small>${r.done} of ${r.total} settled</small></span>
      <progress max="${r.total||1}" value="${r.done}" aria-label="Settled steps"></progress>
      <span class="mono">${esc(r.id)}</span></button>`).join('')||
       '<p class="emptyRuns">'+(runs.length?'No matching runs. Try another filter.':'No runs yet. Select Run to supply inputs and review permissions.')+'</p>';
    rows.forEach(({r,i})=>click('run'+i,()=>openRun(r.id)));
    for(const [name] of tabs){
      const btn=$('filter-'+name);
      btn.classList.toggle('active',filter===name);
      btn.setAttribute('aria-pressed',String(filter===name));
    }
  }
  function index(){
    $('panel').innerHTML='<div class="row"><h2 class="grow">Local runs</h2>'+button('reload','Refresh')+'</div>'+
      '<input id="findRun" type="search" aria-label="Find a run" placeholder="Name, status or run ID" value="'+esc(query)+'">'+
      '<div class="seg runSegments">'+tabs.map(([key,label])=>button('filter-'+key,label,'')).join('')+'</div>'+
      '<div id="runWarning" role="status"></div><div id="runRows"></div><hr>'+button('inspectArchive','Open evidence ZIP');
    $('findRun').oninput=e=>{query=e.target.value;list();};
    for(const [name] of tabs) click('filter-'+name,()=>{filter=name;list();});
    click('reload',showRuns);
    click('inspectArchive',ArchiveReader.open);
    list();
  }
  function receive(data){
    if(!Array.isArray(data.runs)) return;
    const changed=!same(runs,data.runs);
    runs=data.runs;
    counts(runs);
    if(!run&&$('runRows')){
      $('runWarning').textContent=data.warnings?.length?'Some journals could not be verified. Check the private workspace.':'';
      if(changed){
        const old=document.activeElement,top=$('panel').scrollTop;
        const pos=[...$('runRows').children].indexOf(old);
        list();
        $('panel').scrollTop=top;
        if(pos>=0&&old.dataset.run){
          const rows=[...$('runRows').querySelectorAll('button[data-run]')];
          const match=rows.find(b=>b.dataset.run===old.dataset.run);
          const next=match||rows[Math.min(pos,rows.length-1)]||$('filter-'+filter);
          next.focus({preventScroll:true});
          next.scrollIntoView({block:'nearest'});
        }
      }
    }
    const summary=run&&runs.find(r=>r.id===run.id);
    if(summary&&!acting&&!readFailures&&
       (summary.seq!==run.events.at(-1)?.seq||summary.recovery!==!!run.needsRecovery||
        summary.baseline!==!!run.needsBaseline)&&!polling) schedule(true);
  }
  function start(){
    following=true;pane='auto';allEvents=false;limit=30;
  }
  function manual(){
    if(!jumping){following=false;limit=30;}
  }
  function focus(data){
    const states=Object.entries(data.states);
    for(const name of ['uncertain','failed','waiting']){
      const match=states.find(([,s])=>s.status===name&&(name!=='waiting'||s.token));
      if(match) return match[0];
    }
    if(data.status==='limited') return data.callHold.node;
    const recent=[...data.events].reverse();
    return recent.find(e=>e.node&&data.states[e.node]?.status==='running')?.node||
      recent.find(e=>e.node&&e.event==='completed')?.node||states[0]?.[0];
  }
  function move(target){
    jumping=true;
    try{seekRun(target);}finally{jumping=false;}
  }
  function next(data){
    return following&&tab==='runs'&&!drag&&(!$('modal').open||$('modal').classList.contains('decisions'))?focus(data):null;
  }
  function progress(){
    const states=Object.values(run.states),total=states.length,skips=states.filter(s=>s.status==='skipped').length;
    const active=states.filter(s=>s.status==='running').length;
    const done=states.filter(s=>s.status==='completed').length;
    const liveNow=!run.needsRecovery&&!run.needsBaseline&&active>0;
    const status=run.needsRecovery?'Interrupted':run.needsBaseline?'Check needed':liveNow?active+' running':
      ended(run.status)?'Finished':run.status==='ready'?'Ready':'On hold';
    return `<section class="runMeter"><div class="row"><span class="grow">${done} of ${total} done${skips?' · '+skips+' skipped':''}</span>
        <span class="${liveNow?'inFlight':''}">${esc(status)}</span></div>
      <progress aria-label="Settled steps including skipped branches" max="${total||1}" value="${done+skips}"></progress>
      <div class="row"><small class="grow">v${esc(run.graph.version)} · ${esc(run.digest.slice(0,10))} · #${run.events.at(-1).seq}</small>
      <button id="followRun" aria-label="Follow active step" aria-pressed="${following}" title="Follow the active step. Picking a node stops following.">${following?'Following':'Follow step'}</button></div>
      <div id="liveAlert" role="status" class="bad"></div></section>`;
  }
  const uses={waiting:'Waiting on an upstream step',inactive:'Inactive branch',used:'Received',prior:'Previous attempt',
    next:'Ready for the next attempt',unused:'No value used',unavailable:'Recorded version unavailable'};
  function value(data){
    const text=typeof data==='string'?data:json(data);
    if(text===undefined) return '<p>No recorded value.</p>';
    return '<pre tabindex="0" class="traceValue">'+esc(text===''?'""':text)+'</pre>';
  }
  function inputs(info){
    let result=info.supplied?'<h4>Supplied to the run</h4>'+value(run.inputs[runNode]):'';
    if(info.guard) result+='<p>Depends on '+esc(info.guard)+' · '+esc(run.states[info.guard]?.status)+'</p>';
    result+=info.ports.map((p,i)=>{
      const source=run.states[p.source];
      const verified=['used','next','prior'].includes(p.use)&&source?.status==='completed'&&p.version===source.version;
      return `<section class="tracePort"><div class="row"><strong class="grow">${esc(p.port)}</strong>
        <small>${esc(uses[p.use])}</small></div>
        <button id="sourceStep${i}" class="sourceStep" aria-label="Inspect source ${esc(p.source)} for ${esc(p.port)}" title="Inspect source">← ${esc(p.source)}${p.version?' · '+esc(p.version.slice(0,9)):''}</button>
        ${p.condition!=='always'?'<small>Condition · '+esc(p.condition)+'</small>':''}
        ${verified?value(source.output):''}</section>`;
    }).join('');
    return result||'<p>No inputs recorded.</p>';
  }
  function output(current,info){
    if(current.status==='completed'){
      if(!info.verified) return '<p class="bad">The stored output does not match this attempt. Check the journal.</p>';
      return '<small>Recorded version · '+esc(current.version.slice(0,12))+'</small>'+value(current.output);
    }
    if(current.status==='waiting') return '<p>Waiting for a decision. The candidate is available above.</p>';
    if(current.status==='skipped') return '<p>The branch was skipped.</p>';
    return '<p>Output appears after the step finishes.</p>';
  }
  function eventLabel(e){
    const parts=[e.event==='assessed'?(e.passed?'Check passed':'Check failed'):
      e.event[0].toUpperCase()+e.event.slice(1)];
    if(e.status&&e.status!==e.event) parts.push(e.status);
    if(e.attempt) parts.push('attempt '+e.attempt);
    if(Number.isInteger(e.criterion)) parts.push('criterion '+(e.criterion+1));
    if(e.maximum) parts.push('limit '+e.maximum);
    if(e.model) parts.push(e.model);
    if(e.simulated||e.synthetic) parts.push('simulation');
    if(Number.isFinite(e.elapsedMs)) parts.push((e.elapsedMs/1000).toFixed(1)+' s');
    return parts.join(' · ');
  }
  function activity(){
    const rows=run.events.filter(e=>allEvents||e.node===runNode).reverse();
    return `<div class="row traceLogHead"><small class="grow">${rows.length} events · newest first</small>
        ${button('logScope',allEvents?'This step':'Whole run','')}</div>
      <ol class="traceLog" aria-label="Execution events">${rows.slice(0,limit).map(e=>`<li tabindex="-1" id="logEvent${e.seq}">
        <time>#${e.seq} · ${esc(time(e.time,true))}</time>
        ${allEvents&&e.node?'<div class="mono">'+esc(e.node)+'</div>':''}
        <span>${esc(eventLabel(e))}</span></li>`).join('')}</ol>
      ${rows.length>limit?button('olderEvents','Show older events'):rows.length?'':'<p>No events for this step yet.</p>'}`;
  }
  function view(current,info){
    const active=pane==='auto'?(current.status==='completed'?'output':'inputs'):pane;
    const selected=[['inputs','Inputs'],['output','Output'],['log','Log']];
    return `<div class="row traceCounts"><small class="grow">Attempt ${current.attempts} · ${current.retries} retries · ${current.revisions} revisions</small></div>
      ${info.criteria?'<p>Checks · '+(current.reviews?.length||0)+' of '+info.criteria+'</p>':''}
      <div class="seg runSegments" role="group" aria-label="Step details">${selected.map(([key,label])=>
        `<button id="step-${key}" class="${cls(key,active)}" aria-pressed="${key===active}">${label}</button>`).join('')}</div>
      <div class="traceBody">${active==='inputs'?inputs(info):active==='output'?output(current,info):activity()}</div>`;
  }
  function bind(info){
    click('followRun',()=>{
      following=!following;
      if(following) move(focus(run)); else runPanel();
      $('followRun')?.focus({preventScroll:true});
    });
    if(!info) return;
    const hold=()=>{
      if(!following)return;
      manual();
      $('followRun').textContent='Follow step';
      $('followRun').setAttribute('aria-pressed','false');
    };
    const body=document.querySelector('.traceBody');
    body.onfocusin=hold;
    body.onpointerdown=hold;
    body.querySelectorAll('pre').forEach((el,i)=>{el.id='traceValue'+i;el.onscroll=hold;});
    for(const key of ['inputs','output','log']) click('step-'+key,()=>{
      manual();
      pane=key;limit=30;
      runPanel();
      $('step-'+key).focus({preventScroll:true});
    });
    info.ports.forEach((p,i)=>{if($('sourceStep'+i)) click('sourceStep'+i,()=>{
      pane='output';
      seekRun(p.source);
      $('stepPath')?.focus();
    });});
    if($('logScope')) click('logScope',()=>{allEvents=!allEvents;limit=30;runPanel();$('logScope').focus({preventScroll:true});});
    if($('olderEvents')) click('olderEvents',()=>{
      const index=limit;
      limit+=30;runPanel();
      const target=document.querySelectorAll('.traceLog li')[index]||$('logScope');
      target.focus({preventScroll:true});target.scrollIntoView({block:'nearest'});
    });
  }
  return {counts,index,receive,start,manual,focus,move,next,progress,view,bind};
})();
