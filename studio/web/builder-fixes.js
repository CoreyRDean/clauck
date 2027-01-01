'use strict';
// Only rejected graph replies can enter this loop. Every turn uses its own
// one-use preview and the original draft, path, pin and sharing choices.
globalThis.BuilderFixes=(()=>{
  const categories=new Set(['files','connections','definition','wiring','settings','fields','evidence','stdout']);
  const editor=globalThis.crypto?.getRandomValues?
    Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join(''):null;
  let credits=null, active=null;
  function budget(){
    const field=$('builderFixLimit');
    if(!field||!field.value.trim()||!Number.isSafeInteger(Number(field.value))||Number(field.value)<0)
      return 0;
    return Number(field.value);
  }
  function summary(n=budget()){
    return n?'Up to '+n+' extra '+(n===1?'turn':'turns')+' for fixes':'Local fixes only';
  }
  function sync(use,held,provider){
    const field=$('builderFixLimit'),hint=$('builderFixHint');
    if(!field||!hint) return;
    if(credits!==!!provider.credits){
      credits=!!provider.credits;
      field.value=credits?'0':'2';
    }
    $('builderFixPolicy').hidden=hint.hidden=!use||held;
    field.disabled=!!active;
    const refresh=()=>{
      hint.textContent=summary();
      hint.disabled=!!active;
      $('builderFixCost').textContent='Studio checks the entire proposal first. Choose 0 to use local fixes only. '+
        (credits?'Extra turns may spend credits.':'Extra turns use included allowance.');
      if(use&&!held){
        const btn=$('send');
        btn.title='Send to Codex · '+summary();
        btn.setAttribute('aria-label',btn.title);
      }
    };
    field.oninput=refresh;
    refresh();
  }
  function large(view,n=budget()){
    const margins=view.repairMargins;
    const extra=margins?.length?margins[Math.min(n,margins.length)-1]:view.repairMargin;
    return view.bytes+(n?(extra||0):0)>65536;
  }
  function options(approved){
    const {confirmed,material,ticket,...settings}=approved;
    return settings;
  }
  function stopFor(id){
    if(!active||!id||active.id!==id) return false;
    active.stop=true;
    const stop=$('stopBuilderFixes');
    if(stop) stop.hidden=true;
    return true;
  }
  async function submit(approved,limit,current,api,wait,localWire=false){
    if(!Number.isSafeInteger(limit)||limit<0) limit=0;
    if(active) throw Error('A proposal is already being checked.');
    const stop=$('stopBuilderFixes'),field=$('builderFixLimit');
    const work=active={stop:false};
    if($('builderFixHint')) $('builderFixHint').disabled=true;
    if(field) field.disabled=true;
    if(stop){
      stop.hidden=!limit;
      stop.onclick=()=>{work.stop=true;stop.hidden=true;wait?.stage('Finishing this turn. No more fixes will start.');};
    }
    let tries=0, next=approved;
    const hints=new Set([].concat(approved.repair||[]).filter(hint=>categories.has(hint)));
    try{
      while(true){
        try{
          work.id=next.ticket?.split('.')[0];
          const data=await api('build',localWire&&editor?{...next,wireEditor:editor}:next);
          if(tries) data.fixTurns=tries;
          return data;
        }catch(error){
          if(error.status!==422||!categories.has(error.repair)||error.code||error.providerHold||error.attempted)
            throw error;
          error.fixTurns=tries;
          const repeated=hints.has(error.repair);
          hints.add(error.repair);
          const repair=hints.size===1?error.repair:[...hints];
          error.settings={...options(approved),repair};
          // Honor the approved repair turns. When those stop, keep the last
          // eligible connection available for a local choice.
          // No new guidance means the next turn would resend the same request.
          error.repeated=repeated;
          if(repeated && tries<limit && !work.stop && current()){
            error.message+=' Stopped automatic fixes because the next request would be identical.';
            throw error;
          }
          if(tries>=limit||work.stop||!current()) throw error;
          wait?.stage('Checking the whole workflow · Fix '+(tries+1)+' of '+limit+'…');
          const settings=error.settings;
          let review;
          try{
            review=await api('build-preview',settings);
            if(!review?.ticket||!review.material)
              throw Error('Studio could not verify the next request. Your draft is unchanged.');
          }catch(problem){
            // A preview cannot start work. Keep the last rejected turn’s scope
            // so the operator can correct it without reconstructing the selection.
            if(problem.code||problem.providerHold||problem.attempted) throw problem;
            const failure=Error(problem.message||'Studio could not prepare the repair.');
            throw Object.assign(failure,{settings:error.settings,repair:error.repair,connection:error.connection,
              fixTurns:tries,previewFailed:true});
          }
          if(work.stop||!current()) throw error;
          next={...settings,ticket:review.ticket,material:review.material,confirmed:true};
          tries++;
        }
      }
    }finally{
      if(stop){stop.hidden=true;stop.onclick=null;}
      if(field) field.disabled=false;
      if($('builderFixHint')) $('builderFixHint').disabled=false;
      active=null;
    }
  }
  function chooseSource(issue,current,review){
    if(!current()) throw Error('The draft changed. Review the current request.');
    const wire=issue.connection;
    modal('Choose a source for '+wire.label,
      '<p>The proposal has no step named “<bdi>'+esc(wire.missing)+'</bdi>”. '+
      'Choose a '+esc(wire.type)+' output for <bdi>'+esc(wire.target)+' · '+esc(wire.port)+'</bdi>.</p>'+
      '<label>Find a step<input id="wireFind" type="search" placeholder="Name or step ID"></label>'+
      '<label>Source step<select id="wireSource"></select></label>'+
      '<p id="wireHint" class="stepHelp"></p>'+
      '<p>Studio will check the whole proposal. Nothing runs or changes on the canvas.'+
      (issue.settings.keep?' A valid proposal keeps the original reply and your choice in Local proposals.':'')+'</p>'+
      '<div class="row wrap">'+button('wireCheck','Check proposal','primary')+button('wireCancel','Cancel')+
      '<small role="status" id="wireStatus">Local check · No model call</small></div>');
    const query=$('wireFind'),input=$('wireSource'),check=$('wireCheck'),status=$('wireStatus'),hint=$('wireHint');
    function describe(){
      const item=wire.choices.find(n=>n.id===input.value);
      check.disabled=!item;
      hint.textContent=item?item.label+' · '+item.id+' → '+wire.label+' · '+wire.port:
        'Choose a step you trust for this input. You can cancel and revise your request instead.';
    }
    query.oninput=()=>{
      const term=query.value.trim().toLowerCase();
      const choices=wire.choices.filter(n=>(n.label+' '+n.id).toLowerCase().includes(term));
      input.replaceChildren(new Option(choices.length?'Select a source…':'No matching steps',''),
        ...choices.map(n=>new Option(n.label+' · '+n.id+' ('+n.kind+')',n.id)));
      input.value='';describe();
    };
    input.onchange=describe;
    query.oninput();
    query.focus();
    click('wireCancel',closeModal);
    click('wireCheck',async()=>{
      const source=input.value;
      if(check.disabled||!source) return;
      if(!current()) throw Error('The draft changed. Review the current request.');
      check.disabled=input.disabled=query.disabled=true;
      status.textContent='Checking the proposal…';
      try{
        const data=await api('build-connect',{editor,token:wire.token,base:wire.base,source});
        if(!check.isConnected||!$('modal').open) return;
        if(!current()||data.base!==wire.base||!data.graph||data.question)
          throw Error('The draft changed. Nothing was applied. Review the current request.');
        closeModal();
        review(data);
      }catch(error){
        if(!check.isConnected||!$('modal').open) return;
        $('error').textContent=error.message;
        $('error').hidden=false;
        status.textContent='No changes applied. No turn sent.';
        check.disabled=input.disabled=query.disabled=false;
        input.focus();
        $('error').scrollIntoView({block:'nearest'});
      }
    });
  }
  return {budget,summary,sync,submit,large,stopFor,chooseSource};
})();
