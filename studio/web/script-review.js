'use strict';
// Displaying a graph, an Inbox entry or a preview never launches a process.
const ScriptReview=(()=>{
  const control=/[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/g;
  const visible=value=>value.replace(control,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'));
  const literal=value=>visible(JSON.stringify(value));
  const bytes=value=>new TextEncoder().encode(value).length;
  const kind=t=>t.mode==='api'?'api':'program';
  const label=t=>kind(t)==='api'?'API call':'Script';
  const matches=(data,t)=>data?.id===t.id&&data.states[t.node]?.status==='waiting'&&
    data.states[t.node].token===t.token&&data.trace?.[t.node]?.kind===kind(t);
  function problem(data,t){
    if(!matches(data,t)) return 'This request has changed. Check the latest step.';
    if(data.needsBaseline||data.needsRecovery||data.replayBlocked?.length)
      return 'Review the recovery message for this run first.';
    if(data.status==='paused') return 'Resume the run first. The '+label(t)+' still needs your approval.';
    if(data.status==='limited') return 'Review the attempt limit in Runs first.';
    if(data.accessConnected===false) return 'Reconnect the selected Agent resources in Runs first.';
    if(data.status==='uncertain'||Object.values(data.states).some(s=>s.status==='uncertain'))
      return 'Check the uncertain attempt in Runs first. It may already have made changes.';
    if(data.workerSettling||!['waiting','failed'].includes(data.status)||
        Object.values(data.states).some(s=>s.status==='running'))
      return 'Other work is finishing. Review the '+label(t)+' when the run settles.';
    return '';
  }
  function show(view){
    const language=view.language==='python'?'Python':'Bash';
    const clean=visible(view.source);
    const inputs=view.argv.length?'<h4>Arguments · '+view.argv.length+'</h4><div id="scriptArgs"></div>':'<small>No arguments</small>';
    modal('Review '+language+' Script','<div id="scriptReview"><div id="scriptBody">'+
      '<strong id="scriptTarget"></strong><small>'+esc(view.node)+' · Attempt '+view.attempt+' · '+esc(view.id.slice(0,8))+'</small>'+
      '<p class="scriptWarning">This code runs as you. It can change files and use the network. '+
      'Other processes can see arguments. HOME and the working folder are temporary.</p>'+
      (view.destination?notice({destinations:[{...view.destination,node:view.node,blocked:true}]},null):'')+
      '<h4>Code</h4>'+(clean!==view.source?'<p class="bad">Hidden control characters appear as Unicode escapes. Check the exact text below.</p>':'')+
      '<pre id="scriptSource" tabindex="0" dir="ltr" aria-label="Code"></pre>'+
      '<small>Timeout · '+view.timeout+' s &nbsp; Output · '+esc(view.out)+' up to '+view.maxBytes.toLocaleString()+' bytes</small>'+
      '<h4>Standard input · '+bytes(view.stdin).toLocaleString()+' bytes</h4>'+
      '<pre id="scriptInput" tabindex="0" dir="ltr" aria-label="Standard input"></pre>'+inputs+
      '<details><summary>Exact text and input versions</summary><p>Quotes show the boundaries of each string. Backslashes show escapes.</p>'+
      '<pre id="scriptExact" tabindex="0" dir="ltr"></pre></details></div>'+
      '<div class="scriptFoot"><p id="scriptNotice" role="status">After success, the run can continue with its existing permissions.</p>'+
      '<div class="row wrap">'+button('scriptLater','Back to run','quiet')+
      '<span class="grow"></span>'+button('scriptConfirm','Run once','primary')+'</div></div></div>');
    $('scriptTarget').textContent=visible(view.label);
    $('scriptSource').textContent=clean;
    $('scriptInput').textContent=view.stdin?visible(view.stdin):'Empty · 0 bytes';
    if(view.argv.length){
      // A single text node also keeps many tiny arguments inexpensive to inspect.
      const pre=document.createElement('pre');
      pre.dir='ltr';pre.tabIndex=0;
      pre.textContent=view.argv.map((arg,i)=>(i+1)+'  '+literal(arg)).join('\n');
      $('scriptArgs').append(pre);
    }
    $('scriptExact').textContent='Source    '+literal(view.source)+'\nstdin     '+literal(view.stdin)+
      '\nargv      '+literal(view.argv)+'\nGraph     '+view.graph+'\nVersions  '+literal(view.versions);
  }
  function bind(view){
    const apiCall=kind(view)==='api',confirm=apiCall?'apiSend':'scriptConfirm';
    const send=$(confirm),back=$('scriptLater'),message=$('scriptNotice');
    click('scriptLater',closeModal);
    if(!apiCall&&view.destination){
      send.disabled=true;
      message.textContent='This folder check stops the Script. The code and inputs are here for review.';
      return;
    }
    if(apiCall) click('apiRefresh',async()=>{
      if(acting||send!==$(confirm)) return;
      const {id,node,token,mode}=view;
      if($('apiSecret')) $('apiSecret').value='';
      closeModal();
      await review({id,node,token,mode});
    });
    click(confirm,async()=>{
      if(send.disabled||acting||send!==$(confirm)) return;
      const reason=problem(run,view);
      if(reason||run.events.at(-1).seq!==view.expected){
        send.disabled=true;message.textContent=reason||'This run changed. Review the current step again.';return;
      }
      let credential={};
      if(apiCall){
        try{credential=ApiReview.takeSecret($('apiSecret'));}
        catch(e){message.textContent=e.message;return;}
      }
      send.disabled=true;
      message.textContent='Saving your decision…';
      acting=true;clearTimeout(polling);readSequence++;
      const {id,node,expected,token,ticket,material}=view;
      let queued=false;
      try{
        await api(kind(view)+'-run',{id,node,expected,token,ticket,material,confirmed:true,...credential});
        queued=true;
        if(send===$(confirm)) closeModal();
      }catch(error){
        // A lost response can follow a durable claim. Never resend that ticket.
        if(send===$(confirm)){
          message.textContent=apiCall?'Check the service and the run before sending again. The request may have been processed.':
            'Check the run before trying again. '+error.message;
          send.hidden=true;back.focus();
        }else notify('Check the '+label(view)+' in Runs before trying again.');
      }finally{
        delete credential.secret;
        acting=false;
        if(run?.id===id){
          if(queued) RunInspector.start();
          try{await refreshRun();}
          finally{if(run?.id===id) schedule(true);}
        }
      }
    });
    $('scriptBody').scrollTop=0;
    $('heading').tabIndex=-1;$('heading').focus({preventScroll:true});
  }
  async function review(ticket,fromInbox=false){
    if(acting||$('modal').open) return;
    if(fromInbox){
      let accepted=false;
      await openRun(ticket.id,data=>{
        if($('modal').open||!matches(data,ticket)) return false;
        return accepted=true;
      });
      if($('modal').open) return;
      if(!accepted||!matches(run,ticket)) throw Error('This '+label(ticket)+' request changed. Check Inbox again.');
      if(runNode!==ticket.node) RunInspector.move(ticket.node);
    }else await refreshRun();
    if($('modal').open||run?.id!==ticket.id||runNode!==ticket.node) return;
    const reason=problem(run,ticket);
    if(reason){notify(reason);return;}
    const {id,node,token}=ticket, expected=run.events.at(-1).seq;
    const view=await api(kind(ticket)+'-preview',{id,node,token,expected});
    if($('modal').open||!matches(run,ticket)||runNode!==node||run.events.at(-1).seq!==expected) return;
    if(view.id!==id||view.node!==node||view.token!==token||view.expected!==expected||view.graph!==run.digest)
      throw Error('The '+label(ticket)+' preview changed. Check the current run.');
    if(kind(ticket)==='api') ApiReview.show(view,visible,bytes);
    else show(view);
    bind({...view,mode:kind(ticket)});
  }
  function counts(plan){
    return esc(plan.expanded)+' step'+(plan.expanded===1?'':'s')+' · '+esc(plan.turns)+
      ' planned model call'+(plan.turns===1?'':'s')+' before retries or revisions';
  }
  function notice(plan,definition){
    return (plan.destinations||[]).map(row=>{
      const title=definition?.nodes.find(n=>n.id===row.node)?.label;
      return '<section class="scriptDestination">'+
        '<strong>'+(row.blocked?'Folder unavailable for ':'Check the folder if this step runs · ')+'<bdi>'+esc(title||row.node)+'</bdi></strong>'+
        '<small>'+esc(row.node)+' · Python · Line '+esc(row.line)+'</small>'+
        '<p>'+esc(row.message)+'</p>'+
        (row.source?'<p>For a text copy, use <b>Run to here</b> at <bdi>'+esc(row.source)+'</bdi>'+
          (row.approval?' before '+esc(row.approval):'')+'. After completion, use <b>Outputs → Save &amp; show in Finder</b>. '+
          'The .txt file is source text only. Delivery and later approvals stay open.</p>':
          '<p>'+esc(row.fix)+'</p>')+'</section>';
    }).join('');
  }
  function blocked(plan,definition,canEdit,current){
    const first=plan.destinations.find(d=>d.blocked);
    const inspect=canEdit&&definition.nodes.some(n=>n.id===first.node);
    const through=canEdit&&first.source&&definition.nodes.find(n=>n.id===first.source);
    modal('Check the output destination',
      '<p>Nothing started. '+counts(plan)+'.</p>'+
      notice(plan,definition)+
      (through?'<p>Review a separate run through <bdi>'+esc(through.label)+'</bdi>. Check its steps, inputs and permissions before starting. It will not reuse earlier results.</p>':'')+
      '<div class="row wrap deliveryOptions">'+button('deliveryBack','Back','quiet')+
        (inspect?button('deliveryInspect','Inspect Script','raised'):'')+
        (through?button('deliverySource','Review text-only run','primary'):'')+'</div>');
    click('deliveryBack',closeModal);
    const valid=()=>current()&&!locked&&!snapshot&&!CycleEditor.active()&&!parents.length&&!repair&&same(definition,graph);
    if(inspect)click('deliveryInspect',()=>{
      if(!valid())throw Error('The workflow changed. Open Run again.');
      closeModal();selectMatch(first.node);
    });
    if(through)click('deliverySource',()=>{
      if(!valid())throw Error('The workflow changed. Open Run again.');
      closeModal();
      return showRunSheet(copy(definition),null,{id:through.id,current:valid,textOnly:true,originalCounts:counts(plan)});
    });
  }
  return {review,problem,notice,blocked,counts};
})();
