'use strict';
// An active decision is a single dialog. Only its explicit confirmation can
// send a response. The queue and the decision history live on the server.
const Inbox = (() => {
  const postponed=new Set();
  const key=t=>t.id+'/'+t.node+'/'+t.token;
  const ref=t=>({id:t.id,node:t.node,token:t.token});
  const expired=t=>t.expiresAt&&Date.now()>=1000*t.expiresAt;
  const names={manual:'Form',adaptive:'Agent questions',guided:'Agent layout',approval:'Approval'};
  let items=[],warnings=[],reading=0,following='',active=null,opening=0,lastFocus=null;
  function expiryControls(){
    const closed=!!expired(active.ticket);
    for(const name of ['reviewAnswers','decline','revise']) if($(name)) $(name).hidden=closed;
    $('renew').hidden=!closed;
  }
  function update(){
    const count=items.length;
    $('inboxCount').textContent=String(count);
    $('inbox').classList.toggle('pending',!!count);
    $('inbox').setAttribute('aria-label','Decision inbox · '+count+' waiting');
    if(!active) return;
    expiryControls();
    if(!active.sending&&expired(active.ticket)&&['approve','respond','reject','revise'].includes(active.command)){
      active.command=null;
      toggle(false);
      notify('This decision expired. Renew the window and review it again.');
    }
    const i=items.findIndex(t=>key(t)===key(active.ticket));
    if($('place')) $('place').textContent=i<0?'Request changed':`${i+1} of ${count} waiting`;
    if($('later')) $('later').textContent=items.some(t=>key(t)!==key(active.ticket)&&!postponed.has(key(t)))?'Save & next':'Save for later';
    $('modal').classList.toggle('stacked',count>1);
    if(i<0&&!active.sending&&active.listed){
      $('stale').hidden=false;
      $('confirmAction').disabled=true;
      $('later').disabled=true;
      $('decisionActions').querySelectorAll('button').forEach(b=>b.disabled=true);
    }
  }
  async function poll(automatic=false){
    const seq=++reading;
    const data=await api('inbox',{});
    if(seq!==reading) return;
    items=data.items;warnings=data.warnings;
    RunInspector.receive(data);
    update();
    if(automatic&&following&&following===run?.id&&!$('modal').open&&!active&&!acting&&!drag&&
       !document.activeElement?.matches('input,select,textarea')){
      const t=items.find(x=>x.id===following&&!postponed.has(key(x)));
      if(t) await open(t);
    }
  }
  function follow(id){
    following=id;
    guard(()=>poll(true))();
  }
  function focus(){
    $('heading').tabIndex=-1;
    $('heading').focus({preventScroll:true});
    $('modal').scrollTop=0;
  }
  function close(){
    opening++;active=null;
    closeModal();
    (lastFocus?.isConnected?lastFocus:$('inbox')).focus({preventScroll:true});
    lastFocus=null;
  }
  function list(){
    opening++;active=null;
    if(!$('modal').open) lastFocus=document.activeElement;
    modal('Decision inbox',`<div class="row wrap"><h3 class="grow">${items.length} waiting</h3>
      ${button('reloadInbox','Refresh')}</div>
      ${warnings.map(x=>`<p class="bad">${esc(x)}</p>`).join('')}
      ${items.length?items.map((t,i)=>`<button id="ticket${i}" class="ticket item">
        <span class="tile human">${icon('human',19)}</span><span class="grow">
          <strong>${esc(t.label)}</strong><small>${esc(t.name)} · ${esc(t.node)} · ${esc(t.id.slice(0,8))}</small>
          <span class="teaser">${esc(t.prompt)}</span></span>
        <small>${expired(t)?'Expired':names[t.mode]}${postponed.has(key(t))?'<br>Later':''}</small>
      </button>`).join(''):'<p>Your inbox is clear. Requests from all local runs appear here.</p>'}`);
    $('modal').classList.add('decisions');
    click('reloadInbox',show);
    items.forEach((t,i)=>click('ticket'+i,()=>open(t)));
    focus();
  }
  async function show(){
    const seq=++opening;
    const anchor=$('content').firstChild;
    await poll();
    if(seq===opening&&anchor===$('content').firstChild) list();
  }
  function downstream(view){
    return `<div class="downstream"><span class="caps">Next</span>
      ${view.downstream.map(n=>`<span>${esc(n.label)} · ${esc(n.kind)}${n.inference?' · uses model allowance':''}</span>`).join('')||
      '<span>Return this result to the run</span>'}</div>
      ${view.possibleCalls.length?`<details class="future" open><summary>May send data to the model · ${view.possibleCalls.length}</summary>
        ${view.possibleCalls.map(n=>`<div>${esc(n.label)} · ${esc(n.node)}</div>`).join('')}</details>`:''}`;
  }
  function evidence(view){
    return `<div class="row wrap viewTabs">${button('showArtifact',view.isForm?'All inputs':'Artifact','active')}
      ${button('showOriginals','Sources · '+view.originals.reduce((n,s)=>n+(s.collection?s.value.units.length:1),0),'')+button('showChecks','Checks · '+view.checks.length,'')+
        (view.previous?button('showChanges','Changes',''):'')+(view.roadmaps.length?button('showRoadmap','Roadmap',''):'')+button('showSource','Exact data','')}</div>
      <div class="reading" tabindex="0" id="reading"></div>
      <details><summary>Candidate · ${esc(view.digest.slice(0,12))}</summary>
      ${showData({sha256:view.digest,graph:view.graphDigest,inputs:view.versions})}</details>
      ${view.bundles.map((b,i)=>`<div class="archive"><strong>${esc(b.node)} · ${b.bytes} bytes</strong>
        <p class="mono">SHA-256 ${esc(b.sha256)}</p>${button('bundle'+i,'Download private review copy')}</div>`).join('')}`;
  }
  function bindEvidence(view,ticket){
    const tabs=['showArtifact','showOriginals','showChecks','showSource'];
    if(view.previous) tabs.push('showChanges');
    if(view.roadmaps.length) tabs.push('showRoadmap');
    const panes=new Map(),positions={};
    let last;
    function changeTab(selected){
      if(last) positions[last]=$('reading').scrollTop;
      last=selected;
      for(const name of tabs){
        $(name).classList.toggle('active',selected===name);
        $(name).setAttribute('aria-pressed',String(name===selected));
      }
      if(!panes.has(selected)){
        const pane=document.createElement('div');
        if(selected==='showRoadmap') Roadmap.mount(pane,view.roadmaps,{run:ticket.id,graph:view.graphDigest,
          gate:ticket.node,occurrence:view.occurrence,candidate:view.digest},$('note'));
        else pane.innerHTML=selected==='showArtifact'?documentView(view.isForm?view.candidate.inputs:view.candidate):
          selected==='showChecks'?Evidence.support(view.support)+assessments(view.checks):
          selected==='showOriginals'?Evidence.originals(view.originals):
          selected==='showChanges'?Evidence.changes(view):showData(view.candidate);
        panes.set(selected,pane);
      }
      $('reading').replaceChildren(panes.get(selected));
      $('reading').scrollTop=positions[selected]||0;
    }
    for(const name of tabs) click(name,()=>changeTab(name));
    changeTab('showArtifact');
    view.bundles.forEach((b,i)=>click('bundle'+i,async()=>{
      if(!confirm('Save an unapproved local copy for private review? It may contain confidential material.')) return;
      const control=$('bundle'+i);
      const data=await api('bundle',{...ref(ticket),bundle:b.node,confirmPrivate:true});
      if(data.sha256!==b.sha256) throw Error('Review copy changed.');
      await saveZip(data,'review-'+b.sha256.slice(0,12));
      if(control.isConnected) control.textContent='Verified · download again';
    }));
  }
  async function open(ticket,command=''){
    const seq=++opening;
    const anchor=$('content').firstChild;
    let view;
    try{view=await api('decision',ref(ticket));}
    catch(error){
      if(seq===opening&&anchor===$('content').firstChild){
        await poll();
        if(seq===opening&&anchor===$('content').firstChild) list();
        throw error;
      }
      return;
    }
    if(seq!==opening||anchor!==$('content').firstChild) return;
    const t={...ticket,expiresAt:view.expiresAt};
    if(!$('modal').open) lastFocus=document.activeElement;
    const session={ticket:t,view,sending:false,dirty:false,generation:0};
    active=session;
    const source=evidence(view);
    const display=view.isForm?
      Forms.render(view.candidate,view.draft.values)+`<details class="originals"><summary>Original inputs · ${view.checks.length} checks · exact data</summary>${source}</details>`:source;
    modal(view.label,`<div class="row wrap queueBar">${button('allTickets','All pending','quiet')}
      <span class="grow cut">${esc(view.runName)} · ${esc(t.node)} · ${esc(t.id.slice(0,8))}</span>
      <strong id="place"></strong></div>
      <p id="stale" role="alert" hidden>This request has changed. Your entries are still visible. Open the inbox to review the current version.</p>
      <div class="requestTitle"><span class="caps">${view.isForm?'Your response':'Approval scope'}</span>
      <div>${esc(view.prompt)}</div>
      ${view.expiresAt?`<small>Expires ${esc(new Date(view.expiresAt*1000).toLocaleString())}</small>`:''}</div>
      <div id="responseBody">${view.draftVersion?'<p class="savedDraft">Restored your private draft</p>':''}
        ${view.previous?'<p class="revisionNotice">Revised candidate · See Changes for the prior version.</p>':''}
        ${display}${downstream(view)}</div>
      <div id="confirmation" hidden><h3 id="reviewTitle"></h3><div id="reviewDetails"></div></div>
      <details id="notes" ${view.draft.note?'open':''}><summary>Note or revision instructions</summary>
        ${field('note','Private note · sent to the author only for a revision',view.draft.note||'',2)}</details>
      <div class="footer">
        <div class="row wrap" id="decisionActions">${button('decline','Reject','danger')}
        ${view.canRevise?button('revise','Request changes',''):''}
        <span class="grow"></span>${button('later','Save for later')}
        ${button('reviewAnswers',view.isForm?'Review answers':'Review approval','primary')}
        ${button('renew','Renew window','primary')}</div>
        <div id="finalActions" class="row wrap" hidden>${button('editAnswers','Back')}<span class="grow"></span>
        ${button('confirmAction','Confirm','primary')}</div>
      </div>`);
    $('modal').classList.add('decisions');
    if(view.isForm) Forms.bindAnswers(view.candidate,view.draft.values);
    bindEvidence(view,t);
    $('note').maxLength=4000;
    $('content').oninput=()=>{if(active===session) session.dirty=true;};
    click('later',()=>leave('next'));
    click('allTickets',()=>leave('list'));
    click('reviewAnswers',()=>review(session,view.isForm?'respond':'approve'));
    click('decline',()=>review(session,'reject'));
    if(view.canRevise) click('revise',()=>review(session,'revise'));
    click('renew',()=>review(session,'refresh'));
    click('editAnswers',()=>{
      if(session.sending) return;
      session.generation++;
      session.command=null;
      toggle(false);
    });
    click('confirmAction',()=>submit(session));
    toggle(false);
    update();
    session.listed=true;
    if(command&&command!=='respond') await review(session,command);
    await poll();
  }
  function toggle(confirming){
    $('responseBody').hidden=$('decisionActions').hidden=confirming;
    $('confirmation').hidden=$('finalActions').hidden=!confirming;
    expiryControls();
    focus();
  }
  function draft(view){
    return {values:view.isForm?Forms.raw(view.candidate):{},note:$('note').value};
  }
  async function save(session){
    const {ticket,view}=session;
    if(!session.dirty) return;
    const saved=draft(view);
    const {draftVersion}=await api('defer',{...ref(ticket),candidate:view.digest,draftVersion:view.draftVersion,draft:saved});
    view.draftVersion=draftVersion;
    if(session===active&&!same(saved,draft(view))) throw Error('Your answers changed while saving. Save again.');
    session.dirty=false;
  }
  function busy(session,value){
    session.sending=value;
    if(!value&&session!==active) return;
    $('responseBody').inert=value;
    $('note').disabled=value;
    $('modal').setAttribute('aria-busy',String(value));
    $('decisionActions').inert=value;
  }
  async function leave(where){
    const session=active;
    if(!session){close();return;}
    if(session.sending) return;
    session.generation++;
    busy(session,true);
    try{
      if(where==='next') await save(session);
      else if(session.dirty&&$('stale').hidden){
        if(confirm('Save your work as a private draft before leaving?')) await save(session);
        else if(!confirm('Discard unsaved changes to this request?')) return;
      }else if(session.dirty&&!confirm('This request changed. Discard unsaved changes?')) return;
      if(session!==active) return;
      if(where!=='list') postponed.add(key(session.ticket));
      await advance(where,session);
    }finally{busy(session,false);}
  }
  async function advance(where,session){
    if(where==='close'){close();return;}
    await poll();
    if(session!==active) return;
    if(where==='list'){list();return;}
    const next=items.find(t=>key(t)!==key(session.ticket)&&!postponed.has(key(t)));
    if(next) await open(next);
    else close();
  }
  async function review(session,command){
    if(active!==session||session.sending) return;
    const {ticket,view}=session;
    const generation=++session.generation;
    if(expired(ticket)&&['approve','respond','reject','revise'].includes(command)){
      toggle(false);
      throw Error('This decision expired. Renew the window to continue.');
    }
    let details='';
    const actions={
      approve:['Approve this exact artifact?','Confirm approve'],
      reject:['End this run?','Confirm reject'],
      revise:['Return for changes?','Send revision'],
      respond:['Check your answers','Submit answers'],
      refresh:['Renew the decision window?','Renew window']
    };
    if(command==='respond'){
      const raw=draft(view).values;
      const current=()=>active===session&&generation===session.generation&&!session.sending;
      let response;
      try{
        response=await api('preview-answers',{...ref(ticket),candidate:view.digest,raw});
      }catch(error){
        if(current()) throw error;
        return;
      }
      if(!current()||!same(raw,draft(view).values)) return;
      session.response={raw,answerDigest:response.digest};
      details=`<p>This sends the values below. It grants no approval or new permissions.</p>
        ${showData(response.answers)}${downstream(view)}`;
    }else if(command==='approve'){
      if(view.isForm) throw Error('This request requires a response.');
      details=`<p>Approval forwards the original artifact unchanged.</p>
        <div class="reading" tabindex="0">${documentView(view.candidate)}</div>${downstream(view)}`;
    }else if(command==='revise'){
      if(!view.canRevise) throw Error('No revisions remain for this request.');
      details=`<p>Send instructions to <strong>${esc(view.target)}</strong>. This retires dependent results and can use additional model turns.</p>`;
    }else if(command==='refresh') details='<p>Keep this artifact and draft. The previous window can no longer submit a decision.</p>';
    else details='<p>Rejecting ends the entire run, including its other pending requests. It does not undo completed effects.</p>';
    session.command=command;
    $('reviewTitle').textContent=actions[command][0];
    $('reviewDetails').innerHTML=details+`<p class="mono">Candidate · ${esc(view.digest)}</p>`;
    $('confirmAction').textContent=actions[command][1];
    $('confirmAction').className=command==='reject'?'raised danger':'primary';
    toggle(true);
    if(command==='revise'){$('notes').open=true;$('note').focus();}
  }
  async function submit(session){
    if(active!==session||session.sending||!session.command||!$('stale').hidden) return;
    const {ticket,view,command}=session;
    if(expired(ticket)&&['approve','respond','reject','revise'].includes(command)){
      session.command=null;
      toggle(false);
      throw Error('This decision expired. Renew the window and review it again.');
    }
    const note=$('note').value;
    if(command==='revise'&&!note.trim()) throw Error('Describe the change you need.');
    session.generation++;
    busy(session,true);
    $('confirmAction').disabled=true;
    $('editAnswers').disabled=true;
    let confirmed=false;
    try{
      if(command==='refresh') await save(session);
      await api('action',{...ref(ticket),command,draftVersion:view.draftVersion,
        note:command==='refresh'?'':note,...(command==='respond'?{...session.response,candidate:view.digest}:{})});
      confirmed=true;
      session.dirty=false;
      if(ticket.id===run?.id){
        if(ticket.node===runNode&&['approve','respond','revise'].includes(command)) RunInspector.start();
        await refreshRun();
      }
      await advance('next',session);
      if(!active&&!$('modal').open) notify(({respond:'Answers sent',approve:'Approval recorded',reject:'Run rejected',
        revise:'Revision requested',refresh:'Decision window renewed'})[command]);
    }catch(err){
      if(session!==active) throw err;
      if(confirmed){
        close();
        throw Error('Decision saved. Refresh the inbox to see what happens next.');
      }
      try{await poll();}catch(_){}
      if(active===session&&!$('stale').hidden) throw Error('The request changed. Check its run before proceeding.');
      throw Error('Submission not confirmed. Check the run before retrying. '+err.message);
    }finally{
      busy(session,false);
      if(session===active){
        $('confirmAction').disabled=!$('stale').hidden;
        $('editAnswers').disabled=false;
      }
    }
  }
  function dismiss(){
    if($('modal').classList.contains('decisions')) return leave('close');
    if(!$('modal').classList.contains('designer')||Forms.canClose()) closeModal();
  }
  function init(){
    $('modal').oncancel=guard(event=>{event.preventDefault();return dismiss();});
    const tick=async()=>{
      try{if(!document.hidden) await poll(true);}
      catch(_){$('inboxCount').textContent='?';}
      finally{setTimeout(tick,2600);}
    };
    tick();
  }
  return {init,show,open,follow,dismiss,evidence,bindEvidence,dirty:()=>!!active?.dirty};
})();
