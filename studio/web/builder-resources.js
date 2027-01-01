'use strict';
// Metadata belongs to the proposal, never the executable graph or shared prompt.
globalThis.BuilderResources=(()=>{
  const reviews=new WeakMap();
  const btn=(id,title,cls='raised')=>'<button type="button" class="'+cls+'" id="'+id+'">'+esc(title)+'</button>';
  function remember(data){
    reviews.set(data.graph,{suggestions:data.resourceSuggestions||[],findings:data.resourceFindings||[]});
  }
  function collect(g,out=new Map(),prefix=''){
    for(const n of g.nodes){
      if(n.kind==='agent'){
        const wires=g.edges.filter(e=>e.to===n.id).map(e=>e.from+(e.outlet?' / '+e.outlet:'')+' → '+e.port+' · '+e.type+' · '+e.when);
        out.set(prefix+n.id,{n,wires});
      }
      if(['cycle','repeat'].includes(n.kind)&&(n.config.limit??1)>0)
        collect(g.packages[n.config.pin],out,prefix+n.id+'/');
    }
    return out;
  }
  function configured(access){
    if(!access)return 'Run defaults';
    if(!access.tools.length&&!access.instructions.length&&!access.mcp?.length)return 'No tools or extra guidance';
    return ResourcePlan.describe(access);
  }
  const priorKey=row=>JSON.stringify([row?.n.config.prompt,row?.n.config.fields,row?.n.out,row?.wires]);
  // Compare only the selected or requested resources. Even an exact catalog
  // match says nothing about a live server, permission or use in this run.
  function localCheck(rows, active, review){
    const button=$('builderCatalog'), output=$('builderAvailability');
    if(!button||!rows.length)return;
    const current=()=>button.isConnected&&button===$('builderCatalog')&&active();
    button.onclick=async()=>{
      if(!current()||button.disabled)return;
      button.disabled=true;
      output.textContent='Checking local versions and registrations…';
      try{
        const data=await api('agent-catalog',{});
        if(!current())return;
        const byID=new Map(data.instructions.map(p=>[p.id,p]));
        const servers=new Map((data.servers||[]).map(s=>[s.name,s]));
        output.innerHTML=rows.map((r,i)=>{
          const a=r.n.config.access;
          const lines=[];
          for(const pin of a?.instructions||[]){
            const local=data.instructions.find(p=>p.id===pin.id&&p.digest===pin.digest)||byID.get(pin.id);
            lines.push((!local?'No local match':local.digest===pin.digest?'Version matches':'Version changed')+' · '+pin.id);
          }
          for(const s of r.suggestions){
            if(s.kind==='tool'||a?.instructions.some(p=>p.id===s.name||p.id.split('/').at(-1)===s.name))continue;
            const matches=data.instructions.filter(p=>p.name===s.name||p.id===s.name);
            lines.push(s.name+' · '+(!matches.length?'No local match':matches.length===1?'One local match':
              matches.length+' local matches')+' · Suggested only');
          }
          for(const entry of a?.mcp||[]){
            const server=servers.get(entry.server);
            const missing=entry.tools.map(t=>t.name).filter(name=>!server?.tools.includes(name));
            lines.push(entry.server+' · '+(!server?'No registration found':missing.length?
              'Tools not listed · '+missing.join(', '):'Tools listed in settings')+(server?.notice?' · '+server.notice:''));
          }
          return '<section><strong>'+esc(r.n.label+' · '+r.key)+'</strong>'+
            lines.map(line=>'<small'+(/Version changed|No local match|not listed|No registration/.test(line)?' class="resStop"':'')+'>'+esc(line)+'</small>').join('')+
            (r.guidance?btn('builderPin'+i,'Compare guidance'):'')+'</section>';
        }).join('')+
          (data.warnings||[]).map(w=>'<p class="resStop">'+esc(w)+'</p>').join('')+
          '<small>Catalog snapshot only. Check current versions in Run. Review server tools separately in the editor. Check actual calls in Evidence.</small>';
        rows.forEach((r,i)=>{
          if(r.guidance)$('builderPin'+i).onclick=()=>review([{...r,guidanceOnly:true}]);
        });
        button.textContent='Check again';
        output.scrollIntoView({block:'nearest'});
      }catch(e){
        if(current())output.textContent='Local check incomplete. '+e.message;
      }finally{
        if(button.isConnected)button.disabled=false;
      }
    };
  }
  async function mount(el,source,g,active,accept){
    if(!el||!g)return;
    const meta=reviews.get(g)||{findings:[],suggestions:[]};
    const prior=collect(source),now=collect(g);
    el.innerHTML='<small>Checking actual routes and configured access locally…</small>';
    try{
      const inventory=await api('resource-inventory',{graph:g});
      const {digest,findings,plan,recipients,passages}=inventory;
      if(!el.isConnected||el!==$('resBuilder'))return;
      const tasks=[],removed=[];
      for(const [key,before] of prior)if(!now.has(key))removed.push(key+' · '+configured(before.n.config.access));
      for(const [key,row] of now){
        const before=prior.get(key),access=row.n.config.access;
        const notes=findings.filter(hit=>hit.node===key);
        const changed=!!before&&priorKey(before)!==priorKey(row);
        const suggestions=meta.suggestions.filter(item=>item.node===key);
        const idOnly=notes.some(r=>r.code==='source_ids');
        const reader=idOnly||notes.some(r=>r.code==='reader');
        const guidance=!!access?.instructions.length||suggestions.some(s=>s.kind!=='tool');
        const limited=notes.some(r=>['supplied_only','private_default'].includes(r.code))&&
          !notes.some(r=>r.code==='research_setup');
        const discovery=!limited&&(notes.some(r=>r.code==='research_setup')||
          suggestions.some(s=>s.kind==='tool'&&s.name==='search_web'));
        const enabled=AgentTools.allowsRun(access);
        const unselected=access&&suggestions.filter(s=>s.kind==='tool'&&!access.tools.includes(s.name)&&
          !(enabled&&['search_web','list_files','read_file','search_files','write_file'].includes(s.name)));
        const proposed=suggestions.map(s=>{
          const chosen=s.kind==='tool'?access?.tools.includes(s.name):
            access?.instructions.some(p=>p.id===s.name||p.id.split('/').at(-1)===s.name);
          const state=chosen?'Configured · review in Run':s.kind!=='tool'?'Find the local version':
            s.name==='search_web'?limited?'May conflict with the task. Keep the restriction and use supplied material.':
            !enabled?'Requires run tools':'Approve a public topic or exact searches in Run':
            ['list_files','read_file','search_files','write_file'].includes(s.name)?
            !enabled?'Requires run tools':'Working folder only · review in Run':
            ['list_sources','search_sources','read_source'].includes(s.name)?
            access?'Review selection':'Inherited if available and approved':'Check the provider or use supplied passages';
          return '<p><strong>'+esc(s.name)+'</strong> · '+esc(state)+'</p><small>'+esc(s.reason)+
            ' · Proposed data · '+esc(s.data)+'</small>';
        }).join('');
        const why=notes.filter(f=>!['unverified_guidance','source_ids'].includes(f.code)).map(f=>f.message+' '+f.fix);
        if(unselected?.length)why.unshift('Outside this Agent’s current selection · '+unselected.map(s=>s.name).join(', ')+'. Review what each tool can see or use supplied evidence.');
        if(changed||meta.findings.some(f=>f.node===key&&f.code==='changed_task'))why.unshift('Same ID, changed task or input. Recheck who should see the data.');
        if(!before)why.unshift('New Agent. Confirm the purpose and its recipients.');
        const requires=!!(notes.length||suggestions.length||changed||why.length);
        tasks.push({key,reader,idOnly,guidance,discovery,limited,passage:passages?.[key],reason:why.join(' '),suggestions,requires,changed,proposed,prior:before,...row});
      }
      tasks.sort((a,b)=>Number(b.reader)-Number(a.reader)||Number(b.discovery)-Number(a.discovery)||Number(b.requires)-Number(a.requires)||Number(b.changed)-Number(a.changed));
      const unresolved=tasks.filter(t=>t.requires),routes=findings.filter(r=>r.code==='branch_port');
      const readers=tasks.filter(t=>t.reader);
      const local=tasks.filter(t=>t.guidance||t.n.config.access?.mcp?.length);
      const choices=tasks.filter(t=>t.requires||t.suggestions.length);
      const searches=tasks.filter(t=>t.discovery);
      const risk=routes.length+unresolved.length;
      const count=plan.calls.filter(c=>c.kind==='review').reduce((n,c)=>n+c.turns,0);
      const setup=globalThis.SetupReview?.assess(g,inventory);
      let markup=(plan.destinations?.length?ScriptReview.notice(plan,g):'')+
        (setup?SetupReview.compact(setup):'')+
        '<strong>Structure validated · '+plan.expanded+' steps</strong>'+
        '<p>'+plan.turns+' planned model calls including '+count+' review checks. Branches, revisions and retries can change this. Tool calls are separate.</p>'+
        '<small>Setup only. A simulation assumes model outputs. Use Evidence to check actual work. Private settings may have been hidden from Smith.</small>';
      if(risk)markup+='<p class="resStop">'+(unresolved.length?unresolved.length+' Agent'+(unresolved.length===1?'':'s')+' to review. ':'')+
        (readers.length?readers.length+' may need original files. ':'')+routes.map(r=>esc(r.node+' · '+r.message+' '+r.fix)).join(' ')+'</p>';
      if(readers.length){
        const ids=readers.filter(t=>t.idOnly);
        markup+='<section class="toolReadiness"><strong>Original files · '+readers.length+
          (readers.length===1?' Agent':' Agents')+'</strong><p>'+
          (ids.length?'Read files needs an exact ID. List files can find IDs when the input only gives a file count. ':'')+
          (ids.length<readers.length?'Check for earlier passages before adding a reader. ':'')+
          'Compare a change to this proposal. Select originals and review access separately in Run.</p>'+
          btn('builderReaders',ids.length===readers.length?'Compare file lookup':'Compare file readers')+'</section>';
      }
      if(local.length)markup+='<section class="toolReadiness"><strong>Local skills and connections</strong>'+
        '<small>Compare file versions and registered tools on this Mac. Nothing is sent and no server starts.</small>'+
        btn('builderCatalog','Check local setup')+'<div id="builderAvailability" role="status"></div></section>';
      if(searches.length){
        const defaults=searches.filter(s=>AgentTools.allowsRun(s.n.config.access)).length,explicit=searches.length-defaults;
        markup+='<section class="toolReadiness"><strong>Research setup · '+searches.length+
          (searches.length===1?' Agent':' Agents')+'</strong><p>'+
          (defaults?defaults+(defaults===1?' inherits':' inherit')+' run tools. In Run, approve a public topic for selected Agents or allow exact searches. ':'')+
          (explicit?explicit+(explicit===1?' uses an explicit selection':' use explicit selections')+' without the built-in web tool. ':'')+
          'Working files start in a separate run folder. Search results are excerpts. Check how each step will get original material.</p>'+
          btn('builderResearch','Review research access')+'</section>';
      }
      markup+='<div class="resActions">'+btn('builderRoutes','Test routes locally')+
        (choices.length?btn('builderResourceReview','Review resources · '+choices.length):'')+
        (meta.previous?btn('undoBuilderResources','Undo resource change','quiet'):'')+'</div>';
      if(meta.change)markup+='<details><summary>Local resource changes</summary>'+ResourcePlan.summary(meta.change)+'</details>';
      if(removed.length)markup+='<details><summary>Removed Agents · '+removed.length+'</summary>'+
        '<p>Earlier access cannot follow a replacement ID.</p>'+removed.map(s=>'<small>'+esc(s)+'</small>').join('')+'</details>';
      if(tasks.length)markup+='<details id="builderAgents"><summary>Agents by task · '+tasks.length+'</summary>'+
        '<p>Original tools can use the approved selection. Guidance supplies instructions only. No access is approved by this proposal.</p>'+
        '<details><summary>Possible original recipients · '+Object.keys(recipients).length+'</summary>'+
        '<small>'+esc(Object.keys(recipients).join(', ')||'None')+'</small></details>'+
        tasks.map((r,i)=>'<details'+(i===0&&r.requires?' open':'')+'><summary>'+esc(r.n.label+' · '+r.key)+'</summary>'+
          '<p>'+esc(configured(r.n.config.access))+'</p>'+
          (r.idOnly?'<small>Read files needs an exact ID. Compare file lookup if IDs are missing.</small>':'')+
          (r.reason?'<small>'+esc(r.reason)+'</small>':'')+r.proposed+
          (r.reader||r.passage?.routes.length?ResourcePlan.passageHint(r.passage):'')+
          (r.changed?'<details><summary>Earlier task and routes</summary><pre>'+
            esc(r.prior.n.config.prompt+'\n'+r.prior.wires.join('\n'))+'</pre></details>':'')+
          '<details><summary>Proposed instructions and routes</summary><pre>'+
            esc(r.n.config.prompt+'\n'+r.wires.join('\n'))+'</pre></details>'+
          btn('builderAgent'+i,'Compare resources')+'</details>').join('')+'</details>';
      el.innerHTML=markup;
      const notice=$('proposalRoute'),problem=el.querySelector('[data-route-stop]');
      if(notice&&problem){
        notice.innerHTML=btn('proposalResult','Run blocked · Review required result','raised');
        $('proposalResult').onclick=()=>{
          if(!active()||!problem.isConnected)return;
          problem.closest('details').open=true;
          problem.focus({preventScroll:true});
          problem.scrollIntoView({block:'start'});
        };
      }
      const review=targets=>{
        if(!active())return;
        ResourcePlan.open({definition:g,digest,targets,active,proposal:true,apply(result){
          if(!active())return;
          reviews.set(result.graph,{...meta,previous:g,change:result});
          accept(result.graph,'Compared and updated '+result.changes.length+
            ' Agent selection(s) in this proposal. No permissions were granted.');
        }});
      };
      $('builderRoutes').onclick=()=>{if(active())RoutePreview.open(g);};
      if($('undoBuilderResources'))$('undoBuilderResources').onclick=()=>{
        if(active())accept(meta.previous,'Restored the previous proposal. Your workflow is unchanged.');
      };
      if(setup)globalThis.AgentRoles?.bind(el,setup,row=>{
        const task=tasks.find(t=>t.key===row.key);
        if(task&&active())return review([task]);
      });
      localCheck(local,active,review);
      if($('builderReaders'))$('builderReaders').onclick=()=>review(readers.map(r=>({...r,lookup:true})));
      if($('builderResearch'))$('builderResearch').onclick=()=>review(searches);
      if($('builderResourceReview'))$('builderResourceReview').onclick=()=>review(choices);
      tasks.forEach((r,i)=>$('builderAgent'+i).onclick=()=>review([r]));
      const log=el.closest('#thread');
      // Resource lookups may finish after the reader has started comparing instructions.
      if(log?.scrollHeight&&!log.querySelector('#taskCompare')){
        const problem=el.querySelector?.('.scriptDestination');
        if(problem)log.scrollTop+=problem.getBoundingClientRect().top-log.getBoundingClientRect().top-10;
        else log.scrollTop=log.scrollHeight;
      }
    }catch(e){
      if(el.isConnected)el.textContent='Local checks incomplete. '+e.message;
    }
  }
  // Keep suggestions with the verified graph, never with another proposal's
  // undo history or grant. The caller checked that only presentation changed.
  function carry(from,to){
    const row=reviews.get(from);
    if(row)reviews.set(to,{suggestions:row.suggestions,findings:row.findings});
  }
  return {mount,remember,carry};
})();
