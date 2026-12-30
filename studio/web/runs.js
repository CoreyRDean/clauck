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
  function manual(resetPane=false){
    if(jumping) return;
    following=false;limit=30;
    if(resetPane){pane='auto';allEvents=false;}
  }
  function showStep(){
    // Leave keyboard focus on the graph. Keep reconciliation notices in view.
    if(jumping||!runNode||tab!=='runs'||run.needsBaseline||run.needsRecovery||$('modal').open) return;
    ($('callRecovery')||$('stepPath'))?.scrollIntoView({block:'start'});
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
  // A checkpoint redraw replaces the panel. Restore a selection only if the
  // same step still shows the same text when that synchronous redraw ends.
  function preserveSelection(){
    const range=window.getSelection();
    const text=range?.anchorNode;
    const box=text?.parentElement;
    if(!range||range.isCollapsed||range.focusNode!==text||!box?.matches('pre.traceValue')) return;
    const step=runNode,start=range.anchorOffset,end=range.focusOffset;
    queueMicrotask(()=>{
      const replacement=$(box.id)?.firstChild;
      if(runNode===step&&replacement?.nodeType===Node.TEXT_NODE&&replacement.data===text.data)
        range.setBaseAndExtent(replacement,start,replacement,end);
    });
  }
  function next(data){
    if(!following&&tab==='runs') preserveSelection();
    return following&&tab==='runs'&&!drag&&(!$('modal').open||$('modal').classList.contains('decisions'))?focus(data):null;
  }
  function progress(){
    const states=Object.values(run.states),total=states.length,skips=states.filter(s=>s.status==='skipped').length;
    const active=states.filter(s=>s.status==='running').length;
    const done=states.filter(s=>s.status==='completed').length;
    // Worker checkpoints can precede the next dispatch or final run status.
    const liveNow=live({status:run.status,active,recovery:run.needsRecovery,baseline:run.needsBaseline});
    const labels={ready:'Ready',waiting:'Waiting for input',paused:'Paused',uncertain:'Check result',
      failed:'Failed',limited:'Attempt limit',completed:'Finished',cancelled:'Cancelled',rejected:'Rejected'};
    let status=labels[run.status]||'On hold';
    if(run.needsRecovery) status='Interrupted';
    else if(run.needsBaseline) status='Check needed';
    else if(liveNow&&run.status==='paused') status='Pausing';
    else if(liveNow) status=active?active+' running':'Updating status';
    return `<section class="runMeter"><div class="row"><span class="grow">${done} of ${total} done${skips?' · '+skips+' skipped':''}</span>
        <span class="${liveNow?'inFlight':''}">${esc(status)}</span></div>
      <progress aria-label="Settled steps including skipped branches" max="${total||1}" value="${done+skips}"></progress>
      <small>v${esc(run.graph.version)} · ${esc(run.digest.slice(0,10))} · Event #${run.events.at(-1).seq}</small>
      ${run.status==='paused'&&run.events.at(-1)?.reason==='provider_hold'
        ? '<p role="status">Paused before the next model step. No attempt was used for that step. '+
          (run.providerHold?'Review the hold in Settings, then refresh this run.':'Review this run before you resume.')+'</p>':''}
      <div id="liveAlert" role="status" class="bad"></div></section>`;
  }
  const uses={waiting:'Waiting on an upstream step',inactive:'Inactive branch',used:'Received',prior:'Previous attempt',
    next:'Ready for the next attempt',unused:'No value used',unavailable:'Recorded version unavailable'};
  const evidence=[];
  function whitespaceView(text,label,source){
    // Include the extra separators that Python str.strip accepts, and invisible
    // formatting characters that can otherwise look like a successful trim.
    const first=text.search(/^ | $|  |[^\S ]|[\u001c-\u001f\u0085\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069]/);
    if(first<0) return '';
    let start=Math.min(Math.max(0,first-60),Math.max(0,text.length-160));
    let end=Math.min(text.length,start+160);
    // Avoid splitting a surrogate pair at either edge of the preview.
    if(start&&/[\udc00-\udfff]/.test(text[start])) start++;
    if(end<text.length&&/[\ud800-\udbff]/.test(text[end-1])) end--;
    const marks={' ':'·','\t':'⇥','\n':'↵','\r':'␍'};
    const code=c=>c.charCodeAt(0).toString(16).toUpperCase().padStart(4,'0');
    const special=/[\s\u0000-\u001f\u007f-\u009f\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069·⇥↵␍⟨⟩…]/g;
    const preview=text.slice(start,end).replace(special,c=>marks[c]||'⟨U+'+code(c)+'⟩');
    const exact=JSON.stringify(text).replace(special,c=>c===' '?c:'\\u'+code(c));
    // Restore the disclosure only for the same port and recorded version.
    const key=encodeURIComponent(JSON.stringify([run.id,runNode,label,source]));
    return '<small>Spacing preview. · marks a space, ⇥ a tab, ↵ a line break and ␍ a carriage return.</small>'+
      '<pre class="traceWhitespace" tabindex="0">'+(start?'…':'')+esc(preview)+(end<text.length?'…':'')+'</pre>'+
      '<details class="traceExact" id="traceExact-'+esc(key)+'"><summary id="traceToggle-'+esc(key)+'">Details · Exact text (JSON)</summary>'+
      '<pre tabindex="0" class="traceValue">'+esc(exact)+'</pre></details>';
  }
  function resultLabels(current,info){
    // Only the recorded decision supplies questions, never the editable graph
    // or a different form with similar keys.
    function questions(state){
      const evidence=state?.formEvidence,answers=state?.output;
      const fields=evidence?.form?.fields?.length?evidence.form.fields:evidence?.design?.fields;
      if(!Array.isArray(fields)||!fields.length||!answers||typeof answers!=='object'||Array.isArray(answers)||
         fields.length!==Object.keys(answers).length||
         !fields.every(f=>f&&typeof f.label==='string'&&typeof f.id==='string'&&Object.hasOwn(answers,f.id))||
         new Set(fields.map(f=>f.id)).size!==fields.length) return null;
      return fields;
    }
    if(info.kind==='human') return {fields:questions(current)};
    // Resolve only the pinned instance in this recording, including repeat rounds.
    const path=runNode.split('/'),leaf=path.pop();
    let scope=run.graph;
    for(const part of path){
      const [id,round,...extra]=part.split(':');
      const owner=scope?.nodes?.find(n=>n.id===id);
      if(extra.length||!owner) return {};
      if(owner.kind==='repeat'){
        if(!/^[1-9]\d*$/.test(round)||!(Number(round)<=owner.config.limit)) return {};
      }else if(owner.kind!=='cycle'||round!==undefined) return {};
      scope=scope.packages?.[owner.config.pin];
    }
    const step=scope?.nodes?.find(n=>n.id===leaf);
    const groups=new Map();
    if(step?.kind!=='script'||!['collect','template'].includes(step.config.op)) return {};
    for(const p of info.ports){
      const src=run.states[p.source],trace=run.trace?.[p.source];
      if(p.use!=='used'||!p.version||p.version!==src?.version||src.status!=='completed'||
         trace?.kind!=='human'||trace.verified!==true) continue;
      const fields=questions(src);
      if(!fields) continue;
      if(step.config.op==='template'){
        // Keep text as text. Do not interpret arbitrary JSON-looking strings.
        if(step.config.arg==='{'+p.port+'}'&&current.output===JSON.stringify(src.output)){
          return {fields,preview:src.output};
        }
      }else if(Object.hasOwn(current.output,p.port)&&
               JSON.stringify(src.output)===JSON.stringify(current.output[p.port])){
        groups.set(p.port,{label:trace.label,fields});
      }
    }
    return {groups};
  }
  function value(data,label,source,result){
    if(result?.preview||(data!==null&&typeof data==='object')){
      const index=evidence.length;
      evidence.push({data,label,result,provenance:{run:run.id,step:runNode,...source}});
      return '<div id="traceEvidence'+index+'"></div>';
    }
    const text=typeof data==='string'?data:json(data);
    if(text===undefined) return '<p>No recorded value.</p>';
    if(typeof data==='string'){
      const preview=whitespaceView(data,label,source);
      if(preview) return preview;
    }
    const labelText=typeof data==='string'?(data===''?'Empty text':'Text'):
      data===null?'Null':typeof data==='boolean'?'Boolean':
      Number.isInteger(data)&&!Number.isSafeInteger(data)?'Number · Exact digits unavailable':'Number';
    return '<small>'+labelText+'</small><pre tabindex="0" class="traceValue">'+esc(text)+'</pre>';
  }
  function inputs(info){
    let result=info.supplied?'<h4>Supplied to the run</h4>'+value(run.inputs[runNode],'Run input',{origin:'supplied'}):'';
    if(info.guard) result+='<p>Depends on '+esc(info.guard)+' · '+esc(run.states[info.guard]?.status)+'</p>';
    result+=info.ports.map((p,i)=>{
      const source=run.states[p.source];
      const pinned=['used','next','prior'].includes(p.use);
      const verified=pinned&&source?.status==='completed'&&(!run.trace||run.trace[p.source]?.verified===true)&&
        typeof p.version==='string'&&p.version.length>0&&p.version===source.version;
      let status=uses[p.use]||uses.unavailable;
      if(pinned){
        status=verified?{used:'Used in this attempt',prior:'Used in the previous attempt',
          next:'Available · Next attempt has not started'}[p.use]:uses.unavailable;
      }else if(p.use==='waiting'){
        if(info.eligible==='ready'||source?.status==='skipped') status=uses.inactive;
        else if(source?.status==='completed') status='Source complete · Step still waiting';
      }
      return `<section class="tracePort"><div class="row"><strong class="grow">${esc(p.port)}</strong>
        <small>${esc(status)}</small></div>
        <button id="sourceStep${i}" class="sourceStep" aria-label="Inspect source ${esc(p.source)} for ${esc(p.port)}" title="Inspect current output">← ${pinned&&!verified?'Current output · ':''}${esc(p.source)}${verified?' · '+esc(p.version.slice(0,9)):''}</button>
        ${p.condition!=='always'?'<small>Condition · '+esc(p.condition)+'</small>':''}
        ${verified?value(source.output,'Input · '+p.port,{source:p.source,version:p.version,use:p.use}):''}</section>`;
    }).join('');
    return result||'<p>No inputs recorded.</p>';
  }
  function output(current,info){
    if(current.status==='completed'){
      if(current.output===undefined) return '<p class="bad">This step is marked complete, but its output is missing. Check the journal.</p>';
      if(typeof current.version!=='string'||!current.version) return '<p class="bad">The output version is missing. Check the journal.</p>';
      if(info.verified!==true) return '<p class="bad">The stored output does not match this attempt. Check the journal.</p>';
      if(current.output && (typeof current.output==='object'&&!Array.isArray(current.output)||
         typeof current.output==='string'&&current.output.startsWith('{')&&info.kind==='script')){
        const result=resultLabels(current,info);
        if(result.preview||typeof current.output==='object'){
          const label=result.preview?'Text · Answer preview':result.fields?'Recorded answers':'Results';
          return value(current.output,label,
            {version:current.version,attempt:current.attempts},result);
        }
      }
      return '<small>Recorded version · '+esc(current.version.slice(0,12))+'</small>'+value(current.output,'Step output',{version:current.version,attempt:current.attempts});
    }
    if(current.status==='waiting'){
      if(current.candidate===undefined) return '<p class="bad">The candidate for this decision is missing. Check the journal.</p>';
      return '<p>The candidate awaits a decision. This step has no final output yet.</p>';
    }
    if(current.status==='uncertain') return '<p>Studio could not confirm a result for this attempt.</p>';
    if(current.status==='failed') return current.denied?
      '<p>The check failed. Review the findings in Node evidence before requesting a revision.</p>':
      '<p>This attempt failed. Open the Log to see what happened.</p>';
    if(current.status==='skipped') return '<p>The branch was skipped.</p>';
    if(current.status==='rejected') return '<p>The candidate was rejected. This step has no final output.</p>';
    if(current.status==='cancelled') return '<p>This step was cancelled. No final output was recorded.</p>';
    return '<p>No output has been recorded yet.</p>';
  }
  function eventLabel(e){
    const parts=[e.event==='assessed'?(e.passed?'Check passed':'Check failed'):
      e.event[0].toUpperCase()+e.event.slice(1)];
    if(e.status&&e.status!==e.event) parts.push(e.status);
    if(Number.isSafeInteger(e.attempt)&&e.attempt>0) parts.push('attempt '+e.attempt);
    if((e.event==='error'||e.event==='interrupted')&&e.status==='uncertain')
      parts.push('Result unconfirmed. Check usage for this attempt.');
    if(e.event==='interrupted'&&e.status==='ready') parts.push('Returned to ready.');
    if(e.event==='error'&&e.status==='failed'&&!e.serviceMessage)
      parts.push('This attempt did not finish. Check later events for a retry.');
    if(e.event==='denied') parts.push('The review requires a revision.');
    if(Number.isInteger(e.criterion)) parts.push('criterion '+(e.criterion+1));
    if(Number.isInteger(e.maximum)) parts.push('limit '+e.maximum);
    if(e.model) parts.push(e.model);
    if(e.event==='error'&&e.serviceMessage) parts.push(e.serviceMessage);
    if(e.simulated||e.synthetic) parts.push('simulation');
    if(Number.isFinite(e.elapsedMs)) parts.push(e.elapsedMs+' ms');
    return parts.join(' · ');
  }
  const phases={
    preflight:'preparing the request',initialize:'starting Codex',account:'checking the account',
    allowance:'checking usage limits',thread:'opening a conversation',turn:'starting the model request',
    stream:'receiving the response',output:'checking the response',audit:'checking the account afterward'
  };
  const checks={
    passed:'The follow-up account check passed. This alone cannot confirm the result or cost.',
    failed:'The follow-up account check failed.',not_run:'No follow-up account check ran.',
    unknown:'The follow-up account check is unconfirmed.'
  };
  const guidance={
    review:'Review the run and usage before deciding what to do.',
    wait:'Wait and check the blocker again.',stop:'Do not repeat this request.',
    unknown:'No retry guidance was recorded.'
  };
  function failureDetails(e){
    if(e.event!=='error'||(!e.failureUnavailable&&!Object.hasOwn(e,'failure'))) return '';
    const f=e.failure;
    // Only the display timeline supplies these facts. Never infer them from a later hold.
    const known=(table,key)=>typeof key==='string'&&Object.hasOwn(table,key);
    if(e.failureUnavailable||!Number.isSafeInteger(e.seq)||f?.provider!=='codex'||
        typeof f.attempted!=='boolean'||e.status!==(f.attempted?'uncertain':'failed')||
        !known(phases,f.phase)||!known(checks,f.audit)||!known(guidance,f.retry))
      return '<div>Call details unavailable. Check the run and usage.</div>';
    const send=f.attempted?'Studio tried to send the model request. That alone does not confirm delivery.':
      'Studio did not try to send a model request on this attempt.';
    const http=['4xx','5xx'].includes(f.httpClass)?' · HTTP '+f.httpClass:'';
    return '<div>Problem while '+phases[f.phase]+'. '+send+'</div>'+
      '<details class="sourceReceipt" id="callReceipt'+e.seq+'"><summary id="callSummary'+e.seq+'">Codex call details</summary>'+
      '<div>'+checks[f.audit]+'</div><div>'+guidance[f.retry]+'</div>'+
      '<small>Recorded phase · '+f.phase+http+'</small></details>';
  }
  function sourceDetails(e){
    if(e.sourceUnavailable) return '<p class="bad">Source records are inconsistent or unavailable.</p>';
    if(!e.sourceCalls) return '';
    if(!e.sourceCalls.length) return '<small>No source calls recorded for this attempt.</small>';
    const names={list_sources:'List sources',search_sources:'Search sources',read_source:'Read source'};
    return e.sourceCalls.map(call=>{
      const label='Source call '+call.ordinal+' · '+(names[call.tool]||'Unknown tool');
      if(call.failed) return '<p class="bad">'+esc(label)+' · Failed</p>';
      const list=call.tool==='list_sources';
      const count=call.results.length;
      const summary=list?'source ID':'excerpt';
      const rows=call.results.map(r=>{
        const range=list?r.bytes+' bytes':(r.end-r.start)+' bytes · ['+r.start+', '+r.end+')';
        return '<div><bdi>'+esc(r.id)+'</bdi> · '+esc(range)+'</div>';
      }).join('');
      return '<details class="sourceReceipt" id="sourceReceipt'+e.seq+'-'+call.ordinal+'"><summary>'+esc(label)+' · '+count+' '+summary+(count===1?'':'s')+
        '</summary>'+rows+'<small>'+(list?'Listing only. No source text.':
        'Byte ranges exclude the end offset. They can overlap.')+' Delivery and use are unconfirmed.</small></details>';
    }).join('');
  }
  function operatorNote(e){
    if(!allEvents||e.hasOperatorNote!==true||!Number.isSafeInteger(e.seq)) return '';
    return `<details class="operatorNote" id="operatorNote${e.seq}" data-seq="${e.seq}">
      <summary id="noteSummary${e.seq}" aria-label="Operator note for event ${e.seq}">Operator note</summary>
      <div role="status" dir="auto"></div></details>`;
  }
  function bindNote(details){
    const {id,digest}=run,seq=Number(details.dataset.seq);
    const text=details.querySelector('[role=status]');
    let generation=0;
    details.ontoggle=async()=>{
      const request=++generation;
      if(!details.open){text.textContent='';return;}
      const current=()=>request===generation&&details.open&&details.isConnected&&run?.id===id&&run.digest===digest;
      if(!current()) return;
      text.textContent='Loading note…';
      try{
        const reply=await api('operator-note',{id,digest,seq});
        if(typeof reply.note!=='string') throw Error();
        if(current()) text.textContent=reply.note;
      }catch{
        if(current()) text.textContent='Note unavailable. Close and reopen to retry.';
      }
    };
  }
  let logStep;
  function activity(){
    // Execution list jumps keep the Log pane open but change its step.
    if(logStep!==runNode) allEvents=false;
    logStep=runNode;
    // Match outcomes to the recorded start for each step before reversing or paging.
    const starts=new Map(), rows=[];
    for(const e of run.events){
      if(!allEvents&&e.node!==runNode) continue;
      if(e.event==='started') starts.set(e.node,e.attempt);
      if(['invalidated','retry','skipped'].includes(e.event)) starts.delete(e.node);
      const outcome=['completed','waiting','denied','discarded','error','interrupted'].includes(e.event);
      rows.push(outcome&&e.attempt==null&&starts.has(e.node)?{...e,attempt:starts.get(e.node)}:e);
      if(outcome&&e.event!=='waiting') starts.delete(e.node);
    }
    rows.reverse();
    const scope=allEvents?'Whole run':'This step';
    return `<div class="row traceLogHead"><small class="grow">${scope} · ${rows.length} ${rows.length===1?'event':'events'} · newest first</small>
        ${button('logScope',allEvents?'This step':'Whole run','')}</div>
      <ol class="traceLog" aria-label="Execution events · ${scope}">${rows.slice(0,limit).map(e=>`<li tabindex="-1" id="logEvent${e.seq}">
        <time>#${e.seq} · ${esc(time(e.time,true))}</time>
        ${allEvents&&e.node&&Object.hasOwn(run.states,e.node)?
          '<button id="eventStep'+e.seq+'" class="mono eventStep" data-step="'+esc(e.node)+'" title="Inspect the current state of this step">'+esc(e.node)+'</button>':''}
        <span>${esc(eventLabel(e))}</span>${failureDetails(e)}${sourceDetails(e)}${operatorNote(e)}</li>`).join('')}</ol>
      ${rows.length>limit?button('olderEvents','Show older events'):rows.length?'':`<p>No events for this ${allEvents?'run':'step'} yet.</p>`}`;
  }
  function view(current,info){
    evidence.length=0;
    const active=pane==='auto'?(current.status==='completed'?'output':'inputs'):pane;
    const sources=run.reference&&info.usesModel&&run.events?.filter(e=>e.node===runNode);
    let receipt='';
    if(sources){
      const calls=sources.flatMap(e=>e.sourceCalls||[]);
      const failed=calls.filter(c=>c.failed).length;
      const missing=sources.some(e=>e.sourceUnavailable);
      receipt='<p class="sourceCount">'+(calls.length?
        calls.length+' source call'+(calls.length===1?'':'s')+' recorded across attempts. See Log for prepared replies.':
        'No source call details to show for this step.')+
        (failed?'<strong class="bad"> '+failed+' failed.</strong>':'')+
        (missing?'<strong class="bad"> Some source records are unavailable.</strong>':'')+'</p>';
    }
    const selected=[['inputs','Inputs'],['output','Output'],['log','Log']];
    return `<div class="row traceCounts"><small class="grow">${current.attempts?'Attempt '+current.attempts:'No attempts yet'} · ${current.retries} retries · ${current.revisions} revisions</small></div>
      ${receipt}${info.criteria?'<p>Checks · '+(current.reviews?.length||0)+' of '+info.criteria+'</p>':''}
      <div class="seg runSegments" role="group" aria-label="Step details">${selected.map(([key,label])=>
        `<button id="step-${key}" class="${cls(key,active)}" aria-pressed="${key===active}">${label}</button>`).join('')}</div>
      <div class="traceBody">${active==='inputs'?inputs(info):active==='output'?output(current,info):activity()}</div>`;
  }
  function reveal(el){
    if(!el) return;
    el.focus({preventScroll:true});
    el.scrollIntoView({block:'start'});
  }
  function callProblem(key){
    const s=run.states[key],info=run.trace?.[key];
    return run.replayBlocked?.includes(key)||s?.status==='uncertain'||(s?.status==='failed'&&!s.denied&&
      (info?.usesModel??['agent','review'].includes(info?.kind)));
  }
  function recoveryEvidence(review){
    // Never infer a provider outcome from local starts or a matching timestamp.
    const count=n=>Number.isSafeInteger(n)&&n>0;
    const current=review?.candidate===true&&review.reason==='candidate'&&review.disposition==='unknown'&&
      count(review.revision)&&review.revision===run.events?.at(-1)?.seq&&
      [review.attempts,review.uncertainFailures,review.guardRefusals].every(count)&&
      review.uncertainFailures+review.guardRefusals<=review.attempts&&review.attempts<=review.revision;
    if(!current) return '<p>The full record is unavailable. This step stays blocked.</p>';
    const unbound=review.holdBinding==='unbound';
    const hash=value=>typeof value==='string'&&/^[0-9a-f]{64}$/.test(value);
    const snapshot=review.evidence?.snapshotHash,marker=review.evidence?.markerHash;
    const reference=(label,value)=>hash(value)?'<dt>'+label+'</dt><dd class="mono">'+esc(value)+'</dd>':'';
    const ids=reference('Run snapshot',snapshot)+(unbound?reference('Hold record',marker):'');
    return '<p>Studio stopped a later attempt on this device. The earlier request remains unresolved.</p>'+
      '<dl><dt>Local starts across this run</dt><dd>'+review.attempts+'</dd>'+
      '<dt>Uncertain outcomes on blocked steps</dt><dd>'+review.uncertainFailures+'</dd>'+
      '<dt>Later refusals on those steps</dt><dd>'+review.guardRefusals+'</dd></dl>'+
      '<p>Local starts include refusals. They cannot tell you how many requests reached Codex.</p>'+
      (unbound?'<p>The older hold has no run ID. Its time alone cannot link it to this step.</p>':
        '<p>No link between a hold and this step could be verified.</p>')+
      '<p>A matching balance cannot confirm the result or its cost.</p>'+
      (ids?'<p>These fingerprints identify local records only.</p><dl class="reviewHashes">'+ids+'</dl>':'');
  }
  function recovery(){
    if(run.needsBaseline||run.needsRecovery) return;
    const keys=Object.keys(run.states);
    const target=ended(run.status)?null:callProblem(runNode)?runNode:keys.find(k=>run.states[k].status==='uncertain')||keys.find(callProblem);
    if(!target){
      // A stopped run can retain a provider hold without a retryable step.
      if(run.providerHold){
        $('refresh').closest('.runControls').insertAdjacentHTML('beforeend',button('recoverySettings','Open Codex settings'));
        click('recoverySettings',providerSettings);
      }
      return;
    }

    const bar=$('refresh').closest('.runControls');
    bar.insertAdjacentHTML('afterbegin',button('jumpProblem','Review call',''));
    click('jumpProblem',()=>{
      if(target!==runNode) seekRun(target);
      reveal($('callRecovery'));
    });
    if(target!==runNode) return;
    const s=run.states[target],info=run.trace[target],retry=$('cmd-retry');
    if(run.replayBlocked?.includes(target)){
      const box=document.createElement('section');
      box.className='callRecovery recoveryReview';
      box.id='callRecovery';
      box.tabIndex=-1;
      box.setAttribute('aria-label','Original result unknown');
      box.innerHTML='<div id="callAdvice" role="status"><strong>Original result unknown · Replay blocked</strong>'+
        '<p>Studio cannot confirm the result of this step. Codex may have used allowance or credits.</p>'+
        (run.recoveryReview?.retired
          ? '<p>Recorded as permanently unknown. Replay and new Codex requests remain blocked.</p>'
          : '<p>Leave the hold in place. You can read the Log without sending another request.</p>')+'</div>'+
        '<details><summary>What Studio recorded</summary>'+recoveryEvidence(run.recoveryReview)+'</details>';
      if(retry){retry.disabled=true;retry.remove();}
      $('panel').querySelector(':scope > pre.bad')?.remove();
      $('panel').querySelector('.runMeter').before(box);
      globalThis.UnknownHold?.mount(box,run,target);
      return;
    }
    const uncertain=s.status==='uncertain',blocked=!!run.providerHold;
    const exhausted=Number.isInteger(run.retryLimit)&&s.retries>=run.retryLimit;
    const denied=s.error==='service_policy';
    const unsent=s.status==='failed'&&['trial_stopped','prior_attempt'].includes(s.error);
    const settings=blocked||uncertain||unsent||['account','allowance','reserve','included_only','credit_risk','balance_changed'].includes(s.error);
    const cause=s.error==='service_error'?'Codex reported an error. Studio could not identify the cause.':
      s.error==='reference_limit'?'Studio could not complete a source request. Check the source calls in the Log and the selected references.':
      s.error==='prior_attempt'?'Studio could not confirm an earlier call.':
      s.error==='trial_stopped'?'The Codex session had stopped.':info.serviceMessage||explain(s.error);
    const advice=[];
    // A later local refusal does not resolve a previous call.
    const previous=!uncertain&&run.events.findLast(e=>e.node===target&&e.status==='uncertain'&&
      (e.event==='error'||e.event==='interrupted'));
    if(unsent) advice.push('Studio blocked this attempt locally.');
    if(previous) advice.push('Earlier call (event #'+previous.seq+') · '+(previous.serviceMessage||
      (previous.event==='interrupted'?'Studio lost contact with the worker.':'Studio could not confirm a result.')));
    if(uncertain||previous||run.providerHold==='prior_attempt')
      advice.push((uncertain?'This':'An earlier')+' call may have used your allowance. Check your Codex usage.');
    if(blocked){
      if(run.providerHold==='busy')
        advice.push('Studio is busy. Wait a moment, then select Refresh. This does not retry the call.');
      else if(run.providerHold==='prior_attempt')
        advice.push('Open Codex settings to review the hold. If the result is unclear or your credits changed, leave the hold in place. After review, select Refresh here.');
      else if(run.providerHold==='trial_storage')
        advice.push('Studio cannot verify the local turn record. Keep the record intact. Reopen Settings to check again.');
      else
        advice.push('Calls are blocked. Open Settings to check the Codex session and your usage. Return here and select Refresh to check the hold.');
    }
    if(exhausted) advice.push('This step has no retries left. Stop ends the run and keeps the journal.');
    else if(retry&&!retry.disabled&&!denied&&!blocked){
      if(uncertain||previous){
        advice.push('Only retry if you accept a possible duplicate call.');
        if(uncertain||unsent)
          advice.push('A note is required. Describe how you checked the earlier call and acknowledge the risk of duplicate cost.');
      }
      advice.push(run.status==='paused'?'Confirming Retry queues this step. The run stays paused.':
        'Confirming Retry can send a new request and continue the run.');
    }
    const box=document.createElement('section');
    box.className='callRecovery';
    box.id='callRecovery';
    box.tabIndex=-1;
    box.setAttribute('aria-label','Model call details');
    box.innerHTML=`<div id="callAdvice" role="status"><strong>${uncertain?'No confirmed result':unsent?'No new model request sent':'This step failed'}</strong>
      <div class="mono">${esc(target)} · Attempt ${esc(s.attempts)}</div>
      <p>${esc(cause)}</p>${advice.map(text=>'<p>'+esc(text)+'</p>').join('')}</div>
      <div class="row wrap">${settings?button('recoverySettings','Open Codex settings'):''}</div>`;
    // Reuse the original confirmation, token and checkpoint checks.
    if(retry){
      retry.disabled=Boolean(retry.disabled||blocked||exhausted||denied);
      retry.setAttribute('aria-describedby','callAdvice');
      box.lastElementChild.append(retry);
    }
    $('panel').querySelector(':scope > pre.bad')?.remove();
    $('panel').querySelector('.runMeter').before(box);
    if(settings) click('recoverySettings',providerSettings);
  }
  function navigation(info){
    const controls=$('refresh').closest('.runControls');
    controls.classList.add('runBar');
    // For an incomplete checkpoint the node badges describe the last journal.
    if(run.needsRecovery||run.needsBaseline){
      const warning=document.createElement('strong');
      warning.className='runHold';
      warning.textContent=run.needsRecovery?'Interrupted':'Check needed';
      controls.prepend(warning);
    }
    const list=$('panel').querySelector('.executionList');
    const selected=list.querySelector('.active');
    selected?.setAttribute('aria-current','step');
    list.id='runSteps';
    controls.insertAdjacentHTML('beforeend',`<div class="row runRoute">
      <button id="jumpSteps" aria-controls="runSteps" title="Go to the execution list">Steps · ${list.childElementCount}</button>
      <button id="jumpDetail" class="grow" title="${esc(runNode)}" ${info?'':'disabled'}><span class="cut">${esc(runNode||'Select a step')}</span></button>
      <button id="followRun" aria-label="Follow active step" aria-pressed="${following}" title="Follow the active step. Picking a node stops following.">${following?'Following':'Follow step'}</button>
      </div>`);
    click('jumpSteps',()=>reveal(selected||list.firstElementChild));
    click('jumpDetail',()=>reveal($('stepPath')));
    list.addEventListener('focusin',hold);
    // The step's existing click handler selects its graph and round first.
    list.onclick=e=>{
      if(e.target.closest('button')?.title===runNode) reveal($('callRecovery')||$('stepPath'));
    };
  }
  function hold(event){
    if(!event.target.isConnected) return;
    if(pane==='auto'&&event.target.closest('.traceBody'))
      pane=$('step-output').classList.contains('active')?'output':'inputs';
    if(!following)return;
    manual();
    $('followRun').textContent='Follow step';
    $('followRun').setAttribute('aria-pressed','false');
  }
  function bind(info){
    navigation(info);
    recovery();
    click('followRun',()=>{
      following=!following;
      if(following){
        start();
        move(focus(run));
        $('panel').scrollTop=0;
      }else runPanel();
      $('followRun')?.focus({preventScroll:true});
    });
    if(!info) return;
    const body=document.querySelector('.traceBody');
    evidence.splice(0).forEach(({data,label,provenance,result},index)=>{
      EvidencePresenter.mount($('traceEvidence'+index),data,{label,provenance,result});
    });
    body.addEventListener('focusin',hold);
    body.onpointerdown=hold;
    body.querySelectorAll('pre.traceValue').forEach((el,i)=>{el.id='traceValue'+i;el.onscroll=hold;});
    for(const key of ['inputs','output','log']) click('step-'+key,()=>{
      manual();
      pane=key;limit=30;
      if(key==='log'&&['cancelled','rejected'].includes(run.status)){logStep=runNode;allEvents=true;}
      runPanel();
      $('step-'+key).focus({preventScroll:true});
    });
    info.ports.forEach((p,i)=>{if($('sourceStep'+i)) click('sourceStep'+i,()=>{
      pane='output';
      seekRun(p.source);
      reveal($('stepPath'));
    });});
    body.querySelectorAll('.operatorNote').forEach(bindNote);
    body.querySelectorAll('.eventStep').forEach(el=>click(el.id,()=>{
      pane='auto';allEvents=false;
      seekRun(el.dataset.step);
      reveal($('callRecovery')||$('stepPath'));
    }));
    if($('logScope')) click('logScope',()=>{allEvents=!allEvents;limit=30;runPanel();$('logScope').focus({preventScroll:true});});
    if($('olderEvents')) click('olderEvents',()=>{
      const index=limit;
      limit+=30;runPanel();
      const target=document.querySelectorAll('.traceLog li')[index]||$('logScope');
      target.focus({preventScroll:true});target.scrollIntoView({block:'nearest'});
    });
  }
  return {counts,index,receive,start,manual,showStep,focus,move,next,progress,view,bind};
})();
