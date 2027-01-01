'use strict';
// Keep navigation local. Only the existing action controls can affect a run.
const RunInspector=(()=>{
  let filter='all',pane='auto',following=true,allEvents=false,limit=30,query='',jumping=false;
  let exact=null;
  function forVersion(pin,name,version){
    if(!/^[a-f0-9]{64}$/.test(pin)||snapshot||locked||acting||$('modal').open)return;
    cancelOpen();
    owner=new WeakSet([past]);
    exact={pin,name,version};
    query='';filter='all';back=null;tab='runs';
    renderPanel();
    $('findRun')?.focus();
    return showRuns();
  }
  const ended=s=>['completed','cancelled','rejected','halted'].includes(s);
  const live=r=>r.status==='halted'?r.halt?.pending?.length>0:!r.recovery&&!r.baseline&&!ended(r.status)&&(r.status==='running'||r.active>0);
  const group=r=>live(r)?'active':ended(r.status)?'history':'held';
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
  // A run read can outlive the row, query or editor that requested it.
  // Keep only a scroll anchor, never a cached run or a decision token.
  let issued=0,received=0,opening,back,owner=new WeakSet();
  const beginRead=()=>++issued;
  const rowFor=id=>Array.from($('runRows').children).find(el=>!el.hidden&&el.dataset.run===id);
  function point(row){
    return {id:row.dataset.run,top:row.getBoundingClientRect().top-$('panel').getBoundingClientRect().top};
  }
  function readingPlace(){
    const panel=$('panel'),rows=$('runRows').children;
    if(!panel.scrollTop||!rows.length) return;
    // The pointer or a screen reader may be over a different row than
    // keyboard focus. Keep the first visible row stable during refresh.
    const edge=panel.getBoundingClientRect().top;
    let lo=0,hi=rows.length;
    while(lo<hi){
      const mid=Math.floor((lo+hi)/2);
      if(rows[mid].getBoundingClientRect().bottom<=edge) lo=mid+1;
      else hi=mid;
    }
    if(lo<rows.length) return point(rows[lo]);
  }
  function position(place,focus=true){
    const row=rowFor(place.id);
    if(!row) return focus&&$('findRun').focus();
    const panel=$('panel');
    panel.scrollTop+=point(row).top-place.top;
    if(!focus) return;
    row.focus({preventScroll:true});
    if(point(row).top+row.offsetHeight<=0||point(row).top>=panel.clientHeight)
      row.scrollIntoView({block:'nearest'});
  }
  function pending(){
    const panel=$('runRows');
    panel.querySelector('[aria-busy]')?.removeAttribute('aria-busy');
    const row=opening&&rowFor(opening.id);
    if(row) row.setAttribute('aria-busy','true');
    $('runOpening').textContent=row?'Opening '+row.querySelector('strong').textContent:'';
  }
  function cancelOpen(){
    if(!opening) return;
    opening=null;
    if($('runRows')) pending();
  }
  async function openRow(id){
    const panel=$('runRows');
    if(opening?.id===id||!rowFor(id)) return;
    const request=opening={id};
    let accepted=false;
    const current=()=>opening===request&&panel===$('runRows')&&tab==='runs'&&!snapshot&&
      owner.has(past)&&!$('modal').open;
    pending();
    try{
      await openRun(id,data=>{
        if(!current()) return false;
        const row=rowFor(id),latest=runs.find(r=>r.id===id);
        const seq=data.events?.at(-1)?.seq;
        if(!row||!latest||data.id!==id||latest.digest!==data.digest||
            !Number.isSafeInteger(seq)||latest.seq>seq||latest.seq===seq&&(
              latest.status!==data.status||latest.recovery!==!!data.needsRecovery||
              latest.baseline!==!!data.needsBaseline)){
          notify('The run changed. Refresh the list and choose the run again.');
          return false;
        }
        accepted=true;
        back=point(row);
        return true;
      });
    }catch(error){
      if(accepted||current()) throw error;
    }finally{
      if(opening===request) cancelOpen();
    }
  }
  function filterRows(){
    const q=query.trim().toLocaleLowerCase(),panel=$('runRows');
    const visible=panel.entries.filter(({r,text})=>
      (!exact||r.digest===exact.pin)&&(filter==='all'||filter===group(r))&&(!q||text.includes(q)));
    const matches=visible.length;
    if(matches!==panel.childElementCount||visible.some(({row})=>row.parentNode!==panel)){
      const fragment=document.createDocumentFragment();
      for(const {row} of visible) fragment.append(row);
      panel.replaceChildren(fragment);
    }
    const empty=$('emptyRuns');
    empty.hidden=!!matches;
    if(!matches) empty.textContent=exact?'No matching runs for this snapshot.':runs.length?'No matching runs. Try another filter.':'No runs yet. Select Run to supply inputs and review permissions.';
    if(opening&&!rowFor(opening.id)) cancelOpen();
  }
  function list(){
    const rows=runs.map((r,i)=>({r,i}));
    $('runRows').innerHTML=rows.map(({r,i})=>`<button id="run${i}" class="item runRow" data-run="${esc(r.id)}">
      <span class="row"><strong class="cut grow">${esc(r.name)}</strong>${badge(r.recovery?'interrupted':r.baseline?'unverified':r.status==='halted'&&live(r)?'stopping':r.status)}</span>
      <span class="row"><small class="runWhen">${esc(time(r.when))}</small><small class="runPending" aria-hidden="true">Opening…</small><span class="grow"></span><small>${r.done} of ${r.total} settled</small></span>
      <progress max="${r.total||1}" value="${r.done}" aria-label="Settled steps"></progress>
      <span class="mono">${esc(r.id)}</span></button>`).join('');
    const panel=$('runRows');
    panel.entries=rows.map(({r,i})=>{
      const row=$('run'+i);
      const text=[r.name,r.id,r.digest,r.status,r.recovery?'interrupted':'',r.baseline?'unverified':''].join(' ').toLocaleLowerCase();
      row.onclick=guard(()=>{if(row.parentNode===panel&&panel.isConnected) return openRow(r.id);});
      return {r,row,text};
    });
    filterRows();
    if(opening) pending();
  }
  function changeFilter(){
    cancelOpen();
    filterRows();
    markTab();
  }
  function markTab(){
    for(const [name] of tabs){
      const btn=$('filter-'+name);
      btn.classList.toggle('active',filter===name);
      btn.setAttribute('aria-pressed',String(filter===name));
    }
  }
  function index(){
    cancelOpen();
    if(!owner.has(past)){
      owner=new WeakSet([past]);
      query='';filter='all';back=null;exact=null;
    }
    $('panel').innerHTML='<div class="row"><h2 class="grow">Local runs</h2>'+button('reload','Refresh')+'</div>'+
      (exact?'<div class="libraryHistory"><strong>'+esc(exact.name)+' · v'+esc(exact.version)+'</strong>'+
        '<small>Only this snapshot · '+esc(exact.pin.slice(0,12))+'</small>'+
        button('allVersions','Show all runs','quiet')+'</div>':'')+
      '<div class="lookupSearch"><input id="findRun" type="search" aria-label="Find a run" placeholder="Name, status or ID" value="'+esc(query)+'">'+
      (exact?'':button('byInput','Find by input…',''))+'</div>'+
      '<div class="seg runSegments">'+tabs.map(([key,label])=>button('filter-'+key,label,'')).join('')+'</div>'+
      '<div id="runWarning" role="status"></div><span id="runOpening" role="status"></span><div id="runRows"></div><p id="emptyRuns" class="emptyRuns" hidden></p><hr>'+button('inspectArchive','Open evidence ZIP');
    $('findRun').oninput=e=>{query=e.target.value;changeFilter();};
    $('findRun').onkeydown=e=>{
      if(e.key!=='ArrowDown'||e.isComposing||e.altKey||e.metaKey||e.ctrlKey||e.shiftKey) return;
      const first=$('runRows').querySelector('button:not([hidden])');
      if(first){e.preventDefault();first.focus();}
    };
    for(const [name] of tabs) click('filter-'+name,()=>{filter=name;changeFilter();});
    click('reload',showRuns);
    if(exact)click('allVersions',()=>{
      exact=null;query='';filter='all';back=null;
      index();$('findRun').focus();
    });
    else click('byInput',()=>{cancelOpen();RunLookup.open();});
    click('inspectArchive',ArchiveReader.open);
    list();
    markTab();
    if(back){position(back);back=null;}
  }
  function receive(data,stamp=beginRead()){
    if(!Array.isArray(data.runs)||stamp<received) return;
    received=stamp;
    const changed=!same(runs,data.runs);
    runs=data.runs;
    counts(runs);
    if(!run&&$('runRows')){
      $('runWarning').textContent=data.warnings?.length?'Some journals could not be verified. Check the private workspace.':'';
      if(changed){
        const old=document.activeElement,top=$('panel').scrollTop;
        const focus=old?.parentElement===$('runRows')?point(old):null;
        const place=readingPlace();
        list();
        $('panel').scrollTop=top;
        if(place) position(place,false);
        if(focus){
          const row=rowFor(focus.id);
          if(!row) $('findRun').focus();
          else if(focus.top>=0&&focus.top<$('panel').clientHeight) position(focus);
          else row.focus({preventScroll:true});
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
    ($('callRecovery')||$('cmd-extend')?.closest?.('.limitCard')||$('stepPath'))?.scrollIntoView({block:'start'});
  }
  function focus(data){
    if(data.status==='halted'&&data.states[data.halt?.node]) return data.halt.node;
    const pause=data.events?.at(-1);
    if(data.status==='paused'&&pause?.reason==='agent_setup'&&data.states[pause.step]) return pause.step;
    const states=Object.entries(data.states);
    for(const name of ['uncertain','failed','waiting']){
      const match=states.find(([,s])=>s.status===name&&(name!=='waiting'||s.token));
      if(match) return match[0];
    }
    if(data.status==='limited') return data.callHold.node;
    const skipped=typeof RunOutputs!=='undefined'&&RunOutputs.skippedEnd(data);
    if(skipped) return skipped;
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
  function decision(){
    if(run.status!=='waiting'||run.needsBaseline||run.needsRecovery||run.recoveryReview?.separateHold) return;
    const paths=Object.keys(run.states).filter(key=>run.states[key].status==='waiting'&&run.states[key].token);
    if(!paths.length||(paths.length===1&&paths[0]===runNode)) return;
    return paths[(paths.indexOf(runNode)+1)%paths.length];
  }
  function reading(run){
    const states=Object.values(run.states),total=states.length,skips=states.filter(s=>s.status==='skipped').length;
    const active=states.filter(s=>s.status==='running').length;
    const done=states.filter(s=>s.status==='completed').length;
    // Worker checkpoints can precede the next dispatch or final run status.
    const liveNow=live({status:run.status,halt:run.halt,active,recovery:run.needsRecovery,baseline:run.needsBaseline});
    const labels={ready:'Ready',waiting:'Waiting for input',paused:'Paused',uncertain:'Check result',
      failed:'Failed',limited:'Attempt limit',halted:'Halted',completed:'Finished',cancelled:'Cancelled',rejected:'Rejected'};
    const skippedEnd=!run.needsBaseline&&!run.needsRecovery&&typeof RunOutputs!=='undefined'&&!!RunOutputs.skippedEnd(run);
    let status=labels[run.status]||'On hold';
    if(run.needsRecovery) status='Interrupted';
    else if(run.needsBaseline) status='Check needed';
    else if(run.status==='halted') status=liveNow?'Halted · finishing':'Halted';
    else if(liveNow&&run.status==='paused') status='Pausing';
    else if(liveNow) status=active?active+' running':'Updating status';
    else if(skippedEnd) status='No final output';
    return {total,skips,done,status,liveNow,skippedEnd};
  }
  function progress(){
    const target=decision();
    const {total,skips,done,status,liveNow}=reading(run);
    return `<section class="runMeter"><div class="row"><span class="grow">${done} of ${total} done${skips?' · '+skips+' skipped':''}</span>
        <span class="${liveNow?'inFlight':''}">${esc(status)}</span></div>
      ${run.queuedWork?'<p role="status">'+(run.queuedWork.state==='attention'?'Request needs review. Open Inbox.':
        'Queued · '+esc(run.queuedWork.label)+' · You can work on another graph.')+'</p>':''}
      <progress aria-label="Settled steps including skipped branches" max="${total||1}" value="${done+skips}"></progress>
      <small>v${esc(run.graph.version)} · ${esc(run.digest.slice(0,10))} · Event #${run.events.at(-1).seq}</small>
      ${run.status==='paused'&&run.events.at(-1)?.reason==='agent_setup'&&globalThis.AgentNeeds?AgentNeeds.pending(run.events.at(-1)):''}
      ${run.status==='paused'&&run.events.at(-1)?.reason==='provider_hold'
        ? '<p role="status">Paused before the next model step. No attempt was used for that step. '+
          (run.providerHold?'Review the hold in Settings, then refresh this run.':'Review this run before you resume.')+'</p>':''}
      ${target?'<button id="showDecision" class="link cut" type="button">Show decision · '+esc(run.trace?.[target]?.label||target)+'</button>':''}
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
  function quoteChecks(info){
    if(!info?.verified||!info.quoteChecks?.length)return '';
    const labels={read:'Quote matches read bytes',search:'Matches a search excerpt only',
      different:'Quote differs from recorded bytes',conflict:'Conflicting byte records',missing:'No direct record for this exact range'};
    const rows=info.quoteChecks.map(row=>'<div class="quoteCheck"><strong'+
      (row.status==='read'?'':row.status==='search'?' class="quoteSearch"':' class="bad"')+'>'+
      esc(labels[row.status])+'</strong><small><bdi>'+esc(row.field)+'</bdi>'+(row.line?' · Line '+esc(row.line):'')+
      '</small><small><bdi>'+esc(row.id)+'</bdi> ['+esc(row.start)+', '+esc(row.end)+')</small>'+
      '<small>Attempt '+esc(row.attempt)+(row.call?' · Source call '+esc(row.call):'')+'</small></div>');
    return '<div class="quoteChecks">'+rows.join('')+
      '<small>Checks up to eight recognized quotes against this author’s replies. Check context and claims separately.</small></div>';
  }
  function inputs(info){
    let result=info.supplied?'<h4>Supplied to the run</h4>'+value(run.inputs[runNode],'Run input',{origin:'supplied'}):'';
    const link=info.readerLink;
    if(link) result+='<div class="quoteChecks"><strong>Reader input matches the draft</strong><small>'+
      (link.simulated?'Simulated · ':'')+(link.draftOnly?'Draft-only request matched':'Other reader context possible')+
      '</small><details><summary>Compare recorded versions</summary>'+
      [['Draft',link.artifactVersion],['Reader input',link.supportingInputVersion],['Reader output',link.supportingVersion],
       ['Draft SHA-256',link.artifactSHA256],['Reader request SHA-256',link.supportingRequestSHA256]].map(([label,id])=>
         '<small>'+label+'</small><code>'+esc(id)+'</code>').join('')+
      '<small>The reader produces a separate output. The journal checks the data flow. It cannot verify independent reasoning.</small></details></div>';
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
        ${verified?value(source.output,'Input · '+p.port,{source:p.source,version:p.version,use:p.use})+quoteChecks(run.trace?.[p.source]):''}</section>`;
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
      if(info?.kind==='api') return '<p>Ready to review. Studio will send the request only after you approve it.</p>';
      if(info?.kind==='program') return '<p>Waiting for you to review the Script. Code has not run for this request.</p>';
      if(current.candidate===undefined) return '<p class="bad">The candidate for this decision is missing. Check the journal.</p>';
      return '<p>The candidate awaits a decision. This step has no final output yet.</p>';
    }
    if(current.status==='uncertain') return '<p>Studio could not confirm a result for this attempt.</p>';
    if(current.status==='failed') return current.denied?
      '<p>The check failed. Review the findings in Node evidence before requesting a revision.</p>':
      '<p>This attempt failed. Open the Log to see what happened.</p>';
    if(current.status==='skipped') return '<p>The branch was skipped.</p>';
    if(current.status==='rejected') return '<p>The candidate was rejected. This step has no final output.</p>';
    if(current.status==='halted') return '<p>This step stopped the whole run. It has no output.</p>';
    if(current.status==='cancelled') return '<p>This step was cancelled. No final output was recorded.</p>';
    return '<p>No output has been recorded yet.</p>';
  }
  function eventLabel(e){
    const parts=[e.event==='assessed'?(e.passed?'Check passed':'Check failed'):
      e.event[0].toUpperCase()+e.event.slice(1)];
    if(e.event==='started'&&e.webEnabled!=null&&globalThis.AgentTools?.atStart)
      parts.push(AgentTools.atStart(e));
    if(e.event==='work-tool'){
      parts[0]=e.record&&globalThis.AgentTools?AgentTools.operation(e.record):'Agent tool';
      parts.push(!e.record?'Details unavailable':e.record.ok?e.record.bytes+' reply bytes':'Failed');
    }
    if(e.status&&e.status!==e.event) parts.push(e.status);
    if(Number.isSafeInteger(e.attempt)&&e.attempt>0) parts.push('attempt '+e.attempt);
    if((e.event==='error'||e.event==='interrupted')&&e.status==='uncertain')
      parts.push('Result unconfirmed. Check usage for this attempt.');
    if(e.event==='interrupted'&&e.status==='ready') parts.push('Returned to ready.');
    if(e.event==='error'&&e.status==='failed'&&!e.serviceMessage)
      parts.push('This attempt did not finish. Check later events for a retry.');
    if(e.event==='reconcile') parts.push('History recheck requested · Draft and review unchanged');
    if(e.event==='recheck') parts.push('Same draft · Recheck '+e.checks.join(', '));
    if(e.event==='denied') parts.push('The review found failed checks.');
    if(e.event==='review-exception') parts.push('Operator continued with the failed findings recorded.');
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
      if(['invalidated','retry','retry-once','skipped'].includes(e.event)) starts.delete(e.node);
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
        'No direct original lookup recorded here. Check Inputs for earlier evidence.')+
        (failed?'<strong class="bad"> '+failed+' failed.</strong>':'')+
        (missing?'<strong class="bad"> Some source records are unavailable.</strong>':'')+'</p>';
    }
    if(info.kind==='agent')receipt+=globalThis.AgentTools?.attempt?.(run,runNode)||'';
    if(info.kind==='check'&&typeof Steps!=='undefined')receipt+=Steps.checkDetail?.(info,current)||'';
    const selected=[['inputs','Inputs'],['output','Output'],['log','Log']];
    const author=info.criteria&&info.returnTo&&run.states[info.returnTo];
    const revisions=author?author.revisions:current.revisions;
    const revisionLabel=revisions+(author?' author':'')+(revisions===1?' revision':' revisions');
    return `<div class="row traceCounts"><small class="grow">${current.attempts?'Attempt '+current.attempts:'No attempts yet'} · ${current.retries} retries · ${revisionLabel}</small>${globalThis.AttemptHistory?.link(run,runNode)||''}</div>
      ${receipt}${current.recheck?'<p>Rechecking · '+current.recheck.remaining.length+' remaining · Next check '+(1+current.recheck.remaining[0])+'</p>':
        info.criteria?'<p>Checks · '+(current.reviews?.length||0)+' of '+info.criteria+'</p>':''}
      <div class="seg runSegments" role="group" aria-label="Step details">${selected.map(([key,label])=>
        `<button id="step-${key}" class="${cls(key,active)}" aria-pressed="${key===active}">${label}</button>`).join('')}</div>
      <div class="traceBody">${active==='inputs'?inputs(info):active==='output'?output(current,info)+quoteChecks(info):activity()}</div>`;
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
      if(run.providerHold&&run.providerHold!=='busy'){
        $('refresh').closest('.runControls').insertAdjacentHTML('beforeend',button('recoverySettings','Open Codex settings'));
        click('recoverySettings',providerSettings);
      }
      return;
    }

    const bar=$('refresh').closest('.runControls');
    if(run.trace?.[target]?.planRepair){
      bar.insertAdjacentHTML('afterbegin',button('jumpProblem','Fix plan…','primary'));
      click('jumpProblem',()=>DynamicReview.open({id:run.id,node:target}));
      return;
    }
    bar.insertAdjacentHTML('afterbegin',button('jumpProblem','Review call',''));
    click('jumpProblem',()=>{
      if(target!==runNode) seekRun(target);
      reveal($('callRecovery'));
    });
    if(target!==runNode) return;
    const s=run.states[target],info=run.trace[target],retry=$('cmd-retry')||$('cmd-retry-once');
    if(run.replayBlocked?.includes(target)){
      const box=document.createElement('section');
      box.className='callRecovery recoveryReview';
      box.id='callRecovery';
      box.tabIndex=-1;
      box.setAttribute('aria-label','Original result unknown');
      box.innerHTML='<div id="callAdvice" role="status"><strong>Original result unknown · Replay blocked</strong>'+
        '<p>Studio cannot confirm the result of this step. Codex may have used allowance or credits.</p>'+
        (run.recoveryReview?.separateHold
          ? '<p>Recorded as permanently unknown. This run stays locked. You can inspect its original inputs and log.</p>'
          : run.recoveryReview?.retired
          ? '<p>Recorded as permanently unknown. Replay and new Codex requests remain blocked.</p>'
          : '<p>Leave the hold in place. You can read the Log without sending another request.</p>')+'</div>'+
        '<details><summary>What Studio recorded</summary>'+recoveryEvidence(run.recoveryReview)+'</details>';
      if(retry){retry.disabled=true;retry.remove();}
      $('panel').querySelector(':scope > pre.bad')?.remove();
      $('panel').querySelector('.runMeter').before(box);
      if(!run.recoveryReview?.separateHold) globalThis.UnknownHold?.mount(box,run,target);
      return;
    }
    const uncertain=s.status==='uncertain';
    if(uncertain&&run.retryReview?.node===target&&globalThis.CallRetry)
      return CallRetry.mount(target,retry);
    const canQueue=run.providerHold==='busy'&&!uncertain&&s.error!=='prior_attempt'&&
      !run.events.some(e=>e.node===target&&e.status==='uncertain');
    const blocked=!!run.providerHold&&!canQueue;
    const exhausted=Number.isInteger(run.retryLimit)&&s.retries>=run.retryLimit&&!run.extraRetries?.includes(target);
    const denied=s.error==='service_policy';
    const unsent=s.status==='failed'&&['trial_stopped','prior_attempt'].includes(s.error);
    const settings=blocked||uncertain||unsent||['account','allowance','reserve','included_only','credit_risk','balance_changed'].includes(s.error);
    const revision=info.revisionBytes;
    const cause=revision?'Studio stopped this '+revision.toLocaleString()+'-byte revision before sending it. The draft and failed checks are saved.':
      s.error==='service_error'?'Codex reported an error. Studio could not identify the cause.':
      s.error==='reference_limit'?(run.workTools?'Tool budget reached. Open Agent tools to raise the budget, then retry this step.':'Studio could not complete a source request. Check the source calls in the Log and the selected references.'):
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
    if(canQueue)
      advice.push('Another request is running. Studio can queue this retry. You can keep working in another graph.');
    if(blocked){
      if(run.providerHold==='busy')
        advice.push('Wait to confirm the earlier result. You can work on another graph and return through Inbox. Select Refresh to check the hold.');
      else if(run.providerHold==='prior_attempt')
        advice.push('Open Codex settings to review the hold. If the result is unclear or your credits changed, leave the hold in place. After review, select Refresh here.');
      else if(run.providerHold==='trial_storage')
        advice.push('Studio cannot verify the local turn record. Keep the record intact. Reopen Settings to check again.');
      else
        advice.push('Calls are blocked. Open Settings to check the Codex session and your usage. Return here and select Refresh to check the hold.');
    }
    if(exhausted) advice.push('This step has no retries left under the usual limit. Check for an unresolved attempt or hold before trying again.');
    else if(run.extraRetries?.includes(target)&&!denied&&!blocked)
      advice.push('You can allow one more attempt. It can use more of your allowance or repeat earlier work.');
    else if(retry&&!retry.disabled&&!denied&&!blocked){
      if(uncertain||previous){
        advice.push('Only retry if you accept a possible duplicate call.');
        if(uncertain||unsent)
          advice.push('A note is required. Describe how you checked the earlier call and acknowledge the risk of duplicate cost.');
      }
      if(revision) advice.push(run.status==='paused'?'Queue the full revision. The run stays paused.':
        'Send the full revision to the original Agent. Completed steps stay in place.');
      else advice.push(run.status==='paused'?'Confirming Retry queues this step. The run stays paused.':
        'Confirming Retry can send a new request and continue the run.');
    }
    const box=document.createElement('section');
    box.className='callRecovery';
    box.id='callRecovery';
    box.tabIndex=-1;
    box.setAttribute('aria-label','Model call details');
    box.innerHTML=`<div id="callAdvice" role="status"><strong>${uncertain?'No confirmed result':unsent?'No new model request sent':revision?'Continue the saved revision':'This step failed'}</strong>
      <div class="mono">${esc(target)} · Attempt ${esc(s.attempts)}</div>
      <p>${esc(cause)}</p>${advice.map(text=>'<p>'+esc(text)+'</p>').join('')}</div>
      <div class="row wrap">${settings?button('recoverySettings','Open Codex settings'):''}</div>`;
    // Reuse the original confirmation, token and checkpoint checks.
    if(retry){
      retry.disabled=Boolean(retry.disabled||blocked||exhausted||denied);
      if(revision){
        retry.textContent=run.accessConnected===false?'Review access & continue…':'Continue revision…';
        retry.className='primary';
      }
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
    globalThis.RunPulse?.select(run,runNode);
    if($('showDecision')) click('showDecision',()=>{
      const path=decision();
      if(!path) return;
      seekRun(path);
      showStep();
    });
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
    if(typeof DocumentReader!=='undefined'&&info.verified===true&&
        (pane==='output'||pane==='auto')){
      const state=run.states[runNode];
      if(state?.status==='completed'&&typeof state.version==='string'&&state.version)
        DocumentReader.offer(body,{
          key:JSON.stringify(['output',run.id,runNode,run.digest,state.attempts,state.version]),
          title:runNode,value:state.output,stamp:'Recorded output · '+state.version.slice(0,12),exit:'Back to run'
        });
    }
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
  async function openFailure(f){
    let seen=false;
    await openRun(f.id,data=>{
      if($('modal').open||data.events.at(-1)?.seq!==f.seq||data.states[f.node]?.status!==f.status){
        notify('The run changed. Check the current Inbox before taking action.');
        return false;
      }
      return seen=true;
    });
    if(!seen||run?.id!==f.id||run.events.at(-1)?.seq!==f.seq||$('modal').open) return;
    if(f.reason==='limited'&&run.callHold?.node===f.node&&canExtendRun()) return actionDialog('extend',false);
    if(f.reason==='evidence'&&globalThis.SourceDesk)return SourceDesk.open(run,f.node);
    await RunRepair.inspect(f.node);
  }
  return {counts,index,forVersion,beginRead,receive,start,manual,showStep,focus,move,next,reading,progress,view,bind,openFailure};
})();
