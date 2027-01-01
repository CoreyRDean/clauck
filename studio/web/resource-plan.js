'use strict';
// Local comparison only. Run controls remain mounted. A selection cannot approve a tool or start work.
globalThis.ResourcePlan=(()=>{
  const titles={list_sources:'List files',search_sources:'Search text',read_source:'Read files'};
  const all=Object.keys(titles);
  const quoteRequest='For decisive claims grounded in selected originals, use read_source if approved. '+
    'Cite a short, single-line read on its own line as FILE_ID [start,end) exact quote. '+
    'Use the complete returned text and UTF-8 byte offsets. Report gaps. A search hit alone is insufficient.';
  const names=a=>!a?'Run defaults':a.tools.map(k=>titles[k]).join(', ')||'No original file tools';
  const info={list_sources:'See selected filenames and sizes.',search_sources:'Find passages in selected files.',read_source:'Read ranges from a selected file.'};
  const pinName=p=>p.id+' · '+p.digest.slice(0,12);
  const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const button=(id,label,cls='raised')=>'<button type="button" id="'+id+'" class="'+cls+'">'+esc(label)+'</button>';
  function proposedTools(access,item,proposal){
    // When reading is already possible, propose only a way to find file IDs.
    if(!proposal&&item.reader&&equal(access?.tools,['read_source']))return ['list_sources','read_source'];
    if(!proposal)return item.reader&&access?[...all]:(access?.tools||all).slice();
    if(item.lookup&&access)return all.filter(k=>k!=='search_sources'||access.tools.includes(k));
    const tools=[...(access?.tools||[])];
    if(item.guidanceOnly)return tools;
    for(const s of item.suggestions||[]){
      if(s.kind==='tool'&&all.includes(s.name)&&!tools.includes(s.name))tools.push(s.name);
    }
    return tools;
  }
  function target(g,key){
    const path=key.split('/'),id=path.pop();
    for(const part of path){
      const n=g?.nodes.find(r=>r.id===part);
      g=g?.packages[n?.config.pin];
    }
    const n=g?.nodes.find(r=>r.id===id);
    if(!n||n.kind!=='agent')return null;
    const reviews=g.nodes.filter(r=>r.kind==='review'&&r.config.target===id);
    const inputs=g.edges.filter(e=>e.to===id).map(e=>e.from+(e.outlet?' / '+e.outlet:'')+' → '+e.port+' · '+e.type+' · '+e.when);
    return {path,id,n,reviews,inputs};
  }
  function describe(a){
    if(!a)return 'Run defaults including working files and public search when approved';
    return [names(a),a.runTools?'Working files and web search if approved':'No working files or Exa',a.instructions.map(pinName).join(', ')||'No extra instructions',
            ...(a.mcp||[]).map(m=>m.server+' · '+m.tools.length+' configured server tools')].join(' · ');
  }
  // This is a local plan. Only a completed run can supply a checked quote.
  function passageHint(row){
    const wrap=(title,extra='')=>'<div class="resRoute"><strong>'+esc(title)+'</strong>'+extra+'</div>';
    if(row===null)return '<small>Checking earlier readers…</small>';
    if(!row)return '<small>Could not check earlier readers. Confirm the input and file version before relying on it.</small>';
    if(row.skipped)return wrap('This step is skipped for these inputs.');
    const note=row.limited?'<small>Some connections could not be traced. Check the inputs directly.</small>':'';
    if(!row.routes.length)return wrap('No earlier file reader found on this path',
      note+'<small>Supply a verified excerpt or add a reader if the step needs originals.</small>');
    const methods={default:'Read files if approved',read:'Read files if approved',id:'Needs an exact file ID',search:'Search excerpts only'};
    const lines=row.routes.map(r=>'<small><bdi>'+esc(r.source)+'</bdi> → <bdi>'+esc(r.target)+'.'+esc(r.port)+
      '</bdi> · '+esc(methods[r.mode])+(r.relay?' · Through another Agent':'')+
      (r.conditional?' · May be skipped':'')+'</small>').join('');
    return wrap('Possible earlier evidence',lines+
      (row.more?'<small>'+esc(row.more)+' more possible connections</small>':'')+note+
      '<small>Steps can omit text. Check the quote, file ID and location in this step’s Inputs before relying on it.</small>');
  }
  function detail(t){
    return t.reviews.map(r=>'<div class="resExcerpt"><strong>'+esc(r.label)+'</strong>'+
      r.config.criteria.map((c,i)=>'<p>'+esc((i+1)+'. '+c)+'</p>').join('')+'</div>').join('')+
      '<details><summary>Current instructions and inputs</summary><pre>'+esc(t.n.config.prompt)+'</pre>'+
      '<small>'+esc(t.inputs.join(', ')||'No inbound connections')+'</small></details>';
  }
  function summary(r){
    return r.changes.map(c=>'<div class="resDiff"><strong>'+esc(c.label+' · '+c.node)+'</strong>'+
      (!equal(c.before,c.after)?'<p>Before · '+esc(describe(c.before))+'</p><p class="resGood">After · '+esc(describe(c.after))+'</p>':'')+
      (c.needs?'<p>Requirements · '+esc(AgentNeeds.describe(c.needs.before))+' → '+esc(AgentNeeds.describe(c.needs.after))+'</p>':'')+
      (c.prompt?'<details open><summary>Instructions</summary><pre>− '+esc(c.prompt.before)+'\n+ '+esc(c.prompt.after)+'</pre></details>':'')+
      c.forks.map(f=>'<small>'+esc(f.id+' · '+f.before.slice(0,10)+' → '+f.after.slice(0,10))+'</small>').join('')+'</div>').join('');
  }
  function open({definition,digest,targets,active,apply,selection=null,canSave=false,proposal=false,reload}){
    const dlg=$('resourcePlan');
    if(!dlg||dlg.open||!active())return;
    const rows=targets.map(item=>{
      const t=target(definition,item.key);
      if(!t)return null;
      const a=t.n.config.access;
      // Keep catalog review and the local lookup comparison separate from model suggestions.
      const tools=proposedTools(a,item,proposal);
      const canInherit=proposal&&a&&!a.tools.length&&!a.instructions.length&&!a.mcp?.length;
      return {...t,...item,needs:t.n.config.needs,catalogRevision:0,access:a,canInherit,runTools:a?.runTools===true,pins:[...(a?.instructions||[])],useDefaults:!a,
        checked:!!a&&!equal(a.tools,tools)&&!(item.lookup&&targets.length>1),tools,prompt:t.n.config.prompt+
          (item.requestQuote&&!t.n.config.prompt.includes(quoteRequest)?'\n\n'+quoteRequest:'')};
    }).filter(Boolean);
    if(!rows.length)return;
    const opener=document.activeElement;
    let mode=proposal?'proposal':'run',current=null,serial=0,loading=false,available=null,recovery='';
    const live=()=>dlg.open&&active()&&$('resChanges')===host;
    dlg.innerHTML=`<div class="resTitle"><div class="grow"><small>${proposal?'Smith · Local review':'Run setup · Agent resources'}</small>
      <h2 id="resPlanHeading" tabindex="-1">${rows.length===1?esc(rows[0].n.label):'Compare Agent resources'}</h2></div>
      ${button('resCancel','Cancel','quiet')}</div>
      <div id="resChanges">
      ${!proposal?'<fieldset id="resScope"><legend>Apply to</legend><label><input type="radio" name="resourceScope" value="run" checked>This run only</label>'+
        (canSave?'<label><input type="radio" name="resourceScope" value="save">Save a new workflow version</label>':
         '<small>Start from a saved, unchanged graph to save a new version here.</small>')+'</fieldset>':''}
      <p id="resScopeNotice"></p>
      <div id="resAtAGlance" aria-live="polite"></div><div id="resTargets"></div><div id="resRefresh"></div>
      <section id="resCompare" aria-live="polite"></section></div>
      <div class="resEnd"><div class="grow" id="resStatus" role="status"></div>${button('resApply','Apply to this run','primary')}</div>`;
    const host=$('resChanges'),go=$('resApply'),status=$('resStatus'),diff=$('resCompare');
    const set=(id,fn)=>{const b=$(id);if(b)b.onclick=fn;};
    function close(){
      if(!dlg.open)return;
      dlg.close();
      dlg.replaceChildren();
      dlg.oncancel=null;
      opener?.focus({preventScroll:true});
    }
    dlg.oncancel=e=>{e.preventDefault();if(!loading)close();};
    set('resCancel',()=>{if(!loading)close();});
    $('resTargets').innerHTML=rows.map((r,i)=>{
      const a=r.access, id='resStep'+i;
      const hints=(r.suggestions||[]).map(s=>'<p><bdi>'+esc(s.kind+' · '+s.name)+'</bdi> · '+esc(s.reason)+
        '<small>Proposed data · '+esc(s.data)+'</small></p>').join('');
      return `<section class="resCard" data-row="${i}">
        ${rows.length>1?'<label class="runGrant"><input type="checkbox" id="'+id+'Include"'+(r.checked?' checked':'')+'><strong>'+esc(r.n.label)+'</strong></label>':''}
        <small>${esc(r.key)} · ${esc(describe(a))}</small>
        ${r.reason&&(proposal||!r.reviews.length)?'<p>'+esc(r.reason)+'</p>':''}${hints}
        ${r.idOnly?'<p>Read files needs an exact file ID. List files lets this Agent see selected names, IDs and sizes. If the input provides the IDs, you can keep the current access.</p>':''}
        ${detail(r)}
        ${proposal&&globalThis.AgentNeeds?AgentNeeds.editor(id+'Need-',r.needs):''}
        ${r.reader&&r.passage?passageHint(r.passage):''}
        ${!a&&proposal?'<label class="runGrant"><input id="'+id+'Explicit" type="checkbox"><span>Choose individual file tools. To include working files and web search, select guidance and enable run tools below.</span></label>':''}
        ${r.canInherit?'<label class="runGrant"><input id="'+id+'Inherit" type="checkbox"><span>Use run defaults for this Agent<small>'+(r.limited?'Check the restriction in this task before changing tools. ':'')+'Replaces the empty selection. The Agent can use approved originals, working files and approved public search. Review access again in Run.</small></span></label>':''}
        <fieldset id="${id}Files"><legend>Selected originals</legend>
        ${all.map(k=>'<label><input type="checkbox" id="'+id+k+'"'+(r.tools.includes(k)?' checked':'')+'><span>'+titles[k]+'<small>'+info[k]+'</small></span></label>').join('')}
        </fieldset>
        <details${r.requestQuote?' open':''}><summary>Edit instructions</summary>
          <label>Agent prompt<textarea id="${id}Prompt" rows="5">${esc(r.prompt)}</textarea></label>
          <small>Instructions describe the task. They cannot supply a missing tool.</small>
          ${button(id+'Quote','Add exact quote instructions','quiet')}</details>
        <details${r.guidance?' open':''}><summary>Skills and pinned guidance · <span id="${id}PinCount">${r.pins.length}</span></summary>
          <p>Guidance grants no tool access. A run can send the selected instructions to Codex.</p>
          <div id="${id}Pins"></div>${button(id+'Lookup','Check local catalog')}
          <div id="${id}Catalog"></div></details>
        ${proposal&&!a?.mcp?.length?'<label class="runGrant" id="'+id+'Together" hidden><input type="checkbox" id="'+id+'RunTools"><span>Use run tools with these instructions<small>Working files and public search still need your approval in Run. Original file tools stay as selected above.</small></span></label>':''}
        <small id="${id}Note"></small></section>`;
    }).join('');
    function scope(){
      $('resScopeNotice').textContent=mode==='save'?
        'Save in the local library. Existing runs and pinned consumers stay on their versions. Undo returns to the original here and keeps the saved version.':
        mode==='proposal'?'Change only the proposal in this window. The original Smith receipt stays intact. Apply the proposal separately.':
        'Keep the saved workflow unchanged.';
      go.textContent=mode==='save'?'Save version & use here':mode==='run'?'Apply to this run':'Update proposal';
    }
    function changes(){
      return rows.flatMap((r,i)=>{
        const id='resStep'+i,change={path:r.path,node:r.id};
        if(r.prompt!==r.n.config.prompt)change.prompt=r.prompt;
        if(proposal&&globalThis.AgentNeeds&&!AgentNeeds.equal(r.needs,r.n.config.needs))change.needs=r.needs;
        if(r.canInherit&&r.useDefaults)change.useDefaults=true;
        if(!r.useDefaults&&(!r.access||!equal(r.tools,r.access.tools)))change.tools=r.tools;
        if(!r.useDefaults&&!equal(r.pins,r.access?.instructions||[]))change.instructions=r.pins;
        if(proposal&&!r.useDefaults&&r.runTools!==(r.access?.runTools===true))change.runTools=r.runTools;
        const note=$(id+'Note');
        $(id+'Quote').hidden=!(r.useDefaults||r.tools.includes('read_source'))||r.prompt.includes(quoteRequest);
        note.textContent=r.useDefaults?'In Run, review Agent tools. Approve a topic or restrict Exa to exact searches. Select originals separately.':!r.tools.includes('read_source')?
          'This Agent still cannot open a complete original. It can use supplied passages.':
          'The reader needs approved originals and a provider that supports tools. No web, repository or write access is added.';
        if(!r.useDefaults&&r.runTools)note.textContent=(r.tools.includes('read_source')?
          'Choose and approve originals for this reader.':'This Agent cannot open original files. It can use supplied passages.')+
          ' Review the working folder and public search separately in Run.';
        else if(!r.useDefaults&&r.pins.length)note.textContent+=' This Agent will have no working folder or Exa search.';
        if(!r.useDefaults&&r.tools.includes('read_source')&&r.tools.length===1)
          note.textContent+=' Read files needs an exact file ID. The index gives only a count. Add List files or Search text if the input lacks IDs.';
        if(!r.useDefaults&&(r.tools.length||r.runTools)&&/\b(?:no (?:external )?tools|without tools|(?:do not|never|don’t) (?:use|call) (?:any )?tools)\b/i.test(r.prompt))
          note.textContent+=' Check the prompt. It may still prohibit these tools.';
        if(rows.length>1&&!r.checked)return [];
        return Object.keys(change).length>2?[change]:[];
      });
    }
    function busy(value){
      loading=value;
      go.disabled=value||!current;
      $('resCancel').disabled=value;
      host.inert=value;
    }
    function show(r){
      const o=r.originals;
      const newReaders=Object.keys(r.recipients).filter(k=>!equal(r.recipients[k],r.previousRecipients[k]));
      const gone=Object.keys(r.previousRecipients).filter(k=>!(k in r.recipients));
      const eligible=Object.values(r.plan.collections).some(pin=>!pin);
      const first=r.changes[0];
      const single=r.changes.length===1&&!equal(first.before,first.after);
      const count=r.changes.length;
      const change=single&&(first.before?.runTools||first.after?.runTools)?
        (first.after?.runTools?'Guidance with run tools · Review in Run':'Run tools removed · Check this Agent’s task'):
        single?names(first.before)+' → '+names(first.after):
        count===1&&first.prompt?'Instructions changed · Same access':count+' Agent'+(count===1?'':'s')+' changed';
      const delta=r.plan.turns-r.previousTurns;
      const budget=o?.explicitBudget;
      const lists=r.changes.filter(c=>c.after?.tools.includes('list_sources'));
      const tight=budget&&lists.filter(c=>budget.minimumCalls+(c.after.tools.includes('read_source')?1:0)>budget.calls);
      const capacity=tight?.length?'<p class="resStop" id="resListingBudget">'+
        esc('Listing all '+o.count.toLocaleString()+' file IDs takes at least '+budget.minimumCalls+
          ' calls. '+tight.map(c=>c.label).join(', ')+' · '+budget.calls+' source calls and '+budget.kib+
          ' KiB per attempt. To reach a specific file, supply its ID or use Search text to find a passage.')+'</p>':'';

      $('resAtAGlance').innerHTML='<strong>'+esc(change)+'</strong>'+
        '<small>'+esc([o?.status==='checked'?o.count.toLocaleString()+' originals rechecked':o?.status==='changed'?'Originals changed':'No originals checked',
          delta?(delta>0?'+':'')+delta+' planned model calls':'Same planned call count',
          o?.receipt?'Receipt recipients need approval':''].filter(Boolean).join(' · '))+'</small>'+capacity;
      diff.innerHTML='<h3>What changes</h3>'+summary(r)+
        '<p>Workflow '+esc(r.graph.version)+' · '+esc(r.digest.slice(0,12))+
        ' · '+esc(r.previousTurns)+' → '+esc(r.plan.turns)+' planned model calls before retries or revisions.</p>'+
        (newReaders.length?'<p>New or changed access · '+esc(newReaders.join(', '))+'</p>':'')+
        (gone.length?'<p>Removed · '+esc(gone.join(', '))+'</p>':'')+
        (o?.status==='checked'?'<p class="resGood">'+esc(o.count.toLocaleString())+' originals rechecked · '+esc(o.size.toLocaleString())+
          ' bytes · '+esc(o.inventory.slice(0,12))+'</p>':'')+
        (o?.receiptProblem?'<p>'+esc(o.receiptProblem)+'</p>':'')+
        (r.changes.some(c=>c.before&&!c.after)?'<p class="resStop">Run defaults can expose all selected originals and permit working file writes. Review these choices and public searches before starting.</p>':'')+
        (r.changes.some(c=>c.after?.tools.length)&&!eligible?'<p class="resStop">Setup blocked. An unpinned document input and Verify source files check are missing. Use supplied passages or add that connection before running.</p>':'')+
        '<details><summary>Recipients and cost</summary><p>Can use selected tools after approval · '+esc(Object.keys(r.recipients).join(', ')||'None')+'</p>'+
        (o?.receipt?'<p>Optional byte receipt · '+esc([...o.receipt.authors,...o.receipt.reviewers].join(', '))+
          ' · '+esc(o.receipt.promptBytes.toLocaleString())+' bytes per included request</p>':'')+
        '<p>Tool calls are separate. Larger replies and extra instructions can use more allowance. No provider has run.</p></details>';
    }
    async function refreshFiles(){
      if(!live()||loading||!reload)return;
      const box=$('resRefresh'),{token,selected}=selection.references;
      busy(true);
      try{
        const response=await api('reference-refresh',{token,selected});
        if(!live())return;
        box.innerHTML='<h3>Review new file versions</h3><p>'+esc(response.differences.length)+' selected files changed or disappeared. '+
          'Keep '+esc(response.retained.length)+' by name, including any updated versions. Other files stay unselected. File approval and the receipt expire.</p>'+
          '<pre tabindex="0">'+esc(response.differences.map(d=>d.id+'\n'+d.before+'\n→ '+(d.after||'Unavailable')).join('\n'))+'</pre>'+
          button('resUseVersions','Use new versions in Inputs');
        set('resUseVersions',()=>{
          if(!live()||loading)return;
          close();
          reload(response);
        });
        $('resUseVersions').focus();
      }catch(e){if(live())status.textContent=e.message;}
      finally{if(live())busy(false);}
    }
    let timer;
    function compare(delay=0){
      clearTimeout(timer);
      const ticket=++serial,items=changes();
      scope();
      recovery='';
      status.className='';
      current=null;
      go.disabled=true;
      diff.replaceChildren();
      $('resAtAGlance').replaceChildren();
      $('resRefresh').replaceChildren();
      status.textContent=items.length?'Checking the graph and selection locally…':'Choose a change to compare.';
      if(!items.length)return;
      timer=setTimeout(async()=>{
        if(!live())return;
        const request={graph:definition,base:digest,changes:items,selection,mode,confirm:null};
        try{
          const response=await api('resource-plan',request);
          if(!live()||serial!==ticket)return;
          show(response);
          if(response.originals?.status==='changed'){
            status.textContent=response.originals.reason;
            status.className='resStop';
            if(reload){
              $('resRefresh').innerHTML=button('resScan','Review new file versions');
              set('resScan',refreshFiles);
              diff.replaceChildren();
            }
            return;
          }
          status.className='';
          status.textContent=proposal?'Review only. No access granted.':'The workflow version changes. Review Agent and Codex access again.';
          current={...request,confirm:response.comparison};
          go.disabled=false;
        }catch(e){if(live()&&serial===ticket)status.textContent=e.message;}
      },delay);
    }
    function uncertain(payload,message,checked){
      current=payload;
      recovery=checked?'compare':'check';
      status.className='resStop';
      status.textContent=checked?message:'Save unconfirmed. Check the local copies and link without writing.';
      go.textContent=checked?'Compare again':'Check saved version';
      const box=$('resRefresh');
      box.innerHTML='<details><summary>Save details</summary><p></p></details>'+
        button('resRecheck',checked?'Check saved version':'Compare again');
      box.querySelector('p').textContent=message;
      set('resRecheck',()=>{
        if(!live()||loading||current!==payload)return;
        if(!checked){compare();return;}
        recovery='check';
        go.click();
      });
    }
    set('resApply',async()=>{
      if(!live()||loading||!current)return;
      if(recovery==='compare'){compare();return;}
      const payload=current,ticket=serial,checking=!!recovery;
      busy(true);
      status.className='';
      status.textContent=checking?'Checking the saved version locally…':'Rechecking before applying…';
      try{
        const result=await api(checking?'resource-check-save':'resource-plan',payload);
        if(!live()||ticket!==serial){
          if(dlg.open&&$('resChanges')===host&&ticket===serial){
            current=null;
            status.textContent=result.saved?'Saved locally. The editor changed. Reopen Run.':'Reopen this comparison.';
          }
          return;
        }
        if(result.comparison!==payload.confirm)throw Error('Compare the changes again.');
        if(checking){
          if(result.versionState==='linked'){
            if(recovery!=='use'){
              status.textContent='Both copies and the version link match. Use '+result.graph.version+' here without saving again.';
              go.textContent='Use saved version here';
              recovery='use';
              return;
            }
            close();
            apply({...result,saved:true});
            return;
          }
          if(!['unlinked','missing'].includes(result.versionState))throw Error('Could not confirm the saved version.');
          const partial=result.versionState==='unlinked';
          recovery='';
          status.className='resStop';
          status.textContent=partial?'Both copies match, but the version link is missing. Finish saving to link them.':
            'The new copy and version link are missing. You can save again.';
          go.textContent=partial?'Finish save & use here':'Save again & use here';
          return;
        }
        if(!result.applied||(payload.mode==='save'&&!result.saved))throw Error('Compare the changes again.');
        close();
        apply(result);
      }catch(e){
        if(!live()||ticket!==serial)return;
        if(payload.mode==='save'){
          uncertain(payload,e.message,checking);
          return;
        }
        current=null;
        status.textContent=e.message;
        $('resRefresh').innerHTML=button('resRecheck','Compare again');
        set('resRecheck',()=>compare());
      }finally{
        if(dlg.open&&$('resChanges')===host){
          busy(false);
          if(live()&&current)go.focus({preventScroll:true});
        }
      }
    });
    function pins(r,i){
      const id='resStep'+i, list=$(id+'Pins');
      $(id+'PinCount').textContent=r.pins.length;
      $(id+'Lookup').disabled=r.useDefaults&&!proposal;
      if(!r.pins.length)r.runTools=false;
      if($(id+'Together')){
        $(id+'Together').hidden=r.useDefaults||!r.pins.length;
        $(id+'RunTools').checked=r.runTools;
      }
      if($(id+'Pair'))$(id+'Pair').hidden=!r.useDefaults;
      if($(id+'Pin'))$(id+'Pin').hidden=$(id+'Pin').disabled=r.useDefaults;
      if($(id+'Policy'))$(id+'Policy').hidden=!r.useDefaults;
      if($(id+'Inherit'))$(id+'Inherit').disabled=!r.useDefaults&&(r.tools.length>0||r.pins.length>0);
      if(r.useDefaults&&!proposal){r.catalogRevision++;$(id+'Catalog').replaceChildren();}
      $(id+'Files').disabled=r.useDefaults;
      list.innerHTML=r.pins.map((p,j)=>{
        const entry=available?.find(v=>v.id===p.id&&v.digest===p.digest)||available?.find(v=>v.id===p.id);
        const stay=!proposal&&r.runTools&&r.pins.length===1;
        return '<div class="row wrap">'+esc(pinName(p))+
          (available&&!entry?' · Missing':entry&&entry.digest!==p.digest?' · Changed':'')+
          (stay?'<small>Choose another version here. To remove the last instruction and change run tools, use the Agent editor.</small>':
            button(id+'Remove'+j,'Remove','quiet'))+'</div>';
      }).join('');
      r.pins.forEach((p,j)=>$(id+'Remove'+j)&&set(id+'Remove'+j,()=>{
        r.pins.splice(j,1);select(r,i);pins(r,i);compare();
      }));
    }
    function select(r,i){
      const field=$('resStep'+i+'Include');
      if(field)field.checked=r.checked=true;
    }
    async function catalog(r,i){
      const id='resStep'+i, box=$(id+'Catalog');
      const current=++r.catalogRevision;
      box.textContent='Reading local names…';
      try{
        const data=await api('agent-catalog',{});
        if(!live()||current!==r.catalogRevision||(r.useDefaults&&!proposal))return;
        available=data.instructions;
        rows.forEach(pins);
        const stale=r.pins.find(p=>!available.some(v=>v.id===p.id&&v.digest===p.digest));
        const want=stale?.id||(r.suggestions||[]).find(s=>s.kind!=='tool')?.name||'';
        box.innerHTML='<label>Find local guidance<input type="search" autocomplete="off"></label><div></div><section></section>';
        const field=box.querySelector('input'),result=box.querySelector('div'),preview=box.querySelector('section');
        let turn=0;
        field.oninput=()=>{
          const stamp=++turn;
          const found=available.filter(row=>(row.name+' '+row.id).toLowerCase().includes(field.value.toLowerCase())).slice(0,15);
          preview.replaceChildren();
          result.innerHTML=found.map((row,j)=>button(id+'See'+j,'Preview '+row.id+' · '+row.digest.slice(0,10),'quiet')).join('')||
            '<p>No local match. Use supplied guidance or keep this step tool-free.</p>';
          found.forEach((row,j)=>set(id+'See'+j,async()=>{
            const pin={id:row.id,digest:row.digest};
            const version=++turn;
            try{
              const content=await api('agent-preview',pin);
              if(!live()||current!==r.catalogRevision||version!==turn||version<=stamp)return;
              if(content.digest!==pin.digest||content.id!==pin.id)throw Error('Reload the catalog. This file changed.');
              preview.innerHTML='<strong>'+esc(pinName(pin))+'</strong><pre tabindex="0">'+esc(content.text)+'</pre>'+
                button(id+'Pin','Use this exact version')+
                (proposal?button(id+'Pair','Use this version with run tools')+
                  '<small id="'+id+'Policy">Keep working files and public search available in Run. Original file tools start off. Choose any you need above.</small>':'');
              pins(r,i);
              const attach=pair=>{
                if(pair!==r.useDefaults||loading||current!==r.catalogRevision||turn!==version)return;
                if(pair){
                  if(!proposal||r.access?.mcp?.length)return;
                  r.useDefaults=false;
                  r.runTools=true;
                  r.tools=[];
                  for(const k of all)$(id+k).checked=false;
                  if($(id+'Explicit'))$(id+'Explicit').checked=true;
                  if($(id+'Inherit'))$(id+'Inherit').checked=false;
                }
                const prev=r.pins.findIndex(item=>item.id===pin.id);
                if(prev>=0)r.pins[prev]=pin;else r.pins.push(pin);
                pins(r,i);select(r,i);compare();preview.replaceChildren();
                $(id+'RunTools')?.focus?.();
              };
              set(id+'Pin',()=>attach(false));
              if(proposal)set(id+'Pair',()=>attach(true));
            }catch(e){if(live()&&current===r.catalogRevision&&version===turn)preview.textContent=e.message;}
          }));
        };
        field.value=want;
        field.oninput();
        field.focus();
      }catch(e){if(live()&&current===r.catalogRevision)box.textContent=e.message;}
    }
    rows.forEach((r,i)=>{
      const id='resStep'+i;
      if(proposal&&globalThis.AgentNeeds)AgentNeeds.bind(id+'Need-',r.needs,needs=>{
        r.needs=needs;select(r,i);compare();
      });
      const prompt=$(id+'Prompt');
      prompt.value=r.prompt;
      prompt.oninput=()=>{r.prompt=prompt.value;select(r,i);compare(320);};
      set(id+'Quote',()=>{
        if(loading||r.prompt.includes(quoteRequest))return;
        r.prompt+='\n\n'+quoteRequest;
        prompt.value=r.prompt;
        select(r,i);compare();prompt.focus();
        prompt.scrollTop=prompt.scrollHeight;
      });
      for(const k of all)$(id+k).onchange=()=>{
        r.tools=all.filter(n=>$(id+n).checked);
        if($(id+'Inherit'))pins(r,i);
        select(r,i);compare();
      };
      if($(id+'RunTools'))$(id+'RunTools').onchange=e=>{
        if(!r.pins.length||r.useDefaults)return;
        r.runTools=e.target.checked;select(r,i);compare();
      };
      if($(id+'Include'))$(id+'Include').onchange=e=>{r.checked=e.target.checked;compare();};
      if($(id+'Inherit'))$(id+'Inherit').onchange=e=>{
        r.useDefaults=e.target.checked;select(r,i);pins(r,i);compare();
      };
      if($(id+'Explicit'))$(id+'Explicit').onchange=e=>{
        r.useDefaults=!e.target.checked;select(r,i);pins(r,i);compare();
      };
      pins(r,i);
      set(id+'Lookup',()=>catalog(r,i));
    });
    host.querySelectorAll('[name="resourceScope"]').forEach(el=>el.onchange=()=>{mode=el.value;compare();});
    dlg.showModal();
    $('resPlanHeading').focus();
    compare();
  }
  return {open,describe,names,target,summary,passageHint,quoteRequest};
})();
