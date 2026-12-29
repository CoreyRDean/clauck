'use strict';
// A draft holds one graph and the unsent request. No account, grants or chat.
const Recovery=(()=>{
  let opened=null, writing=false;
  const pin=()=>document.body.dataset.savedDigest||'';
  const editor=()=>snapshot||{graph,saved,parents,locked,proposal,intent:$('intent').value};
  function unsaved(){
    const root=editor();
    return writing||saving||preparingBuilder||$('send').disabled||Inbox.dirty()||
      [root,...root.parents].some(c=>!c.locked&&
        (!!c.intent||!!c.proposal||JSON.stringify(c.graph)!==c.saved));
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
    modal('Builder drafts',`
      <p>Keep the current graph and unsent request in a private file on this Mac until you delete it.
      Studio leaves out chat and proposals. Nothing runs or goes to a provider.</p>
      <div class="row wrap draftEntry"><div class="grow"><strong>${esc(graph.name)}</strong>
      <small>${source?'Saved graph · '+esc(source.slice(0,12)):'New graph or example'} · ${Array.from(intent).length} request characters</small>
      </div>${button('keepDraft','Keep draft','primary')}</div>
      <p id="draftMessage" role="status"></p>
      <div class="row"><h3 class="grow">On this Mac</h3>${button('reloadDrafts','Refresh','quiet')}</div>
      <div id="draftRows" aria-live="polite">Loading…</div>`);
    const rows=$('draftRows'),keep=$('keepDraft'),info=$('draftMessage');
    const active=()=>rows.isConnected&&$('modal').open;
    async function action(fn){
      if(!active()||rows.getAttribute('aria-busy')==='true') return;
      rows.setAttribute('aria-busy','true');
      const wasDisabled=keep.disabled;
      keep.disabled=true;
      try{await fn();}
      catch(error){if(active()) notify(error.message);}
      finally{
        rows.removeAttribute('aria-busy');
        if(fn!==list) keep.disabled=wasDisabled;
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
         !confirm('Replace the open graph and builder conversation? You will lose unsaved changes and the current request.')) return;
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
    click('keepDraft',()=>action(saveDraft));
    click('reloadDrafts',show);
    action(list);
  }
  function pending(){
    const root=editor();
    return [root,...root.parents.slice().reverse()].find(c=>!c.locked&&(c.intent||c.proposal));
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
    while(parents.length&&(locked||!$('intent').value&&!proposal)){
      const depth=parents.length;
      leaveChild();
      if(parents.length>=depth) return;
    }
    if(locked) return;
    BuilderDock.open();
    if($('intent').value) $('intent').focus();
    else if(proposal){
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
    $('intent').setAttribute('aria-describedby','draftInfo requestNote');
    $('intent').addEventListener('input',refresh);
    refresh();
    click('builderDrafts',show);
    BuilderDock.init();
    Object.defineProperty(window,'studioDraftUnsaved',{get:unsaved});
    window.addEventListener('beforeunload',e=>{
      if(unsaved()){e.preventDefault();e.returnValue='';}
    });
  }
  return {init,refresh,keep};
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
      if(['Error','Needs a fix'].includes(last[0])) return 'Check request';
      if(last[0]==='Question') return 'Question';
      if(!proposal) return 'Reply';
    }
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
    const label=note?'Builder · '+note:'Builder';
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
    toggle.setAttribute('aria-label','Minimize builder');
    sync();
    const input=$('intent');
    input.style.height='auto';
    if(input.value) input.style.height=input.scrollHeight+'px';
  }
  function change(){
    if(locked||composing) return;
    if(minimized){
      const showReply=proposal||$('send').disabled||messages.length&&!seen.has(messages.at(-1));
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
    minimized=true;
    if(messages.length) seen.add(messages.at(-1));
    $('builderDock').prepend(toggle);
    toggle.removeAttribute('aria-label');
    toggle.setAttribute('aria-expanded','false');
    $('compose').classList.add('minimized');
    sync();
    toggle.focus();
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
  return {init,sync,open,get minimized(){return minimized;}};
})();
