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
  const repeats=(a,b)=>a.trim()===b.trim();
  function laterText(){
    const another=items.some(t=>key(t)!==key(active.ticket)&&!postponed.has(key(t)));
    if(active.dirty) return another?'Save & next':'Save for later';
    return another?'Skip to next':'Decide later';
  }
  function expiryControls(){
    const closed=!!expired(active.ticket);
    for(const name of ['reviewAnswers','decline','revise']) if($(name)) $(name).hidden=closed;
    $('renew').hidden=!closed;
  }
  function updateStack(){
    const picker=$('otherRequest');
    const others=items.filter(t=>key(t)!==key(active.ticket));
    const choosing=document.activeElement===picker||document.activeElement===$('switchRequest');
    $('requestStack').hidden=!others.length||!!active.command;
    if(active.others&&same(others.map(key),active.others.map(key))) return;
    const selected=active.others?.[picker.selectedIndex];
    active.others=others;
    picker.replaceChildren(...others.map(t=>new Option(
      t.label+' · '+t.name+' · '+t.node+' · '+t.id.slice(0,8))));
    const index=selected?others.findIndex(t=>key(t)===key(selected)):-1;
    if(selected) active.lostChoice=index<0;
    picker.selectedIndex=active.lostChoice?-1:Math.max(0,index);
    if(selected&&index<0){
      $('queueStatus').textContent='The selected request is no longer waiting.';
      if(choosing) (others.length?picker:$('allTickets')).focus();
    }
    $('switchRequest').disabled=picker.selectedIndex<0;
  }
  function update(){
    const count=items.length;
    if($('inboxCount').textContent!==String(count)){
      $('inboxCount').textContent=String(count);
      $('inbox').classList.toggle('pending',!!count);
      $('inbox').setAttribute('aria-label','Decision inbox · '+count+' waiting');
    }
    if(!active) return;
    expiryControls();
    if(!active.sending&&expired(active.ticket)&&['approve','respond','reject','revise'].includes(active.command)){
      active.command=null;
      toggle(false);
      notify('This decision expired. Renew the window and review it again.');
    }
    updateStack();
    const i=items.findIndex(t=>key(t)===key(active.ticket));
    if($('place')) $('place').textContent=i<0?'Request changed':`${i+1} of ${count} waiting`;
    if($('later')) $('later').textContent=laterText();
    $('modal').classList.toggle('stacked',count>1);
    if(i<0&&active.listed&&(!active.sending||active.rechecking)){
      $('stale').hidden=false;
      $('confirmAction').disabled=true;
      $('later').disabled=true;
      $('saveDraft').disabled=true;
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
  function close(dismissed=false){
    if(dismissed) following='';
    opening++;active=null;
    closeModal();
    if(lastFocus?.isConnected) lastFocus.focus({preventScroll:true});
    if(!lastFocus||document.activeElement!==lastFocus||lastFocus===document.body) $('inbox').focus({preventScroll:true});
    lastFocus=null;
  }
  function list(){
    const previous=active&&items.findIndex(t=>key(t)===key(active.ticket));
    opening++;active=null;
    if(!$('modal').open) lastFocus=document.activeElement;
    modal('Decision inbox',`<div class="row wrap"><h3 class="grow">${items.length} waiting</h3>
      ${button('reloadInbox','Refresh')}</div>
      ${warnings.map(x=>`<p class="bad">${esc(x)}</p>`).join('')}
      ${items.length?items.map((t,i)=>`<button id="ticket${i}" class="ticket item">
        <span class="tile human">${icon('human',19)}</span><span class="grow">
          <strong>${esc(t.label)}</strong><small>${esc(t.name)} · ${esc(t.node)} · ${esc(t.id.slice(0,8))}</small>
          ${repeats(t.label,t.prompt)?'':`<span class="teaser">${esc(t.prompt)}</span>`}</span>
        <small>${expired(t)?'Expired':names[t.mode]}${postponed.has(key(t))?'<br>Later':''}</small>
      </button>`).join(''):warnings.length?'<p>No requests found in the runs Studio could read.</p>':'<p>Your inbox is clear. Requests from all local runs appear here.</p>'}`);
    $('modal').classList.add('decisions');
    click('reloadInbox',show);
    items.forEach((t,i)=>click('ticket'+i,()=>open(t)));
    if(previous!=null&&previous>=0) $('ticket'+previous).focus();
    else focus();
  }
  async function show(){
    if(active) return leave('list');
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
  function revisionNotice(view){
    const prior=view.previous;
    if(!prior) return '';
    const outcome=prior.oldStatus==='completed'?
      (view.isForm?'The previous answers no longer apply.':'The previous approval no longer applies.'):
      prior.oldStatus==='waiting'?'The previous request was still waiting for a decision.':'This step needs a new decision.';
    const subject=view.isForm?'The form and its inputs':'The artifact';
    return `<div class="row wrap revisionNotice"><span class="grow">${outcome}
      ${subject} ${prior.digest===view.digest?'remained unchanged':'changed'}.</span>
      ${button('comparePrevious','Compare versions','quiet')}</div>`;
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
    if($('whyDecision')) click('whyDecision',()=>{
      if(view.isForm) $('decisionDetails').open=true;
      changeTab('showChecks');
      const first=$('reading').querySelector('.assessments details');
      if(first) first.open=true;
      $('reading').focus();
    });
    if(view.previous&&$('comparePrevious')) click('comparePrevious',()=>{
      if(view.isForm) $('showChanges').closest('details').open=true;
      changeTab('showChanges');
      $('reading').focus();
    });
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
  function suggestions(view){
    const warning='<p role="status">Studio could not read the suggestions. You can still decide.</p>';
    if(view.handoffWarning) return warning;
    const items=view.handoffs;
    if(items==null) return '';
    const labels={approve:'Approve the artifact',reject:'Reject the run',respond:'Answer the form',revise:'Request a revision'};
    if(!Array.isArray(items)||items.some(item=>!item||typeof item.command!=='string'||!Object.hasOwn(labels,item.command)||
      typeof item.note!=='string'||typeof item.receipt!=='string'||!/^[a-f0-9]{64}$/.test(item.receipt))) return warning;
    if(!items.length) return '';
    return `<details class="originals decisionSuggestions"><summary>Recent agent suggestions · ${items.length}</summary>
      <p>These notes are unverified. They cannot change your answers or grant permission.</p>
      ${items.map(item=>`<article><strong>Suggestion · ${esc(labels[item.command])}</strong>
        <pre dir="auto" tabindex="0">${esc(item.note)}</pre>
        <details><summary>Receipt</summary><code>${esc(item.receipt)}</code></details></article>`).join('')}</details>`;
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
    const repeatedQuestion=view.isForm&&questions(view.candidate).some(({field})=>repeats(field.label,view.prompt));
    const prompt=repeats(view.label,view.prompt)||repeatedQuestion?'':view.prompt;
    const display=view.isForm?
      Forms.render(view.candidate,view.draft.values,{title:view.label,prompt})+
        `<details class="originals" id="decisionDetails"><summary>Details · Inputs, sources and exact data</summary>${source}</details>`:source;
    modal(view.label,`<div class="row wrap queueBar">${button('allTickets','All pending','quiet')}
      <span class="grow cut">${esc(view.runName)} · ${esc(t.node)} · ${esc(t.id.slice(0,8))}</span>
      <strong id="place"></strong></div>
      <div class="row" id="requestStack" hidden>
        <label for="otherRequest">Also waiting</label>
        <select id="otherRequest" class="grow"></select>
        ${button('switchRequest','Switch')}
      </div>
      <small id="queueStatus" role="status"></small>
      <p id="stale" role="alert" hidden>This request has changed. Your entries are still visible. Open the inbox to review the current version.</p>
      ${prompt||view.expiresAt?`<div class="requestTitle">
        ${prompt?`<div>${esc(prompt)}</div>`:''}
        ${view.expiresAt?`<small>Decision deadline · ${esc(new Date(view.expiresAt*1000).toLocaleString())}</small>`:''}</div>`:''}
      <div id="responseBody">
        ${view.isForm?'<p class="bad" id="answerError" role="alert" hidden></p>':''}
        ${view.checks.length?`<div class="row wrap decisionWhy">
          <span class="grow">Review the model’s findings before you decide.</span>
          ${button('whyDecision','See evidence · '+view.checks.length+(view.checks.length===1?' check':' checks'),'quiet')}</div>`:''}
        ${revisionNotice(view)}
        ${display}${downstream(view)}${suggestions(view)}</div>
      <div id="confirmation" hidden><h3 id="reviewTitle" tabindex="-1"></h3><div id="reviewDetails"></div></div>
      <details id="notes" ${view.draft.note?'open':''}><summary>${view.canRevise?'Note or revision instructions':'Add a note'}</summary>
        ${field('note','Studio saves submitted notes in the run log. If the run completes, its private evidence ZIP includes them.'+
          (view.canRevise?' If you request changes, the author and reviewers can also receive this note.':''),view.draft.note||'',2)}</details>
      <div class="footer" id="decisionFooter">
        <div class="row draftTools">
          <span class="grow" id="draftState" role="status" tabindex="-1">${view.draftVersion?'Private draft restored':''}</span>
          <button id="saveDraft" class="quiet" aria-keyshortcuts="Meta+S Control+S" title="Save a private draft (⌘S or Ctrl+S)" hidden>Save draft</button>
        </div>
        <div class="row wrap" id="decisionActions">${button('decline','Reject run…','danger')}
        ${view.canRevise?button('revise','Request revision…',''):''}
        <span class="grow"></span>${button('later','Decide later')}
        ${button('reviewAnswers',view.isForm?'Review answers':'Review approval','primary')}
        ${button('renew','Renew window','primary')}</div>
        <div id="finalActions" class="row wrap" hidden>${button('editAnswers','Back')}<span class="grow"></span>
        ${button('confirmAction','Confirm','primary')}</div>
      </div>`);
    $('modal').classList.add('decisions');
    if(view.isForm) Forms.bindAnswers(view.candidate,view.draft.values);
    bindEvidence(view,t);
    $('note').maxLength=4000;
    $('content').oninput=e=>{
      if(active!==session||!(e.target.id==='note'||e.target.closest('.decisionForm'))) return;
      if(e.target.id!=='note'){
        // Even an edit followed by Undo invalidates an in-flight preview.
        session.generation++;
        const issue=session.answerIssue;
        if(issue&&e.target.closest('fieldset')===$('field'+issue.index)&&corrected(issue))
          clearAnswerError(session);
      }
      if(session.dirty) return;
      session.dirty=true;
      $('draftState').textContent='Unsaved edits';
      $('later').textContent=laterText();
      $('saveDraft').hidden=false;
      const field=document.activeElement;
      if(field.matches('textarea,input')&&field.getBoundingClientRect().bottom>
         $('decisionFooter').getBoundingClientRect().top){
        field.scrollIntoView({block:'nearest'});
      }
    };
    click('saveDraft',()=>saveHere(session));
    $('otherRequest').onchange=()=>{
      session.lostChoice=false;
      $('queueStatus').textContent='';
      $('switchRequest').disabled=$('otherRequest').selectedIndex<0;
    };
    click('switchRequest',()=>{
      const target=session.others[$('otherRequest').selectedIndex];
      if(active===session&&target) return leave('switch',target);
    });
    click('later',()=>leave('next'));
    click('allTickets',()=>leave('list'));
    click('reviewAnswers',()=>review(session,view.isForm?'respond':'approve'));
    click('decline',()=>review(session,'reject'));
    if(view.canRevise) click('revise',()=>review(session,'revise'));
    click('renew',()=>review(session,'refresh'));
    click('editAnswers',()=>edit(session));
    click('confirmAction',()=>submit(session));
    toggle(false);
    update();
    session.listed=true;
    if(command&&command!=='respond') await review(session,command);
    await poll();
  }
  function toggle(confirming,target){
    $('responseBody').hidden=$('decisionActions').hidden=confirming;
    $('confirmation').hidden=$('finalActions').hidden=!confirming;
    expiryControls();
    updateStack();
    if(target&&!target.hidden&&!target.disabled) target.focus();
    else focus();
  }
  function draft(view){
    return {values:view.isForm?Forms.raw(view.candidate):{},note:$('note').value};
  }
  function matchesDraft(stored,saved){
    // The server sorts field names. Keep selection order within each field.
    const values=stored?.values;
    if(stored?.note!==saved.note||!values||typeof values!=='object'||Array.isArray(values)) return false;
    const ids=Object.keys(saved.values);
    return ids.length===Object.keys(values).length&&
      ids.every(id=>Object.hasOwn(values,id)&&same(values[id],saved.values[id]));
  }
  async function save(session){
    const {ticket,view}=session;
    if(!session.dirty) return;
    const saved=draft(view);
    const validVersion=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
    $('draftState').textContent='Saving private draft…';
    let receipt;
    // Saving a draft cannot retire a ticket. Keep checking for concurrent revisions.
    session.rechecking=true;
    try{
      receipt=await api('defer',{...ref(ticket),candidate:view.digest,draftVersion:view.draftVersion,draft:saved});
      if(!validVersion(receipt?.draftVersion)) throw Error('Draft save was not confirmed.');
    }catch(error){
      // A reply can be lost after the write. Read once. Never replay the write.
      if(session!==active) throw error;
      const current=await api('decision',ref(ticket)).catch(()=>null);
      if(session!==active) throw error;
      if(current?.digest!==view.digest||!validVersion(current?.draftVersion)||!matchesDraft(current.draft,saved)){
        $('draftState').textContent='Draft save not confirmed';
        throw error;
      }
      receipt=current;
    }finally{session.rechecking=false;}
    view.draftVersion=receipt.draftVersion;
    if(session===active&&!same(saved,draft(view))){
      $('draftState').textContent='Unsaved edits';
      throw Error('Your answers changed while saving. Save again.');
    }
    session.dirty=false;
    if(session===active){
      $('draftState').textContent='Private draft saved';
      $('later').textContent=laterText();
      $('saveDraft').hidden=true;
    }
  }
  async function saveHere(session){
    if(session!==active||session.sending||!session.dirty||!$('stale').hidden) return;
    const anchor=document.activeElement;
    session.generation++;
    $('error').hidden=true;
    busy(session,true,true);
    try{await save(session);}
    finally{
      busy(session,false);
      if(session===active&&anchor===$('saveDraft')&&document.activeElement===document.body)
        (anchor.hidden?$('draftState'):anchor).focus({preventScroll:true});
    }
  }
  function busy(session,value,keepEditing=false){
    session.sending=value;
    if(!value&&session!==active) return;
    $('responseBody').inert=value&&!keepEditing;
    $('note').disabled=value&&!keepEditing;
    $('modal').setAttribute('aria-busy',String(value));
    $('decisionActions').inert=value;
    $('requestStack').inert=value;
    $('saveDraft').disabled=value||!$('stale').hidden;
  }
  // Only the next read is cancelable. Draft saves and submissions stay protected.
  async function loadTicket(session,target){
    session.loading=target;
    try{await open(target);}
    finally{session.loading=null;}
  }
  async function leave(where,target){
    const session=active;
    if(!session){close(true);return;}
    if(where==='close'&&session.loading){
      postponed.add(key(session.ticket));
      close(true);
      return;
    }
    if(session.sending) return;
    const anchor=document.activeElement;
    session.generation++;
    busy(session,true);
    try{
      if(where==='next') await save(session);
      else if(session.dirty&&$('stale').hidden){
        if(confirm('Save your work as a private draft before leaving?')) await save(session);
        else if(!confirm('Discard unsaved changes to this request?')) return;
      }else if(session.dirty&&!confirm('This request changed. Discard unsaved changes?')) return;
      if(session!==active) return;
      if(where==='switch') return await loadTicket(session,target);
      if(where!=='list') postponed.add(key(session.ticket));
      await advance(where,session);
    }finally{
      busy(session,false);
      if(session===active&&document.activeElement===document.body){
        (anchor?.isConnected&&!anchor.disabled?anchor:$('allTickets')).focus({preventScroll:true});
      }
    }
  }
  async function advance(where,session){
    if(where==='close'){close(true);return;}
    await poll();
    if(session!==active) return;
    if(where==='list'){list();return;}
    const next=items.find(t=>key(t)!==key(session.ticket)&&!postponed.has(key(t)));
    if(next) await loadTicket(session,next);
    else close();
  }
  function clearAnswerError(session){
    if(session.answerIssue){
      const group=$('field'+session.answerIssue.index);
      group.removeAttribute('aria-invalid');
      group.removeAttribute('aria-errormessage');
      session.answerIssue=null;
    }
    $('answerError').hidden=true;
    $('answerError').textContent='';
  }
  // This only retires a field hint. The server must still preview every response.
  function corrected({field,index}){
    if(['choice','multiple','toggle'].includes(field.kind))
      return !field.required||!!$('field'+index).querySelector('input:checked');
    const text=$('answer'+index).value;
    if(!text) return !field.required;
    if(field.kind==='text'||field.kind==='paragraph') return !!text.trim();
    try{
      const value=JSON.parse(text);
      if(value===null) return !field.required;
      if(field.kind==='number') return typeof value==='number'&&Math.abs(value)<=Number.MAX_SAFE_INTEGER;
      return field.kind==='array'?Array.isArray(value):typeof value==='object'&&!Array.isArray(value);
    }catch{return false;}
  }
  function focusAnswer(index){
    const field=$('field'+index);
    let input=field.querySelector('input:checked')||field.querySelector('input,textarea');
    if(!input||input.hidden) input=field.querySelector('[aria-invalid="true"]:not([hidden])')||field.querySelector('[data-ve-action]');
    if(!input){field.tabIndex=-1;input=field;}
    input.focus({preventScroll:true});
    input.scrollIntoView({block:'center'});
  }
  function edit(session,index){
    if(session!==active||session.sending) return;
    session.generation++;
    const trigger=$(({reject:'decline',revise:'revise',refresh:'renew'})[session.command]||'reviewAnswers');
    session.command=null;
    session.response=null;
    toggle(false,index===undefined&&$('stale').hidden?trigger:null);
    if(index!==undefined) focusAnswer(index);
  }
  function questions(candidate){
    const fields=candidate.form.fields.length?candidate.form.fields:candidate.design.fields;
    const rows=fields.map((field,index)=>({field,index}));
    return candidate.design?candidate.design.blocks.filter(b=>b.kind==='field')
      .map(b=>rows.find(row=>row.field.id===b.field)):rows;
  }
  function answerValue(field,value){
    if(value===null) return '<small>No answer</small>';
    if(field.kind==='toggle') return value?'Yes':'No';
    if(field.kind==='choice'||field.kind==='multiple'){
      return '<div class="answerLabels">'+[value].flat().map(v=>{
        const option=field.options.find(o=>o.value===v);
        return `<bdi class="questionText">${esc(option.label)}</bdi>`;
      }).join(', ')+'</div>';
    }
    if(typeof value==='object') return showData(value);
    return `<span class="detail">${esc(String(value))}</span>`;
  }
  function answerPreview(rows,answers){
    return rows.map(({field,index})=>`<section class="question">
      <div class="row wrap"><strong class="questionText grow">${esc(field.label)}</strong>
        <button id="editAnswer${index}" class="quiet" aria-label="Edit answer for ${esc(field.label)}">Edit</button></div>
      ${answerValue(field,answers[field.id])}</section>`).join('')+
      `<details><summary>Exact answers</summary>${showData(answers)}</details>`;
  }
  async function review(session,command){
    if(active!==session||session.sending) return;
    const {ticket,view}=session;
    const generation=++session.generation;
    if(expired(ticket)&&['approve','respond','reject','revise'].includes(command)){
      toggle(false);
      throw Error('This decision expired. Renew the window to continue.');
    }
    let details='',rows=[];
    const actions={
      approve:['Approve this exact artifact?','Approve artifact'],
      reject:['End this run?','Reject run'],
      revise:['Request a revision?','Send request'],
      respond:['Check your answers','Submit answers'],
      refresh:['Renew the decision window?','Renew window']
    };
    if(command==='respond'){
      rows=questions(view.candidate);
      const raw=draft(view).values;
      const current=()=>active===session&&generation===session.generation&&!session.sending&&$('stale').hidden;
      let response;
      try{
        response=await api('preview-answers',{...ref(ticket),candidate:view.digest,raw});
      }catch(error){
        if(!current()||!same(raw,draft(view).values)) return;
        const invalid=rows.filter(({field})=>
          error.message==='Decision · Invalid JSON or number in '+field.label||
          error.message==='Decision · Check the response for '+field.label+'.');
        if(expired(ticket)) throw Error('This decision expired. Renew the window and review it again.');
        clearAnswerError(session);
        const alert=$('answerError');
        if(invalid.length===1){
          session.answerIssue=invalid[0];
          const group=$('field'+invalid[0].index);
          group.append(alert);
          group.setAttribute('aria-invalid','true');
          group.setAttribute('aria-errormessage',alert.id);
        }else $('responseBody').prepend(alert);
        alert.textContent=error.message;
        alert.hidden=false;
        if(session.answerIssue) focusAnswer(session.answerIssue.index);
        else alert.scrollIntoView({block:'nearest'});
        return;
      }
      if(!current()||!same(raw,draft(view).values)) return;
      if(expired(ticket)) throw Error('This decision expired. Renew the window and review it again.');
      session.response={raw,answerDigest:response.digest};
      details=`<p>This sends the values below. It grants no approval or new permissions.</p>
        ${answerPreview(rows,response.answers)}${downstream(view)}`;
    }else if(command==='approve'){
      if(view.isForm) throw Error('This request requires a response.');
      details=`<p>Approval forwards the original artifact unchanged.</p>
        <div class="reading" tabindex="0">${documentView(view.candidate)}</div>${downstream(view)}`;
    }else if(command==='revise'){
      if(!view.canRevise) throw Error('No revisions remain for this request.');
      details=`<p>Send instructions to <strong>${esc(view.target)}</strong>. This closes pending requests that depend on that step. Their drafts do not carry over. A revision replaces dependent results and can use additional model turns.</p>`;
    }else if(command==='refresh') details='<p>Renewing keeps this item and your draft. Review the item again before you submit a decision.</p>';
    else details='<p>Rejecting ends the entire run, including its other pending requests. It does not undo completed effects. You can read your note in Log under Whole run. Rejected runs have no evidence ZIP.</p>';
    if(view.isForm) clearAnswerError(session);
    session.command=command;
    $('reviewTitle').textContent=actions[command][0];
    $('editAnswers').textContent=command==='respond'?'Edit answers':'Back';
    $('reviewDetails').innerHTML=details+`<details><summary>Candidate details</summary>
      <p class="mono">SHA-256 ${esc(view.digest)}</p></details>`;
    for(const {index} of rows) click('editAnswer'+index,()=>edit(session,index));
    $('confirmAction').textContent=actions[command][1];
    $('confirmAction').className=command==='reject'?'raised danger':'primary';
    if(command==='revise') $('notes').open=true;
    toggle(true,$(command==='revise'?'note':'reviewTitle'));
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
    if(command==='revise'&&!note.trim()){
      $('notes').open=true;
      $('note').focus();
      throw Error('Describe the change you need.');
    }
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
      // A newer background poll can finish first. Accept stale evidence from either poll.
      session.rechecking=true;
      try{await poll();}catch(_){}
      finally{session.rechecking=false;}
      if(active===session&&!$('stale').hidden) throw Error('The request changed. Check its run before proceeding.');
      throw Error('Submission not confirmed. Check the run before retrying. '+err.message);
    }finally{
      busy(session,false);
      if(session===active){
        $('confirmAction').disabled=!$('stale').hidden;
        $('editAnswers').disabled=false;
        if(document.activeElement===document.body)
          $($('stale').hidden?'editAnswers':'allTickets').focus();
      }
    }
  }
  function dismiss(){
    if($('modal').classList.contains('decisions')) return leave('close');
    if(!$('modal').classList.contains('designer')||Forms.canClose()) closeModal();
  }
  function init(){
    $('modal').addEventListener('keydown',guard(event=>{
      if(!active||event.isComposing||event.shiftKey||event.altKey||
         !(event.metaKey||event.ctrlKey)||event.key.toLowerCase()!=='s') return;
      event.preventDefault();
      return saveHere(active);
    }));
    $('modal').oncancel=guard(event=>{event.preventDefault();return dismiss();});
    const tick=async()=>{
      try{if(!document.hidden) await poll(true);}
      catch(_){
        if($('inboxCount').textContent!=='?') $('inboxCount').textContent='?';
        $('inbox').setAttribute('aria-label','Decision inbox · count unavailable');
      }
      finally{setTimeout(tick,2600);}
    };
    tick();
  }
  return {init,show,open,follow,dismiss,evidence,bindEvidence,dirty:()=>!!active?.dirty};
})();
