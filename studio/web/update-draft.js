'use strict';
// The app freezes the editor first. Bind each decision to one attempt and the
// exact work reviewed. Never clear the editor or overwrite an earlier draft.
const UpdateDraft=(()=>{
  const draft='resolve-draft', edits='resolve-graph';
  const choice=status=>status===draft||status===edits;
  const pin=()=>document.body.dataset.savedDigest||'';
  let offered=null, generation=0;
  function readiness(){
    const root=snapshot||{graph,saved,parents,locked,proposal,messages,intent:$('intent').value};
    const contexts=[root,...root.parents];
    if(contexts.some(c=>c.locked&&(c.intent||c.proposal)))
      return 'A locked graph still has a request or proposal. Review it before updating.';
    const open=contexts.filter(c=>!c.locked);
    const changed=open.some(c=>JSON.stringify(c.graph)!==c.saved);
    const earlier=open.some(c=>globalThis.BuilderSteering?.has(c.messages));
    const proposed=open.some(c=>c.proposal)||earlier;
    const typed=open.some(c=>c.intent);
    if(parents.length&&!snapshot&&!locked&&(JSON.stringify(graph)!==saved||proposal||root.intent))
      return 'Review the request or proposal and save this child graph before going back. Going back can discard your edits.';
    if((changed||proposed||typed)&&(snapshot||parents.length))
      return 'Return to the main graph to review unsaved work before updating.';
    if(earlier) return 'Open Revision history. Compare the earlier reply or set it aside. To keep a copy, use Drafts, then Conversation copies.';
    if(proposed) return 'Open Revision history. Apply or discard the pending proposal before updating.';
    if((typed||changed)&&(edition||repair)) return 'Finish editing this version or repair before updating.';
    if(typed&&$('mode').value==='codex'&&(messages.at(-1)?.[0]==='Question'||messages.at(-1)?.[3]?.question))
      return 'This reply depends on the earlier conversation. Finish the reply or copy the full request before updating.';
    return changed?edits:typed?draft:'ready:'+pin();
  }
  function identity(){
    return JSON.stringify([epoch,revision,builderEpoch,textRevision,pin(),saved,graph,$('mode').value,$('intent').value]);
  }
  function summary(changed){
    // Keep graph text and request contents out of the native question.
    const label=value=>String(value||'').replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu,' ').trim();
    const parts=[];
    if(changed){
      const prior=saved?JSON.parse(saved):null;
      const fields=['name','version','nodes','edges','packages'].filter(key=>
        prior&&JSON.stringify(graph[key])!==JSON.stringify(prior[key])).map(key=>key==='edges'?'wires':key);
      parts.push('“'+label(graph.name)+'” · '+label(graph.version)+' · '+(graph.nodes?.length||0)+' nodes · '+
        (graph.edges?.length||0)+' wires');
      parts.push(fields.length?'Unsaved changes to '+fields.join(', ')+'.':'This graph has no saved baseline in the editor.');
    }
    const count=Array.from($('intent').value).length;
    if(count) parts.push('Unsent Smith request · '+count+(count===1?' character':' characters'));
    return parts.join('\n');
  }
  async function resolve(action,attempt){
    const current=++generation;
    const changed='The editor changed. Review the current work and try again.';
    const previous=offered;
    offered=null;
    const status=await window.studioUpdateReadiness();
    if(current!==generation) return {reason:changed};
    if(!choice(status)) return {reason:action&&status.startsWith('ready:')?changed:status};
    if(!action){
      offered={attempt,identity:identity(),status};
      return {reason:status,details:summary(status===edits)};
    }
    if(!previous||attempt!==previous.attempt||status!==previous.status||previous.identity!==identity())
      return {reason:changed};
    if(action==='discard'){
      // Native keeps this only in memory until installation succeeds, so a
      // failed exchange can still offer a local copy after the server stops.
      return {reason:'ready:'+pin(),recovery:{
        graph:status===edits?JSON.stringify(graph):'',request:$('intent').value}};
    }
    if(action!=='keep') return {reason:changed};
    try{
      if(await Recovery.keep()!==true) return {reason:'The draft save was not confirmed. Check Drafts before updating.'};
    }
    catch(error){return {reason:'Could not save the Smith draft. '+error.message};}
    if(current!==generation) return {reason:changed};
    const after=await window.studioUpdateReadiness();
    if(current!==generation||previous.identity!==identity()) return {reason:changed};
    if(after!==status) return {reason:choice(after)||after.startsWith('ready:')?changed:after};
    return {reason:'ready:'+pin()};
  }
  async function check(action,attempt){return (await resolve(action,attempt)).reason;}
  function cancel(){generation++;offered=null;}
  function focus(){
    cancel();
    globalThis.BuilderDock?.open();
    $('intent').focus();
    $('intent').scrollIntoView({block:'nearest'});
  }
  return {check,resolve,readiness,focus,cancel};
})();
