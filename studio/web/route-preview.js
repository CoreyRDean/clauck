'use strict';
globalThis.RoutePreview = (() => {
  const labels = {run:'Run', skip:'Skip', hold:'Hold', resume:'Resume', unknown:'Unknown',
    failed:'Failed', halt:'Stop', stopped:'Stopped'};
  const yesNo = [['','Unspecified'],['true','True'],['false','False']];
  const select = (id, options) => `<select id="${id}">${options.map(([v,t]) =>
    `<option value="${esc(v)}">${esc(t)}</option>`).join('')}</select>`;
  const count = (n,word) => `${n} ${word}${Math.abs(n)===1?'':'s'}`;
  const line = (label,html) => `<label>${esc(label)}${html}</label>`;
  const area = (id,placeholder) => `<textarea rows="2" id="${id}" placeholder="${esc(placeholder)}" spellcheck="false" autocomplete="off"></textarea>`;
  const changed = (a,b) => !a || a.status!==b.status || a.boolean!==b.boolean ||
    a.attempts!==b.attempts || JSON.stringify(a.ports)!==JSON.stringify(b.ports) ||
    JSON.stringify(a.resources)!==JSON.stringify(b.resources);
  const state = row => labels[row.status] + (typeof row.boolean==='boolean'?' · '+row.boolean:'');
  function field(id,f) {
    let input;
    if(f.kind==='toggle') input=select(id,yesNo);
    else if(f.kind==='choice') input=select(id,[['','Choose…'],...f.options.map(o=>[o.value,o.label])]);
    else if(f.kind==='multiple') input=`<select multiple id="${id}">${f.options.map(o=>
      `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join('')}</select>`;
    else input=area(id,['paragraph','text'].includes(f.kind)?'Sample answer':f.kind+' · JSON');
    return line(f.label+(f.required?'':' (optional)'),input);
  }
  function control(c,i) {
    const id='rpControl'+i;
    const title=c.id.includes('/')?c.label+' · '+c.id:c.label;
    if(c.kind==='input') return line(title,c.out==='boolean'?select(id,yesNo):
      area(id,c.out==='text'?'Sample text':c.out+' · JSON'));
    if(c.kind==='approval') return line(title,select(id,[['','Wait for approval'],
      ['true','Approve exact output'],['false','Reject and stop']]));
    if(c.kind==='review') return line(title,select(id,[['','Assume pass'],['false','Fail review']]));
    const fields=c.fields.length ? c.fields.map((f,j)=>field(id+'f'+j,f)).join('') :
      line('Sample answers · JSON',area(id+'adaptive','{"build":false}'))+
      '<small>Live questions can differ.</small>';
    return `<div class="rpAnswer">${line(title,select(id,[['','Wait for answers'],['sample','Try sample answers']]))}
      <div hidden id="${id}Fields">${fields}</div></div>`;
  }
  function settings(report) {
    const groups = {input:[], decisions:[], review:[]};
    report.controls.forEach((c,i)=>groups[c.kind==='approval'||c.kind==='answer'?'decisions':c.kind].push(control(c,i)));
    const agents=report.steps.filter(s=>s.kind==='agent');
    return (groups.input.length?'<h3>Sample inputs</h3>'+groups.input.join('')+'<small>Blank inputs leave values unknown.</small>':'')+
      (groups.decisions.length?'<h3>Owner decisions</h3>'+groups.decisions.join(''):'')+
      (groups.review.length?`<details><summary>Review outcomes (${groups.review.length})</summary>${groups.review.join('')}</details>`:'')+
      (agents.length?`<details><summary>Sample agent outputs (${agents.length})</summary>
        <p>Use a JSON object to test conditions that depend on an agent. Leave blank to assume success with an unknown output.</p>
        ${agents.map((s,i)=>line(s.label+' · '+s.id,area('rpAgent'+i,'JSON object'))).join('')}</details>`:'')+
      line('Model attempt limit','<input id="rpLimit" type="number" min="0" step="1" placeholder="No limit">');
  }
  function parsed(el,label) {
    try {return JSON.parse(el.value);}
    catch {el.focus();throw Error('Check the JSON for '+label+'.');}
  }
  function payload(graph,report) {
    const rawInputs={}, answers={}, reviews={}, samples={};
    report.controls.forEach((c,i)=>{
      const id='rpControl'+i,v=$(id).value;
      if(v==='') return;
      if(c.kind==='input') rawInputs[c.id]=v;
      else if(c.kind==='approval') answers[c.id]=v==='true';
      else if(c.kind==='review') reviews[c.id]=false;
      else if(!c.fields.length) answers[c.id]=parsed($(id+'adaptive'),c.label);
      else answers[c.id]=Object.fromEntries(c.fields.map((f,j)=>{
        const el=$(id+'f'+j);
        const value=f.kind==='multiple' ? Array.from(el.selectedOptions,o=>o.value) : el.value;
        if(!value.length){
          if(f.required){el.focus();throw Error('Answer “'+f.label+'” or choose Wait for answers.');}
          return [f.id,null];
        }
        return [f.id,['toggle','number','array','object'].includes(f.kind)?parsed(el,f.label):value];
      }));
    });
    report.steps.filter(s=>s.kind==='agent').forEach((s,i)=>{
      const el=$('rpAgent'+i);
      if(el.value.trim()) samples[s.id]=parsed(el,s.label);
    });
    const limit=$('rpLimit').value===''?null:Number($('rpLimit').value);
    if($('rpLimit').validity?.badInput || limit!==null && (!Number.isSafeInteger(limit)||limit<0))
      throw Error('Enter a nonnegative whole number for the model attempt limit.');
    return {graph,rawInputs,answers,reviews,samples,limit};
  }
  const originalModes = {none:'Cannot open originals', unlinked:'No link to originals', default:'Originals if selected',
    id:'Read by ID', list:'List files only', read:'Find and read files', search:'Search excerpts only'};
  const gaps = {
    inventory:'The selected tools need a local collection. Check the inventory input and any fixed digest or Dynamic Cycle.',
    private:'This task looks private. Keep public search off or restrict this Agent before you run.',
    lookup:'Reading needs a file ID. Supply the IDs or add List files or Search text to the reader.',
    excerpts:'Search can return excerpts. Add Read files if the task needs a full document.',
    read_here:'This Agent appears to need a direct read. Check its Read files setting and the collection input.',
    originals:'No reader found for the original files. Check the earlier reader and its route or supply the passages yourself.',
    web_here:'This Agent appears to need its own web search. Check its access and public search settings before you run.',
    web:'No active step can supply a built-in web search. Check the active research step or supply the public evidence.',
    research:'No active reader or web search step found. Check for supplied evidence or a suitable connected tool.'
  };
  const needsAttention = r => r && (r.issues.length || r.limited);
  function evidence(r, previous) {
    const detail = v => {
      const tools=[originalModes[v.originals], v.web?'Web if approved':'No built-in web search'];
      if(v.guidance) tools.push(count(v.guidance,'guidance file'));
      if(v.connected) tools.push(count(v.connected,'configured server tool'));
      const paths=[v.passage,v.lead].filter(Boolean).map(p=>
        `<small>${p.mode==='web'?'Possible web lead':'Possible passage'} · ${esc(p.source)} → ${esc(p.port)}`+
        `${p.relay?' via another Agent':''}${p.mode==='web'?'':' · '+esc(originalModes[p.mode])}</small>`);
      return `<small>${esc(tools.join(' · '))}</small>${paths.join('')}`+
        v.issues.map(code=>`<p>${esc(gaps[code])}</p>`).join('')+
        (v.limited?'<p>Some steps can change the text. Inspect the inputs before relying on this route.</p>':'');
    };
    const compare=previous && JSON.stringify(previous)!==JSON.stringify(r);
    if(!r&&!compare) return '';
    const warn=needsAttention(r);
    return `<details class="rpEvidence${warn?' rpWarning':''}" ${warn||compare?'open':''}>
      <summary>${warn?'Check evidence':compare?'Evidence changed':'Possible tools and evidence'}</summary>
      ${r?detail(r):'<small>No prediction for this step.</small>'}
      ${compare?`<div class="rpEarlier">Previous route${detail(previous)}</div>`:''}
      </details>`;
  }
  function render(report,baseline,filter) {
    const before=new Map((baseline?.steps||[]).map(s=>[s.id,s]));
    const diff=report.steps.filter(s=>changed(before.get(s.id),s));
    const a=report.attempts;
    const delta=baseline ? a.base-baseline.attempts.base : 0;
    const comparison=baseline?`<div class="rpCompare">${diff.length} of ${report.steps.length} steps changed · ${delta>0?'+':''}${count(delta,'model attempt')}
      <small>Compares routes, Boolean values, active inputs and possible evidence. Content can change on the same route.</small></div>`:'';
    const countStatus=status=>report.steps.filter(s=>s.status===status).length;
    const headroom=a.headroom===null?'No attempt limit':a.headroom<0?`${-a.headroom} over the limit`:`${a.headroom} left of ${a.limit}`;
    const resources=report.steps.filter(s=>s.resources);
    const concerns=resources.filter(s=>needsAttention(s.resources));
    const advice=resources.length ? (concerns.length?
      `<div class="rpWarning rpHint">${count(concerns.length,'Agent')} ${concerns.length===1?'needs':'need'} attention ${filter==='attention'?'':'<button type="button" id="rpFocusEvidence">Show steps</button>'}</div>`:'')+
      '<small>This preview traces possible evidence. Review access in Run and actual tool use in Evidence.</small>':'';
    const summary=`<strong>${count(a.base,'model attempt')}</strong> · ${a.criteria} for review ·
      <span class="${a.headroom<0?'rpDanger':''}">${headroom}</span>
      <div class="rpStats">${countStatus('skip')} skipped · ${countStatus('hold')} waiting · ${countStatus('unknown')} unknown · ${countStatus('failed')} failed</div>
      ${advice}
      <details><summary>Attempts, retries and assumptions</summary>
      <p>Largest single revision on this route adds an estimated ${count(a.revision,'attempt')}.
      Allow up to ${a.retryLimit} ordinary retries per step and ${a.revisionLimit} revisions per target. Tool calls are separate.</p>
      <ul>${report.notes.map(n=>`<li>${esc(n)}</li>`).join('')}</ul></details>${comparison}`;
    const problems=new Set(report.warnings.map(w=>w.id));
    concerns.forEach(s=>problems.add(s.id));
    const warnings=report.warnings.length?`<details class="rpWarning" ${report.warnings.length<=3?'open':''}>
      <summary>${count(report.warnings.length,'route warning')}</summary>
      ${report.warnings.map(w=>`<p><b>${esc(w.id)}</b> · ${esc(w.message)}</p>`).join('')}</details>`:'';
    const rows=report.steps.filter(s=>filter==='changed'?diff.includes(s):filter==='attention'?
      problems.has(s.id)||['hold','unknown','failed','halt'].includes(s.status):true);
    const controls=new Map(report.controls.map((c,i)=>[c.id,i]));
    const list=rows.map(s=>{
      const old=before.get(s.id);
      const different=old&&changed(old,s);
      const outcome=different && state(old)!==state(s)?esc(state(old))+' → '+esc(state(s)):esc(state(s));
      const jump=controls.has(s.id)&&['hold','failed','halt','resume'].includes(s.status)?
        `<button type="button" data-rp-focus="rpControl${controls.get(s.id)}">Change sample</button>`:'';
      const ports=s.join?' · Join · '+(s.ports.length?s.ports.map(esc).join(', '):'no active inputs'):'';
      const prior=different&&JSON.stringify(old.ports)!==JSON.stringify(s.ports)?
        `<small>Previous inputs · ${old.ports.map(esc).join(', ')||'none'}</small>`:'';
      return `<li class="${different?'rpChanged':''}"><div class="rpRow"><b>${esc(s.label)}</b>
        <span data-outcome="${esc(s.status)}">${outcome}</span></div>
        <small>${esc(s.id)} · ${esc(s.kind)}${s.attempts?' · '+count(s.attempts,'attempt'):''}${s.simulated?' · simulated':''}${ports}</small>
        <div>${esc(s.reason)}</div>${prior}${jump}${evidence(s.resources,old?.resources)}</li>`;
    }).join('');
    return {summary,route:warnings+(list?`<ol>${list}</ol>`:'<p>No steps match this filter.</p>')};
  }

  let active=null;
  async function open(graph,rawInputs={},limit=null,indexed='') {
    const dialog=$('routePreview');
    if(dialog.open) return;
    const opener=document.activeElement, token={};
    active=token;
    const current=()=>dialog.open && active===token;
    const snapshot=JSON.parse(JSON.stringify(graph));
    const supplied={...rawInputs};
    let report,baseline=null,dirty=false,busy=false;
    dialog.setAttribute('aria-labelledby','rpTitle');
    dialog.innerHTML=`<div class="rpTop"><div><h2 id="rpTitle">Preview routes</h2>
      <small>Local simulation only. No work starts and no choices are saved.</small></div>
      <button id="rpClose" type="button" autofocus>Close</button></div>
      <div id="rpMessage" role="status" aria-live="polite">Checking the workflow…</div>
      <div class="rpBody" id="rpBody" hidden>
        <div class="rpSide"><fieldset id="rpChoices"></fieldset>
          <div class="rpApply"><button class="primary" id="rpUpdate" type="button">Update preview</button></div></div>
        <div id="rpPending" hidden>Update the preview to see how these choices affect the route.</div>
        <section aria-label="Predicted route" class="rpResults" id="rpResults">
          <div id="rpSummary" aria-live="polite"></div>
          <div class="rpTools"><button id="rpPin" type="button">Pin for comparison</button>
            <select aria-label="Show steps" id="rpFilter"><option value="all">All steps</option>
            <option value="attention">Needs attention</option><option id="rpDiff" value="changed" disabled>Changed steps</option></select>
          </div><div id="rpRoute"></div></section></div>`;
    dialog.onkeydown=e=>e.stopPropagation();
    dialog.onclose=()=>{
      if(active!==token || dialog.open) return;
      active=null;
      dialog.onclose=dialog.onkeydown=null;
      dialog.replaceChildren();
      if(opener?.isConnected) opener.focus({preventScroll:true});
    };
    $('rpClose').onclick=()=>dialog.close();
    dialog.showModal();
    function message(text,error=false) {
      $('rpMessage').textContent=text;
      $('rpMessage').hidden=!text;
      $('rpMessage').classList.toggle('rpDanger',error);
    }
    function draw() {
      const html=render(report,baseline,$('rpFilter').value);
      $('rpSummary').innerHTML=html.summary;
      $('rpRoute').innerHTML=html.route;
      if($('rpFocusEvidence'))$('rpFocusEvidence').onclick=()=>{
        $('rpFilter').value='attention';
        draw();
        $('rpFilter').focus();
        $('rpFilter').scrollIntoView({block:'nearest'});
      };
      $('rpDiff').disabled=!baseline;
      $('rpPin').textContent=baseline?'Clear comparison':'Pin for comparison';
      $('rpResults').scrollTop=0;
    }
    function edit(){
      dirty=true;
      $('rpPin').disabled=true;
      $('rpResults').hidden=true;
      $('rpPending').hidden=false;
      message('Sample changed. Update the preview to check this route.');
    }
    async function update() {
      if(busy||!current()) return;
      busy=true;
      const scrollToResults=document.activeElement===$('rpUpdate');
      $('rpUpdate').disabled=true;
      message('Checking this route…');
      try{
        const request=payload(snapshot,report);
        $('rpChoices').disabled=true;
        const next=await api('route-preview',request);
        if(!current()) return;
        report=next;
        dirty=false;
        message('');
        $('rpResults').hidden=false;
        $('rpPending').hidden=true;
        draw();
        if(scrollToResults) $('rpResults').scrollIntoView({block:'nearest'});
      }catch(error){
        if(current()) message(error.message||'Check the sample and try again.',true);
      }finally{
        if(current()){
          busy=false;
          $('rpChoices').disabled=$('rpUpdate').disabled=false;
          $('rpPin').disabled=dirty;
        }
      }
    }
    try{
      report=await api('route-preview',{graph:snapshot});
      if(!current()) return;
      $('rpChoices').innerHTML=(indexed?`<p class="rpWarning">Local references · ${esc(indexed)}. No files are opened in this preview.
        The route assumes the inventory passes. Original contents remain unknown.</p>`:'')+settings(report);
      $('rpLimit').value=limit??'';
      report.controls.forEach((c,i)=>{
        const el=$('rpControl'+i);
        if(c.kind==='input' && Object.hasOwn(supplied,c.id)) el.value=supplied[c.id]??'';
        if(c.kind==='input'&&c.id===indexed){el.disabled=true;el.placeholder='Local collection · assumed available';}
        if(c.kind==='answer') el.onchange=()=>{$('rpControl'+i+'Fields').hidden=!el.value;};
      });
      $('rpChoices').oninput=edit;
      $('rpChoices').onchange=edit;
      $('rpRoute').onclick=e=>{
        const id=e.target.closest('button[data-rp-focus]')?.dataset.rpFocus;
        if(id){
          const control=$(id), group=control.closest('details');
          if(group) group.open=true;
          control.focus();
        }
      };
      $('rpUpdate').onclick=update;
      $('rpFilter').onchange=draw;
      $('rpPin').onclick=()=>{
        if(dirty||busy) return;
        baseline=baseline?null:report;
        $('rpFilter').value='all';
        draw();
      };
      $('rpBody').hidden=false;
      if(Object.keys(supplied).length||limit!=null){edit();await update();}
      else{message('');draw();}
    }catch(error){if(current()) message(error.message||'Check this workflow and retry.',true);}
  }
  return {open};
})();
