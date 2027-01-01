'use strict';

window.ProviderHold=(()=>{
  function message(state){
    switch(state?.reason){
      case 'busy': return 'Another check is in progress. Wait a moment, then reopen Settings.';
      case 'account': return 'Studio could not confirm the account. Check which personal account you used in Codex.';
      case 'balance_changed': return 'The account or credit balance changed. Check your Codex usage and credits for this time.';
      case 'reserve': return 'Your included allowance reached the reserve. Edit the reserve for future turns or wait for the next reset.';
      case 'allowance': return 'Studio could not confirm enough included usage. Check the usage limits and reset time in Codex.';
      default: return state?.status==='stopped'
        ? 'This session stopped. Review the result in Studio and check your Codex usage.'
        : 'Studio could not verify the record. Keep the hold in place and reopen Settings to check again.';
    }
  }
  const validTime=value=>Number.isSafeInteger(value)&&value>0&&value<1e11;
  function comparable(state,result){
    return result?.status==='compared'&&validTime(result.savedAt)&&result.savedAt===state.savedAt&&
      validTime(result.checkedAt)&&result.checkedAt>=Math.max(state.at,state.savedAt)&&
      Number.isInteger(result.reserve)&&result.reserve>=0&&result.reserve<=99&&
      (result.usedPercent===undefined||(Number.isFinite(result.usedPercent)&&
        result.usedPercent>=0&&result.usedPercent<=100));
  }

  async function mount(el,afterChange,viewRuns){
    const section=document.createElement('section');
    section.className='providerHold';
    section.setAttribute('aria-label','Review previous Codex turn');
    el.replaceChildren(section);
    el.hidden=false;
    const active=()=>el.contains(section)&&el.isConnected;
    function add(tag,text,parent=section,cls=''){
      const item=document.createElement(tag);
      item.textContent=text;
      if(cls) item.className=cls;
      parent.append(item);
      return item;
    }
    function stamp(parent,epoch){
      const date=new Date(epoch*1000);
      const time=add('time',date.toLocaleString(undefined,{
        year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',second:'2-digit',timeZoneName:'short'
      }),parent);
      time.dateTime=date.toISOString();
    }
    function recovery(){
      const help=add('details','',section,'holdHelp');
      add('summary','What if I can’t verify it?',help);
      add('p','Keep the hold. Do not retry or claim you verified the result.',help);
      const steps=add('ol','',help);
      add('li','In Runs, open the step and check Log and Output around the time above. For a request to Smith, look for the reply in the conversation.',steps);
      add('li','If a retry was blocked, select the failed step in Runs and choose Review permanent hold. It preserves the unknown result and keeps Codex blocked. You can also leave this decision for later.',steps);
      add('li','Check usage and credits in your personal Codex account. A matching time or balance alone cannot prove what happened.',steps);
      add('p','Studio blocks Codex requests. A due schedule that needs Codex pauses when Studio checks it. You can still use Try safely or run local-only Cycles.',help);
      if(!viewRuns) return;
      const link=add('button','View runs',help);
      link.type='button';
      add('small','Closes Settings and shows the local list. Press ⌘, to return to Settings.',help);
      const note=add('p','',help);
      note.setAttribute('role','status');
      link.onclick=()=>{
        if(!active()||!section.contains(link)||!help.open) return;
        if(section.querySelector('.holdCompare button:disabled, .holdReview input:disabled')){
          note.textContent='Wait for the current check to finish.';
          return;
        }
        note.textContent=viewRuns()||'';
      };
    }
    function disclosure(parent,state,disableCompare){
      const review=add('details','',parent,'holdReview');
      add('summary','Only if you verified the exact result',review);
      add('p','If the result, usage or credit change is uncertain, leave this closed. An account match cannot confirm the outcome.',review);
      const label=add('label','',review);
      const check=add('input','',label);
      check.type='checkbox';
      check.checked=false;
      add('span','I verified the result of this exact turn and checked its usage and credits in my Codex account.',label);
      add('small','Studio checks the account again before clearing this hold. It will not retry the request, resume a run or mark work successful.',review);
      const button=add('button','Record review and clear hold',review);
      button.type='button';
      button.disabled=true;
      let submitted=false;
      review.ontoggle=()=>{
        if(!review.open&&!submitted){
          check.checked=false;
          button.disabled=true;
        }
      };
      check.onchange=()=>{button.disabled=submitted||!check.checked;};
      button.onclick=async()=>{
        if(submitted||review.open===false||!check.checked||!active()||!section.contains(button)) return;
        submitted=true;
        disableCompare?.();
        check.disabled=button.disabled=true;
        button.textContent='Recording review…';
        let result;
        try{result=await api('provider-ack',{ticket:state.ticket,confirmed:true});}
        catch(error){result={status:'unavailable',reason:error?.code};}
        if(!active()||!section.contains(button)) return;
        render(result,true);
        if(result?.status==='clear'){
          try{await afterChange?.();}
          catch{if(active()) add('p','Reopen Settings to refresh the account status.');}
        }
      };
    }
    function comparePanel(state){
      const panel=add('div','',section,'holdCompare');
      add('strong','Saved account reference',panel);
      stamp(panel,state.savedAt);
      add('p','Compare the signed-in account and credit balance with this saved reference. This read-only check sends no prompt and leaves the hold in place.',panel);
      const button=add('button','Compare account now',panel);
      button.type='button';
      const report=add('div','',panel,'holdReport');
      report.setAttribute('role','status');
      report.setAttribute('aria-atomic','true');
      const controls=add('div','');
      let busy=false,recording=false;
      button.onclick=async()=>{
        if(busy||recording||!active()||!section.contains(button)) return;
        busy=button.disabled=true;
        controls.replaceChildren();
        report.replaceChildren();
        add('p','Checking the current account…',report);
        let result;
        try{result=await api('provider-compare',{ticket:state.ticket});}
        catch(error){result={status:'unavailable',reason:error?.code};}
        if(!active()||!section.contains(button)) return;
        busy=button.disabled=false;
        button.textContent='Compare again';
        report.replaceChildren();
        if(!comparable(state,result)){
          add('strong','Current account unverified',report);
          add('p',message(result),report);
          return;
        }
        const match=result.match===true&&['ok','reserve','allowance'].includes(result.reason);
        const differs=result.match===false||result.reason==='balance_changed';
        add('strong',differs?'Account or balance changed':match?'Account and balance match now':'Current account unverified',report);
        stamp(report,result.checkedAt);
        add('p','This comparison cannot show whether the earlier turn finished or what it cost.',report);
        const usage=result.usedPercent===undefined?'Usage unavailable':result.usedPercent+'% used';
        add('small',usage+' · Reserve setting '+result.reserve+'%',report,'holdReserve');
        if(!match){
          add('p',message(result),report);
          return;
        }
        if(result.reason!=='ok'){
          add('p',message(result),report);
          return;
        }
        if(state.canAcknowledge===true||state.canAcknowledge===undefined){
          disclosure(controls,state,()=>{recording=button.disabled=true;});
        }
      };
    }
    function interrupted(){
      add('h3','A Codex request was interrupted');
      add('p','Studio stopped waiting before it could confirm the result or usage. This can block other requests, even in a different graph.');
      const report=add('div','',section,'holdReport');
      const retry=add('button','Check again');
      retry.type='button';
      let busy=false;
      async function check(){
        if(!active()||busy) return;
        busy=true;
        retry.hidden=true;
        report.replaceChildren();
        const pending=add('p','Checking for other Clauck windows and workers…',report);
        pending.setAttribute('role','status');
        const wait=globalThis.StudioWait?.start(pending,'Checking on this Mac…');
        let item;
        try{
          item=await api('manual-preview',{});
          if(!active()) return;
          const clients=item?.clients;
          if(item?.phase!=='sending'||!Number.isSafeInteger(item.attempts)||item.attempts<2||
              !/^[0-9a-f]{64}$/.test(item.ticket)||!/^[0-9a-f]{64}$/.test(item.reference)||
              !validTime(item.expiresAt)||typeof clients?.complete!=='boolean'||
              !['apps','workers','schedulers'].every(k=>Number.isSafeInteger(clients[k])&&clients[k]>=0))
            throw Error();
        }catch(error){
          if(active()){
            report.replaceChildren();
            add('p','Studio could not check this interruption. Let active work finish, then check again. If the hold has changed, reopen Settings.',report).setAttribute('role','alert');
            retry.hidden=false;
          }
          return;
        }finally{wait?.stop();busy=false;}
        report.replaceChildren();
        const c=item.clients;
        if(!c.complete||c.apps||c.workers||c.schedulers||item.canConfirm!==true){
          add('strong',c.complete?'Other Clauck clients need attention':'The local check was incomplete',report);
          if(c.apps) add('p','Close other copies of Clauck Studio ('+c.apps+'). Keep this one open.',report);
          if(c.workers) add('p','Let other Clauck workers finish or close their clients ('+c.workers+').',report);
          if(c.schedulers) add('p','Pause any loaded Clauck schedulers ('+c.schedulers+') before continuing.',report);
          if(!c.complete) add('p','Keep this copy open in Applications. Wait for other Clauck activity to finish, then check again.',report);
          retry.hidden=false;
          return;
        }
        add('strong','Continue with new requests only',report);
        add('p','Leave this result and its usage permanently unknown. Studio saves the evidence. A new attempt at this step requires a separate decision. Earlier holds and model schedules stay blocked.',report);
        const label=add('label','',report);
        const box=add('input','',label);
        box.type='checkbox';
        box.checked=false;
        add('span','I closed other Clauck clients. My personal account is unchanged, with zero credits and auto-reload off.',label);
        const submit=add('button','Allow future requests…',report);
        submit.type='button';
        submit.disabled=true;
        box.onchange=()=>{submit.disabled=busy||!box.checked;};
        add('small','Confirm on this Mac. Nothing is sent now. Close this window to leave the hold in place.',report);
        const details=add('details','',report,'holdHelp');
        add('summary','How Studio protects this request',details);
        add('p','Local reservation '+item.attempts+' · '+item.reference.slice(0,12)+'. This record alone does not identify a graph or prove what Codex received. The local check found no other recognized clients.',details);
        add('p','Keep credits at zero and auto-reload off. Studio checks the account and included allowance before new requests. Codex has no per-request credit lock.',details);
        submit.onclick=async()=>{
          if(busy||!active()||!section.contains(submit)||!box.checked||submit.disabled) return;
          busy=box.disabled=submit.disabled=true;
          const stateLine=add('p','Waiting for confirmation on this Mac…',report);
          stateLine.setAttribute('role','status');
          const pending=globalThis.StudioWait?.start(stateLine,'Waiting for confirmation…');
          let saved=false;
          try{
            if(Date.now()>=item.expiresAt*1000) throw Error();
            const decision=await api('manual-record',{ticket:item.ticket,clientsClosed:true,outcomeUnknown:true,
              noReplay:true,futureOnly:true,zeroCredits:true});
            if(!active()) return;
            saved=decision?.reference===item.reference&&decision.attempts===item.attempts&&decision.phase==='enabled'&&
              decision.outcome==='unknown'&&decision.usage==='unknown';
            if(!saved) throw Error();
            const fresh=await api('provider-hold',{});
            if(!active()) return;
            if(fresh?.retiredUnknown!==true||fresh.manualPhase!=='enabled') throw Error();
            render(fresh);
            add('p','Ready for new requests. Nothing was sent or retried.').setAttribute('role','status');
            afterChange?.(fresh);
          }catch{
            if(!active()) return;
            report.replaceChildren();
            add('p',saved?'The decision was recorded. Reopen Settings to check current access.':
              'Confirmation did not finish or the local record changed. Check again before continuing. No request was sent.',report).setAttribute('role','alert');
            retry.hidden=false;
            retry.focus?.();
          }finally{pending?.stop();busy=false;}
        };
      }
      retry.onclick=check;
      check();
    }
    function render(state,submitted=false){
      section.replaceChildren();
      if(state?.status==='clear'){
        if(!submitted){el.hidden=true;return;}
        add('p','Review recorded. No turn was sent or retried.').setAttribute('role','status');
        return;
      }
      if(state?.status==='pending'&&state.retiredUnknown===true&&state.manualPhase==='sending'){
        interrupted();
        return;
      }
      if(state?.retiredUnknown===true&&state.manualPhase==='enabled'){
        add('h3','Codex for new work');
        add('p','You can use Smith and start new runs. Studio checks your personal account, included usage and zero credit balance before each request.');
        add('strong','Keep auto-reload off');
        add('p','Do not add credits or switch accounts while a turn runs. Codex does not offer a per-request spending lock.');
        const prior=add('details','');
        add('summary','What stays on hold',prior);
        add('p','The earlier result is permanently unknown. The original evidence stays intact. Earlier requests and scheduled model work cannot resume through this route.',prior);
        return;
      }
      add('h3','Codex is on hold');
      if(state?.status!=='pending'){
        add('p',message(state));
        return;
      }
      if(!validTime(state.at)||typeof state.ticket!=='string'||!state.ticket.trim()){
        add('p',message());
        return;
      }
      if(state.retiredUnknown===true){
        add('strong','Earlier result permanently unknown');
        if(state.manualPhase){
          add('p',state.manualPhase==='test-ready'?'The separate test has not completed. Manual requests are still blocked.':
            state.manualPhase==='tested'?'The one-use test completed. Permission for new requests was not granted.':
            'Studio cannot confirm a settled result for the new route. Check the latest run before doing anything else.');
          return;
        }
        add('p','That attempt cannot run again. This decision did not grant any new use of Codex. Model schedules remain on hold.');
        return;
      }
      const attempt=add('div','',section,'holdAttempt');
      add('strong','Earlier turn · outcome unknown',attempt);
      stamp(attempt,state.at);
      add('p','This turn may have used allowance or credits. Keep the hold unless you can verify the exact result and usage.');
      recovery();
      if(state.canCompare===true&&validTime(state.savedAt)){
        comparePanel(state);
      }else if((state.canCompare===undefined&&state.canAcknowledge===undefined)||
               (state.canCompare===false&&state.canAcknowledge===true)){
        disclosure(section,state);
      }else{
        add('p','Studio has no verified account reference for this turn. Leave it on hold.');
      }
      add('small','Closing this window or changing the reserve leaves the hold in place.',section,'holdDefault');
    }
    add('p','Checking the local turn record…').setAttribute('role','status');
    let state;
    try{state=await api('provider-hold',{});}
    catch{state={status:'unavailable'};}
    if(active()) render(state);
    return state;
  }
  return {mount};
})();
