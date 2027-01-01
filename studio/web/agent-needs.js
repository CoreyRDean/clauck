'use strict';
// Shared by the inspector, local proposal editor, preflight and pause notice.
// These are task requirements only. No resource identifiers or grants.
globalThis.AgentNeeds=(()=>{
  const labels={
    working_files:'Working files', search_web:'Public search', choose_searches:'Agent-selected searches',
    list_sources:'List original files', search_sources:'Search original text', read_source:'Read original files',
    browser:'Browser tests', images:'Image input', commands:'Command execution'
  };
  const scope={
    working_files:'Read and write text in the run folder. Returning source text alone needs no folder.',
    search_web:'Search via Exa using an approved public topic or exact terms.',
    choose_searches:'Choose public queries before opening the private task. Requires a topic and a selected Agent.',
    list_sources:'Names and IDs from the selected originals.',
    search_sources:'Find passages in the selected originals.',
    read_source:'Open selected text by ID. Provide IDs or include a way to find them.',
    browser:'Run and inspect a page. Studio has no built-in browser executor for Agents.',
    images:'Inspect pixels. This Agent receives text and structured data.',
    commands:'Run a command. A separate Script needs its own review.'
  };
  const title=k=>Object.hasOwn(labels,k)?labels[k]:'Unknown tool';
  const count=(n,s)=>n+' '+s+(n===1?'':'s');
  const options=['','optional','required'];
  const names=['No need','Optional','Required'];
  const canonical=k=>k.replace(/:\d+\//g,'/');
  const describe=n=>Object.entries(n||{}).map(([k,v])=>title(k)+' · '+v).join(', ')||'No declared needs';
  function editor(id,needs,alone=false){
    return '<details class="jobNeeds"><summary>Task requirements'+
      (needs?' · '+Object.keys(needs).length:'')+'</summary>'+
      '<p>Mark what this Agent must do and what could help. Required tools must be available before a call. An optional tool may be absent.</p>'+
      '<small>These choices travel with the workflow. They grant no access. Skills provide instructions only.</small>'+
      Object.keys(labels).map(k=>'<label><span><strong>'+title(k)+'</strong><small>'+scope[k]+'</small></span>'+
        '<select id="'+id+k+'" aria-label="'+title(k)+' requirement">'+options.map((level,i)=>
          '<option value="'+level+'"'+((needs?.[k]||'')===level?' selected':'')+'>'+names[i]+'</option>').join('')+'</select></label>').join('')+
      '<small id="'+id+'Info" role="status"></small>'+
      (alone?'<button type="button" id="'+id+'Only" class="raised" disabled>Apply requirements only</button>'+
         '<small>Keep the current tool selection, including run defaults. Other unsaved choices in this window will close.</small>':'')+'</details>';
  }
  function read(id){
    const result={};
    for(const k of Object.keys(labels)){
      const level=$(id+k).value;
      if(level)result[k]=level;
    }
    return Object.keys(result).length?result:null;
  }
  function bind(id,old,change){
    for(const k of Object.keys(labels))$(id+k).onchange=()=>{
      let hint='';
      if(['search_web','choose_searches'].includes(k)&&$(id+k).value){
        const other=k==='search_web'?'choose_searches':'search_web';
        if($(id+other).value){
          $(id+other).value='';
          hint='Only one search mode can apply. Replaced '+title(other)+'. ';
        }
      }
      const needs=read(id);
      $(id+'Info').textContent=hint+describe(needs)+'.';
      const save=$(id+'Only');
      if(save)save.disabled=equal(needs,old);
      change(needs);
    };
  }
  function equal(a,b){
    return Object.keys(labels).every(k=>(a?.[k]||'')===(b?.[k]||''));
  }
  function issue(name,state){
    const problem={
      restricted:'The Agent’s tool selection excludes this capability.',
      input:'There is no selectable input for original files.',
      unsupported:'Studio has no matching built-in Agent tool. A skill cannot perform this action.',
      files:'The run folder is off.',
      originals:'This run has no selected originals.',
      budget:'The tool budget cannot cover all required operations.',
      topic:'This Agent needs permission to choose its own public queries.',
      search:'This Agent has no approved public searches.'
    };
    const fix={
      restricted:'Check the Agent’s selection and task together. Keep deliberate restrictions.',
      input:'Connect Local references or provide the text and revise the task.',
      unsupported:'Provide separate evidence or change the task to allow a manual check.',
      files:'Review Working files and the Agents that will receive access.',
      originals:'Select Local references for the file input.',
      budget:'Review tool calls per attempt. Public topics need one call to open the assignment.',
      topic:'Approve a public topic and include this Agent.',
      search:'Approve a public topic for this Agent or enter exact searches.'
    };
    return {name:title(name)+' required',reason:problem[state]||'Check the selected tools.',
      fix:fix[state]||'Review this Agent before starting.'};
  }
  function active(rows){
    const hit=rows?.find(r=>r.missing&&r.route==='active');
    if(!hit)return null;
    const state=hit.states[hit.missing],why=issue(hit.missing,state);
    return {message:hit.node+' · '+why.name+'. '+why.fix,
      focus(){
        let control;
        if(state==='files')control=$('workFiles');
        if(state==='originals')control=$('runBody')?.querySelector('[id^="modeInput"]');
        if(state==='budget')control=$('workCalls');
        if(['topic','search'].includes(state)){
          control=state==='topic'&&$('workWeb')?.checked&&!$('workAuto')?.checked?$('workAuto'):
            globalThis.AgentTools?.searchControl(canonical(hit.node));
        }
        control=control||$('needsGap');
        if(!control)return;
        for(let el=control.parentElement;el;el=el.parentElement)if(el.tagName==='DETAILS')el.open=true;
        control.focus({preventScroll:true});control.scrollIntoView({block:'center'});
      }};
  }
  function pending(e){
    const why=issue(e.need,e.issue);
    return '<section class="needsGap" role="status"><strong>'+esc(e.step+' · '+why.name)+'</strong>'+
      '<p>'+esc(why.reason+' '+why.fix)+'</p><small>Paused before this attempt. '+
      (['files','budget','topic','search'].includes(e.issue)?
       'Open Agent tools, review access and resume.':'Review the workflow and inputs before starting a corrected run.')+
      '</small></section>';
  }
  function readiness(data){
    const rows=data.requirements||[];
    const missing=active(rows);
    let out=missing?'<p id="needsGap" class="needsGap" tabindex="-1" role="status">'+esc(missing.message)+'</p>':'';
    if(rows.length){
      const names={files:'Folder off',originals:'No originals',budget:'Tool budget too low',topic:'Topic needed',
        search:'No approved searches',unsupported:'Unsupported',restricted:'Excluded',selected:'Selected',eligible:'Eligible',input:'Missing input'};
      out+='<details class="jobNeeds"><summary>Requirements for this run · '+rows.length+'</summary>'+
        rows.map(r=>'<p><bdi>'+esc(r.node)+'</bdi> · '+esc(r.route)+'<small>'+
          (r.route==='skipped'?'No tools needed on this route.':Object.entries(r.states).map(([k,v])=>
            esc(title(k)+' · '+(r.levels?.[k]||'')+' · '+(names[v]||'Unknown'))).join('<br>'))+'</small></p>').join('')+
        '<small>Conditional steps check again when reached. Check Evidence for actual use.</small></details>';
    }
    const b=data.correctionBudget;
    if(b?.calls&&Array.isArray(b.changes)){
      const short=b.changes.filter(x=>x.calls>b.remaining&&x.calls>0);
      if(b.remaining<0||short.length){
        out+='<details class="jobNeeds"><summary>Attempt limit · '+(b.remaining<0?count(b.calls,'planned call')+' · '+count(-b.remaining,'attempt')+' short':
          b.remaining===0?'No room for corrections after a full pass':'Some corrections may need more attempts')+
          '</summary><p>'+count(b.calls,'planned model call')+'. '+
          (b.remaining<0?count(-b.remaining,'call')+' beyond the current limit.':count(b.remaining,'attempt')+' left after a full pass.')+'</p>'+
          short.map(x=>'<p><bdi>'+esc(x.target)+'</bdi> · up to '+count(x.calls,'more call')+'</p>').join('')+
          '<small>The limit stays as you set it. Skips, retries and generated work can change the count.</small></details>';
      }
    }
    return out;
  }
  const rules={result:'A result is present. False and zero count.',nonempty:'A value is present.',
    coverage_v1:'Compares a plan or marked text with the approved revision. Actual test results need separate evidence.',
    text_receipt:'Compares supplied text and readback. File origin and behavior need separate checks.',
    equals_input:'Compares the two supplied values.',sources:'Checks the selected file inventory.',
    schema:'Checks the supplied structure.'};
  function coverage(work){
    const c=work.coverage;
    if(!c||!(c.changes.length||c.scripts||c.evidence.length&&c.agents))return '';
    const label=k=>work.definitions.get(canonical(k))?.step.label||k;
    const link=k=>'<bdi>'+esc(label(k))+'</bdi>';
    const proof=r=>{
      if(r.kind==='program')return 'Requires confirmation. Check its inputs, destination and actual result.';
      if(r.kind==='human')return 'A person decides. Record the evidence they used.';
      if(r.kind==='review')return count(r.criteria,'model check')+' on '+r.target+'. Author inputs · '+
        (r.authorInputs.join(', ')||'None')+(r.context?' · Extra context comes from the draft.':'.')+' Check which inputs actually arrive.';
      return Object.hasOwn(rules,r.rule)?rules[r.rule]:'Checks the supplied value using '+r.rule+'.';
    };
    return '<details class="jobNeeds coverage"><summary>Checks & corrections · '+count(c.calls,'model call')+
      (c.scripts?' · '+count(c.scripts,'Script confirmation'):'')+'</summary>'+
      '<p>'+count(c.reviews,'review check')+' included · '+count(c.decisions,'human decision')+'. '+
      (c.agents?'Explicit schemas · '+c.contracts+' of '+c.agents+'. '+(c.contracts<c.agents?'The rest return named text fields.':''):'')+'</p>'+
      '<small>One pass through the planned steps before retries. '+(c.dynamic?'Generated steps can add calls. ':'')+
      (c.conditional||c.skipped?'Conditions can skip steps. ':'')+'Tool calls are separate. Cost is unknown.</small>'+
      (c.changes.length?'<h4>One correction</h4>'+c.changes.map(r=>'<p><strong>'+link(r.target)+'</strong> · up to '+
        count(r.calls,'more model call')+(r.scripts?' · '+count(r.scripts,'Script confirmation'):'')+
        '<small>Returned by '+r.triggers.map(link).join(', ')+'</small></p>').join(''):'')+
      (c.evidence.length?'<h4>What each step checks</h4><small>These are planned checks. '+(c.scripts?'Check actual behavior separately. A receipt confirms only the reported bytes.':'Review each result before relying on it.')+'</small>'+
        c.evidence.map(r=>'<p>'+link(r.node)+(r.conditional?' · Conditional':'')+'<small>'+esc(proof(r))+'</small></p>').join(''):'')+
      '</details>';
  }
  return {describe,scope,editor,read,bind,equal,issue,active,pending,readiness,coverage};
})();
