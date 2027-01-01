'use strict';
// An active decision is a single dialog. Only its explicit confirmation can
// send a response. The queue and the decision history live on the server.
const Inbox = (() => {
  const postponed=new Set();
  const key=t=>t.id+'/'+t.node+'/'+t.token;
  const ref=t=>({id:t.id,node:t.node,token:t.token});
  const expired=t=>t.expiresAt&&Date.now()>=1000*t.expiresAt;
  const names={dynamic:'Review generated plan',api:'Review API call',program:'Review Script',manual:'Form',adaptive:'Agent questions',guided:'Agent layout',approval:'Approval'};
  let items=[],warnings=[],reading=0,following='',active=null,opening=0,lastFocus=null;
  let failures=[],history=[],listed=null,queued=[],finished=[],observed=null;
  const calls=()=>globalThis.LongCalls?.rows()||[];
  const callCount=()=>globalThis.LongCalls?.count()||0;
  let summaries=new Map();
  const version=x=>x.version?' · v'+esc(x.version):'';
  const unread=()=>finished.filter(x=>x.unread);
  const alerts=()=>queued.filter(x=>x.state==='attention');
  const waiting=()=>queued.length-alerts().length;
  const inQueue=id=>queued.some(x=>x.id===id&&x.state!=='attention');
  function background(label,id){
    unfollow();
    guard(()=>poll())();
    notify(label+' · '+id.slice(0,8)+'. You can keep editing. Check Inbox for updates.');
  }
  function unfollow(){
    following='';
    if(!active) opening++;
  }
  function attention(data){
    const byId=summaries=new Map((data.runs||[]).map(x=>[x.id,x]));
    queued=data.queue||[];
    finished=(data.finished||[]).filter(x=>byId.has(x.id)).map(x=>({...byId.get(x.id),...x}));
    const notices=new Map();
    for(const x of unread()) notices.set(x.ticket,x.name+(x.status==='completed'?' finished.':' halted.'));
    for(const x of alerts()) notices.set(x.ticket,x.label+' needs review.');
    for(const x of data.failures||[]){
      if(x.reason==='limited') notices.set(x.id+'/'+x.seq,(byId.get(x.id)?.name||'A run')+' reached its attempt limit.');
    }
    for(const x of data.items||[]) if(!inQueue(x.id)) notices.set(key(x),x.name+' needs your decision.');
    if(observed&&typeof notify==='function'&&!$('modal').open&&!document.hidden){
      const fresh=[...notices].filter(([k])=>!observed.has(k));
      if(fresh.length) notify((fresh.length===1?fresh[0][1]:fresh.length+' run updates.')+' Open Inbox.');
    }
    observed=notices;
  }
  function groupFailures(data){
    // The same graph can have several independent unfinished runs.
    failures=[];history=[];
    const stoppable=new Set(data.stoppable||[]);
    for(const f of data.failures||[]){
      const summary=summaries.get(f.id);
      if(!summary||summary.seq!==f.seq) continue;
      const selected=run?.id===f.id;
      if(inQueue(f.id)) continue;
      const current=f.reason!=='blocked';
      (current?failures:history).push({...f,selected,name:summary.name,version:summary.version,when:summary.when,
        digest:summary.digest,stoppable:current&&f.reason!=='checkpoint'&&stoppable.has(f.id)});
    }
    failures.sort((a,b)=>Number(b.selected)-Number(a.selected));
  }
  function counts(showFinished=true){
    const n=failures.length;
    const waiting=items.length+(items.length===1?' decision waiting':' decisions waiting');
    const parts=[];
    if(warnings.length) parts.push('Partial count');
    if(callCount()) parts.push(callCount()+(callCount()===1?' long request to review':' long requests to review'));
    if(calls().length>callCount()) parts.push((calls().length-callCount())+' still running');
    if(n) parts.push(n+(n===1?' step needs review':' steps need review'));
    if(items.length) parts.push(waiting);
    if(alerts().length) parts.push(alerts().length+' queued requests need review');
    if(queued.length>alerts().length) parts.push((queued.length-alerts().length)+' queued');
    if(showFinished&&unread().length) parts.push(unread().length+' finished');
    return parts.join(' · ')||'No action needed';
  }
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
    const total=count+failures.length+alerts().length+callCount();
    const done=unread().length;
    globalThis.webkit?.messageHandlers?.studioCount?.postMessage(total);
    if($('inboxQueued')){
      $('inboxQueued').hidden=!waiting();
      $('inboxQueued').textContent=waiting()+' queued';
    }
    // The Dock badge and the action count cover the same requests.
    // Never turn a completed run into a request for a decision.
    const write=(id,value)=>{
      if($(id)&&$(id).textContent!==value) $(id).textContent=value;
    };
    write('inboxCount',String(total));
    write('inboxFinished',done?done+' finished':'');
    write('inboxReason',(total?' to review':'')+(warnings.length?' · Partial':''));
    if($('inboxReview')) $('inboxReview').hidden=!total&&!warnings.length;
    if($('inboxReason')) $('inboxReason').hidden=false;
    if($('inboxFinished')) $('inboxFinished').hidden=!done;
    $('inbox').classList.toggle('pending',!!total);
    const details=total&&count!==total?counts():[warnings.length?'Partial count':'',done?done+' finished':'',waiting()?waiting()+' queued':''].filter(Boolean).join(' · ');
    const label=[total?total+' to review':'',details].filter(Boolean).join(' · ');
    $('inbox').setAttribute('aria-label','Inbox · '+(label||counts()));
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
  function listKeys(){
    return JSON.stringify([items.map(key),failures,history,warnings,queued,finished.map(f=>[f.ticket,f.unread]),
      calls().map(c=>[LongCalls.key(c),LongCalls.state(c)])]);
  }
  function observeRun(snapshot){
    if(globalThis.LongCalls?.observeRun?.(snapshot)) update();
  }
  let latestRead;
  function poll(automatic=false){
    latestRead=readInbox(automatic);
    return latestRead;
  }
  async function readInbox(automatic){
    const seq=++reading,stamp=RunInspector.beginRead?.();
    let data;
    try{data=await api('inbox',{});}
    catch(error){
      if(seq===reading)globalThis.StudioDashboard?.observed(null);
      throw error;
    }
    if(seq!==reading) return false;
    globalThis.LongCalls?.receive(data,typeof run==='undefined'?null:run);
    attention(data);
    items=data.items.filter(t=>!inQueue(t.id));warnings=data.warnings;groupFailures(data);
    RunInspector.receive(data,stamp);
    reconcileStops(seq);
    changedStop();
    update();
    globalThis.StudioDashboard?.observed(data);
    // Never move a row under the pointer or replace a decision draft.
    if(automatic&&listed&&$('inboxUpdate')&&listed!==listKeys()){
      $('inboxUpdate').hidden=false;
      if($('inboxEmpty')) $('inboxEmpty').hidden=true;
    }
    if(automatic&&!document.hidden&&following&&following===run?.id&&!failures.some(f=>f.id===following)&&
       !$('modal').open&&!$('sourcePanel')?.open&&!active&&!acting&&!drag&&!globalThis.LongCalls?.engaged()&&
       !document.activeElement?.matches('input,select,textarea')){
      const t=items.find(x=>x.id===following&&!['program','api','dynamic'].includes(x.mode)&&!postponed.has(key(x)));
      if(t) await open(t);
    }
    return true;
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
    opening++;active=null;listed=null;
    closeModal();
    if(lastFocus?.isConnected) lastFocus.focus({preventScroll:true});
    if(!lastFocus||document.activeElement!==lastFocus||lastFocus===document.body) $('inbox').focus({preventScroll:true});
    lastFocus=null;
  }
  const reasons={
    evidence:'Waiting for a required source',proposal:'Generated plan needs correction',limited:'Paused · Attempt limit reached',revision:'Failed · Revision needed',failed:'Step failed',uncertain:'Result uncertain · Check for possible charges',
    blocked:'Result unknown · Replay blocked',exhausted:'Retry limit reached',checkpoint:'Check the run checkpoint'
  };
  function failureRow(f,i){
    const date=new Date(f.when*1000).toLocaleString();
    const action=f.reason==='evidence'?'Review sources':f.reason==='proposal'?'Fix plan…':f.reason==='limited'?'Continue…':f.reason==='revision'?'Review failure':f.reason==='blocked'?'View evidence':'Inspect step';
    const inspectButton=`<button id="failure${i}" class="ticket item">
      <span class="tile ${f.reason==='limited'?'':'bad'}">${icon('pulse',19)}</span><span class="grow">
        <strong>${esc(f.label)}</strong><span class="${f.reason==='limited'?'':'bad'}">${esc(reasons[f.reason])}</span>
        <small>${esc(f.name)}${version(f)} · ${esc(f.node)}</small>
        <small>${f.selected?'Current run · ':''}${esc(date)} · ${esc(f.id.slice(0,8))}</small></span>
      <small>${action}</small></button>`;
    if(!f.stoppable) return inspectButton;
    return `<div class="investigate">${inspectButton}
      <button id="stopFailure${i}" class="danger" aria-label="Stop run ${esc(f.name)} · ${esc(f.id.slice(0,8))} · ${esc(f.label)}">Stop run…</button></div>`;
  }
  // A run-level action from a step never selects a run or opens its editor.
  let stopping=null;
  // A closed confirmation does not cancel its POST. Wait for a read that
  // started after the reply before offering any more decisions on this run.
  const pendingStops=new Map();
  function reconcileStops(seq){
    for(const [id,after] of pendingStops){
      if(seq>after&&summaries.has(id)){
        pendingStops.delete(id);
        if(listed&&$('inboxUpdate')) $('inboxUpdate').hidden=false;
      }
    }
  }
  function returnToList(session,message='',advance=false){
    if(stopping!==session||!$('modal').open||session.anchor!==$('content').firstChild) return;
    stopping=null;
    list(message);
    const {row,order,top}=session;
    const index=order.indexOf(row);
    const candidates=[...order.slice(index+1),...order.slice(0,index).reverse()].filter(x=>x.id!==row.id);
    if(!advance) candidates.unshift(row);
    let target;
    for(const candidate of candidates){
      const i=failures.findIndex(f=>f.id===candidate.id&&f.node===candidate.node);
      if(i<0||pendingStops.has(candidate.id)) continue;
      target=$(candidate===row&&failures[i].stoppable?'stopFailure'+i:'failure'+i);
      break;
    }
    const fallback=failures.findIndex(f=>!pendingStops.has(f.id));
    target=target||(fallback>=0?$('failure'+fallback):$('ticket0'));
    if(!target||target.disabled) target=$('reloadInbox');
    const dialog=$('modal');
    dialog.scrollTop=top;
    target.focus({preventScroll:true});
    const r=target.getBoundingClientRect();
    if(r.top<$('heading').getBoundingClientRect().bottom+12||r.bottom>dialog.getBoundingClientRect().bottom)
      target.scrollIntoView({block:'nearest'});
  }
  function changedStop(){
    const s=stopping;
    if(!s||s.sent||!$('confirmStop')||s.anchor!==$('content').firstChild) return;
    if(!failures.some(f=>f.id===s.row.id&&f.seq===s.row.seq&&f.node===s.row.node&&f.stoppable&&
       f.reason===s.row.reason&&f.digest===s.row.digest)){
      if(document.activeElement===$('confirmStop')) $('keepRun').focus({preventScroll:true});
      $('confirmStop').disabled=true;
      $('stopFeedback').textContent='This run changed. Go back to review the latest Inbox.';
      $('keepRun').textContent='Back to Inbox';
    }
  }
  async function confirmStop(s){
    if(stopping!==s||s.sent||s.anchor!==$('content').firstChild||$('confirmStop').disabled) return;
    if(pendingStops.has(s.row.id)) return;
    pendingStops.set(s.row.id,Infinity);
    s.sent=true;
    $('confirmStop').disabled=true;
    $('keepRun').textContent='Back to Inbox';
    $('stopNote').disabled=true;
    $('stopFeedback').textContent='Checking the run…';
    $('keepRun').focus({preventScroll:true});
    try{
      const result=await api('action',{...s.ref,command:'cancel',note:$('stopNote').value});
      s.queued=result?.id===s.row.id&&result.queued;
      s.accepted=result?.id===s.row.id&&!s.queued;
    }catch(error){s.problem=error.status===400?error.message:'';}
    pendingStops.set(s.row.id,reading);
    await readStop(s);
  }
  async function readStop(s){
    if(s.checking) return;
    s.checking=true;
    try{
      await refreshInbox();
      const current=summaries.get(s.row.id);
      if(!current||current.digest!==s.row.digest) throw Error();
      const stopped=current.status==='cancelled'&&current.seq>s.row.seq;
      const label=s.row.name+' · '+s.row.id.slice(0,8);
      const message=s.queued?'Request queued. Review its status in Inbox.':
        stopped&&s.accepted?'Stopped '+label+'. The journal is available in Runs.':
        stopped?label+' is stopped. The journal confirms the status only. Check Log for your note.':
        s.problem||'Stop unconfirmed. Review the refreshed run before deciding what to do next.';
      if(stopped&&run?.id===s.row.id) schedule(true);
      if(stopping===s) returnToList(s,message,stopped);
      else notify(message);
    }catch(_){
      const message='Stop unconfirmed. Refresh Inbox to check the journal. Studio will not send another stop.';
      if(stopping!==s||s.anchor!==$('content').firstChild) return notify(message);
      $('stopFeedback').textContent=message;
      $('confirmStop').textContent='Check result';
      $('confirmStop').disabled=false;
      click('confirmStop',()=>readStop(s));
    }finally{s.checking=false;}
  }
  async function askStop(row,order){
    if(active||stopping||pendingStops.has(row.id)||!row.stoppable) return;
    const s={row,order,top:$('modal').scrollTop,anchor:$('content').firstChild,
      ref:{id:row.id,expected:row.seq,inboxStop:{node:row.node,reason:row.reason,digest:row.digest}}};
    const seq=++opening;
    let view;
    try{view=await api('inbox-stop-preview',s.ref);}
    catch(_){try{await refreshInbox();}catch(_){}}
    if(seq!==opening||active||!$('modal').open||s.anchor!==$('content').firstChild) return;
    stopping=s;
    if(!view||view.id!==row.id||view.seq!==row.seq||view.digest!==row.digest)
      return returnToList(s,'Could not confirm this step. Refresh Inbox to review the current run.');
    listed=null;
    const other=view.steps.filter(x=>x.node!==row.node);
    const decisions=view.steps.filter(x=>x.status==='waiting').length;
    modal('Stop this run?',`<div class="stopReview">
      <h3>${esc(view.name)}${version(view)}</h3>
      <small>Started ${esc(new Date(view.started*1000).toLocaleString())} · Event #${view.seq}</small>
      <code>${esc(view.id)}</code>
      <p><strong>${esc(row.label)}</strong> · ${esc(row.node)}<br><span class="bad">${esc(reasons[row.reason])}</span></p>
      <p>Stopping ends the entire run. You cannot resume it.</p>
      ${other.length?`<details ${other.length<=5?'open':''}><summary>${other.length} other ${other.length===1?'step':'steps'} affected</summary>
        <ul>${other.map(x=>`<li>${esc(x.label)} <small>${esc(x.node)} · ${esc(x.status)}</small></li>`).join('')}</ul></details>`:''}
      ${decisions?`<p>${decisions} pending ${decisions===1?'decision will close':'decisions will close'} without an answer.</p>`:''}
      ${view.uncertain||view.active?'<p class="bad">Stopping cannot undo changes or resolve uncertain results. Check for earlier charges, file changes or requests to services.</p>':''}
      ${stopRunWarning()}
      <label>Note for the journal (optional)<textarea rows="2" maxlength="4000" id="stopNote"></textarea></label></div>
      <div class="footer"><div id="stopFeedback" role="status"></div><div class="row end">
        ${button('keepRun','Keep run')}${button('confirmStop','Stop run','danger')}</div></div>`);
    s.anchor=$('content').firstChild;
    $('modal').classList.add('decisions');
    click('keepRun',dismissStop);
    click('confirmStop',()=>confirmStop(s));
    changedStop();
    $('keepRun').focus({preventScroll:true});
  }
  function dismissStop(){
    const s=stopping;
    if(s) returnToList(s,s.sent?'Stop unconfirmed. Refresh Inbox to check this run.':'');
  }
  async function inspect(f){
    const seq=++opening,anchor=$('content').firstChild;
    const checked=await poll();
    if(seq!==opening||active||!$('modal').open||anchor!==$('content').firstChild) return;
    const current=[...failures,...history].find(x=>x.id===f.id&&x.node===f.node);
    if(!checked||!current||current.seq!==f.seq||current.reason!==f.reason){
      list('This run changed. Review the updated inbox before opening a step.');
      return;
    }
    close(true);
    await RunInspector.openFailure(current);
  }
  const queueRef=q=>({id:q.id,ticket:q.ticket});
  function queueRows(){
    return !queued.length?'':'<section class="workQueue"><h3>Queued work</h3>'+
      '<p>Keep Studio open. Pending requests leave the queue when you quit. Studio checks the saved version and permissions before starting.</p>'+
      queued.map((q,i)=>'<div class="queueItem"><div class="grow"><strong>'+esc(q.label)+'</strong>'+
        '<small>'+esc(q.id.slice(0,8))+' · '+(q.state==='attention'?'Needs review':q.state==='dispatching'?'Starting…':'Queued · '+q.position)+'</small>'+
        (q.message?'<p class="bad">'+esc(q.message)+'</p>':'')+'</div>'+
        button('queueView'+i,'Review')+(q.state==='dispatching'?'':button('queueRemove'+i,q.state==='attention'?'Dismiss':'Cancel request','quiet'))+'</div>').join('')+'</section>';
  }
  function finishRow(x){
    return '<button class="ticket item" id="finished'+finished.indexOf(x)+'"><span class="tile">'+icon('pulse',19)+'</span>'+
      '<span class="grow"><strong>'+esc(x.name)+'</strong><small>'+esc(x.status==='completed'?'Completed':'Halted')+version(x)+' · '+esc(new Date(x.when*1000).toLocaleString())+
      ' · '+esc(x.id.slice(0,8))+'</small></span><small>'+(x.status==='completed'?'Open result':'Inspect halt')+'</small></button>';
  }
  function completions(){
    const read=finished.filter(x=>!x.unread),newItems=unread();
    return (newItems.length?'<section><div class="row wrap"><h3 class="grow ticketGroup">Finished</h3>'+button('markFinished','Mark finished as read','quiet')+
      '</div>'+newItems.map(finishRow).join('')+'</section>':'')+
      (read.length?'<details><summary>Past results · '+read.length+'</summary>'+read.map(finishRow).join('')+'</details>':'');
  }
  async function openResult(x){
    if(typeof finishInspectorEdit==='function'&&!finishInspectorEdit()) return;
    if(x.state){ // A queued run has no completion receipt.
      close(true);
      await openRun(x.id);
      return;
    }
    const seq=++opening,anchor=$('content').firstChild;
    let opened=false;
    await openRun(x.id,data=>{
      if(seq!==opening||active||!$('modal').open||anchor!==$('content').firstChild) return false;
      if(data.id!==x.id||data.digest!==x.digest||data.status!==x.status||data.events?.at(-1)?.seq!==x.seq||
         data.needsBaseline||data.needsRecovery||data.halt?.pending?.length||data.workerSettling){
        list('This result changed. Refresh Inbox and check the run again.');
        return false;
      }
      close(true);
      opened=true;
      return true;
    });
    if(opened&&run?.id===x.id){
      const result=$('resultLead')||$('runResults')||$('stepPath');
      if(result){
        if(result.id==='resultLead') result.tabIndex=-1;
        result.focus({preventScroll:true});
        $('panel').scrollTop=0;
      }
    }
    if(opened&&run?.id===x.id&&x.unread){
      await api('notice-read',queueRef(x));
      await poll();
    }
  }
  async function remove(q){
    await api('queue-remove',queueRef(q));
    await show();
  }
  async function viewQueued(q){
    const seq=++opening,detail=await api('queue-inspect',queueRef(q));
    if(seq!==opening||!$('modal').open) return;
    const d=detail.data;
    modal('Queued request', '<div class="stack"><h3>'+esc(q.label)+'</h3>'+
      (detail.state==='attention'?'<p class="bad">'+esc(q.message)+'</p>':
      '<p>Studio will check the version and permissions before starting. Closing this window discards unsent work.</p>')+
      '<p>'+esc(d.node||q.id)+(d.proof?' · Receipt selected':'')+'</p>'+
      (d.note?'<strong>Note</strong><pre class="repairSource">'+esc(d.note)+'</pre>':'')+
      (d.query?'<strong>Source search</strong><pre class="repairSource">'+esc(d.query)+'</pre>':'')+
      (d.raw||d.rawInputs?'<strong>Input</strong><pre class="repairSource">'+esc(typeof d.raw==='string'&&d.raw?d.raw:JSON.stringify(d.rawInputs||d.raw,null,2))+'</pre>':'')+
      '<div class="row wrap">'+button('backInbox','Inbox')+
      (q.operation!=='start'?button('openQueuedRun','Open run'):'')+
      (detail.state==='dispatching'?'':button('removeQueued',detail.state==='attention'?'Dismiss':'Cancel request','raised'))+'</div></div>');
    click('backInbox',show);
    if($('removeQueued')) click('removeQueued',()=>remove(q));
    if($('openQueuedRun')) click('openQueuedRun',()=>openResult(q));
  }
  function list(message=''){
    const previous=active&&items.findIndex(t=>key(t)===key(active.ticket));
    opening++;active=null;
    if(!$('modal').open) lastFocus=document.activeElement;
    const long=calls();
    listed=listKeys();
    modal('Inbox',`<div class="row wrap"><h3 class="grow">${counts(false)}</h3>
      ${unread().length?button('inboxResults',unread().length+' finished','quiet'):''}
      ${button('reloadInbox','Refresh')}</div>
      ${warnings.map(x=>`<p class="bad">${esc(x)}</p>`).join('')}
      <p id="inboxUpdate" role="status" hidden>The inbox changed. Refresh to see the latest steps and decisions.</p>
      ${message?`<p role="alert">${esc(message)}</p>`:''}
      ${long.map((c,i)=>`<button class="ticket item" id="longRequest${i}">
        <span class="tile">${icon('pulse',19)}</span><span class="grow">
        <strong>${esc(LongCalls.caption(c))}</strong><span>${esc(LongCalls.state(c))}${c.kind==='builder'?'':' · Attempt '+esc(c.attempt)}</span>
        <small>${c.kind==='builder'?'Smith request':esc(c.node)+' · '+esc(c.id.slice(0,8))}</small></span><small>Review</small></button>`).join('')}
      ${queueRows()}
      ${failures.length?'<h3 class="ticketGroup">Needs investigation</h3>':''}
      ${failures.map(failureRow).join('')}
      ${items.length?'<h3 class="ticketGroup">Decisions</h3>':''}
      ${items.length?items.map((t,i)=>`<button id="ticket${i}" class="ticket item">
        <span class="tile human">${icon('human',19)}</span><span class="grow">
          <strong>${esc(t.label)}</strong><small>${esc(t.name)}${version(summaries.get(t.id)||{})} · ${esc(t.node)} · ${esc(t.id.slice(0,8))}</small>
          ${repeats(t.label,t.prompt)?'':`<span class="teaser">${esc(t.prompt)}</span>`}</span>
        <small>${expired(t)?'Expired · Review':(names[t.mode]||'Request')+' · Open'}${postponed.has(key(t))?'<br>Later':''}</small>
      </button>`).join(''):''}
      ${completions()}
      ${!long.length&&!queued.length&&!finished.length&&!items.length&&!failures.length&&!history.length?`<p id="inboxEmpty">${warnings.length?
        'No requests found in the runs Studio could read.':'Your inbox is clear. Decisions and failed steps appear here.'}</p>`:''}
      ${history.length?`<details><summary>Blocked steps · ${history.length}</summary>
        <p>These steps have unresolved results. Open a step to inspect the record.</p>
        ${history.map((f,i)=>failureRow(f,i+failures.length)).join('')}</details>`:''}`);
    $('modal').classList.add('decisions');
    click('reloadInbox',show);
    const first=unread()[0],firstIndex=finished.indexOf(first);
    if(first) click('inboxResults',()=>{
      const target=$('finished'+firstIndex);
      if(!target) return list('Refresh Inbox to check new results.');
      target.focus({preventScroll:true});
      target.scrollIntoView({block:'center'});
    });
    long.forEach((c,i)=>click('longRequest'+i,()=>{
      if(!calls().some(x=>LongCalls.key(x)===LongCalls.key(c)))
        return list('This request changed. Check the latest Inbox.');
      close(true);
      LongCalls.review(c);
    }));
    queued.forEach((q,i)=>{
      click('queueView'+i,()=>viewQueued(q));
      if($('queueRemove'+i)) click('queueRemove'+i,()=>remove(q));
    });
    finished.forEach((x,i)=>click('finished'+i,()=>openResult(x)));
    const toRead=unread();
    if(toRead.length) click('markFinished',async()=>{
      const seq=++opening,anchor=$('content').firstChild;
      $('markFinished').disabled=true;
      try{
        for(const x of toRead) await api('notice-read',queueRef(x));
      }finally{
        if(seq===opening&&!active&&$('modal').open&&anchor===$('content').firstChild) $('markFinished').disabled=false;
      }
      if(seq===opening&&!active&&$('modal').open&&anchor===$('content').firstChild) await show();
    });
    const rows=failures;
    [...rows,...history].forEach((f,i)=>{
      if(pendingStops.has(f.id)){
        $('failure'+i).disabled=true;
        if(f.stoppable){
          const check=$('stopFailure'+i);
          check.textContent='Refresh';
          check.className='quiet';
          check.setAttribute('aria-label','Refresh Inbox to check '+f.name);
          click(check.id,show);
        }
        return;
      }
      click('failure'+i,()=>inspect(f));
      if(f.stoppable) click('stopFailure'+i,()=>askStop(f,rows));
    });
    items.forEach((t,i)=>{
      if(pendingStops.has(t.id)) $('ticket'+i).disabled=true;
      else click('ticket'+i,()=>open(t));
    });
    if(previous!=null&&previous>=0) $('ticket'+previous).focus();
    else focus();
  }
  async function show(){
    if(stopping&&stopping.anchor===$('content').firstChild) return;
    if(active) return leave('list');
    const seq=++opening;
    const anchor=$('content').firstChild;
    // A background read can supersede this request before it commits the
    // tickets. Join that read instead of presenting the previous plan.
    await refreshInbox();
    if(seq===opening&&anchor===$('content').firstChild) list();
  }
  async function refreshInbox(){
    let request=poll();
    for(;;){
      await request;
      if(request===latestRead) return;
      request=latestRead;
    }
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
    const comparisons=view.comparisons||[];
    return `<div class="row wrap viewTabs">${button('showArtifact',view.isForm?'All inputs':view.fileNames?.length?'Files · '+view.fileNames.length:'Artifact','active')+
        (comparisons.length?button('showClaims','Compare sources · '+comparisons.length,''):'')}
      ${button('showOriginals','Sources · '+view.originals.reduce((n,s)=>n+(s.collection?s.value.units.length:1),0),'')+button('showChecks','Checks · '+view.checks.length,'')+
        (view.previous?button('showChanges','Changes',''):'')+(view.roadmaps.length?button('showRoadmap','Roadmap',''):'')+button('showSource','Exact data','')}</div>
      <div class="reading" tabindex="0" id="reading"></div>
      <details><summary>Candidate · ${esc(view.digest.slice(0,12))}</summary>
      ${showData({sha256:view.digest,graph:view.graphDigest,inputs:view.versions})}</details>
      ${view.bundles.map((b,i)=>`<div class="archive"><strong>${esc(b.node)} · ${b.bytes} bytes</strong>
        <p class="mono">SHA-256 ${esc(b.sha256)}</p>${button('bundle'+i,'Download private review copy')}</div>`).join('')}`;
  }
  function bindEvidence(view,ticket,session){
    const tabs=['showArtifact','showOriginals','showChecks','showSource'];
    if(view.comparisons?.length) tabs.push('showClaims');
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
        else if(selected==='showArtifact'&&view.fileNames?.length)
          RunOutputs.renderFiles(pane,view.fileNames,view.candidate.documents,{
            stamp:'File in candidate · '+view.digest.slice(0,12),exit:session?'Back to decision':'Back to details',
            key:['pending',ticket.id,ticket.node,view.graphDigest,view.occurrence,view.digest,view.previous?.digest],
            previous:view.previous
          });
        else if(selected==='showClaims'){
          const target=session&&(view.canRevise||view.extraRevision)?view.target:null;
          pane.innerHTML=SourceDesk.compare(view.comparisons,target);
          view.comparisons.forEach((row,i)=>{
            const action=pane.querySelector('#checkClaim'+i);
            if(action) action.onclick=guard(()=>prepareClaim(session,row));
          });
        }
        else pane.innerHTML=selected==='showArtifact'?documentView(view.isForm?view.candidate.inputs:view.candidate):
          selected==='showChecks'?Evidence.support(view.support)+assessments(view.checks):
          selected==='showOriginals'?Evidence.originals(view.originals):
          selected==='showChanges'?Evidence.changes(view):showData(view.candidate);
        panes.set(selected,pane);
      }
      $('reading').replaceChildren(panes.get(selected));
      $('reading').scrollTop=positions[selected]||0;
      if(selected==='showClaims'&&!Object.hasOwn(positions,selected)) SourceDesk.centerMatches($('reading'));
    }
    for(const name of tabs) click(name,()=>changeTab(name));
    if($('whyDecision')) click('whyDecision',()=>{
      if($('decisionDetails')) $('decisionDetails').open=true;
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
    if(typeof DocumentReader!=='undefined'&&!view.isForm&&!view.reviewQuestion&&!view.fileNames?.length){
      const canFlag=session&&(view.canRevise||view.extraRevision);
      const current=()=>!!(active===session&&!session.sending&&!session.command&&$('stale')?.hidden&&!expired(ticket));
      DocumentReader.offer($('showArtifact').parentElement,{
        key:JSON.stringify(['decision',ticket.id,ticket.node,view.graphDigest,view.occurrence,view.versions,view.digest,view.previous?.digest,view.previous?.occurrence]),
        value:view.candidate,title:view.label,checks:view.checks,previous:view.previous,originals:view.originals,
        stamp:'Candidate · '+view.digest.slice(0,12),digest:view.digest,exit:session?'Back to decision':'Back to details',
        current:session?current:null,target:view.targetLabel||view.target,sameTarget:view.targetIsCandidate===true,
        decision:{prompt:view.prompt,event:view.occurrence,inputs:view.versions,downstream:view.downstream,
          calls:view.possibleCalls?.length},
        comparisons:view.comparisons,
        inspect:index=>{
          if(session&&!current())return;
          changeTab('showClaims');
          const panel=$('reading');
          const record=panel.querySelectorAll('.claimCheck')[index];
          if(!record)return panel.focus();
          record.open=true;
          record.querySelector('summary').focus();
          record.scrollIntoView({block:'nearest'});
          SourceDesk.centerMatches(record);
        },
        prepare:note=>{
          if(!canFlag||!current())return 'Return to the decision and review the current version.';
          const box=$('revisionNote');
          if(!box)return 'Revision is unavailable.';
          if(box.value.includes(note.trim()))return;
          const next=box.value?box.value+'\n\n'+note:note;
          if(next.length>box.maxLength)return 'Your revision note is full. Edit it before adding a reference.';
          box.value=next;
          box.dispatchEvent(new Event('input',{bubbles:true}));
        },
        feedback:canFlag?guard(()=>review(session,'revise')):null
      });
    }
    view.bundles.forEach((b,i)=>click('bundle'+i,async()=>{
      if(!confirm('Save an unapproved local copy for private review? It may contain confidential material.')) return;
      const control=$('bundle'+i);
      const data=await api('bundle',{...ref(ticket),bundle:b.node,confirmPrivate:true});
      if(data.sha256!==b.sha256) throw Error('Review copy changed.');
      await saveZip(data,'review-'+b.sha256.slice(0,12));
      if(control.isConnected) control.textContent='Verified · download again';
    }));
  }
  async function prepareClaim(session,row){
    if(!session||active!==session||session.sending||session.command||!$('stale').hidden||
       expired(session.ticket)||session.view.target!==row.node||!session.view.comparisons.includes(row)) return;
    const box=$('revisionNote');
    if(!box||!/^E-[0-9a-f]{12}$/.test(row.source)) return;
    // Refer to an existing source only. Never insert the passage, model text or a private note.
    const note='Recheck the claim tied to ['+row.source+'] against the recorded passage. '+
      'Correct any unsupported conclusion or state what is missing. Keep unrelated work intact.';
    if(!box.value.includes(note)){
      const next=box.value?box.value+'\n\n'+note:note;
      if(next.length>box.maxLength) throw Error('Your revision note is full. Edit the note before adding this source.');
      box.value=next;
      box.dispatchEvent(new Event('input',{bubbles:true}));
    }
    await review(session,'revise');
  }
  function suggestions(view){
    const warning='<p role="status">Studio could not read the suggestions. You can still decide.</p>';
    if(view.handoffWarning) return warning;
    const items=view.handoffs;
    if(items==null) return '';
    const labels={approve:view.reviewQuestion?'Approve this question':'Approve the artifact',reject:'Reject the run',respond:'Answer the form',revise:'Request a revision'};
    if(!Array.isArray(items)||items.some(item=>!item||typeof item.command!=='string'||!Object.hasOwn(labels,item.command)||
      typeof item.note!=='string'||typeof item.receipt!=='string'||!/^[a-f0-9]{64}$/.test(item.receipt))) return warning;
    if(!items.length) return '';
    return `<details class="originals decisionSuggestions"><summary>Recent agent suggestions · ${items.length}</summary>
      <p>These notes are unverified. They cannot change your answers or grant permission.</p>
      ${items.map(item=>`<article><strong>Suggestion · ${esc(labels[item.command])}</strong>
        <pre dir="auto" tabindex="0">${esc(item.note)}</pre>
        <details><summary>Receipt</summary><code>${esc(item.receipt)}</code></details></article>`).join('')}</details>`;
  }
  function focusQuestion(view){
    const item=view.reviewQuestion;
    if(!item)return '';
    const text=value=>esc(DynamicReview.visible(value));
    return `<section id="reviewQuestion" class="requestTitle">
      <div><strong><bdi>${text(item.text)}</bdi></strong></div>
      <small>Draft under review</small>
      <div><bdi>${text(view.candidate.draft)}</bdi></div>
    </section>`;
  }
  async function open(ticket,command=''){
    if(['program','api','dynamic'].includes(ticket.mode)){
      // Never steal focus while a sibling is settling. Selecting the row is
      // still useful then: the run view explains the next available action.
      postponed.add(key(ticket));
      if(active||listed) close(true);
      else following='';
      return ticket.mode==='dynamic'?DynamicReview.open(ticket,true):ScriptReview.review(ticket,true);
    }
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
    active=session;listed=null;
    const source=evidence(view);
    const sources=globalThis.SourceDesk?`<div class="evLine">
      <small>${view.evidenceStatus?esc(view.evidenceStatus):'A mention alone does not give access.'}</small>
      ${button('decisionSources','Review or add sources','raised')}</div>`:'';
    const foldSources=view.reviewQuestion&&!view.evidenceStatus;
    const repeatedQuestion=view.isForm&&questions(view.candidate).some(({field})=>repeats(field.label,view.prompt));
    const prompt=repeats(view.label,view.prompt)||repeatedQuestion?'':view.prompt;
    const display=view.reviewQuestion?
      `<details class="originals" id="decisionDetails"><summary>All questions, sources and exact data</summary>${foldSources?sources:''}${source}</details>`:
      view.isForm?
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
      ${!view.reviewQuestion&&(prompt||view.expiresAt)?`<div class="requestTitle">
        ${prompt?`<div>${esc(prompt)}</div>`:''}
        ${view.expiresAt?`<small>Decision deadline · ${esc(new Date(view.expiresAt*1000).toLocaleString())}</small>`:''}</div>`:''}
      <div id="responseBody">
        ${focusQuestion(view)}
        ${view.isForm?'<p class="bad" id="answerError" role="alert" hidden></p>':''}
        ${view.checks.length?`<div class="row wrap decisionWhy">
          <span class="grow">${view.checks.some(c=>!c.pass)?
            '<strong class="bad">This draft continued with failed checks.</strong> Review them before you decide.':
            'Review the model’s findings before you decide.'}</span>
          ${button('whyDecision','See evidence · '+view.checks.length+(view.checks.length===1?' check':' checks'),'quiet')}</div>`:''}
        ${foldSources?'':sources}
        ${revisionNotice(view)}
        ${display}${downstream(view)}${suggestions(view)}</div>
      <div id="confirmation" hidden><h3 id="reviewTitle" tabindex="-1"></h3><div id="reviewDetails"></div></div>
      <details id="notes" ${view.draft.note?'open':''}><summary>Add a private note</summary>
        ${field('note','Submitted notes stay in the run log and private evidence ZIP. Studio does not forward them as revision instructions.',view.draft.note||'',2)}</details>
      ${view.canRevise||view.extraRevision?`<div id="revisionBody" hidden>
        ${field('revisionNote','Revision instructions for the author and reviewers. Private notes stay out of this request.',view.draft.revision||'',3)}
        <div id="revisionRequests"></div></div>`:''}
      <div class="footer" id="decisionFooter">
        <div class="row draftTools">
          <span class="grow" id="draftState" role="status" tabindex="-1">${view.draftVersion?'Private draft restored':''}</span>
          <button id="saveDraft" class="quiet" aria-keyshortcuts="Meta+S Control+S" title="Save a private draft (⌘S or Ctrl+S)" hidden>Save draft</button>
        </div>
        <div class="row wrap" id="decisionActions">${button('decline','Reject run…','danger')}
        ${view.extraRevision?button('revise','Review extra revision…',''):view.canRevise?button('revise','Request revision…',''):''}
        <span class="grow"></span>${button('later','Decide later')}
        ${button('reviewAnswers',view.isForm?'Review answers':view.reviewQuestion?'Review this decision':'Review approval','primary')}
        ${button('renew','Renew window','primary')}</div>
        <div id="finalActions" class="row wrap" hidden>${button('editAnswers','Back')}<span class="grow"></span>
        ${button('confirmAction','Confirm','primary')}</div>
      </div>`);
    $('modal').classList.add('decisions');
    if(view.isForm) Forms.bindAnswers(view.candidate,view.draft.values);
    bindEvidence(view,t,session);
    if($('decisionSources'))click('decisionSources',()=>{
      if(active!==session||session.sending)return;
      return SourceDesk.open({id:t.id},view.target||'',guard(()=>poll()));
    });
    $('note').maxLength=4000;
    if($('revisionNote'))$('revisionNote').maxLength=4000;
    $('content').oninput=e=>{
      const author=e.target.id==='revisionNote';
      if(active!==session||!(author||e.target.id==='note'||e.target.closest('.decisionForm'))) return;
      if(author)$('revisionRequests').replaceChildren();
      else if(e.target.id!=='note'){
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
    if(view.canRevise||view.extraRevision) click('revise',()=>review(session,'revise'));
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
    const revising=confirming&&active?.command==='revise';
    $('notes').hidden=revising;
    if($('revisionBody'))$('revisionBody').hidden=!revising;
    $('responseBody').hidden=$('decisionActions').hidden=confirming;
    $('confirmation').hidden=$('finalActions').hidden=!confirming;
    expiryControls();
    updateStack();
    if(target&&!target.hidden&&!target.disabled) target.focus();
    else focus();
  }
  function draft(view){
    const revision=$('revisionNote')?.value;
    return {values:view.isForm?Forms.raw(view.candidate):{},note:$('note').value,...(revision?{revision}:{})};
  }
  function matchesDraft(stored,saved){
    // The server sorts field names. Keep selection order within each field.
    const values=stored?.values;
    if(stored?.note!==saved.note||stored?.revision!==saved.revision||!values||typeof values!=='object'||Array.isArray(values)) return false;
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
    if($('revisionNote'))$('revisionBody').inert=value&&!keepEditing;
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
      approve:view.reviewQuestion?['Approve this question for this draft?','Approve question '+view.reviewQuestion.number]:
        ['Approve this exact artifact?','Approve artifact'],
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
      const recognized=globalThis.SourcePlan?await SourcePlan.response(ticket,response.answers):'';
      if(!current()||!same(raw,draft(view).values))return;
      session.response={raw,answerDigest:response.digest};
      details=`<p>This sends the values below. It grants no approval or new permissions.</p>
        ${recognized}${answerPreview(rows,response.answers)}${downstream(view)}`;
    }else if(command==='approve'){
      if(view.isForm) throw Error('This request requires a response.');
      const item=view.reviewQuestion;
      details=item?`<div class="reading reviewExcerpt" tabindex="0"><strong><bdi>${esc(DynamicReview.visible(item.text))}</bdi></strong>
          <p><bdi>${esc(DynamicReview.visible(view.candidate.draft))}</bdi></p></div>
        <p>${item.number===item.total?'This is the last question. Approving it sends the unchanged draft to any later steps.':
          'This approves one question. You’ll review the next one separately.'} This gives no new access.</p>
        <details><summary>Exact draft and all questions</summary>${documentView(view.candidate)}</details>${downstream(view)}`:
        `<p>Approval forwards only this exact artifact. Check downstream actions below. This choice gives no new access.</p>
        <div class="reading" tabindex="0">${documentView(view.candidate)}</div>${downstream(view)}`;
    }else if(command==='revise'){
      if(!view.canRevise&&!view.extraRevision) throw Error('No active revision target.');
      if(view.extraRevision) actions.revise=['Allow one more revision of this draft?','Allow 1 more revision'];
      details=`<p>Send instructions to <strong>${esc(view.target)}</strong>. This closes pending requests that depend on that step. Their drafts do not carry over. A revision replaces dependent results and can use additional model turns.</p>`;
      if(view.targetIsCandidate===false&&!view.isForm) details+='<p>The reviewed result differs from the draft that this Cog will revise. Specify the change in your instructions.</p>';
      if(view.extraRevision) details=`<p>This step has had ${esc(String(view.revisionCount))} revisions. This choice allows one more for the current draft only. Repeated checks can use more of your allowance. The attempt limit and permissions stay the same.</p>`+details;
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
    toggle(true,$(command==='revise'?'revisionNote':'reviewTitle'));
  }
  async function submit(session){
    if(active!==session||session.sending||!session.command||!$('stale').hidden) return;
    const {ticket,view,command}=session;
    if(expired(ticket)&&['approve','respond','reject','revise'].includes(command)){
      session.command=null;
      toggle(false);
      throw Error('This decision expired. Renew the window and review it again.');
    }
    const note=$(command==='revise'?'revisionNote':'note').value;
    if(command==='revise'&&!note.trim()){
      $('revisionNote').focus();
      throw Error('Describe the change you need.');
    }
    session.generation++;
    busy(session,true);
    $('confirmAction').disabled=true;
    $('editAnswers').disabled=true;
    let confirmed=false,preparing=command==='revise'&&globalThis.SourcePlan;
    try{
      const changes=preparing?await SourcePlan.revision($('revisionRequests'),ticket,note):{};
      if(!changes||session!==active||!$('stale').hidden)return;
      preparing=false;
      if(command==='refresh') await save(session);
      const queuedResult=await api('action',{...ref(ticket),command,draftVersion:view.draftVersion,...changes,
        ...(command==='revise'&&view.extraRevision?{extraRevision:view.extraRevision}:{}),
        note:command==='refresh'?'':note,...(command==='respond'?{...session.response,candidate:view.digest,...globalThis.SourcePlan?.decisions('evResponse')}:{})});
      confirmed=true;
      session.dirty=false;
      if(queuedResult?.queued){
        close(true);
        background('Decision queued',ticket.id);
        return;
      }
      if(ticket.id===run?.id){
        if(ticket.node===runNode&&['approve','respond','revise'].includes(command)) RunInspector.start();
        await refreshRun();
      }
      await advance('next',session);
      if(!active&&!$('modal').open) notify(({respond:'Answers sent',approve:'Approval recorded',reject:'Run rejected',
        revise:'Revision requested',refresh:'Decision window renewed'})[command]);
    }catch(err){
      if(session!==active||preparing) throw err;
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
    if(typeof RunRepair!=='undefined'&&!RunRepair.canClose()) return;
    if(stopping&&stopping.anchor===$('content').firstChild) return dismissStop();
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
      try{await poll(true);}
      catch(_){
        if($('inboxCount').textContent!=='?') $('inboxCount').textContent='?';
        globalThis.webkit?.messageHandlers?.studioCount?.postMessage(0);
        if($('inboxFinished')) $('inboxFinished').hidden=true;
        if($('inboxReview')) $('inboxReview').hidden=false;
        if($('inboxReason')) $('inboxReason').hidden=true;
        $('inbox').classList.toggle('pending',false);
        $('inbox').setAttribute('aria-label','Inbox · count unavailable');
      }
      finally{setTimeout(tick,2600);}
    };
    tick();
  }
  return {init,show,open,refreshInbox,observeRun,follow,unfollow,background,dismiss,evidence,bindEvidence,dirty:()=>!!active?.dirty};
})();
