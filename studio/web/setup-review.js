'use strict';
// A local review of the assembled definition. No grants, graph metadata or draft
// decisions live here. Never treat prompt hints as proof of an execution failure.
globalThis.SetupReview=(()=>{
  const parentKey=key=>key.split('/')[0];
  const canonical=key=>key.replace(/:\d+\//g,'/');
  const title=(row)=>row.step.label+' · '+row.key;
  const request=g=>api('resource-inventory',{graph:g});
  const plural=(n,s)=>n+' '+s+(n===1?'':'s');
  const button=(id,text,cls='raised')=>'<button type="button" class="'+cls+'" id="'+id+'">'+esc(text)+'</button>';
  function steps(g){
    const records=new Map();
    function visit(local,prefix,outerGate){
      const incoming=new Map(),leads=new Map(),byID=new Map(local.nodes.map(n=>[n.id,n]));
      for(const step of local.nodes){
        incoming.set(step.id,[]);leads.set(step.id,[]);
      }
      for(const edge of local.edges){
        incoming.get(edge.to).push(edge);
        leads.get(edge.from).push(prefix+edge.to);
      }
      function path(id){
        const todo=[id],seen=new Set();
        let conditional=outerGate,wrapped=false;
        while(todo.length){
          const here=todo.pop();
          if(seen.has(here))continue;
          seen.add(here);
          for(const wire of incoming.get(here)){
            if(wire.when!=='always')conditional=true;
            const prior=byID.get(wire.from);
            if(['cycle','repeat','dynamic'].includes(prior.kind))wrapped=true;
            todo.push(wire.from);
          }
        }
        return {conditional,wrapped};
      }
      for(const step of local.nodes){
        const key=prefix+step.id;
        const route=path(step.id);
        const wires=incoming.get(step.id).map(w=>({...w,from:prefix+w.from}));
        records.set(key,{key,step,...route,incoming:wires,next:[...new Set(leads.get(step.id))],issues:[]});
        if(['cycle','repeat'].includes(step.kind)&&(step.config.limit??1)>0){
          visit(local.packages[step.config.pin],key+'/',route.conditional||!!step.config.until);
        }
      }
    }
    visit(g,'',false);
    return records;
  }

  function assess(g,inventory){
    const {findings=[],plan,passages={},recipients={}}=inventory;
    const definitions=steps(g);
    const flexible=Object.values(plan.collections||{}).includes('');
    const dynamic=[...definitions.values()].some(r=>r.step.kind==='dynamic');
    const versions=[];
    const add=(row,code,name,reason,fix,gap=false)=>{
      if(!row.issues.some(i=>i.code===code))row.issues.push({code,name,reason,fix,gap});
    };
    for(const item of plan.resultRoutes||[]){
      const row=definitions.get(canonical(item.conflict));
      if(!row)continue;
      row.stop ||= item.blocked;
      const issue=describe(item,definitions);
      add(row,'result_'+canonical(item.node),issue.name,issue.reason,issue.fix,!item.conditional);
      row.resultConflict=true;
    }
    for(const finding of plan.destinations||[]){
      const row=definitions.get(canonical(finding.node));
      if(!row)continue;
      if(!row.writer||finding.blocked)row.writer=finding;
      row.stop ||= finding.blocked;
      add(row,'destination','Folder unavailable in the temporary home',
        'Script line '+finding.line+'. '+finding.message,finding.fix,true);
    }
    for(const check of inventory.coverage?.reviewOrder||[]){
      const row=definitions.get(canonical(check.node));
      if(row?.step.kind!=='review')continue;
      const index=check.criterion+1;
      const prefix=check.conditional?'If this route runs, ': '';
      if(check.kind==='file'){
        const later=definitions.get(canonical(check.later));
        if(!later)continue;
        row.laterEvidence=later;
        add(row,'later_file','Check '+index+' may need a later result',
          prefix+(prefix?'the':'The')+' review runs before “'+title(later)+'”. It cannot use that step’s file evidence.',
          'Review the source here. Require the written file and any interaction test after the writer, before final approval.');
      }else if(check.kind==='policy'){
        row.policySource=definitions.get(canonical(row.incoming.find(w=>w.port==='artifact')?.from||row.incoming[0]?.from||''));
        add(row,'policy_source','Check '+index+' may need the expected policy',
          (check.conditional?'Check which inputs arrive on this route. ':'')+
          'The review sees the author’s inputs. The task prompt stays with the author. Extra review context comes from the draft.',
          'Look for the approved policy in those inputs. If missing, connect it to the author so the reviewer can compare it independently.');
      }
    }
    for(const row of definitions.values()){
      const {key,step}=row,c=step.config,a=c.access;
      if(a?.instructions?.length||a?.mcp?.length)versions.push(row);
      if(step.kind==='api'&&c.mock)
        add(row,'sample','This API uses a sample','This step returns the saved example. It cannot establish what a live service returns.',
            'Keep the sample for a rehearsal. For a live request, review the endpoint and credentials in the API step.');
      if(step.kind!=='agent')continue;
      const reader=Object.hasOwn(passages,key)?passages[key]:null;
      row.skipped=!!reader?.skipped;
      // An extra Always input could activate an optional Agent. Do not
      // change eligibility, a package contract or a fixed inventory.
      const safe=c.startOnRun!==true&&!dynamic&&!key.includes('/')&&!row.conditional&&!row.wrapped&&
        !Object.keys(plan.collections||{}).length&&!!recipients[key]?.length;
      for(const requirement of inventory.requirements||[]){
        if(!requirement.missing||canonical(requirement.node)!==key||!globalThis.AgentNeeds)continue;
        const need=requirement.missing,state=requirement.states[need];
        const issue=AgentNeeds.issue(need,state);
        const stop=requirement.route==='active';
        row.stop ||= stop;
        add(row,'need_'+need,issue.name,(stop?'':'If this branch runs, ')+(stop?issue.reason:'check this tool. '+issue.reason),issue.fix,stop);
        if(state==='input')row.canAdd=safe;
      }
      if(a?.tools?.length&&(!flexible||dynamic)){
        add(row,'no_input','File tools have no Local references input',
          dynamic?'Local references are unavailable in a workflow with generated steps.':
          'You selected tools for original files. This workflow has no place to choose those files for this run.',
          'Connect a file input with a Sources check, or supply the text and review any unused tools. A filename alone gives the Agent no contents.',true);
        row.canAdd=safe;
      }
      const notes=findings.filter(f=>f.node===key);
      const has=code=>notes.some(n=>n.code===code);
      if(!row.skipped&&!has('supplied_only')&&(has('reader')||has('original_input')||has('source_ids'))){
        const earlier=reader?.routes?.[0];
        if(!a&&has('original_input')&&!earlier)row.canAdd=safe;
        const id=has('source_ids');
        if(!row.issues.some(i=>i.code==='no_input')){
          const text=earlier?'An earlier producer, '+earlier.source+', can pass text through '+earlier.port+
            (earlier.conditional?' on a conditional route.':'.')+' Check the exact passage in Evidence.':
            id?'Read files needs an exact file ID. The file count does not supply it.':
            'The task or its review mentions originals. The current setup cannot retrieve them directly with the selected file tools.';
          add(row,'reader',earlier?'Confirm the earlier passage':id?'Check file IDs':'Check the source of the evidence',text,
            earlier?'Keep this step tool-free if supplied evidence is enough.':
            id?'Supply the ID or review List files and Search text.':'Use an approved excerpt or review the input and tools together.');
        }
      }
      const discovery=has('research_setup')||has('research_path');
      if(!row.skipped&&discovery&&!has('supplied_only')&&a&&!a.runTools&&!a.mcp?.length&&!row.issues.length)
        add(row,'research','Check the research route','This Agent cannot use Exa with this selection.',
          'Check supplied evidence first. If new searches are needed, review run tools here and approve the public scope in Run.');
      if(!row.skipped&&(has('restricted')||has('private_default')))
        add(row,'scope','Check the intended access','The instructions may limit the tools selected for this task.',
          'Keep deliberate restrictions. Review what the Agent should receive before starting.');
    }
    for(const f of findings)if(f.code==='branch_port'&&definitions.has(f.node))
      add(definitions.get(f.node),f.code,'Check the condition on the wire',f.message,f.fix);
    g.edges.forEach((e,index)=>{
      const row=definitions.get(e.to);
      if(e.type!=='boolean'||!row)return;
      const branch=['only-true','only-false'].includes(e.port)&&e.when!==e.port&&row.issues.some(i=>i.code==='branch_port');
      if(branch||row.resultConflict&&e.when!=='always')
        (row.wires??=[]).push({index,from:e.from,port:e.port,condition:row.resultConflict?e.when:''});
    });
    for(const row of definitions.values()){
      row.issues.sort((a,b)=>Number(b.gap)-Number(a.gap));
      row.gap=!!row.issues[0]?.gap;
    }
    const rows=[...definitions.values()].filter(r=>r.issues.length)
      .sort((a,b)=>Number(!!b.stop)-Number(!!a.stop)||Number(b.gap)-Number(a.gap));
    return {rows,definitions,versions,plan,coverage:inventory.coverage,recipients,findings,passages,digest:inventory.digest,
            gaps:rows.filter(r=>r.gap).length,inputs:g.nodes.filter(n=>n.kind==='input').length};
  }

  function displayRecipient(key,work){
    const step=work.definitions.get(canonical(key))?.step;
    const names={list_sources:'List files',search_sources:'Search text',read_source:'Read files'};
    return '<li><bdi>'+esc(step?step.label+' · '+key:key)+'</bdi><small>'+
      esc(work.recipients[key].map(tool=>names[tool]||tool).join(', '))+'</small></li>';
  }

  function addSource(g,row){
    if(!row.canAdd||row.step.kind!=='agent'||row.step.config.startOnRun===true||
        !g.nodes.includes(row.step))throw Error('Recheck the workflow before adding an input.');
    const draft=copy(g),target=row.key;
    const fresh=base=>unique(base,draft.nodes.map(n=>n.id));
    const source={id:fresh('originals'),label:'Local references',kind:'input',out:'object',config:{},
      ...Arrange.initial(draft,'input',target)};
    draft.nodes.push(source);
    const check={id:fresh('inventory'),label:'Check original files',kind:'check',out:'object',config:{op:'sources',arg:''},
      ...Arrange.initial(draft,'check',source.id)};
    draft.nodes.push(check);
    const port=unique('originals',draft.edges.filter(e=>e.to===target).map(e=>e.port));
    draft.edges.push({from:source.id,to:check.id,port:'files',type:'object',when:'always'},
      {from:check.id,to:target,port,type:'object',when:'always'});
    return {draft,source,check,port};
  }

  function describe(item,definitions){
    const name=id=>definitions.get(canonical(id))?.step.label||id;
    const condition=item.flag?
      '“'+name(item.conflict)+'” needs “'+name(item.flag)+'” to be both true and false.':
      'No active input can reach “'+name(item.conflict)+'”.';
    const result=item.source===item.node?'The text and receipt cannot arrive together.':
      '“'+name(item.node)+'” cannot receive a result from “'+name(item.source)+'”.';
    return {
      name:item.conditional?'Check this branch before using it':'A required result is unreachable',
      reason:condition+' '+result,
      fix:'Review the incoming wires. Keep the required check. Use Try safely to test each choice.'
    };
  }

  async function blocked(plan,g,digest,editable,still){
    // Run can be selected before the editor's background review has painted.
    // Resolve the same draft first so Inspect returns to a usable control.
    if(editable){
      let work;
      try{work=await review(g,digest);}
      catch{ /* The validated plan still describes the missing result. */ }
      if(!still()||$('modal').open||graph!==g)return;
      editable=canEdit();
      if(work&&editable)install(g,work);
    }
    const definitions=steps(g),items=plan.resultRoutes.filter(r=>r.blocked);
    const rows=items.map(r=>definitions.get(canonical(r.conflict)));
    modal('A required result is unreachable',
      '<p>Nothing started. '+esc(plural(plan.turns,'planned model turn'))+' in the full plan.</p>'+
      items.map((r,i)=>{
        const row=rows[i],issue=describe(r,definitions);
        return '<section class="setupReview"><h3><bdi>'+esc(row?title(row):r.conflict)+'</bdi></h3>'+
          '<p>'+esc(issue.reason)+'</p><p>'+esc(issue.fix)+'</p>'+
          (editable&&row?button('requiredLocate'+i,row.key.includes('/')?'Inspect parent Cycle':'Inspect conditions'):'')+
          '</section>';
      }).join('')+
      '<p>To work on an independent result, select that step and review Run to here.</p>'+
      '<div class="row">'+button('requiredBack','Back','primary')+'</div>');
    click('requiredBack',closeModal);
    if(editable)rows.forEach((row,i)=>{
      if(!row)return;
      click('requiredLocate'+i,()=>{
        if(!still()||!canEdit()||!same(g,graph))throw Error('The workflow changed. Validate again.');
        closeModal();selectMatch(parentKey(row.key));
        $('stepSetup')?.querySelector('button')?.focus({preventScroll:true});
      });
    });
  }

  const label=r=>r.stop?'Blocks this run':r.gap?'Needs setup':'Review';
  function route(work,r){
    const after=r.next.map(id=>work.definitions.get(id)).filter(Boolean);
    const guard=r.skipped?'Skipped on this route':r.conditional?'Check the branch':r.key.includes('/')?'Inside a Cycle':'';
    return '<small class="setupRoute">'+esc([guard,after.length?'Feeds '+after.map(t=>t.step.label).join(', '):
      r.key.includes('/')?'Check the parent output':'End of this path'].filter(Boolean).join(' · '))+'</small>';
  }
  const reason=issue=>'<strong>'+esc(issue.name)+'</strong><p>'+esc(issue.reason)+'</p><p>'+esc(issue.fix)+'</p>';
  function overview(work,editable=false){
    const {rows,gaps,versions}=work;
    const roles=(globalThis.AgentNeeds?.coverage(work)||'')+
      (globalThis.AgentRoles?.view(work,editable?'edit':'view')||'')+
      (typeof Steps==='undefined'?'':Steps.proofList?.(work)||'');
    if(!rows.length&&!versions.length)return roles;
    const lead=gaps?plural(gaps,'step')+(gaps===1?' needs setup':' need setup'):rows.length?'Review '+plural(rows.length,'step'):'Check local versions';
    const body=rows.map((r,i)=>{
      const actions=!editable?'':'<div class="row wrap">'+
        (r.canAdd&&!proposal?button('setupAdd'+i,'Preview file input','primary'):'')+
        (r.policySource?button('setupAuthor'+i,'Inspect author inputs'):'')+
        (r.laterEvidence?button('setupLater'+i,'Inspect later step'):'')+
        (r.wires||[]).map(w=>button('setupWire'+w.index,'Inspect '+w.from+' → '+w.port+(w.condition?' · '+w.condition:''))).join('')+
        button('setupLocate'+i,r.key.includes('/')?'Inspect parent Cycle':'Inspect step')+'</div>';
      return '<details class="setupTask"'+(i?'':' open')+'><summary><span>'+esc(label(r))+'</span> · <bdi>'+esc(title(r))+'</bdi></summary>'+
        '<div>'+(r.writer?ScriptReview.notice({destinations:[r.writer]}):'')+
          r.issues.filter(i=>i.code!=='destination').map(reason).join('')+route(work,r)+actions+'</div></details>';
    }).join('');
    const inventory=versions.length?'<div class="setupVersions">'+
      button('setupLookup','Check local versions')+
      '<small>Compare pinned guidance and listed server tools on this Mac. No connections or file grants.</small>'+
      '<div id="setupVersions" role="status"></div></div>':'';
    return '<section class="setupReview" aria-label="Workflow setup"><h3>'+esc(lead)+'</h3>'+
      '<small>'+plural(work.inputs,'input')+' at run start · '+plural(work.plan.gates?.length||0,'human decision')+
      ' · Permissions are separate.</small>'+body+inventory+'</section>'+roles;
  }

  function compact(work,inRun=false,fix=null){
    const rows=work.rows.filter(r=>!r.writer||r.resultConflict);
    const gaps=rows.filter(r=>r.gap).length;
    const roles=(globalThis.AgentNeeds?.coverage(work)||'')+
      (globalThis.AgentRoles?.view(work,inRun?(fix?.roles?'run':'view'):'proposal')||'')+
      (typeof Steps==='undefined'?'':Steps.proofList?.(work)||'');
    if(!rows.length)return roles;
    const order=rows.find(r=>r.laterEvidence||r.policySource);
    return '<details class="setupReview"><summary>'+esc(gaps?
      'Needs setup · '+plural(gaps,'step'):'Check setup · '+plural(rows.length,'step'))+
      (order?' · '+esc(order.laterEvidence?'Check evidence order':'Check review inputs'):'')+'</summary>'+
      rows.map((r,i)=>'<div class="setupCompact"'+(r.stop&&r.resultConflict?' data-route-stop tabindex="-1"':'')+
        '><strong><bdi>'+esc(title(r))+'</bdi></strong>'+
        r.issues.map(i=>'<p>'+esc(i.name+'. '+i.reason+' '+i.fix)+'</p>').join('')+route(work,r)+
        (fix&&r.canAdd?(fix.editable?button('runAddFiles'+i,'Preview file input'):'<p>'+esc(fix.reason)+'</p>'):
          fix&&r.issues.some(issue=>issue.code==='no_input')?
            '<p>Inspect this route in the full draft. Adding an input here could change when this step runs or which files it receives.</p>':'')+
        '</div>').join('')+
      '<small>'+(inRun?'A preview leaves this run and your files unchanged.':
        'Review the proposal before applying it. Choose Validate in the editor for repair options.')+
      ' Use Evidence to check actual calls.</small></details>'+roles;
  }

  function compare(work,catalog){
    const instructions=new Map(catalog.instructions.map(p=>[p.id,p.digest]));
    const servers=new Map((catalog.servers||[]).map(s=>[s.name,s]));
    const checks=[];
    for(const row of work.versions){
      const a=row.step.config.access;
      const issues=[];
      for(const pin of a.instructions||[]){
        const hash=instructions.get(pin.id);
        if(hash!==pin.digest)issues.push((hash?'Version changed · ':'No local version · ')+pin.id);
      }
      for(const m of a.mcp||[]){
        const server=servers.get(m.server);
        if(!server){issues.push('No registration · '+m.server);continue;}
        const missing=m.tools.map(t=>t.name).filter(name=>!server.tools.includes(name));
        if(missing.length)issues.push('Tools missing · '+m.server+' · '+missing.join(', '));
        if(server.notice)issues.push(m.server+' · '+server.notice);
      }
      if(issues.length)checks.push({row,issues});
    }
    return checks;
  }

  function bind(work,still,editable){
    function locate(control,row){
      control.onclick=guard(()=>{
        if(!still()||!control.isConnected)throw Error('The workflow changed. Validate again.');
        closeModal();selectMatch(parentKey(row.key));
        const target=$('stepSetup');
        if(target&&!target.hidden)target.querySelector('button')?.focus({preventScroll:true});
      });
    }
    if(editable)work.rows.forEach((row,i)=>{
      locate($('setupLocate'+i),row);
      if(row.policySource)locate($('setupAuthor'+i),row.policySource);
      if(row.laterEvidence)locate($('setupLater'+i),row.laterEvidence);
      for(const w of row.wires||[])click('setupWire'+w.index,()=>{
        if(!still()||!canEdit())throw Error('The workflow changed. Validate again.');
        closeModal();select(w.index);$('when')?.focus();
      });
      const btn=$('setupAdd'+i);
      if(btn)btn.onclick=guard(()=>preview(btn,row,work,still));
    });
    if(editable)globalThis.AgentRoles?.bind($('content'),work,row=>{
      if(!still()||!canEdit())throw Error('The workflow changed. Validate again.');
      closeModal();selectMatch(parentKey(row.key));
      if(!row.key.includes('/')&&row.step.kind==='agent'){
        const target=$('agentChoose');
        target?.scrollIntoView({block:'nearest'});
        target?.focus({preventScroll:true});
      }
    });
    const lookup=$('setupLookup');
    if(!lookup)return;
    lookup.onclick=guard(async()=>{
      if(!lookup.isConnected||!still()||lookup.disabled)return;
      const out=$('setupVersions');
      const live=()=>lookup.isConnected&&still()&&out===$('setupVersions');
      lookup.disabled=true;out.textContent='Checking local settings…';
      try{
        const catalog=await api('agent-catalog',{});
        if(!live())return;
        const missing=compare(work,catalog);
        if(cached?.work===work&&editable){
          cached.lastCheck=missing.map(({row})=>({...row,gap:true,
            issues:[{name:'Local versions need review. Check again before starting.'}]}));
          paint();
        }
        out.innerHTML=(missing.length?'<p><strong>Needs setup at last check · '+plural(missing.length,'step')+'</strong></p>'+
          missing.map(({row,issues},i)=>
          '<p><strong>'+esc(title(row))+'</strong></p>'+issues.map(s=>'<p>'+esc(s)+'</p>').join('')+
          (editable?button('setupVersion'+i,'Inspect step'):'')).join(''):
          '<p>Listed tools and pinned versions match the current catalog.</p>')+
          (catalog.warnings||[]).map(t=>'<p>'+esc(t)+'</p>').join('')+
          '<small>Snapshot only. Check again in Run. Server availability and actual use are still unknown.</small>';
        if(editable)missing.forEach(({row},i)=>locate($('setupVersion'+i),row));
      }catch(e){
        if(live())out.textContent='Could not compare the settings. Check the local catalog again.';
      }finally{if(lookup.isConnected)lookup.disabled=false;}
    });
  }

  // Validate and Run use the same guarded rewrite and the same recipient list.
  async function prepare(g,row,work,live){
    const {draft,source,check,port}=addSource(g,row);
    const checked=await api('validate',{graph:draft});
    if(!live())return;
    const next=await request(draft);
    if(!live())return;
    const recipients=Object.keys(next.recipients);
    if(next.digest!==checked.digest||next.plan.collections[source.id]!==''||
       next.plan.turns!==work.plan.turns||!recipients.includes(row.key)||
       !same(next.recipients,work.recipients)||next.findings.some(r=>r.code==='no_input'&&r.node===row.key)){
      throw Error('Could not confirm the new file route. The workflow is unchanged.');
    }
    const explanation='<strong>'+esc(title(row))+'</strong>'+
        '<p>Add two steps and two wires. Keep existing instructions, tools and connections.</p>'+
        '<div class="setupPath"><bdi>'+esc(source.label+' · '+source.id)+'</bdi> → <bdi>'+
          esc(check.label+' · '+check.id)+'</bdi> → <bdi>'+esc(row.key+'.'+port)+'</bdi></div>'+
        '<p>Each run needs this input. The check verifies the inventory. The Agent must still read the originals.</p>'+
        '<strong>'+plural(recipients.length,'step')+' could receive access</strong>'+
        '<p>Other eligible steps can also read originals. Review this list before choosing files.</p>'+
        '<ul>'+recipients.map(key=>displayRecipient(key,work)).join('')+'</ul>'+
        '<p>Still '+plural(next.plan.turns,'planned model call')+'. This edit opens no files, grants no access and starts no calls.</p>';
    return {draft,source,check,port,checked,explanation};
  }

  async function preview(btn,row,work,still){
    const live=()=>btn.isConnected&&still()&&canEdit()&&!proposal;
    if(!live()||btn.disabled)return;
    btn.disabled=true;
    try{
      const preview=await prepare(graph,row,work,live);
      if(!preview||!live())return;
      const {draft,explanation}=preview;
      modal('Add a file input?',
        '<section class="setupReview">'+explanation+
        '<div class="row wrap">'+button('setupBack','Back','quiet')+button('setupApply','Add input and check','primary')+
        '</div><small>Updates this draft only. Undo removes both steps and wires together.</small></section>');
      const apply=$('setupApply');
      const current=()=>still()&&canEdit()&&!proposal&&apply===$('setupApply');
      click('setupBack',()=>{
        if(!current())throw Error('The draft changed. Validate again.');
        closeModal();return validate();
      });
      click('setupApply',()=>{
        if(!current())throw Error('The workflow changed. Validate again before applying.');
        closeModal();
        edit(()=>{graph=draft;selection=row.key;});
        selectMatch(row.key);
        recheck(true);
      });
    }catch(e){if(live())throw e;}
    finally{if(btn.isConnected)btn.disabled=false;}
  }


  // Keep one exact editor snapshot. Painter updates the existing cards without
  // redrawing the canvas, moving a port or replacing a focused inspector field.
  let cached=null,observed=null,timer,serial=0;
  const canEdit=()=>!locked&&!snapshot&&!parents.length&&!repair&&!inspectorDraft&&!CycleEditor.active()&&!saving;
  const selected=(g,scope,rev)=>()=>scope===epoch&&rev===revision&&graph===g&&!inspectorDraft;
  function paint(){
    const view=cached?.current()&&!snapshot&&!locked?cached.work:null;
    const byID=new Map();
    for(const row of view?[...view.rows,...(cached.lastCheck||[])]:[]){
      const id=parentKey(row.key);
      if(!byID.has(id)||!byID.get(id).gap&&row.gap)byID.set(id,row);
    }
    const trigger=$('validate');
    if(trigger){
      const gaps=[...byID.values()].filter(r=>r.gap).length;
      trigger.classList.toggle('hasSetup',!!gaps);
      if(gaps)trigger.setAttribute('aria-label','Validate · Needs setup · '+plural(gaps,'step'));
      else trigger.removeAttribute('aria-label');
    }
    for(const el of document.querySelectorAll('#nodes > [data-node], #outline button[data-node]')){
      const row=byID.get(el.dataset.node);
      const mark=el.querySelector('.setupMarker');
      const suffix=' · Needs setup';
      const canvas=el.parentElement.id==='nodes';
      if(!row?.gap){
        if(mark){
          mark.remove();
          if(canvas&&el.getAttribute('aria-label')?.endsWith(suffix))
            el.setAttribute('aria-label',el.getAttribute('aria-label').slice(0,-suffix.length));
        }
      }else if(!mark){
        const tag=document.createElement('span');
        tag.className='setupMarker cut';
        tag.textContent='Needs setup';
        if(canvas){
          el.querySelector('.cardNote')?.prepend(tag);
          el.setAttribute('aria-label',el.getAttribute('aria-label')+suffix);
        }else el.append(tag);
      }
    }
    const info=$('stepSetup');
    if(!info)return;
    const row=byID.get(selection);
    info.hidden=!row;
    if(!row){info.replaceChildren();return;}
    if(info.dataset.setup===view.digest&&info.dataset.key===row.key&&info.querySelector('p')?.textContent===row.issues[0].name)return;
    info.dataset.setup=view.digest;info.dataset.key=row.key;
    info.innerHTML='<strong>'+esc(label(row))+'</strong><p>'+esc(row.issues[0].name)+'</p>'+
      button('setupInspect','Review workflow setup');
    click('setupInspect',validate);
  }
  function relevant(g){
    return g.nodes.some(n=>['agent','cycle','repeat','api','program'].includes(n.kind)||n.kind==='check')||
      g.edges.some(e=>e.port==='only-true'||e.port==='only-false');
  }
  function invalidate(){
    clearTimeout(timer);serial++;observed=cached=null;paint();
  }
  function install(g,work){
    clearTimeout(timer);serial++;
    const current=selected(g,epoch,revision);
    observed=current;
    cached={work,current};
    paint();
  }
  async function review(g,digest){
    if(!relevant(g))return null;
    if(cached?.current()&&graph===g&&cached.work.digest===digest)return cached.work;
    const data=await request(g);
    if(data.digest!==digest)throw Error('The setup review no longer matches this workflow.');
    return assess(g,data);
  }
  function recheck(explicit=false){
    if(!explicit&&observed?.()){paint();return;}
    clearTimeout(timer);
    const ticket=++serial;
    const g=graph,current=selected(g,epoch,revision);
    observed=current;cached=null;paint();
    if(snapshot||locked||inspectorDraft||!g.nodes.length||!relevant(g))return;
    // Only deterministic setup candidates trigger idle review. Prompt hints
    // on an ordinary new task can wait for explicit validation.
    if(!explicit&&!g.nodes.some(n=>n.kind==='program'||n.kind==='cycle'||n.kind==='repeat'||
          n.config.needs||n.config.access?.tools?.length||n.kind==='check'&&['sources','result','text_receipt','coverage_v1'].includes(n.config.op)))return;
    timer=setTimeout(async()=>{
      if(ticket!==serial||!current())return;
      try{
        const data=await request(g);
        if(ticket!==serial||!current()||locked||snapshot)return;
        const work=assess(g,data);
        install(g,work);
        if(explicit)notify('Input connected. Review files and access in Run.');
      }catch(e){
        // An incomplete draft is editable. Validate shows the specific error.
        if(explicit&&ticket===serial&&current())notify('Validate the changed workflow to review setup.');
      }
    },explicit?0:350);
  }
  async function mount(el,g,digest,active,fix=null){
    try{
      const work=await review(g,digest);
      if(!el.isConnected||!active())return;
      el.innerHTML=work?compact(work,true,fix):'';
      el.hidden=!el.innerHTML;
      if(!fix||!work)return;
      const candidates=work.rows.filter(r=>!r.writer||r.resultConflict);
      fix.roles?.(el,work,active,candidates);
      if(candidates.some(r=>r.canAdd))el.querySelector('.setupReview').open=true;
      candidates.forEach((row,i)=>{
        const btn=$('runAddFiles'+i);
        if(!btn)return;
        const live=()=>active()&&btn.isConnected&&canEdit()&&fix.current();
        btn.onclick=guard(async()=>{
          if(btn.disabled)return;
          if(!live())throw Error('The draft changed. Review the active setup before adding a file input.');
          btn.disabled=true;
          try{
            const preview=await prepare(g,row,work,live);
            if(!live()){
              if(active()&&btn.isConnected)throw Error('The setup changed. Preview this input again.');
              return;
            }
            fix.show(preview,live,btn);
          }finally{if(btn.isConnected)btn.disabled=false;}
        });
      });
    }catch(e){
      if(el.isConnected&&active()){el.hidden=false;el.textContent='Setup review unavailable. Check the steps before starting.';}
    }
  }
  return {assess,blocked,addSource,overview,compact,compare,bind,paint,invalidate,recheck,canEdit,review,install,mount};
})();
