'use strict';
// Local explanations only. Produce fixed text and counts, never interpolate task data.
globalThis.SmithLocal=(()=>{
  const roles={agent:'Agent Cog',script:'Transform Cog',check:'Check Cog',human:'Human decision',
    input:'Input Cog',program:'Script Cog',api:'API Cog',review:'Review Cog',loop:'Loop Cog',
    cycle:'Nested Cycle',repeat:'Cycle loop',dynamic:'Dynamic Cycle',halt:'Halt Cog'};
  const items=v=>Array.isArray(v)?v:[];
  const known=(obj,key)=>typeof key==='string'&&obj&&Object.hasOwn(obj,key)?obj[key]:undefined;
  const count=(n,name,plural=name+'s')=>n+' '+(n===1?name:plural);
  const number=v=>Number.isSafeInteger(v)&&v>=0;
  const answer=(label,evidence)=>(summary,what,why,next)=>({label,summary,what,why,next,evidence});
  const unavailable=()=>answer('Selected Cog',[])('Selection unavailable.',
    'There is no matching record to compare.','A different selection could give a misleading answer.',
    'Select the Cog again and reopen help.');

  function cog(graph,n){
    if(!n||typeof n.id!=='string'||!n.id||!graph||
       (Array.isArray(graph.nodes)&&!graph.nodes.includes(n)))return unavailable();
    const label=known(roles,n.kind)||'Selected Cog', c=n.config||{};
    const edges=items(graph.edges).filter(e=>e?.to===n.id);
    const gates=edges.filter(e=>e.when==='only-true'||e.when==='only-false');
    const branches=edges.filter(e=>e.when==='true'||e.when==='false');
    const facts=[count(edges.length,'incoming connection')];
    if(gates.length)facts.push(count(gates.length,'required condition'));
    if(branches.length)facts.push(count(branches.length,'optional branch'));
    const describe=answer(label,facts);
    const what='This shows the current configuration. No earlier version was compared.';
    let why='Other Cogs can depend on the result. Check their expected inputs before editing.';
    let next='Review this Cog and its connections in the Inspector.';
    if(n.kind==='agent'){
      const a=c.access;
      const access=!Object.hasOwn(c,'access')?'Run defaults':
        !Array.isArray(a?.tools)||!Array.isArray(a?.instructions)?'Access unknown':
        a.runTools===true?'Run tools with selected instructions':
        a.tools.length||a.instructions.length||items(a.mcp).length?'Explicit selection':'Explicitly empty selection';
      facts.push(access);
      if(Array.isArray(c.fields))facts.push(count(c.fields.length,'output field'));
      const needs=['list_sources','search_sources','read_source','search_web','choose_searches','working_files',
        'images','browser','commands'].filter(k=>c.needs?.[k]==='required');
      if(needs.length)facts.push(count(needs.length,'required capability','required capabilities'));
      why='Configuration alone cannot confirm availability, approval or actual use. Instructions alone cannot grant tools.';
      next='Compare the job with its requirements and selected tools. Check effective access in Run.';
      if(needs.some(k=>['list_sources','search_sources','read_source'].includes(k)&&Array.isArray(a?.tools)&&!a.tools.includes(k)))
        return describe('A required original file tool is missing from the selection.',what,why,
          'Review the original file tools and the requirement. Check the selected files separately in Run.');
    }else if(n.kind==='review'){
      if(Array.isArray(c.criteria))facts.push(count(c.criteria.length,'criterion','criteria'));
      why='Each criterion needs a separate model attempt. A failed criterion can stop the draft.';
      next='Check the review target, criteria and supporting inputs.';
    }else if(n.kind==='human'){
      why='The Cycle can pause here for a person. A form collects answers and an approval passes the reviewed input onward.';
      next='Check the question and the exact input a person will see.';
    }else if(n.kind==='program'||n.kind==='api'){
      why='A live action can affect files or an external service. The configuration does not show whether it ran.';
      next='Review the inputs, destination and possible effects before deciding.';
    }else if(n.kind==='dynamic'){
      why='The generated plan has its own review. The parent configuration alone cannot show the final route.';
      next='Check the allowed effects and limits, then inspect the generated plan when available.';
    }
    if(edges.some(e=>['only-true','only-false'].includes(e.port)&&e.port!==e.when))
      return describe('A port name differs from its condition.',what,
        'A port name does not control when a Cog runs. The connection condition does.',
        'Check which Boolean value should be required and preview both routes.');
    if(gates.length)why+=' An unmet required condition skips this Cog.';
    else if(branches.length&&edges.length>1)why+=' An inactive optional branch can leave other inputs active.';
    return describe(label+' · '+facts.join(' · '),what,why,next);
  }

  function run(r,key){
    const s=known(r?.states,key),t=known(r?.trace,key)||{};
    if(!s||!key)return unavailable();
    const facts=[],describe=answer(known(roles,t.kind)||'Selected Cog',facts);
    const same='No earlier version was compared.';
    if(r.needsBaseline)return describe('This run needs verification.',same,
      'The saved checkpoint lacks a freshness record.','Compare recorded activity with your records before deciding.');
    if(number(s.revisions)&&s.revisions)facts.push(count(s.revisions,'recorded revision'));
    if(number(s.attempts))facts.push(count(s.attempts,'recorded attempt'));
    if(number(s.retries)&&s.retries)facts.push(count(s.retries,'recorded retry','recorded retries'));
    if(s.status==='uncertain'||items(r.replayBlocked).includes(key))
      return describe('The outcome needs a check.','The record does not establish whether repeating this work is safe.',
        'Repeating a request could duplicate work or cost.','Check prior effects and the recovery instructions before deciding.');
    if(r.needsRecovery||r.recoveryReview?.separateHold)
      return describe('The run has a recovery hold.',same,'The latest work may be unresolved.',
        'Review the checkpoint and any uncertain effects first.');
    const ports=items(t.ports);
    const used=ports.filter(p=>p?.use==='used').length;
    if(used)facts.push(count(used,'input used','inputs used'));
    if(ports.some(p=>p?.use==='unavailable'))facts.push('Some input versions are unavailable');
    if(s.status==='failed'){
      if(t.missingResult==='skipped'||t.missingResult==='empty')
        return describe(t.missingResult==='skipped'?'The source was skipped.':'The source returned an empty result.',
          'The required result is missing.','Checking the same inputs again will still leave that gap.',
          t.missingResult==='skipped'?'Inspect the source route and starting inputs.':'Inspect the source result before changing the check.');
      if(t.kind==='dynamic'&&t.planRepair)return describe('The generated plan failed validation.',
        'The run offers a plan correction.','A replacement needs a separate review.',
        'Inspect the rejected plan and preview a correction.');
      const failed=items(s.reviews).filter(row=>row?.pass===false).length;
      if(t.kind==='review'&&s.denied&&failed)return describe('The draft failed review.',
        count(failed,'criterion','criteria')+' failed.','The current draft has unresolved findings.',
        'Inspect the findings and the reviewed version before choosing a correction.');
      if(s.inputIssue===true)return describe('The proposed inputs need attention.',same,
        'A missing or incompatible input can prevent this action.','Check required inputs and their source versions.');
      if(t.kind==='check')return describe('The check failed.',same,
        'The supplied result did not clear this check.','Compare the rule with its recorded inputs before changing either.');
      if(t.serviceMessage)return describe('Studio recorded a service problem.',same,
        'Changing the task may leave the service problem unresolved.','Read the service guidance and check for prior effects.');
      return describe('This Cog failed.',same,'The status alone does not establish the cause.',
        'Inspect this attempt and its inputs. Check for prior effects before deciding what to change.');
    }
    if((s.status==='skipped'||s.status==='ready'&&t.eligible==='inactive')&&
       t.guard!==key&&known(r.states,t.guard)?.status==='skipped')
      return describe('The guard for this Cog was skipped.',same,
        'This Cog depends on the parent route.','Inspect the parent route before changing this Cog.');
    if(s.status==='skipped'||s.status==='ready'&&t.eligible==='inactive')
      return describe(s.status==='skipped'?'This Cog was skipped.':'This route is inactive.',same,
        'An inactive route can leave a downstream input missing.','Inspect the branch conditions and any required inputs.');
    if(s.status==='ready'&&t.eligible==='blocked')
      return describe('Waiting for inputs.',same,'A dependency is unresolved.','Check the incoming routes and any parent guard.');
    if(s.status==='ready'&&r.status==='limited'&&r.callHold?.node===key)
      return describe('This Cog is at the model attempt limit.',same,'The run has paused at its limit.',
        'Review the remaining work and attempt count before deciding.');
    if(s.status==='ready'&&t.eligible==='ready')
      return describe('The input route is ready.',same,'The run may still have a separate hold.',
        'Check the run status and any outstanding decisions.');
    if(s.status==='waiting')return describe('A decision is pending.',same,
      'This Cog is waiting for a response.','Review the current request and its scope.');
    if(s.status==='completed')return describe('This Cog completed.',same,
      t.verified===true?'The recorded result matches its version. That does not establish correctness.':'Result verification is unconfirmed.',
      'Compare the recorded result with the intended outcome.');
    if(s.status==='running')return describe('This Cog was running at the last checkpoint.',same,
      'The final outcome is still unknown.','Check the latest activity.');
    return describe('No failure diagnosis is available.',same,
      'This status does not identify a cause.','Check the latest run and the selected Cog.');
  }
  return {cog,run};
})();

// One explicitly opened writing draft. Only its caller supplies request events.
globalThis.SmithSidecar=(()=>{
  function mount({root,panel,returnTo,valid,close}){
    const doc=root.ownerDocument,seen=new Set(),wasHidden=panel.hidden;
    let aside=false,quiet=false,unread=false,dismissed=false,ended=false,last=null,state='';
    function element(tag,id,style){
      const el=doc.createElement(tag);
      if(id)el.id='smithWriting'+id;
      el.className=style;
      return el;
    }
    const controls=element('div','','smithWritingControls row wrap');
    const status=element('div','Status','stepHelp');
    const bubble=element('div','Bubble','row wrap');
    status.setAttribute('role','status');
    function current(){return !ended&&root.firstChild===controls&&valid();}
    function action(id,label,fn,style='quiet'){
      const button=element('button',id,style);
      button.type='button';
      button.textContent=label;
      button.onclick=()=>{if(current())fn();};
      return button;
    }
    function restore(){
      aside=false;
      unread=false;
      render();
      returnTo();
    }
    function minimize(){
      aside=true;
      render();
      toggle.focus();
    }
    function dismiss(){
      dismissed=true;
      render();
      toggle.focus();
    }
    const toggle=action('Toggle','Set aside',()=>aside?restore():minimize(),'raised');
    toggle.setAttribute('aria-controls',panel.id);
    const mute=action('Quiet','Quiet',()=>{
      quiet=!quiet;
      if(quiet&&unread)dismissed=true;
      render();
    });
    mute.title='Hide new bubbles for this draft only';
    const stop=action('Close','Close',close);
    stop.title='Discard this local draft';
    const notice=action('Notice','',restore,'raised');
    notice.setAttribute('aria-controls',panel.id);
    const hide=action('Dismiss','Dismiss',dismiss);
    hide.title='Hide this bubble and leave the update unread';
    controls.append(toggle,mute,stop);
    bubble.append(notice,hide);
    root.replaceChildren(controls,status,bubble);

    function render(){
      panel.hidden=aside;
      toggle.textContent=aside?'Resume draft':'Set aside';
      toggle.setAttribute('aria-expanded',String(!aside));
      toggle.setAttribute('data-unread',String(unread));
      toggle.setAttribute('aria-describedby',status.id);
      mute.setAttribute('aria-pressed',String(quiet));
      status.setAttribute('aria-live',quiet?'off':'polite');
      const text=[];
      if(quiet)text.push('Bubbles off for this draft.');
      if(state==='waiting')text.push('Waiting for Smith. Close discards this local draft. A sent turn may still count.');
      if(unread)text.push(state==='error'?'Unread request error.':'Unread reply.');
      const message=text.join(' ');
      if(status.textContent!==message)status.textContent=message;
      bubble.hidden=!unread||dismissed||quiet;
      notice.textContent=state==='error'?'Review request error':'Review reply';
    }
    function key(e){
      if(e.altKey||e.metaKey||e.ctrlKey)return;
      if(e.key==='Escape'&&!e.isComposing&&(!aside||!bubble.hidden)){
        e.stopPropagation();
        e.preventDefault();
        if(e.repeat||!current())return;
        if(!bubble.hidden)dismiss();
        else if(!aside)minimize();
      }else if(e.key==='Enter'||e.key===' '){
        e.stopPropagation();
        if(e.repeat||e.isComposing)e.preventDefault();
      }
    }
    root.addEventListener('keydown',key);
    render();
    function notify(id,kind){
      if(typeof id!=='string'||!id||!['waiting','ready','error'].includes(kind)||!current())return;
      // Only the current pending request can advance an existing ID.
      if(seen.has(id)&&(id!==last||state!=='waiting'||kind==='waiting'))return;
      seen.add(id);
      last=id;
      state=kind;
      unread=aside&&state!=='waiting';
      dismissed=quiet;
      render();
    }
    function destroy(){
      if(ended)return;
      ended=true;
      seen.clear();
      last=null;
      root.removeEventListener('keydown',key);
      if(root.firstChild===controls){
        root.replaceChildren();
        panel.hidden=wasHidden;
      }
    }
    return {notify,destroy};
  }
  return {mount};
})();
