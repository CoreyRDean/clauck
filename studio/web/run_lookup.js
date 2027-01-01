'use strict';
// Deliberate local search. No query storage or eligibility changes on a match.
const RunLookup=(()=>{
  function current(row,data){
    return data.id===row.id&&data.digest===row.digest&&data.status===row.status&&
      data.events?.at(-1)?.seq===row.seq&&!data.needsBaseline&&!data.needsRecovery&&
      (!row.correction||row.correction.id===data.forkParent?.id&&
        JSON.stringify(row.correction.changed)===JSON.stringify(data.forkParent.changed));
  }
  function open(){
    modal('Find by input',
      '<div id="inputLookup"><label for="lookupValue">Exact starting value</label>'+
      '<div class="lookupQuery"><textarea id="lookupValue" rows="1" placeholder="Booking ID or other text" '+
      'aria-describedby="lookupHint" spellcheck="false" autocomplete="off" autocorrect="off" autocapitalize="off"></textarea>'+
      button('lookupGo','Find','primary')+'</div>'+
      '<p id="lookupHint">Enter a complete text input, including spaces and capitalization. Studio checks local runs only.</p>'+
      '<div id="lookupInfo" role="status"></div><div id="lookupRows"></div></div>');
    const input=$('lookupValue'),go=$('lookupGo'),info=$('lookupInfo'),rows=$('lookupRows');
    let revision=0,opening=0;
    function live(stamp){
      return input.isConnected&&$('modal').open&&stamp===revision;
    }
    function reset(){
      revision++;
      go.disabled=!input.value.trim();
      go.removeAttribute('aria-busy');
      info.textContent='';
      rows.replaceChildren();
    }
    function item(row,i){
      const receipt=row.approval;
      const decision=receipt?'<strong class="lookupApproved">Approved text</strong>':
        '<strong>'+esc(({waiting:'Waiting for input',rejected:'Rejected',completed:'Completed',failed:'Failed'})[row.status]||row.status)+'</strong>';
      const more=receipt?'Decision #'+esc(String(receipt.seq))+' · '+esc(receipt.label):row.status==='completed'?
        'Open the run to check its decisions.':'';
      return '<section class="lookupMatch"><div class="lookupMeta">'+decision+
        '<small>'+esc(new Date(row.when*1000).toLocaleString())+'</small></div>'+
        '<h3 dir="auto">'+esc(row.name)+'</h3>'+(row.version?'<small>v'+esc(row.version)+'</small>':'')+'<p>Matched '+esc(row.inputs.join(', '))+'</p>'+
        (row.correction?'<p>Correction of <span class="mono">'+esc(row.correction.id.slice(0,10))+
          '</span> · Changed '+esc(row.correction.labels.join(', '))+'</p>':'')+
        (more?'<p>'+more+'</p>':'')+
        (row.exception?'<p class="bad">This run continued past failed checks. Open the run to review those decisions.</p>':'')+
        '<div class="lookupControls">'+(receipt?button('lookupRead'+i,'Read approved text'):'')+
        button('lookupOpen'+i,'Open run','link')+'<small class="mono" title="'+esc(row.id)+'">'+esc(row.id.slice(0,10))+'</small></div>'+
        '<div id="lookupDetail'+i+'" class="lookupDetail"></div><p id="lookupMessage'+i+'" class="bad" role="alert"></p></section>';
    }
    function bind(row,i,stamp,value){
      const openButton=$('lookupOpen'+i),message=$('lookupMessage'+i),detail=$('lookupDetail'+i);
      openButton.setAttribute('aria-label','Open run '+row.id.slice(0,10));
      click(openButton.id,async()=>{
        const token=++opening;
        message.textContent='';openButton.setAttribute('aria-busy','true');
        try{
          await openRun(row.id,data=>{
            if(!live(stamp)||token!==opening||tab!=='runs'||snapshot)return false;
            if(!current(row,data)){
              message.textContent='This run changed. Search again to see the latest record.';
              return false;
            }
            closeModal();
            return true;
          });
        }catch{
          if(live(stamp)&&token===opening) message.textContent='Could not open this run. Search again.';
        }finally{openButton.removeAttribute('aria-busy');}
      });
      if(!row.approval)return;
      const read=$('lookupRead'+i);
      read.setAttribute('aria-expanded','false');
      read.setAttribute('aria-controls',detail.id);
      click(read.id,async()=>{
        if(read.hasAttribute('aria-busy'))return;
        message.textContent='';
        if(detail.firstChild){
          detail.replaceChildren();
          read.setAttribute('aria-expanded','false');
          read.textContent='Read approved text';
          return;
        }
        read.setAttribute('aria-busy','true');
        try{
          const result=await api('find-input',{id:row.id,value,checkpoint:row.checkpoint});
          if(!live(stamp))return;
          if(result.version!==row.approval.version||result.node!==row.approval.node||
             result.seq!==row.approval.seq||result.field!==row.approval.field||typeof result.text!=='string')throw Error();
          detail.innerHTML='<pre dir="auto" tabindex="0" aria-label="Exact approved text"></pre>'+
            '<small>'+(result.field!==null?'Field “'+esc(result.field)+'” in the approved record. ':'')+
            'This decision covers the saved text. Check delivery separately.</small>';
          detail.firstChild.textContent=result.text;
          read.setAttribute('aria-expanded','true');
          read.textContent='Hide text';
          if(read===document.activeElement)detail.firstChild.focus();
        }catch{
          if(live(stamp))message.textContent='Could not verify this exact copy. Search again.';
        }finally{read.removeAttribute('aria-busy');}
      });
    }
    async function search(){
      if(go.disabled)return;
      reset();
      const value=input.value,stamp=revision;
      go.disabled=true;go.setAttribute('aria-busy','true');
      info.textContent='Checking local runs…';
      try{
        const {matches,incomplete}=await api('find-input',{value});
        if(!live(stamp))return;
        const approved=matches.filter(m=>m.approval);
        const summary=matches.length?matches.length+' matching run'+(matches.length===1?'':'s')+' · '+
          approved.length+' with approved text':'No exact matches in the runs checked.';
        info.innerHTML='<p>'+esc(summary)+'</p>'+
          (matches.length>1&&approved.length<2?'<p>Which run do you mean? Check its version and decision.</p>':'')+
          (incomplete?'<p class="lookupCaution">Some records could not be checked. Results may be incomplete.</p>':'')+
          (approved.length>1?'<p class="lookupCaution">More than one approval matches. Which run and version do you mean? Check both before choosing.</p>':'');
        rows.innerHTML=matches.map(item).join('');
        matches.forEach((row,i)=>bind(row,i,stamp,value));
      }catch{
        if(live(stamp)){
          rows.replaceChildren();
          info.textContent='Could not search local records. Try again.';
        }
      }finally{
        if(live(stamp)){go.disabled=false;go.removeAttribute('aria-busy');}
      }
    }
    input.oninput=reset;
    input.onkeydown=e=>{
      if(e.key==='Enter'&&!e.isComposing&&!e.shiftKey&&!e.metaKey&&!e.ctrlKey&&!e.altKey){
        e.preventDefault();search();
      }
    };
    click('lookupGo',search);
    reset();input.focus();
  }
  function delta(plan,compare){
    const list=items=>'<ul>'+items.map(k=>'<li>'+esc(plan.labels[k])+
      ' <small class="mono">'+esc(k)+'</small></li>').join('')+'</ul>';
    const gates=plan.decisions.map(k=>{
      const status=compare?run.states[k]?.status:null;
      const state=({completed:'Approved',rejected:'Rejected',waiting:'Waiting for a decision',failed:'Failed',cancelled:'Cancelled'})[status];
      return '<div>'+esc(plan.labels[k])+' <small class="mono">'+esc(k)+'</small>'+
        (compare?' · '+esc(state||'No decision'):'')+'</div>';
    }).join('');
    const copy=(label,text)=>'<div><small>'+label+'</small><pre tabindex="0" dir="auto">'+esc(JSON.stringify(text))+'</pre></div>';
    return '<div class="inputDelta">'+plan.changed.map(v=>
      '<section><h3>'+esc(v.label)+(plan.changed.some(t=>t!==v&&t.label===v.label)?
        ' <small class="mono">'+esc(v.key)+'</small>':'')+'</h3>'+
      '<div class="deltaValues">'+copy('Original',v.before)+copy(compare?'Correction':'Proposed',v.after)+'</div></section>').join('')+
      (plan.stopped.length?'<p>Original stop · '+esc(plan.stopped.map(k=>plan.labels[k]).join(', '))+'</p>':'')+
      (gates?'<div class="deltaGate"><strong>'+(compare?'Decisions on this copy':'Needs its own approval')+'</strong>'+gates+'</div>':'')+
      (plan.keptDecisions.length?'<div>Approvals kept in the original'+list(plan.keptDecisions)+'</div>':'')+
      '<details><summary>Affected steps · '+plan.rerun.length+'</summary>'+list(plan.rerun)+'</details>'+
      (plan.unchanged.length?'<details><summary>Unchanged in the original · '+plan.unchanged.length+'</summary>'+
        list(plan.unchanged)+'</details>':'')+
      (plan.recorded.length?'<details><summary>Reused values · '+plan.recorded.length+'</summary>'+
        plan.recorded.map(v=>'<p>'+esc(v.source)+' · '+esc(v.version.slice(0,12))+'</p><pre tabindex="0" dir="auto">'+
          esc(v.value)+'</pre>').join('')+'</details>':'')+'</div>';
  }

  async function correct(compare=false,revise=false){
    const view=run,editor=snapshot,scope=epoch,rev=revision;
    if(!editor||acting||$('modal').open||!(compare?view.forkParent?.changed:view.correctInputs))return;
    const current=()=>editor===snapshot&&scope===epoch&&rev===revision&&!acting&&sameReplay(view,run);
    const live=button=>current()&&button.isConnected&&$('modal').open;
    let source=await api('read',{id:view.id,display:true,replayInputs:true});
    if(!current()||$('modal').open)return;
    if(!sameReplay(view,source)||!source.replayInputs)throw Error('The run changed. Refresh before reviewing it.');
    let starting={};
    if(compare){
      const link=source.forkParent;
      const changes=Object.fromEntries(link.changed.map(k=>[k,source.replayInputs[k]]));
      const plan=await api('fork-preview',{id:link.id,checkpoint:link.checkpoint,changes});
      if(!current()||$('modal').open)return;
      if(plan.preview!==link.preview)throw Error('Cannot verify the correction. Refresh this run.');
      if(!revise){
        modal('Compare inputs',delta(plan,true)+'<p>These changes apply only to this run. Check its decisions before using the result.</p>'+
          button('deltaDone','Done','primary'));
        click('deltaDone',closeModal);
        return;
      }
      if(!['failed','rejected'].includes(source.status)||replayProblem(source))return;
      source=await api('read',{id:link.id,display:true,replayInputs:true});
      if(!current()||$('modal').open)return;
      if(!source.correctInputs||source.id!==link.id||source.forkCheckpoint!==link.checkpoint||!source.replayInputs)
        throw Error('Open the original run and check its starting inputs.');
      starting=changes;
    }
    const problem=replayProblem(source);
    if(problem)throw Error(problem);
    const fields=source.graph.nodes.filter(n=>n.kind==='input'&&n.out==='text');
    const before=source.replayInputs;
    if(!fields.length||fields.some(n=>!Object.hasOwn(before,n.id)||typeof before[n.id]!=='string'))
      throw Error('Could not verify the starting text. Open the original run.');
    function edit(saved){
      modal('Correct starting inputs',
        (revise?'<p>These entries include the last correction. Change a value to prepare another correction of the original run. Both earlier runs stay available.</p>':
          '<p>Review the affected steps and decisions before creating a separate run. The original stays unchanged.</p>')+
        '<div class="inputDelta">'+fields.map((n,i)=>
          '<label for="deltaField'+i+'">'+esc(n.label)+(fields.some(t=>t!==n&&t.label===n.label)?
            ' <small class="mono">'+esc(n.id)+'</small>':'')+
          (n.config.required?' · Required':'')+'</label>'+
          '<textarea id="deltaField'+i+'" rows="2" spellcheck="false" autocorrect="off" autocapitalize="off" dir="auto"></textarea>').join('')+
        '<div class="lookupControls">'+button('deltaCancel','Cancel','link')+button('deltaReview','Review changes','primary')+'</div></div>');
      const review=$('deltaReview'),inputs=fields.map((n,i)=>{
        const el=$('deltaField'+i);
        el.value=before[n.id];
        const original=el.value; // Keep untouched CRLF text byte-for-byte.
        if(Object.hasOwn(starting,n.id))el.value=starting[n.id];
        const prior=el.value;
        el.value=Object.hasOwn(saved,n.id)?saved[n.id]:before[n.id];
        return {el,n,original,prior};
      });
      let token=0;
      function update(){
        token++;
        review.disabled=inputs.every(({el,original})=>el.value===original)||
          (revise&&inputs.every(({el,prior})=>el.value===prior))||
          inputs.some(({n,el})=>n.config.required&&!el.value.trim());
      }
      for(const {el} of inputs)el.oninput=update;
      update();
      click('deltaCancel',closeModal);
      click('deltaReview',async()=>{
        if(!live(review)||review.disabled)return;
        const changes=Object.fromEntries(inputs.filter(({el,original})=>el.value!==original).map(({n,el})=>[n.id,el.value]));
        const data={id:source.id,checkpoint:source.forkCheckpoint,changes},stamp=token;
        review.disabled=true;
        let plan;
        try{plan=await api('fork-preview',data);}
        catch(error){if(live(review)&&token===stamp){update();throw error;}return;}
        if(!live(review)||stamp!==token)return;
        show(data,plan);
      });
      inputs[0].el.focus();
    }
    function show(data,plan){
      modal('Review input correction',delta(plan,false)+
        '<p>The separate run waits for Continue. No model calls, original files or web access.</p>'+
        '<div class="lookupControls">'+button('deltaBack','Back','link')+button('deltaCreate','Create correction','primary')+'</div>');
      const create=$('deltaCreate'),back=$('deltaBack'),occurrence=crypto.randomUUID().replaceAll('-','');
      click('deltaBack',()=>{if(live(back)&&!back.disabled)edit(data.changes);});
      click('deltaCreate',async()=>{
        if(!live(create)||create.disabled)return;
        create.disabled=back.disabled=true;
        try{
          const result=await api('fork-stage',{...data,preview:plan.preview,occurrence});
          if(!live(create))return;
          if(result.id!==occurrence)throw Error('Could not verify the new run.');
          await openRun(result.id,()=>live(create));
          if(run?.id===occurrence&&create.isConnected&&$('modal').open)closeModal();
        }catch(error){
          if(live(create))throw Error(error.message+' Check Runs before trying again. This button reuses the same run ID.');
        }finally{create.disabled=back.disabled=false;}
      });
    }
    edit(starting);
  }
  return {open,correct};
})();
