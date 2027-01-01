'use strict';
// Keep one pending comparison per editor conversation. This is window state,
// never a grant, a model input, a saved proposal receipt or an execution.
globalThis.BuilderSteering=(()=>{
  const held=new WeakMap(),follow=new WeakSet(),combined=new WeakSet();
  let waiting=null;
  function begin(request){
    const turn={owner:messages,scope:epoch,typed:textRevision,before:copy(graph),request};
    waiting=turn;
    // Keep a previous comparison until a new usable reply supersedes it.
    follow.delete(messages);
    sync();
    return turn;
  }
  const live=()=>waiting&&waiting.owner===messages&&waiting.scope===epoch;
  function finish(turn){
    if(turn===waiting)waiting=null;
    sync();
  }
  function editing(){
    if(live()&&textRevision!==waiting.typed&&$('intent').value.trim())follow.add(messages);
    if(!$('intent').value.trim())follow.delete(messages);
    sync();
  }
  function sync(){
    const note=$('steerNote');
    if(!note)return;
    const active=live(),input=$('intent');
    const next=follow.has(messages)&&!!input.value.trim();
    const caption=active?(next?'Follow-up unsent. Review it when the reply arrives.':
      'You can edit the graph or type a follow-up while you wait.'):
      held.has(messages)?'The earlier reply is ready to compare. Nothing applied.':
      next?(proposal?'Your follow-up is still unsent. Review the earlier reply first.':
        'Your follow-up is still unsent.'):'';
    if(note.textContent!==caption)note.textContent=caption;
    note.hidden=!caption;
    if(active)input.placeholder='Type a follow-up…';
    else if(input.placeholder==='Type a follow-up…')
      input.placeholder=$('mode').value==='codex'?'Describe a workflow or change…':'Try “Add a human gate”';
  }
  function enter(){
    if(!live())return false;
    if($('intent').value.trim()){
      follow.add(messages);
      sync();
      $('steerNote').textContent='Follow-up kept here. Nothing else was sent.';
    }
    return true;
  }
  function remember(turn,data,standalone){
    if(!turn||turn.owner!==messages||turn.scope!==epoch)return false;
    const earlier=data.question||data.summary;
    if(earlier)messages.push(['Earlier reply',earlier]);
    if(data.receipt)messages.push(['Local proposal',data.receipt.slice(0,12)]);
    if(data.question||!data.graph||!standalone)return false;
    held.set(messages,{base:turn.before,reply:data.graph,request:turn.request});
    return true;
  }
  function keep(base){
    if(proposal&&!locked&&!snapshot&&!repair&&!edition&&!parents.length)
      held.set(messages,{base,reply:proposal});
  }
  function openThread(){
    $('thread').hidden=false;
    thread();
    $('thread').scrollTop=$('thread').scrollHeight;
  }
  function review(el,active){
    sync();
    const item=held.get(messages);
    if(!el||!item||$('send').disabled||proposal||locked)return;
    const {base,reply,request}=item;
    const plan=ProposalEdits.preview(base,graph,reply);
    const disabled=plan.reason||plan.unchanged;
    const reason=plan.reason||(!plan.conflicts.length&&plan.unchanged?'These changes are already in your draft.':'');
    const conflict=plan.conflicts?.length;
    const alternative=conflict&&ProposalEdits.preview(base,graph,reply,true);
    const describe=value=>esc(typeof value==='string'?value:'('+value.x+', '+value.y+')');
    el.innerHTML='<div class="earlierReply"><strong>Compare with your latest edits</strong>'+
      (conflict?'<p>Both versions changed the same details. Choose a version to preview.</p>'+
        plan.conflicts.map(c=>'<p><strong>'+esc(c.description)+'</strong><br>Yours · '+
          describe(c.canvas)+'<br>Smith · '+describe(c.reply)+'</p>').join('')+
          (disabled?'<small>Your version is already in the draft.</small>':''):
        '<p>'+esc(reason||'Keep your edits and check the remaining changes locally. No model call.')+'</p>')+
      '<details><summary>Earlier changes</summary>'+diff(base,reply)+'</details>'+
      '<div class="row wrap">'+(!disabled?button('compareReply',conflict?'Keep mine and compare':'Compare edits','raised'):'')+
      (alternative&&!alternative.unchanged?button('compareBuilder','Preview Smith’s version','raised'):'')+
      (request&&$('intent').value!==request?button('useEarlierRequest',$('intent').value?'Edit both requests':'Edit request','quiet'):'')+
      button('dismissReply','Set reply aside','quiet')+'</div>'+
      '<small id="comparisonStatus" role="status"></small></div>';
    const current=()=>el.isConnected&&el===$('earlierReply')&&held.get(messages)===item&&active()&&
      !inspectorDraft&&!drag&&!proposal;
    click('dismissReply',()=>{
      if(!current())return;
      held.delete(messages);
      messages.push(['Studio','Kept your current draft and set the earlier changes aside.']);
      openThread();
      $('intent').focus();
    });
    if($('useEarlierRequest'))click('useEarlierRequest',()=>{
      if(!current())return;
      const input=$('intent');
      if(!input.value.startsWith(request+'\n')&&input.value!==request){
        input.value=request+(input.value?'\n\n'+input.value:'');
        input.dispatchEvent(new Event('input',{bubbles:true}));
      }
      follow.add(messages);
      sync();
      input.focus();
      input.setSelectionRange(input.value.length,input.value.length);
      $('useEarlierRequest').hidden=true;
    });
    const choices=[$('compareReply'),$('compareBuilder')].filter(Boolean);
    for(const compare of choices)click(compare.id,async()=>{
      if(compare.disabled||!current())return;
      const chosen=compare.id==='compareBuilder'?alternative:plan;
      for(const b of choices)b.disabled=true;
      const status=$('comparisonStatus');
      status.textContent='Checking the combined draft locally…';
      try{
        const result=await ProposalEdits.checked(chosen,api,current);
        if(!current())return;
        if(chosen.usesReply)globalThis.BuilderResources?.carry(reply,result);
        held.delete(messages);
        combined.add(result);
        proposal=result;
        messages.push(['Studio',chosen===alternative?
          'This preview uses Smith’s version of the conflicting details. Your draft is unchanged.':
          'Compared with the current draft. Your manual edits stay in place. Review the changes before applying.']);
        queueDraftCheck();
        openThread();
        if(document.activeElement===compare||document.activeElement===document.body)
          $('reviewEdits')?.focus();
      }catch(error){
        if(current())status.textContent=error.message;
      }finally{
        if(compare.isConnected){
          for(const b of choices)b.disabled=false;
          if(!current())status.textContent='Review the current graph before comparing again.';
        }
      }
    });
  }
  function confirmChanges(el,selected,active){
    if(!el||!selected)return ()=>true;
    const changes=ProposalEdits.decisions(graph,selected);
    if(!changes.length)return ()=>true;
    el.innerHTML='<div class="decisionDelta"><strong>Review decision changes</strong><ul>'+
      changes.map(change=>'<li>'+esc(change)+'</li>').join('')+'</ul>'+
      '<label class="row"><input type="checkbox" id="confirmDecisionChanges">I reviewed these changes to the draft.</label></div>';
    const box=$('confirmDecisionChanges'),buttons=[$('apply'),$('copyProposal')].filter(Boolean);
    // A web view may restore a checkbox by name when replacing the form.
    // Only a change on this exact review can acknowledge this decision.
    box.checked=false;
    let acknowledged=false;
    function enable(){
      for(const b of buttons)b.disabled=!acknowledged||$('send').disabled;
    }
    box.onchange=()=>{
      if(!box.isConnected||box!==$('confirmDecisionChanges'))return;
      acknowledged=box.checked&&active();
      enable();
    };
    enable();
    return ()=>acknowledged&&box.isConnected&&box===$('confirmDecisionChanges')&&box.checked&&active();
  }
  function snapshotCopy(){
    const row=proposal?{reply:proposal}:held.get(messages);
    const compare=row?{base:row.base&&!ProposalEdits.equal(graph,row.base)?row.base:null,
      reply:row.reply,request:row.request||''}:null;
    const input=$('intent');
    return {graph:copy(graph),intent:input.value,lines:messages.map(([by,text])=>[by,text]),
      selected:selection,range:[input.selectionStart,input.selectionEnd,input.selectionDirection||'none'],
      compare:copy(compare)};
  }
  function restoreCopy(value){
    loadGraph(value.graph,false,false);
    selection=value.selected;
    messages=value.lines.map(([by,text])=>[by,text]);
    // History is displayed as text only. Never resume a stored question,
    // provider binding, comment action or permission from a previous window.
    messages.push(['Studio','Opened a private copy. Earlier messages stay here. Review the draft before sending a new request.']);
    if(value.compare){
      held.set(messages,{base:value.compare.base||copy(graph),reply:value.compare.reply,request:value.compare.request});
    }
    const input=$('intent');
    BuilderDock.open();
    input.value=value.intent;
    if(value.intent.trim())follow.add(messages);
    input.dispatchEvent(new Event('input'));
    render();
    openThread();
    input.focus();
    input.setSelectionRange(...value.range);
  }
  return {begin,finish,editing,enter,remember,keep,review,confirmChanges,sync,snapshotCopy,restoreCopy,
    has:(owner=messages)=>held.has(owner),supersede:()=>held.delete(messages),
    combined:g=>combined.has(g),needsReview:()=>follow.has(messages)||held.has(messages)};
})();
