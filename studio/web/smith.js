'use strict';
// Keep the question in its window. The server verifies tickets, usage and run records.
globalThis.Smith=(()=>{
  const drafts=new WeakMap(),holds=['prior_attempt','trial_storage','trial_stopped'];
  let inflight;
  function cogFacts(n){
    const c=n.config,a=c.access,needs=Object.values(c.needs||{});
    const access=n.kind==='script'?'none':!Object.hasOwn(c,'access')?'inherited':
      a?.tools?.length||a?.instructions?.length||a?.mcp?.length||a?.runTools?'explicit':'empty';
    return {kind:n.kind,out:n.out,startOnRun:c.startOnRun===true,access,
      required:needs.filter(x=>x==='required').length,optional:needs.filter(x=>x==='optional').length,
      inputs:CogShelf.specOf(n).inputs.map(({type,when,required})=>({type,when,required}))};
  }
  function selected(){
    if(tab==='inspect'&&!snapshot&&current()){
      const owner=graph,n=current(),rev=revision,scope=epoch;
      const facts=['agent','script'].includes(n.kind)&&!locked?cogFacts(n):null;
      const signature=()=>JSON.stringify([n,graph.edges.filter(e=>e.to===n.id||e.from===n.id)]);
      const original=signature();
      return {owner:n,key:JSON.stringify([scope,rev]),label:n.label,local:SmithLocal.cog(graph,n),
        details:'This selection stays on this Mac.',design:!!$('designCog')&&!locked,
        valid:()=>tab==='inspect'&&!snapshot&&owner===graph&&current()===n&&rev===revision&&scope===epoch&&
          signature()===original&&(!facts||!locked&&same(facts,cogFacts(n))),
        scope:facts?'Cog type, input types and conditions, output type, start setting, access category and requirement counts. No names, prompts, files or input values.':'',
        target:async()=>{
          const bytes=new TextEncoder().encode(JSON.stringify([crypto.randomUUID(),scope,rev,original,facts]));
          const hash=await crypto.subtle.digest('SHA-256',bytes);
          return {kind:'cog',base:Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join(''),facts};
        }};
    }
    if(tab!=='runs'||!snapshot||!run||!runNode)return;
    const key=runNode,s=run.states[key],t=run.trace[key];
    if(s?.status!=='failed'||!t)return;
    const {id,digest,status}=run,owner=snapshot,expected=run.events.at(-1)?.seq,attempt=s.attempts;
    const review=()=>['failed','paused'].includes(run.status)&&!run.callHold&&!run.needsBaseline&&
      !run.needsRecovery&&!run.recoveryReview?.separateHold&&!run.replayBlocked?.length&&
      !Object.values(run.states).some(x=>['running','uncertain'].includes(x.status));
    const eligible=['check','review'].includes(t.kind)&&review();
    const failed=(s.reviews||[]).filter(row=>row.pass===false);
    const error=s.error?(typeof s.error==='string'?explain(s.error):json(s.error)):'';
    const findings=failed.length?((s.denied?'Failed criteria':'Earlier findings · Review incomplete')+'\n'+json(failed)):'';
    const shared=t.kind==='check'?'Check type and whether a revision target is set':'Criterion counts';
    return {owner,key:JSON.stringify([id,digest,key,expected,attempt]),local:SmithLocal.run(run,key),label:t.label,
      details:'Event '+expected+' · Attempt '+attempt+' · '+key,
      record:[error&&'Attempt '+attempt+' · '+error,findings].filter(Boolean).join('\n\n'),
      inspect:true,valid:()=>tab==='runs'&&snapshot===owner&&run?.id===id&&runNode===key&&run.digest===digest&&
        run.status===status&&run.events.at(-1)?.seq===expected&&run.states[key]?.status==='failed'&&
        run.states[key].attempts===attempt&&(!eligible||review()),
      scope:eligible?shared+', failure status and attempt count. No run ID, names, findings, inputs or results.':'',
      target:async()=>({kind:'check',run:id,node:key,expected,attempt})};
  }
  function unavailable(){
    return providerChoice.reason?explain(providerChoice.reason):providerChoice.canSelect?
      'Choose Codex in Settings to ask a question. Local help is available now.':
      holds.includes(providerChoice.hold)?explain(providerChoice.hold):'';
  }
  function open(){
    if($('modal').open||!finishInspectorEdit())return;
    const context=selected();
    if(!context?.valid())return notify('Select the Cog again to ask Smith.');
    const {owner,key,local,scope}=context;
    const notes=drafts.get(owner)||new Map();
    const note=notes.get(key)||{text:''};
    const prompt=scope?`<hr><label>Ask about this ${context.inspect?'failure':'Cog'}
      <textarea id="smithQuestion" rows="3" placeholder="What should I check first?"></textarea></label>
      <p class="stepHelp">Only your question and these facts can go to ${esc(providerChoice.label||'Codex')}. ${esc(scope)}
      Keep private details out of your question.</p>
      <details><summary>Long questions</summary><label class="check"><input type="checkbox" id="smithFull"> Allow a larger request after review</label></details>
      <div class="row wrap">${button('smithPreview','Review question','raised')}<span id="smithClock"></span></div>
      <div id="smithReview" hidden></div><div id="smithReply"></div>`:'';
    modal('Ask Smith',`<section id="smithPanel" class="stack" aria-label="Selected task">
      <div class="kicker">Local explanation · No model call</div>
      <h3 class="stepPath" tabindex="-1" id="smithTitle"><bdi>${esc(context.label||local.label)}</bdi></h3>
      <strong>${esc(local.summary)}</strong>
      <section id="smithEvidence"><small>${esc(context.details)}</small>
      ${local.evidence.length?'<p>'+esc(local.evidence.join(' · '))+'</p>':''}
      ${context.record?'<details><summary>Recorded findings on this Mac</summary><pre>'+esc(context.record)+'</pre></details>':''}</section>
      <section><strong>What changed?</strong><p>${esc(local.what)}</p></section>
      <section><strong>Why does it matter?</strong><p>${esc(local.why)}</p></section>
      <section><strong>How can I fix it?</strong><p>${esc(local.next)}</p></section>
      <div class="row wrap">${context.design?button('smithDesign','Design Cog…'):''}
      ${context.inspect?button('smithInspect','Inspect this step…'):''}</div>
      ${prompt}<p id="smithStatus" role="status"></p>${button('smithBack','Back','quiet')}</section>`);
    const panel=$('smithPanel'),shown=()=>$('modal').open&&$('smithPanel')===panel;
    const status=(message,bad=false)=>{
      if(!shown())return;
      $('smithStatus').textContent=message;
      $('smithStatus').classList.toggle('bad',bad);
    };
    const stale=()=>status('This selection or request changed. Reopen Ask Smith to review it. No changes applied.',true);
    function back(){
      if(!shown())return;
      closeModal();
      if(context.valid())$('askSmith')?.focus();
    }
    click('smithBack',back);
    if(context.design)click('smithDesign',()=>{
      if(!shown()||!context.valid()||!$('designCog')||saving)return stale();
      back();$('designCog').click();
    });
    if(context.inspect)click('smithInspect',()=>{
      if(!shown()||!context.valid()||acting)return stale();
      back();return RunRepair.inspect(runNode);
    });
    $('smithTitle').focus();
    if(!scope)return;
    const field=$('smithQuestion'),large=$('smithFull'),review=$('smithReview'),reply=$('smithReply');
    let busy=false,ticket=null,edits=0;
    field.value=note.text;
    function reset(){
      ticket=null;review.hidden=true;review.replaceChildren();
    }
    function refresh(){
      if(!shown())return;
      const why=unavailable();
      $('smithPreview').disabled=!!why||busy||!field.value.trim()||!!ticket;
      if(why&&!busy)status(why,true);
    }
    function edit(textChanged){
      edits++;reset();
      if(textChanged){
        note.text=field.value;
        if(note.text){notes.set(key,note);drafts.set(owner,notes);}
        else notes.delete(key);
        reply.replaceChildren();
      }
      if(!busy)status('No new request sent.');
      refresh();
    }
    field.oninput=()=>edit(true);large.onchange=()=>edit(false);
    const matches=a=>shown()&&context.valid()&&edits===a.edits&&
      a.intent===field.value&&a.fullPrompt===large.checked&&same(providerChoice,a.provider)&&!unavailable();
    click('smithPreview',async()=>{
      if(!shown()||busy||ticket||!field.value.trim()||unavailable())return;
      if(!context.valid())return stale();
      busy=true;refresh();status('Preparing the exact question on this Mac…');
      const a={edits,intent:field.value,fullPrompt:large.checked,provider:copy(providerChoice)};
      try{
        const smith=await context.target();
        if(!matches(a))return stale();
        a.request={mode:'codex',intent:a.intent,smith,fullPrompt:a.fullPrompt};
        const view=await api('build-preview',a.request);
        if(!matches(a))return stale();
        if(!view?.ticket||!view.material||!view.base||!view.prompt||!view.schema||view.files!==0)
          throw Error('Studio could not verify this question. No new request sent.');
        const long=longRequestCount(a.intent);
        ticket={...a,view};
        review.hidden=false;
        review.innerHTML=`<strong>${esc(a.provider.label||'Codex')} · One turn</strong>
          <p>${esc(CogProposal.policy())}. This can use your allowance. No tools, changes or automatic retries.</p>
          <details open><summary>Exact request · ${view.bytes.toLocaleString()} bytes</summary>
          <pre id="smithPrompt">${esc(view.prompt)}</pre><strong>Response format</strong><pre>${esc(json(view.schema))}</pre></details>
          ${long?'<p>Sending your full question of '+long.toLocaleString()+' characters.</p>':''}
          <div class="row wrap">${button('smithCancel','Keep editing')+button('smithSend','Send one turn','primary')}</div>`;
        click('smithCancel',()=>{reset();refresh();status('No new request sent.');field.focus();});
        click('smithSend',send);status('Check the contents before sending.');
        $('smithCancel').focus();
      }catch(e){status(e.message,true);}
      finally{busy=false;refresh();}
    });
    async function send(){
      const a=ticket;
      if(!a||!shown()||busy)return;
      if(!matches(a)){reset();refresh();return stale();}
      if(inflight)return status('Another Smith question is in progress. Check Inbox or wait before sending.',true);
      const {view}=a;
      const data={...a.request,ticket:view.ticket,material:view.material,confirmed:true,longRequest:!!longRequestCount(a.intent)};
      reset();busy=true;large.disabled=true;refresh();reply.replaceChildren();
      status('Leaving closes the answer. The request may still count. Monitor it in Inbox.');
      const job=inflight={id:view.ticket.split('.')[0],context};
      const timer=StudioWait.start($('smithClock'),'Waiting for Smith');
      field.focus();
      try{
        const result=await BuilderFixes.submit(data,0,()=>matches(a),api,timer,false);
        if(!matches(a)||result?.base!==view.base||result.material!==view.material)return stale();
        const answer=result.answer;
        if(!['explanation','uncertainty','nextStep'].every(k=>typeof answer?.[k]==='string'&&answer[k].trim()))
          throw Error('Incomplete answer. Review the request before trying again.');
        reply.innerHTML=`<section class="stack" id="smithAnswer" tabindex="-1">
          <h3>Smith’s answer</h3><p>${esc(answer.explanation)}</p>
          <strong>What is uncertain</strong><p>${esc(answer.uncertainty)}</p>
          <strong>Next step to consider</strong><p>${esc(answer.nextStep)}</p></section>`;
        notes.delete(key);status('Review this suggestion. No changes applied.');
        $('smithAnswer').focus();
      }catch(e){
        const hold=e.providerHold||e.code;
        if(holds.includes(hold)&&same(a.provider,providerChoice)){
          providerChoice.hold=hold;updateComposer(false);
        }
        if(!shown())return;
        status((context.valid()?e.message:'The selection changed.')+' No changes applied. No automatic retry.',true);
      }finally{
        timer.stop();
        if(inflight===job)inflight=null;
        large.disabled=false;
        busy=false;refresh();
      }
    }
    refresh();
  }
  // One unsaved draft belongs to this live Inspector selection. A turn never edits the graph.
  let writing;
  function closeWriting(){
    const old=writing;
    writing=null;
    old?.destroy();
  }
  function write(context){
    closeWriting();
    if(!context.valid())return;
    const {body,button:launcher,text}=context,insert=!text;
    body.hidden=false;
    launcher.setAttribute('aria-expanded','true');
    body.innerHTML=`<div id="smithWritingBar"></div>
      <section id="smithWritingPanel" class="stack" aria-label="Draft Agent Instructions">
        <strong>${insert?'Insert at the cursor':'Replace selected text'}</strong>
        ${insert?'':'<pre id="smithPassage" tabindex="0"></pre>'}
        <label>What should Smith write?
          <textarea id="smithRequest" rows="3" placeholder="${insert?'Describe the passage to insert':'Describe the change'}"></textarea></label>
        <p class="stepHelp">Only your request${insert?'':' and the selection above'} go to ${esc(providerChoice.label||'Codex')}. Leave out secrets. Changing the selection or leaving this step discards the draft.</p>
        <details><summary>Larger requests</summary><label class="check"><input type="checkbox" id="smithWritingFull"> Allow a larger request after review</label></details>
        <div class="row wrap">${button('smithWritingPreview','Review request','raised')}<span id="smithWritingClock"></span></div>
        <p id="smithWritingMessage" class="stepHelp" role="status"></p>
        <div id="smithWritingReview" tabindex="-1" hidden></div>
        <div id="smithSuggestion" hidden>
          <label>Suggested text<textarea id="smithReplacement" rows="5"></textarea></label>
          <p class="stepHelp">One Undo restores the original. No save or run.</p>
          ${button('smithApply',insert?'Insert text':'Replace selection','primary')}
        </div>
      </section>`;
    if(!insert)$('smithPassage').textContent=text;
    const panel=$('smithWritingPanel'),field=$('smithRequest'),large=$('smithWritingFull');
    const review=$('smithWritingReview'),suggestion=$('smithSuggestion'),message=$('smithWritingMessage');
    const preview=$('smithWritingPreview'),replacement=$('smithReplacement'),apply=$('smithApply');
    let ticket,received,busy=false,edits=0,composing=false;
    const shown=()=>writing===session&&$('smithWritingPanel')===panel;
    function focus(){
      if(!shown()||panel.hidden)return;
      if(!suggestion.hidden){
        replacement.focus();
        suggestion.scrollIntoView?.({block:'center',behavior:'instant'});
      }else (ticket?review:field).focus();
    }
    panel.onkeydown=e=>{
      if(e.key!=='Escape')return;
      e.stopPropagation();
      if(e.isComposing||composing||e.repeat)return;
      e.preventDefault();
      if(shown()&&!panel.hidden)$('smithWritingToggle').click();
    };
    const session=writing={
      resume(){if(panel.hidden)$('smithWritingToggle').click();else focus();},
      destroy(){
        side.destroy();context.cancel();
        body.hidden=true;body.replaceChildren();
        launcher.setAttribute('aria-expanded','false');
      }
    };
    const side=SmithSidecar.mount({root:$('smithWritingBar'),panel,returnTo:focus,valid:shown,
      close(){if(shown()){closeWriting();launcher.focus();}}});
    function status(msg,bad=false){
      if(!shown())return;
      message.textContent=msg;message.classList.toggle('bad',bad);
    }
    function reset(){
      ticket=null;
      review.hidden=true;review.replaceChildren();
    }
    const matches=a=>shown()&&context.valid()&&edits===a.edits&&field.value===a.intent&&
      large.checked===a.fullPrompt&&same(providerChoice,a.provider)&&!unavailable();
    function refresh(){
      if(!shown())return;
      const why=unavailable();
      field.readOnly=busy;large.disabled=busy;
      preview.disabled=busy||!!why||!!ticket||!!received||!field.value.trim()||composing;
      apply.disabled=true;
      if(why&&!busy)return status(why,true);
      if(received&&!busy){
        const blocker=matches(received)?context.problem(replacement.value):'The selection or request changed. Review it again.';
        apply.disabled=!!blocker||composing;
        status(blocker||'Review the suggestion. Your Instructions are unchanged.',!!blocker);
      }
    }
    function edited(){
      edits++;reset();received=null;
      suggestion.hidden=true;replacement.value='';
      status('No new request sent.');refresh();
    }
    field.oninput=large.onchange=edited;
    replacement.oninput=refresh;
    for(const el of [field,replacement]){
      el.oncompositionstart=()=>{composing=true;refresh();};
      el.oncompositionend=()=>{composing=false;refresh();};
    }
    const stale=()=>status('This selection or request changed. Open a new draft. No changes applied.',true);
    apply.onclick=()=>{
      if(!shown()||panel.hidden||busy||!received||composing)return;
      if(!matches(received)||!context.ready())return stale();
      const problem=context.problem(replacement.value);
      if(problem)return status(problem,true);
      if(!context.apply(replacement.value))return stale();
      if(shown())closeWriting();
    };
    preview.onclick=async()=>{
      if(!shown()||busy||ticket||received||!field.value.trim()||composing||unavailable())return;
      if(!context.valid()||!context.ready())return stale();
      const a={edits,intent:field.value,fullPrompt:large.checked,provider:copy(providerChoice)};
      const startHere=[preview,field,document.body].includes(document.activeElement);
      if(startHere)field.focus();
      busy=true;refresh();status('Preparing a local preview…');
      try{
        const bytes=crypto.getRandomValues(new Uint8Array(32));
        const base=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
        a.request={mode:'codex',intent:a.intent,smith:{kind:'instructions',base,text},fullPrompt:a.fullPrompt};
        const view=await api('build-preview',a.request);
        if(!matches(a))return stale();
        if(!view?.ticket||!view.material||!view.base||!view.prompt||!view.schema||view.files!==0||
            !Number.isSafeInteger(view.bytes)||view.bytes<=0)
          throw Error('Studio could not verify the request. Nothing sent.');
        ticket={...a,view};
        review.hidden=false;
        review.innerHTML=`<strong>${esc(a.provider.label||'Codex')} · One turn</strong>
          <p class="stepHelp">${esc(CogProposal.policy())}. This can use your allowance. No tools or automatic retries.</p>
          <details open><summary>Exact request · ${view.bytes.toLocaleString()} bytes</summary>
          <pre id="smithWritingPrompt" tabindex="0"></pre></details>
          <details><summary>Response format</summary><pre tabindex="0">${esc(json(view.schema))}</pre></details>
          <div class="row wrap">${button('smithWritingCancel','Keep editing')+button('smithWritingSend','Send one turn','primary')}</div>`;
        $('smithWritingPrompt').textContent=view.prompt;
        click('smithWritingCancel',()=>{reset();refresh();status('No new request sent.');field.focus();});
        click('smithWritingSend',()=>send(a));
        status('Check the full request before sending.');
        if(startHere&&context.ready()&&document.activeElement===field)focus();
      }catch(e){reset();status(e.message,true);}
      finally{busy=false;refresh();}
    };
    async function send(revision){
      const a=ticket;
      if(!shown()||panel.hidden||busy||!a||a.request!==revision.request)return;
      if(!context.ready()||!matches(a)||$('smithWritingPrompt').textContent!==a.view.prompt){reset();refresh();return stale();}
      if(inflight)return status('Another Smith request is in progress. Check Inbox or wait before sending.',true);
      const {view}=a,id=view.ticket.split('.')[0];
      const data={...a.request,ticket:view.ticket,material:view.material,confirmed:true,longRequest:!!longRequestCount(a.intent)};
      reset();busy=true;received=null;suggestion.hidden=true;replacement.value='';refresh();
      const job=inflight={id,context,writing:session};
      const timer=StudioWait.start($('smithWritingClock'),'Waiting for Smith');
      side.notify(id,'waiting');
      status('You can set this draft aside while Smith writes.');
      if(!panel.hidden)field.focus();
      try{
        const result=await BuilderFixes.submit(data,0,()=>matches(a),api,timer,false);
        if(!matches(a)){
          if(shown()){stale();side.notify(id,'error');}
          return;
        }
        if(result?.base!==view.base||result.material!==view.material)
          throw Error('The reply does not match the request. Review it again.');
        const value=result.answer?.replacement;
        if(typeof value!=='string'||!value.trim()||value===text||/[\r\0\uD800-\uDFFF]/u.test(value)||
            Object.keys(result.answer).length!==1)throw Error('Smith did not return a usable change.');
        replacement.value=value;received=a;suggestion.hidden=false;
        side.notify(id,'ready');
        if(context.ready()&&document.activeElement===field)focus();
      }catch(e){
        const hold=e.providerHold||e.code;
        if(holds.includes(hold)&&same(a.provider,providerChoice)){
          providerChoice.hold=hold;updateComposer(false);
        }
        if(!shown())return;
        status((context.valid()?e.message:'The selection changed.')+' No changes applied. No automatic retry.',true);
        side.notify(id,'error');
      }finally{
        timer.stop();
        if(inflight===job)inflight=null;
        busy=false;refresh();
      }
    }
    refresh();focus();
  }
  globalThis.SmithWriting={open:write,close:closeWriting,resume:()=>writing?.resume()};
  function returnToQuestion(id){
    if(inflight?.id===id&&inflight.writing){
      if(writing===inflight.writing&&inflight.context.valid())writing.resume();
      return;
    }
    if(inflight?.id===id&&inflight.context.valid()&&!$('modal').open)open();
  }
  return {open,returnToQuestion};
})();
