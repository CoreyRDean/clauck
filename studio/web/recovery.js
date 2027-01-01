'use strict';
// A draft holds one graph and the unsent request. No account, grants or chat.
const Recovery=(()=>{
  let opened=null, writing=false;
  // If the editor changed during an interrupted turn, keep just its typed
  // text in this window. Never replace another graph or save it implicitly.
  const previous=[];
  function preserve(name,text){
    if(!previous.some(p=>p.name===name&&p.text===text)) previous.push({name,text});
    notify('Smith stopped. Your previous request is in Drafts until you close Studio.');
  }
  const pin=()=>document.body.dataset.savedDigest||'';
  const editor=()=>snapshot||{graph,saved,parents,locked,proposal,messages,intent:$('intent').value};
  function unsaved(){
    const root=editor();
    return writing||saving||preparingBuilder||$('send').disabled||Inbox.dirty()||
      [root,...root.parents].some(c=>!c.locked&&
        (!!c.intent||!!c.proposal||globalThis.BuilderSteering?.has(c.messages)||JSON.stringify(c.graph)!==c.saved));
  }
  function available(){
    if(locked||snapshot||parents.length||edition||repair)
      throw Error('Return to the main graph before opening drafts.');
    if(writing||saving||preparingBuilder||$('send').disabled)
      throw Error('Wait for the current save or request to finish.');
  }
  async function write(op,body){
    writing=true;
    try{return await api(op,body);}
    finally{writing=false;}
  }
  // Draft files can have a different object key order from the editor.
  function ordered(value){
    if(Array.isArray(value)) return value.map(ordered);
    if(value&&typeof value==='object')
      return Object.fromEntries(Object.keys(value).sort().map(k=>[k,ordered(value[k])]));
    return value;
  }
  function capture(){
    available();
    const scope=epoch,rev=revision,typed=textRevision,generation=builderEpoch;
    const source=pin(),intent=$('intent').value,base=JSON.stringify(graph),candidate=proposal;
    function unchanged(){
      available();
      if(scope!==epoch||rev!==revision||generation!==builderEpoch||typed!==textRevision||
         candidate!==proposal||source!==pin()||intent!==$('intent').value||base!==JSON.stringify(graph))
        throw Error('Your editor changed. Close Drafts and open it again.');
    }
    const known=opened?.scope===scope&&opened.pin===source?opened.version:null;

    function matches(slot){
      return slot.pin===source&&!slot.stale&&!!slot.version&&slot.intent===intent&&
        same(ordered(slot.graph),ordered(graph));
    }
    async function store(active){
      unchanged();
      const current=await api('draft-load',{pin:source});
      if(!active()) return false;
      unchanged();
      if(current.stale||current.pin!==source)
        throw Error('The saved graph changed. Check the graph before you keep a draft.');
      // Reuse an identical copy without taking ownership of another editor's slot.
      if(matches(current)) return true;
      if(known!==null?current.version!==known:current.graph!==null)
        throw Error('A different draft exists or the draft changed. Open Drafts to check it.');
      const result=await write('draft-save',{pin:source,version:current.version,graph:JSON.parse(base),intent});
      if(!active()) return false;
      unchanged();
      if(!matches(result)) throw Error('Studio could not confirm the saved draft. Check Drafts.');
      opened={scope,pin:source,version:result.version};
      return true;
    }
    return {source,intent,candidate,known,unchanged,store};
  }
  async function keep(){
    return capture().store(()=>true);
  }
  function show(){
    const {source,intent,candidate,known,unchanged,store}=capture();
    const discussion=messages,last=messages.at(-1);
    modal('Smith drafts',`
      <p>Keep the current graph and unsent request in a private file on this Mac until you delete it.
      Studio leaves out chat and proposals. Nothing runs or goes to a provider.</p>
      <div class="row wrap draftEntry"><div class="grow"><strong>${esc(graph.name)}</strong>
      <small>${source?'Saved graph · '+esc(source.slice(0,12)):'New graph or example'} · ${Array.from(intent).length} request characters</small>
      </div>${button('keepDraft','Keep draft','primary')}</div>
      <p id="draftMessage" role="status"></p>
      <details id="privateCopies">
        <summary>Conversation copies</summary>
        <p>Keep a separate copy on this Mac until you delete it. It includes the graph, visible messages,
        unsent text, selection and proposed changes. Review private details before keeping a copy.
        Opening it never restores access, approvals or a running request.</p>
        <div class="row wrap">${button('keepConversation','Keep conversation','raised')}
          ${button('loadConversations','Refresh','quiet')}</div>
        <p id="conversationMessage" role="status"></p><div id="conversationRows"></div>
      </details>
      ${previous.length?'<h3>Interrupted requests · This window only</h3><p>Copy any text you want to keep before closing Studio.</p>':''}
      ${previous.map((p,i)=>`<details>
        <summary>${esc(p.name)} · ${Array.from(p.text).length} characters</summary>
        <textarea id="previousRequest${i}" readonly rows="5" aria-label="Previous request"></textarea>
        ${button('selectPrevious'+i,'Select text')} ${button('forgetPrevious'+i,'Dismiss','quiet')}</details>`).join('')}
      <div class="row"><h3 class="grow">On this Mac</h3>${button('reloadDrafts','Refresh','quiet')}</div>
      <div id="draftRows" aria-live="polite">Loading…</div>`);
    const rows=$('draftRows'),keep=$('keepDraft'),info=$('draftMessage');
    const active=()=>rows.isConnected&&$('modal').open;
    let needsCopies=false,loadedCopies=false;
    async function action(fn){
      if(!active()||rows.getAttribute('aria-busy')==='true') return;
      rows.setAttribute('aria-busy','true');
      const wasDisabled=keep.disabled;
      keep.disabled=true;
      const controls=Array.from($('privateCopies')?.querySelectorAll('button')||[]);
      controls.push($('reloadDrafts'));
      for(const control of controls)control.disabled=true;
      try{await fn();}
      catch(error){if(active()) notify(error.message);}
      finally{
        rows.removeAttribute('aria-busy');
        if(fn!==list) keep.disabled=wasDisabled;
        for(const control of controls)control.disabled=false;
        if(active()&&needsCopies&&history.open&&!loadedCopies){
          needsCopies=false;
          action(copies);
        }
      }
    }
    async function saveDraft(){
      if(!await store(active)) return;
      closeModal();
      notify('Draft kept on this Mac. Open Drafts to recover it.');
    }
    async function recover(item){
      unchanged();
      const result=await api('draft-load',{pin:item.pin});
      if(!active()) return;
      unchanged();
      if(!result.graph||item.version!==result.version||item.stale!==result.stale)
        throw Error('This draft changed. Refresh the list before opening it.');
      const convertsLines=result.intent.includes('\r');
      if(convertsLines&&!confirm('This request has carriage returns. The editor converts them to line breaks. Open a copy and leave the draft unchanged?')) return;
      if((dirty()||intent||candidate||messages.length)&&
         !confirm('Replace the open graph and conversation with Smith? You will lose unsaved changes and the current request.')) return;
      closeModal();
      loadGraph(result.graph,false,false);
      if(result.pin&&!result.stale&&!convertsLines){
        confirmedSnapshot(result.pin);
        opened={scope:epoch,pin:result.pin,version:result.version};
      }else opened=result.stale||convertsLines?null:{scope:epoch,pin:'',version:result.version};
      const editor=$('intent');
      BuilderDock.open();
      editor.value=result.intent;
      editor.dispatchEvent(new Event('input'));
      editor.focus();
      notify(result.stale?'Recovered a copy. The original graph is unavailable.':'Recovered as an editable draft.');
    }
    async function remove(item){
      if(!confirm('Delete the private draft for “'+item.name+'”? The open editor and library will stay unchanged.')) return;
      await write('draft-delete',{pin:item.pin,version:item.version});
      if(opened?.pin===item.pin) opened=null;
      if(active()) show();
    }
    async function list(){
      const {items,warnings}=await api('draft-list',{});
      if(!active()) return;
      const match=items.find(item=>item.pin===source);
      const conflict=known===null?!!match:match?.version!==known;
      keep.disabled=conflict;
      info.textContent=conflict&&!match?'The draft is missing. Save a copy of the graph to keep a separate draft.':
        conflict?'A draft already exists. Recover or delete it first. Choose Make a Copy to keep both graphs.':
        match?'Keep draft updates the draft you opened.':'Studio keeps one draft per saved graph and one for all new graphs and examples.';
      rows.innerHTML=warnings.map(w=>'<p class="bad">'+esc(w)+'</p>').join('')+
        (items.map((item,i)=>`<div class="row wrap draftEntry">
          <div class="grow"><strong>${esc(item.name)}</strong>
          <small>${esc(new Date(item.modified).toLocaleString())} · ${esc(item.pin.slice(0,12)||'New graph')}</small>
          ${item.stale?'<small class="bad">Original unavailable</small>':''}</div>
          ${button('recoverDraft'+i,item.stale?'Recover copy':'Recover')}
          ${button('deleteDraft'+i,'Delete','danger')}</div>`).join('')||'<p>No drafts here yet.</p>');
      items.forEach((item,i)=>{
        click('recoverDraft'+i,()=>action(()=>recover(item)));
        click('deleteDraft'+i,()=>action(()=>remove(item)));
      });
    }
    function checkConversation(){
      unchanged();
      if(discussion!==messages||last!==messages.at(-1))
        throw Error('The conversation changed. Open Drafts again.');
    }
    const history=$('privateCopies'),conversationRows=$('conversationRows');
    async function copies(){
      if(!loadedCopies)conversationRows.textContent='Loading conversation copies…';
      const result=await api('conversation-list',{}).catch(error=>{
        if(active()&&!loadedCopies)conversationRows.textContent='Could not load copies. Choose Refresh to try again.';
        throw error;
      });
      if(!active())return;
      loadedCopies=true;needsCopies=false;
      conversationRows.innerHTML=result.warnings.map(t=>'<p class="bad">'+esc(t)+'</p>').join('')+
        (result.items.map((entry,i)=>'<div class="row wrap draftEntry"><div class="grow"><strong>'+
          esc(entry.name)+'</strong><small>'+esc(new Date(entry.modified).toLocaleString())+' · '+
          entry.lines+' messages'+(entry.changes?' · Changes to compare':'')+'</small></div>'+
          button('openConversation'+i,'Open copy')+button('removeConversation'+i,'Delete','danger')+'</div>').join('')||
         '<small>No conversations kept here yet.</small>');
      result.items.forEach((entry,i)=>{
        const key=entry.key;
        click('openConversation'+i,()=>action(async()=>{
          checkConversation();
          const saved=await api('conversation-open',{key});
          if(!active())return;
          checkConversation();
          if(saved.key!==key||!saved.copy)throw Error('Refresh the conversation list.');
          if((dirty()||intent||candidate||messages.length)&&
            !confirm('Open this copy instead? The current graph, conversation and unsaved edits will leave the editor.'))return;
          closeModal();
          opened=null;
          BuilderSteering.restoreCopy(saved.copy);
        }));
        click('removeConversation'+i,()=>action(async()=>{
          if(!confirm('Delete this private conversation copy for “'+entry.name+'”? The open draft stays unchanged.'))return;
          const result=await write('conversation-delete',{key});
          if(!active())return;
          if(result.deleted!==key)throw Error('Refresh before deleting another copy.');
          $('conversationMessage').textContent='Conversation copy deleted.';
          await copies();
        }));
      });
    }
    if(history){
      history.ontoggle=()=>{
        if(!history.open||loadedCopies||!active())return;
        if(rows.getAttribute('aria-busy')==='true'){
          needsCopies=true;
          conversationRows.textContent='Loading drafts…';
        }else action(copies);
      };
      click('loadConversations',()=>action(copies));
      click('keepConversation',()=>action(async()=>{
        checkConversation();
        const snapshot=BuilderSteering.snapshotCopy();
        const body={copy:snapshot};
        if(new TextEncoder().encode(JSON.stringify(body)).length>4100000)
          throw Error('This conversation exceeds the local request size. Use Keep draft to save the graph and text without the discussion.');
        const result=await write('conversation-keep',body);
        if(!active())return;
        if(!result.key||!ProposalEdits.equal(snapshot,result.copy))
          throw Error('Could not confirm the copy. Refresh the list before trying again.');
        $('conversationMessage').textContent='Kept a private copy. The draft slot is unchanged.';
        await copies();
      }));
    }
    previous.forEach((p,i)=>{
      const field=$('previousRequest'+i);
      field.value=p.text;
      click('selectPrevious'+i,()=>{field.focus();field.select();});
      click('forgetPrevious'+i,()=>{
        if(!active()||!previous.includes(p)||!confirm('Discard this interrupted request from this window?')) return;
        previous.splice(previous.indexOf(p),1);
        field.closest('details').remove();
      });
    });
    click('keepDraft',()=>action(saveDraft));
    click('reloadDrafts',show);
    action(list);
  }
  function pending(){
    const root=editor();
    return [root,...root.parents.slice().reverse()].find(c=>!c.locked&&(c.intent||c.proposal||globalThis.BuilderSteering?.has(c.messages)));
  }
  function refresh(){
    BuilderDock.sync();
    const action=$('returnToDraft');
    if(!action) return;
    const target=pending();
    action.hidden=!target;
    const label=target?.intent?'Unsent request':target?'Review proposal':'';
    if(action.textContent!==label) action.textContent=label;
    const note=locked||!$('intent').value?'':'Unsent request. Save only keeps the graph.';
    if($('requestNote').textContent!==note) $('requestNote').textContent=note;
  }
  function reveal(){
    if(snapshot) exitRun();
    while(parents.length&&(locked||!$('intent').value&&!proposal&&!globalThis.BuilderSteering?.has(messages))){
      const depth=parents.length;
      leaveChild();
      if(parents.length>=depth) return;
    }
    if(locked) return;
    BuilderDock.open();
    if($('intent').value) $('intent').focus();
    else if(proposal||globalThis.BuilderSteering?.has(messages)){
      $('thread').hidden=false;
      thread();
      $('thread').querySelector('details > summary').focus();
    }
  }
  function init(){
    const status=$('status'),group=document.createElement('div');
    group.id='draftStatus';
    status.before(group);
    group.append(status);
    group.insertAdjacentHTML('beforeend','<button type="button" id="returnToDraft" hidden></button>');
    click('returnToDraft',reveal);
    $('compose').insertAdjacentHTML('beforeend',`<div class="row draftTools">
      <button type="button" id="builderDrafts">Drafts…</button>
      <span id="requestNote" role="status"></span>
    </div>`);
    $('intent').setAttribute('aria-describedby','draftInfo requestNote steerNote');
    $('intent').addEventListener('input',refresh);
    refresh();
    click('builderDrafts',show);
    BuilderDock.init();
    Object.defineProperty(window,'studioDraftUnsaved',{get:unsaved});
    window.addEventListener('beforeunload',e=>{
      if(unsaved()){e.preventDefault();e.returnValue='';}
    });
  }
  return {init,refresh,keep,preserve,show};
})();

// The dock only moves its toggle. The editor, draft controls and conversation
// retain their identity and the normal locked-graph rules still own hidden.
globalThis.BuilderDock=(()=>{
  let minimized=false,composing=false,toggle,tools;
  const seen=new WeakSet();
  function notice(){
    const last=messages.at(-1);
    if($('send').disabled) return 'Working';
    if(last&&!seen.has(last)){
      if(['Error','Needs a fix','Stopped'].includes(last[0])) return 'Check request';
      if(last[0]==='Question') return 'Question';
      if(!proposal) return 'Reply';
    }
    if(globalThis.BuilderSteering?.has(messages))return 'Compare reply';
    if(proposal) return 'Review proposal';
    if($('intent').getAttribute('aria-invalid')==='true') return 'Check draft';
    return '';
  }
  function sync(){
    if(!toggle) return;
    const dock=$('builderDock');
    dock.hidden=locked||!minimized;
    if(dock.hidden) return;
    const note=notice(),hold=$('builderHold');
    const label=note?'Smith · '+note:'Smith';
    if(toggle.textContent!==label) toggle.textContent=label;
    const held=['prior_attempt','trial_stopped','trial_storage'].includes(providerChoice.hold);
    hold.hidden=!held;
    if(held){
      const text='Review hold'+(providerChoice.credits===false?' · Credits off':providerChoice.credits?' · Credits allowed':'');
      if(hold.textContent!==text) hold.textContent=text;
    }
  }
  function open(){
    if(!minimized||locked) return;
    minimized=false;
    $('compose').classList.remove('minimized');
    tools.append(toggle);
    toggle.textContent='Minimize';
    toggle.setAttribute('aria-expanded','true');
    toggle.setAttribute('aria-label','Minimize Smith');
    sync();
    const input=$('intent');
    input.style.height='auto';
    if(input.value) input.style.height=input.scrollHeight+'px';
  }
  function change(){
    if(locked||composing) return;
    if(minimized){
      const showReply=proposal||globalThis.BuilderSteering?.has(messages)||$('send').disabled||messages.length&&!seen.has(messages.at(-1));
      open();
      if(showReply){
        const panel=$('thread');
        if(panel.hidden){panel.hidden=false;thread();}
        panel.scrollTop=panel.scrollHeight;
        panel.tabIndex=-1;
        panel.focus();
      }else $('intent').focus();
      return;
    }
    if(messages.length) seen.add(messages.at(-1));
    makeRoom();
    toggle.focus();
  }
  function makeRoom(){
    if(!toggle||locked||composing||minimized) return;
    minimized=true;
    $('builderDock').prepend(toggle);
    toggle.removeAttribute('aria-label');
    toggle.setAttribute('aria-expanded','false');
    $('compose').classList.add('minimized');
    sync();
  }
  function init(){
    toggle=$('builderToggle');
    tools=$('builderDrafts').parentElement;
    tools.append(toggle);
    toggle.onkeydown=e=>{
      if((e.key==='Enter'||e.key===' ')&&(e.repeat||e.isComposing)) e.preventDefault();
    };
    click('builderToggle',change);
    click('builderHold',providerSettings);
    $('intent').addEventListener('compositionstart',()=>{composing=true;});
    $('intent').addEventListener('compositionend',()=>{composing=false;});
  }
  return {init,sync,open,makeRoom,get minimized(){return minimized;}};
})();
