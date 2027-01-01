'use strict';

window.CallRetry=(()=>{
  function summary(r){
    const states=Object.values(r.states);
    const completed=states.filter(s=>s.status==='completed').length;
    const skipped=states.filter(s=>s.status==='skipped').length;
    return 'Keep '+completed+' completed '+(completed===1?'step':'steps')+(skipped?' and '+skipped+' skipped':'')+'.';
  }
  function limit(b){
    if(!b) return 'This sends one new request.';
    const left=b.maximum-b.used;
    if(!left) return 'You used all '+b.maximum+' attempts. This step needs one more.';
    return left===1?'One attempt left. If later steps need more, you can add attempts in this run.':
      left+' attempts left. This step uses one.';
  }
  function mount(target,retry){
    const r=run, s=r.states[target], info=r.trace[target], held=r.retryReview.held;
    if(retry){retry.disabled=true;retry.remove();}
    const box=document.createElement('section');
    box.className='callRecovery';
    box.id='callRecovery';
    box.tabIndex=-1;
    box.setAttribute('aria-label','Recover this step');
    const why=s.error==='timeout'?'The call timed out.':s.error==='cancelled'?'You stopped this attempt.':'Studio lost contact with this call.';
    box.innerHTML='<div id="callAdvice" role="status"><strong>Continue from this step</strong>'+
      '<div class="mono">'+esc(target)+' · Attempt '+s.attempts+'</div><p>'+why+' Codex may have used your allowance.</p>'+
      '<p>'+summary(r)+' '+limit(r.callBudget)+'</p></div>'+
      '<div class="row wrap">'+button('reviewRetry','Review & retry…','primary')+button('recoverySettings','Codex settings')+'</div>';
    $('panel').querySelector(':scope > pre.bad')?.remove();
    $('panel').querySelector('.runMeter').before(box);
    click('recoverySettings',providerSettings);
    click('reviewRetry',()=>open(r,target,info.label||target,held));
  }

  async function open(source,node,label,held){
    if(acting||$('modal').open) return;
    const {id}=source,token=source.states[node].token,expected=source.events.at(-1).seq;
    const valid=()=>run?.id===id&&run.retryReview?.node===node&&run.events.at(-1).seq===expected&&
      run.states[node].status==='uncertain'&&run.states[node].token===token;
    if(!valid()) return notify('Refresh and review the current attempt.');
    if(held){
      modal('Review the interrupted call','<div class="stack"><strong>'+esc(label)+'</strong>'+
        '<p>'+summary(source)+' First, check your usage. You can leave the earlier result unknown. You’ll confirm a new attempt separately.</p>'+
        '<div id="retryHold"></div>'+button('retryLater','Later')+'</div>');
      click('retryLater',closeModal);
      const host=$('retryHold');
      const proceed=async fresh=>{
        if(!host.isConnected||!$('modal').open||fresh?.manualPhase!=='enabled') return;
        host.textContent='Checking this step again…';
        try{
          await refreshRun();
          if(!host.isConnected||!$('modal').open) return;
          if(!valid()||run.retryReview.held) throw Error('The run or hold changed. Refresh and review this step again.');
          closeModal();
          await open(run,node,label,false);
        }catch(e){if(host.isConnected) host.textContent=e.message;}
      };
      const current=await ProviderHold.mount(host,proceed);
      if(current?.manualPhase==='enabled') await proceed(current);
      return;
    }
    if(globalThis.AgentResources?.disconnected(run))
      return AgentResources.reconnect(run,()=>valid()&&open(run,node,label,false));
    modal('Retry this step','<div class="stack" id="retryScope"><p role="status">Verifying saved inputs and the attempt limit…</p></div>');
    const host=$('retryScope'),active=()=>host.isConnected&&$('modal').open;
    const ref={id,node,token,expected};
    try{
      const p=await api('retry-review',{phase:'preview',...ref});
      if(!active()) return;
      if(!valid()||p.node!==node||p.seq!==expected||p.attempt!==source.states[node].attempts||
        ![0,1].includes(p.add)||!p.ticket) throw Error('The run changed. Refresh and review the step again.');
      const prior=source.events.findLast(e=>e.node===node&&e.event==='started')?.workTools;
      const tools=source.workTools;
      const expired=prior&&((prior.files&&!tools?.files)||(prior.web&&!tools?.web));
      host.innerHTML='<strong>'+esc(label)+'</strong><p>'+summary(source)+
        ' Studio will send the saved inputs for this step once, then stop for your next decision.</p>'+
        '<p>'+limit(p.budget)+'</p>'+
        (expired?'<p>Some working file or search access expired. Open Agent tools to review it before retrying, or continue without it.</p>':'')+
        '<small>Attempt '+p.attempt+' · Event #'+p.unknown+
        ' · Result and usage still unknown</small>'+
        '<label class="row"><input type="checkbox" id="retryRisk">I checked for an earlier result and accept possible duplicate usage.</label>'+
        (p.add?'<label class="row"><input type="checkbox" id="retryExtra">Increase the run limit from '+p.budget.maximum+' to '+(p.budget.maximum+1)+'.</label>':'')+
        '<div class="row wrap">'+button('retryLater','Later')+(expired&&$('openWorkTools')?button('retryTools','Agent tools…'):'')+button('retryConfirm','Retry this step','primary')+'</div>'+
        '<small id="retryReport" role="status">Included usage only. Credit spending stays off.</small>';
      const confirm=$('retryConfirm'),risk=$('retryRisk'),more=$('retryExtra'),report=$('retryReport');
      const enable=()=>{confirm.disabled=!risk.checked||(p.add===1&&!more?.checked);};
      risk.onchange=enable;
      if(more) more.onchange=enable;
      enable();
      click('retryLater',closeModal);
      if($('retryTools')) click('retryTools',()=>{closeModal();$('openWorkTools')?.click();});
      click('retryConfirm',async()=>{
        if(confirm.disabled||!risk.checked||(p.add&&!more?.checked)||!active()||acting) return;
        confirm.disabled=risk.disabled=true;
        if(more) more.disabled=true;
        if(!valid()){report.textContent='This run changed. Refresh and review the step again.';return;}
        try{
          report.textContent='Starting one new attempt…';
          const result=await api('retry-review',{phase:'confirm',...ref,ticket:p.ticket,add:p.add,onlyThisStep:true,duplicateUsage:true});
          if(result?.id!==id||result?.node!==node||result.attempt!==p.attempt+1) throw Error('Refresh to check the result.');
          if(active()) closeModal();
          if(run?.id===id){await refreshRun();schedule(true);}
        }catch(e){
          if(active()) report.textContent=e.message+' Check the run before trying again.';
          if(run?.id===id) schedule(true);
        }
      });
      risk.focus();
    }catch(e){
      if(active()){host.textContent=e.message;host.setAttribute('role','alert');}
    }
  }
  return {mount};
})();
