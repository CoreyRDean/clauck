'use strict';
// The native window freezes the editor before checking it. A decision applies
// only to that editor revision. Leave the text intact until the session closes.
const UpdateDraft=(()=>{
  const draft='resolve-draft';
  const pin=()=>document.body.dataset.savedDigest||'';
  let offered=null, generation=0;
  function readiness(){
    const root=snapshot||{graph,saved,parents,locked,proposal,intent:$('intent').value};
    const contexts=[root,...root.parents];
    if(contexts.some(c=>c.locked&&(c.intent||c.proposal)))
      return 'A locked graph still has a request or proposal. Review it before updating.';
    const open=contexts.filter(c=>!c.locked);
    const changed=open.some(c=>JSON.stringify(c.graph)!==c.saved);
    const proposed=open.some(c=>c.proposal);
    const typed=open.some(c=>c.intent);
    if(parents.length&&!snapshot&&!locked&&(JSON.stringify(graph)!==saved||proposal||root.intent))
      return 'Review the request or proposal and save this child graph before going back. Going back can discard your edits.';
    if((changed||proposed||typed)&&(snapshot||parents.length))
      return 'Return to the main graph to review unsaved work before updating.';
    if(changed) return 'The graph has unsaved changes. Choose Save Graph (⌘S) before updating.';
    if(proposed) return 'Open Revision history. Apply or discard the pending proposal before updating.';
    if(typed){
      if(edition||repair) return 'Finish editing the graph before saving the unsent builder request.';
      if($('mode').value==='codex'&&(messages.at(-1)?.[0]==='Question'||messages.at(-1)?.[3]?.question))
        return 'This reply depends on the earlier conversation. Finish the reply or copy the full request before updating.';
      return draft;
    }
    return 'ready:'+pin();
  }
  function identity(){
    return JSON.stringify([epoch,revision,builderEpoch,textRevision,pin(),graph,$('intent').value]);
  }
  async function check(action,attempt){
    const current=++generation;
    const changed='The editor changed. Review the current request and try again.';
    const previous=offered;
    offered=null;
    const status=await window.studioUpdateReadiness();
    if(current!==generation) return changed;
    if(!action){
      if(status===draft) offered={attempt,identity:identity()};
      return status;
    }
    if(!previous||attempt!==previous.attempt||!['keep','discard'].includes(action)) return changed;
    if(status!==draft) return status.startsWith('ready:')?changed:status;
    if(previous.identity!==identity()) return changed;
    if(action==='keep'){
      try{
        if(await Recovery.keep()!==true) return 'The draft save was not confirmed. Check Drafts before updating.';
      }
      catch(error){return 'Could not save the builder draft. '+error.message;}
      if(current!==generation) return changed;
      const after=await window.studioUpdateReadiness();
      if(current!==generation) return changed;
      if(after!==draft) return after.startsWith('ready:')?changed:after;
      if(previous.identity!==identity()) return changed;
    }
    return 'ready:'+pin();
  }
  function cancel(){generation++;offered=null;}
  function focus(){
    cancel();
    globalThis.BuilderDock?.open();
    $('intent').focus();
    $('intent').scrollIntoView({block:'nearest'});
  }
  return {check,readiness,focus,cancel};
})();
