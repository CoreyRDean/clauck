'use strict';
// Per-window, one-use inspection tickets. The journal records observations, never permission.
globalThis.SourceDesk = (() => {
  const kinds={file:'Text file or ZIP',folder:'Folder',repo:'Local Git checkout',pdf:'PDF',
    image:'Screenshot · PNG or JPEG',url:'Public HTTPS page',text:'Pasted excerpt'};
  const stages={requested:'Requested',deferred:'Deferred',declined:'Declined',checked:'Passage checked',
    exception:'Exception',conflict:'Conflict',unavailable:'Unavailable',opened:'Opened',resolve:'Resolve conflict'};
  const btn=(id,label,cls='raised')=>`<button type="button" id="${id}" class="${cls}">${esc(label)}</button>`;
  const opts=(items,value)=>Object.entries(items).map(([key,label])=>
    `<option value="${esc(key)}" ${key===value?'selected':''}>${esc(label)}</option>`).join('');
  const facts=rows=>'<dl class="evFacts">'+rows.filter(([,v])=>v!==''&&v!=null).map(([k,v])=>
    '<dt>'+esc(k)+'</dt><dd><bdi>'+esc(v)+'</bdi></dd>').join('')+'</dl>';
  const fold=(label,html)=>html?'<details><summary>'+esc(label)+'</summary>'+html+'</details>':'';
  const limits=items=>items.length?'<ul class="evLimits">'+items.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>':'';
  const note=(msg,warn=false)=>'<div class="evFinding'+(warn?' evGap':'')+'">'+esc(msg)+'</div>';
  const raw=(label,data)=>fold(label,'<pre>'+esc(JSON.stringify(data,null,2))+'</pre>');
  function banner(r){
    const s=r.evidenceSummary, n=s?.holds.length;
    return `<div class="evBanner ${n?'evGap':''}"><div><strong>Evidence</strong><small>${n?
      n+' step'+(n===1?'':'s')+' on hold':s?.count?s.count+' sources · '+s.exceptions+' exceptions':'Sources &amp; tool history'}</small></div>${
      btn('evOpen',n?'Review holds':'Inspect')}</div>`;
  }
  function bind(r){ if($('evOpen')) $('evOpen').onclick=()=>open(r,r.evidenceSummary?.holds[0]); }
  function highlight(p){
    if(!Number.isInteger(p.hitStart))return esc(p.quote);
    const raw=new TextEncoder().encode(p.quote), decoder=new TextDecoder('utf-8',{ignoreBOM:true});
    const from=p.hitStart-p.start,to=p.hitEnd-p.start;
    const text=(a,b)=>esc(decoder.decode(raw.slice(a,b)));
    return text(0,from)+'<mark>'+text(from,to)+'</mark>'+text(to);
  }
  function centerMatches(el){
    for(const match of el.querySelectorAll('.evExcerpt pre mark')){
      const box=match.parentNode;
      if(box.clientHeight)box.scrollTop+=match.getBoundingClientRect().top-box.getBoundingClientRect().top-box.clientHeight/3;
    }
  }
  function passage(p,omissions){
    if(!p)return '';
    return `<div class="evExcerpt"><bdi>${esc(p.location)}</bdi>
      <small>${esc(p.method)} · bytes ${p.start} to ${p.end} (exclusive) of ${p.size}</small>
      <pre tabindex="0">${highlight(p)}</pre>${limits(omissions)}
      ${fold('Passage fingerprints',facts([['Excerpt digest',p.digest],['Text SHA-256',p.contentHash],
        ['Check',p.verification==='snapshot'?'Saved extraction':'Original bytes']]))}</div>`;
  }
  function compare(rows,target){
    const entries=rows.map((s,i)=>{
      const quoted=s.cited.map(c=>'<small>'+esc(c.field)+(c.clipped?' · excerpt':'')+'</small>'+
        '<pre dir="auto" tabindex="0">'+esc(c.text)+'</pre>').join('');
      const status=stages[s.stage]||s.stage;
      return '<details class="claimCheck"'+(i===0?' open':'')+'><summary>'+esc(s.node)+
        ' · '+esc(status)+' · '+esc(s.source)+'</summary>'+
        (s.claim?'<h3>'+esc(s.claim)+'</h3>':'')+
        (target===s.node&&s.stage==='checked'&&s.passage?
          '<div class="row wrap">'+btn('checkClaim'+i,'Prepare revision…')+
          '<small>Review a note about this source before sending.</small></div>':'')+
        (s.shared.length?note('Shared origin, version or text with '+s.shared.join(', ')+'. Check independence.',true):'')+
        '<div class="claimPair"><section><strong>What the step says</strong>'+
        (quoted||note('No matching citation in this output.',true))+'</section>'+
        '<section><strong>Recorded passage</strong>'+
        (passage(s.passage,s.omissions)||note('No passage for this source. Check what is missing.',true))+
        '</section></div>'+fold('Versions',facts([['Source',s.version],['Output',s.output]]))+'</details>';
    });
    return '<div class="claimChecks"><p>Does the passage support the claim? Check the cited excerpts against the original. '+
      'Correct the source or request a revision before deciding.</p>'+entries.join('')+'</div>';
  }
  function trace(s){
    return (s.cited.length?s.cited.map(c=>'<p><strong>'+esc(c.field)+'</strong> · citation'+(c.clipped?' excerpt':'')+'</p><pre>'+
        esc(c.text)+'</pre>').join(''):'<p>No matching citation in the current output.</p>')+
      facts([['Scope',s.scope],['Source version',s.version],['Private note',s.explanation]])+
      (s.shared.length?note('Shared origin, version or text with '+s.shared.join(', ')+'. Check independence.',true):'')+
      passage(s.passage,s.omissions)+
      fold('Journal identities',facts([['Request',s.source],['Origin digest',s.origin],['Output version',s.output]]))+
      '<small>A citation points to this passage. Verify that the passage supports the claim.</small>'+
      s.reviews.map(r=>fold('Review · '+r.node+' · '+r.status+(r.manual?' · exception':''),
        r.checks.map(c=>facts([['Check',c.passed?'Passed':'Failed'],['Version',c.version],['Evidence',c.evidence],
          ['Feedback',c.feedback]])).join('')||'<p>No checks recorded.</p>')).join('')+
      s.decisions.map(d=>facts([['Decision',d.node+' · '+d.status],['Version',d.version],['Candidate',d.candidate]])).join('');
  }
  function activity(a){
    const c=a.coverage;
    return '<h3>Agent activity</h3><small>Successful replies / attempts · search results are leads. They do not establish a page read.</small>'+
      '<div class="evCounts">'+[['originals','Originals'],['files','Working files'],['web','Web search']].map(([k,label])=>
        `<div>${label}<strong>${a[k].succeeded} / ${a[k].attempted}</strong><small>${a[k].failed} failed</small></div>`).join('')+'</div>'+
      '<p>Originals · '+(c.selectedKnown?a.selected:'unknown count')+' selected · '+c.listed+' listed · '+c.excerpted+
      ' with passages · '+c.full+' fully covered · '+c.bytes+' unique bytes</p>'+
      limits(a.omissions)+fold('Tool receipts · '+a.events.length,a.events.map(e=>
        raw('#'+e.seq+' · '+e.node+' · attempt '+e.attempt+' · '+e.tool+(e.ok?' · reply':' · failed'),e)).join(''));
  }
  function impact(p){
    const i=p.impact, names=a=>a.map(x=>x.label+' ('+x.key+' · '+x.status+')').join(', ');
    return (i.invalidates?note('Applying resets '+i.affected.length+' affected steps. Previous decisions on this branch expire. Earlier effects cannot be undone.',true):
      note('Existing decisions stay in place. Applying does not start work.'))+
      facts([['Approvals',names(i.approvals)],['Reviews',names(i.reviews)],['Check effects',names(i.effects)],
        ['Possible work','Up to '+i.calls+' model attempts on this path before retries or revisions'+
          (i.remaining==null?'':' · '+i.remaining+' left for the run')]])+
      (i.remaining!=null&&i.calls>i.remaining?note('This path may reach the attempt limit. Applying leaves the budget unchanged.',true):'')+
      fold('Affected and retained steps',facts([['Affected',names(i.affected)],['Possible path',i.possible.join(', ')],
        ['Completed elsewhere',i.retained.join(', ')||'None']]));
  }
  function disclosure(p){
    return facts([['Destination',p.destination.label+' · '+p.destination.key],['Reviewers',p.destination.reviewers.join(', ')||'None'],
      ['Scope',p.scope],['Previous version',p.version]])+
      '<small>On a later run step, the Agent and reviewers can receive the scope, versions, omissions, passage, location and claim. Results can reach downstream steps. Private notes stay in the journal and private export.</small>';
  }
  function open(record,key='',onChange=null){
    const dialog=$('sourcePanel'), body=$('evBody'), actions=$('evActions'), id=record.id;
    if(dialog.open)return;
    let busy=false, ticket='', view, prior, proposal, index, choice, dirty=false;
    const call=(verb,fields={})=>api('source-desk',{id,verb,...fields});
    const release=()=>{if(ticket)call('close',{ticket}).catch(()=>{}); ticket='';};
    const on=(name,fn)=>{if($(name))$(name).onclick=()=>perform(fn);};
    function render(title,html,buttons=''){
      $('evTitle').textContent=title;
      body.innerHTML=html;
      body.scrollTop=0;
      centerMatches(body);
      for(const group of body.querySelectorAll('.evCard>details'))group.ontoggle=()=>{if(group.open)centerMatches(group);};
      actions.innerHTML=buttons;
      $('evTitle').focus();
    }
    function error(msg){
      $('evError').hidden=!msg;
      $('evError').textContent=msg;
    }
    async function perform(fn){
      if(busy||!dialog.open)return;
      busy=true;
      error('');
      body.inert=actions.inert=$('evClose').disabled=true;
      dialog.setAttribute('aria-busy','true');
      try{await fn();}
      catch(e){error(e.message||'Check the journal before trying again.');}
      finally{
        busy=false;
        body.inert=actions.inert=$('evClose').disabled=false;
        dialog.removeAttribute('aria-busy');
      }
    }
    async function spend(verb,fields){
      const token=ticket;
      ticket='';
      dirty=true;
      try{
        const reply=await call(verb,{ticket:token,...fields});
        ticket=reply.ticket||'';
        return reply;
      }catch(e){
        render('Check the journal','<p>The preview has ended. Check recorded actions before making another request. Nothing will retry automatically.</p>',btn('evBack','Review evidence'));
        on('evBack',home);
        throw e;
      }
    }
    function close(){
      if(busy)return;
      release();
      dialog.close();
      body.replaceChildren();
      actions.replaceChildren();
      dialog.oncancel=null;
      $('evClose').onclick=null;
      view=prior=proposal=index=choice=null;
      if(dirty&&run?.id===id)refreshRun().catch(()=>{});
      if(dirty&&onChange)onChange();
    }
    function back(){
      actions.innerHTML=btn('evBack','Back to evidence');
      on('evBack',home);
    }
    async function home(result){
      release();
      choice=null;
      back();
      view=await call('view');
      const {sources,suggestions,readiness,history,activity:a}=view;
      const lock=view.lock||(view.active?'A step is active. Pause at a checkpoint before changing evidence.':
        !readiness.targets.length?'There is no authored Agent for new evidence.':'');
      const pending=sources.filter(s=>s.unresolved&&s.status==='ready');
      const visits=new Map(history.filter(e=>e.visit).map(e=>[e.visit,e]));
      const interrupted=[...visits.values()].filter(e=>e.step==='opening');
      const saved=result&&sources.find(s=>s.source===result.source);
      const summary=pending.length?pending.length+' waiting for evidence · '+[...new Set(pending.map(s=>s.node))].join(', '):
        sources.length?'Recorded sources · '+sources.length:'No source decisions yet';
      const next=s=>s.stage==='conflict'?'Compare competing claims or resolve with a reason.':
        s.kind==='repo'?'Choose the local checkout and exact ref.':'Inspect a short passage or explain an exception.';
      const ordered=sources.slice().sort((x,y)=>Number(y.unresolved)-Number(x.unresolved)||Number(y.node===key)-Number(x.node===key));
      const cards=ordered.map(s=>`<article class="evCard" data-source="${esc(s.source)}">
        <div class="evLine"><strong><bdi>${esc(s.title)}</bdi></strong><span class="evState ${s.unresolved||s.stage==='exception'?'evGap':s.stage==='checked'?'evChecked':''}">${esc(stages[s.stage])}</span></div>
        <small>${esc(s.node)} · ${esc(s.status)} · ${s.required?'required':'optional'} · ${esc(s.scope)}</small>
        ${s.claim?'<p>Claim to check · '+esc(s.claim)+'</p>':''}
        ${s.unresolved&&s.status==='ready'?note('On hold. '+next(s),true):''}
        ${s.stage==='exception'?note('Missing evidence accepted as a limitation.',true):''}
        ${!lock&&s.status!=='skipped'?'<button type="button" class="raised evEdit">'+(s.passage?'Correct or resolve':'Inspect or decide')+'</button>':''}
        ${fold('Trace · '+s.source+' · '+s.cited.length+(s.cited.length===1?' citation':' citations'),trace(s))}
        </article>`).join('');
      const hints=suggestions.map(s=>`<div class="evRequest"><bdi>${esc(s.locator)}</bdi>
        <small>${esc([s.kind,s.ref,s.excluded.length?'Exclude '+s.excluded.join(', '):'',s.risk].filter(Boolean).join(' · '))}</small>
        ${lock?'':'<button class="raised evHint">Review mention</button>'}</div>`).join('');
      const receipts=history.slice().reverse().map(e=>raw('#'+e.seq+' · '+e.node+' · '+(e.step||e.stage)+' · '+e.source,e)).join('');
      $('evContext').textContent=view.name+' · '+view.status;
      render('Evidence',(saved?note('Saved · '+stages[saved.stage]+' for '+saved.node+'. No step started.'): '')+
        (lock?note(lock,true):'')+interrupted.map(e=>note('Opening was interrupted at '+e.node+'. The outcome is unknown. Check the journal before opening again.',true)).join('')+
        '<h3>'+esc(summary)+'</h3>'+cards+
        (hints?'<h3>Mentions to review</h3><small>A mention does not grant access or hold work.</small>'+hints:'')+
        (view.hidden?note(view.hidden+' ambiguous or private mentions omitted. Supply a clean address separately.'): '')+
        (!cards&&!hints?'<p>Choose a destination and inspect a specific passage. No source opens until you approve it.</p>':'')+
        SourcePlan.readiness(readiness)+activity(a)+
        (view.exceptions.length?note('Review exceptions recorded · '+view.exceptions.join(', '),true):'')+
        fold('Source journal · '+history.length,receipts),
        btn('evRefresh','Refresh','')+(!lock?btn('evAdd','Add source',saved?'raised':'primary'):''));
      on('evAdd',()=>edit());
      on('evRefresh',()=>home());
      body.querySelectorAll('.evEdit').forEach(b=>b.onclick=()=>perform(()=>edit(sources.find(s=>s.source===b.closest('[data-source]').dataset.source))));
      body.querySelectorAll('.evHint').forEach((b,i)=>b.onclick=()=>perform(()=>edit(null,suggestions[i])));
      if(saved&&onChange)onChange();
      if(saved&&!onChange&&run?.id===id){
        await refreshRun();
        dirty=false;
        const cmd=view.status==='ready'?'continue':view.status==='paused'?'resume':'';
        if(cmd&&!view.active&&run?.id===id&&run.status===view.status&&$('cmd-'+cmd)){
          actions.insertAdjacentHTML('beforeend',btn('evContinue',cmd==='resume'?'Resume run':'Continue','primary'));
          $('evContinue').onclick=()=>{
            const control=$('cmd-'+cmd);
            if(busy||run?.id!==id||!control||run.events.at(-1)?.seq!==view.seq)return error('Run changed. Refresh before continuing.');
            close();
            control.click();
          };
        }
      }
    }
    function edit(row=null,hint={},draft=null){
      release();
      prior=row;
      const s={...hint,...row,...draft}, targets=view.readiness.targets.filter(t=>t.status!=='skipped');
      const purposes={inspect:row?'Inspect a replacement':'Inspect a passage',requested:row?.passage?'Retract passage and request again':'Request without opening',
        deferred:'Defer',declined:'Decline'};
      if(row)purposes.exception='Allow an exception';
      if(row?.stage==='conflict')purposes.resolve='Resolve conflict';
      const selected=draft?.target||row?.node||key;
      const remote=s.kind==='repo'&&/^https?:/i.test(s.locator||s.title);
      const options=(s.choices||[]).filter(ref=>!s.excluded?.includes(ref));
      const checkouts=remote?view.suggestions.filter(s=>s.kind==='repo'&&/^\//.test(s.locator)):[];
      render(row?'Review source':'Add source',
        (row?'<strong>'+esc(row.title)+'</strong> · '+esc(stages[row.stage])+facts([['Scope',row.scope],['Version',row.version]])+
          (row.claim?'<p>'+esc(row.claim)+'</p>':'')+passage(row.passage,row.omissions):'')+
        '<label>Destination Agent<select id="evTarget" '+(row?'disabled':'')+'><option value="">Choose a destination…</option>'+
        opts(Object.fromEntries(targets.map(t=>[t.key,t.label+' · '+t.key+' · '+t.status])),selected)+'</select></label>'+
        '<label>Action<select id="evPurpose">'+opts(purposes,draft?.purpose)+'</select></label>'+
        '<div id="evSpec"><div class="evPair"><label>Source<select id="evKind" '+(row?.kind==='repo'?'disabled':'')+'>'+
        opts(kinds,s.kind)+'</select></label><label>Inspection depth<select id="evDepth">'+
        opts({light:'Focused · 3 reads',deep:'Deep · 12 reads and cross-file find'},s.depth)+'</select></label></div>'+
        '<div id="evLocal"><button id="evPick" type="button" class="raised">Choose file or folder…</button><small id="evPicked"></small></div>'+
        '<label><span id="evAddress"></span><textarea id="evLocator" rows="2" spellcheck="false" autocapitalize="off" autocomplete="off"></textarea></label>'+
        '<div id="evGit">'+(s.risk?note(s.risk,true):'')+
        (remote?'<small>Use a local checkout for '+esc(s.locator||s.title)+'. Confirm it is the right project.</small>':'')+
        checkouts.map((c,i)=>'<button class="raised evCheckout" type="button" data-index="'+i+'">Use '+esc(c.locator)+'</button>').join('')+
        (!s.ref?options.map(ref=>'<button class="raised evBranch" type="button">Choose <bdi>'+esc(ref)+'</bdi></button>').join(''):'')+
        '<div class="evPair"><label>Exact branch or commit<input id="evRef" spellcheck="false" placeholder="Branch or full commit ID"></label>'+
        '<label>Exclude refs, comma separated<input id="evExcluded" spellcheck="false" placeholder="main"></label></div>'+
        '<small>Use a local committed tree. No fetch, branch substitution or PR check. Add an exported diff separately.</small></div>'+
        '<label class="evCheck"><input type="checkbox" id="evRequired"> Require this evidence before the Agent starts</label></div>'+
        '<div id="evAdvice"></div>',btn('evBack','Cancel','')+btn('evReview','Review scope','primary'));
      $('evLocator').value=remote?'':s.locator||(row?.kind==='url'?row.title:'');
      body.querySelectorAll('.evBranch').forEach((b,i)=>b.onclick=()=>{
        $('evRef').value=options[i];
        $('evRef').focus();
      });
      body.querySelectorAll('.evCheckout').forEach((b,i)=>b.onclick=()=>{
        const candidate=checkouts[i];
        $('evLocator').value=candidate.locator;
        $('evExcluded').value=[...new Set([...s.excluded,...candidate.excluded])].join(', ');
        $('evLocator').dispatchEvent(new Event('input'));
      });
      $('evExcluded').value=(s.excluded||[]).join(', ');
      $('evRef').value=s.ref||'';
      $('evRequired').checked=s.required!==false;
      $('evRequired').disabled=!!row?.required;
      function sync(){
        const kind=$('evKind').value, purpose=$('evPurpose').value, inspect=purpose==='inspect';
        const text=kind==='text', url=kind==='url';
        $('evSpec').hidden=!!row&&!inspect;
        $('evLocal').hidden=!inspect||text||url;
        $('evGit').hidden=kind!=='repo';
        $('evAddress').textContent=text?'Excerpt · up to 64 KiB':url?'Public address · no credentials or query':choice?'Paste a path to replace the selection':'Absolute local path';
        $('evPicked').textContent=choice?'Selected · '+choice.name+' · check the type':'';
        $('evLocator').rows=text?6:2;
        $('evAdvice').innerHTML=inspect?note('Review scope first. No source opens yet.'):
          purpose==='exception'?note('An exception removes the evidence requirement for this version without supplying proof.',true):
          purpose==='resolve'?note('Keep this passage and claim. Explain how the conflicting evidence was reconciled.'):
          note((row?.passage?'Retract the current passage. ':'')+($('evRequired').checked?'The branch stays on hold.':'This is optional. The branch can proceed.'),true);
      }
      function forget(){release(); choice=null; sync();}
      $('evLocator').oninput=forget;
      $('evKind').onchange=()=>{
        if(['url','text'].includes($('evKind').value))forget();
        else sync();
      };
      $('evPurpose').onchange=forget;
      $('evRequired').onchange=sync;
      sync();
      $('evPick').onclick=()=>{
        error('');
        const root=$('evPick');
        if(!globalThis.SourceReferences?.chooseOne(root,t=>{
          if(!t||!root.isConnected)return;
          perform(async()=>{
            release();
            choice=null;
            sync();
            choice=await call('selection',{ticket:t});
            ticket=choice.choice;
            $('evLocator').value='';
            if(!$('evKind').disabled&&$('evKind').value!=='repo')$('evKind').value=choice.kind;
            sync();
          });
        }))error('The native picker is unavailable. Paste an absolute local path.');
      };
      on('evBack',home);
      on('evReview',async()=>{
        const target=$('evTarget').value,purpose=$('evPurpose').value,kind=$('evKind').value;
        if(!target)throw Error('Choose the Agent that needs this evidence.');
        const draft={kind,locator:$('evLocator').value,required:$('evRequired').checked,
          depth:$('evDepth').value,ref:$('evRef').value,excluded:$('evExcluded').value.split(',').map(s=>s.trim()).filter(Boolean)};
        const spec=row&&purpose!=='inspect'?null:kind==='repo'?draft:{...draft,ref:'',excluded:[]};
        if(spec&&!choice&&!spec.locator.trim())throw Error('Choose a source or supply its address or excerpt.');
        if(spec?.kind==='text'&&purpose!=='inspect')throw Error('Inspect pasted text first. For a request without reading, choose a file or address.');
        const payload={seq:view.seq,target,purpose,source:row?.source||'',spec};
        if(choice){
          payload.choice=ticket;
          ticket='';
          choice=null;
          sync();
        }
        proposal=await call('propose',payload);
        ticket=proposal.ticket;
        review(()=>edit(row,hint,{...draft,target,purpose}));
      });
    }
    function decision(inspect){
      return (inspect?'<label>Decision<select id="evStage">'+opts({checked:'Use checked passage',conflict:'Flag a conflict and hold'})+
        '</select></label><label>Claim to check · shared with this passage<textarea id="evClaim" rows="2" placeholder="Which conclusion could this change?"></textarea></label>':'')+
        '<label>Private reason · required for conflicts, resolutions and exceptions<textarea id="evReason" rows="2"></textarea></label>'+
        '<small>Up to 1,200 bytes per field. Applying updates only this run and keeps the earlier journal.</small>';
    }
    function review(cancel){
      const p=proposal, inspect=p.purpose==='inspect';
      render(inspect?'Approve one inspection':stages[p.purpose],
        '<h3>'+esc(p.title)+'</h3>'+facts([['Address',p.address],['Evidence',p.required?'Required':'Optional'],
          ['Depth',inspect?p.depth:'']])+note(p.access,!!p.address?.startsWith('https:'))+
        (inspect?'<small>Each preview expires after 10 minutes of inactivity. Opening and reads leave journal entries even if you cancel. Applying is separate.</small>':
          (p.purpose==='resolve'?passage(prior.passage,prior.omissions)+note('Keep this passage and its claim. Record how you resolved the conflict.'):
            note((prior?.passage?'Retract the current passage. ':'')+(p.purpose==='exception'?'Allow work without this evidence.':p.required?'Keep this branch on hold.':'This branch can proceed.'),true)))+
        disclosure(p)+impact(p)+(inspect?'':decision(false)),
        btn('evBack','Back','')+(inspect?btn('evApprove','Approve & open once','primary'):btn('evApply','Apply decision','primary')));
      on('evBack',cancel);
      on('evApply',apply);
      on('evApprove',async()=>{
        index=await spend('open',{confirmed:true});
        inspectSource();
      });
    }
    function inspectSource(){
      const deep=proposal.depth==='deep', items=index.entries.filter(e=>!e.reason&&e.bytes);
      render('Inspect a passage','<div class="evLine"><strong>'+esc(proposal.title)+'</strong><span class="evState">Opened</span></div>'+
        '<small>'+index.available+' of '+index.total+' items available · '+index.bytes+' bytes · inventory alone does not verify a claim.</small>'+
        facts([['Version',index.version]])+limits(index.omissions)+
        fold('Inventory and exclusions',index.entries.map(e=>'<div class="evFile"><bdi>'+esc(e.name)+'</bdi><small>'+
          esc(e.reason||e.bytes+' bytes · '+e.sha256)+'</small></div>').join(''))+
        '<label>Find in<select id="evName">'+(deep?'<option value="">All eligible items · up to 128 or 16 MiB</option>':'')+
          items.map(e=>'<option value="'+esc(e.name)+'">'+esc(e.name)+'</option>').join('')+'</select></label>'+
        '<label>Literal phrase<input id="evTerm" maxlength="128" placeholder="Leave empty to read from a byte position"></label>'+
        '<div class="evPair"><label>Starting byte<input id="evOffset" type="number" min="0" value="0"></label>'+
        '<label>Excerpt bytes<input id="evSize" type="number" min="16" max="8192" value="1600"></label></div>'+
        '<div class="evLine">'+btn('evFind','Find or read')+'<small id="evLeft">'+(deep?12:3)+' reads left</small></div>'+
        '<div id="evResult"></div>',btn('evBack','Back to evidence',''));
      on('evBack',home);
      const name=$('evName'), offset=$('evOffset'), term=$('evTerm');
      name.value=items[0].name;
      const reset=()=>{
        $('evApply')?.remove();
        if($('evFound'))$('evResult').innerHTML=note('Selection changed. Find or read again to confirm this passage.');
      };
      for(const field of [term,offset,$('evSize')])field.oninput=reset;
      name.onchange=()=>{offset.value='0';offset.disabled=!name.value;reset();};
      on('evFind',async()=>{
        if(!name.value&&!term.value)throw Error('Enter a phrase for cross-file search.');
        if(new TextEncoder().encode(term.value).length>Number($('evSize').value))throw Error('Increase the excerpt size to fit the whole phrase.');
        if(!offset.value||!offset.checkValidity()||!$('evSize').value||!$('evSize').checkValidity())throw Error('Use whole byte positions and 16 to 8,192 excerpt bytes.');
        const result=await spend('locate',{name:name.value,term:term.value,offset:Number(offset.value),size:Number($('evSize').value)});
        const {remaining,search,passage:p}=result;
        $('evLeft').textContent=remaining+' reads left';
        $('evFind').disabled=!remaining;
        $('evApply')?.remove();
        const hits=search.hits.length>1?fold('Matching items · '+search.hits.length+' shown',search.hits.map(h=>
          '<button class="evHit" type="button" '+(!remaining?'disabled':'')+'>'+esc(h.name)+' · byte '+h.byte+'</button>').join('')):'';
        $('evResult').innerHTML='<p tabindex="-1" id="evFound">'+search.scanned+' of '+search.eligible+' scanned · '+search.matched+' matching items</p>'+hits+
          (p?passage(p,result.omissions)+decision(true)+disclosure(proposal)+impact(proposal):
            note(remaining?'No matching passage. Check a different term or file.':'No passage selected. Open another inspection to continue.',true));
        body.querySelectorAll('.evHit').forEach((b,i)=>b.onclick=()=>{
          name.value=search.hits[i].name;
          name.onchange();
          offset.value=search.hits[i].byte;
          $('evFind').focus();
        });
        if(p){
          actions.insertAdjacentHTML('beforeend',btn('evApply','Apply passage','primary'));
          on('evApply',apply);
          $('evStage').onchange=()=>$('evApply').textContent=$('evStage').value==='conflict'?'Apply conflict & hold':'Apply passage';
        }
        if(p&&remaining&&term.value&&p.hitEnd<p.size){
          const next=document.createElement('button');
          next.className='raised';
          next.type='button';
          next.textContent='Find next in this file';
          next.onclick=()=>{
            name.value=p.location;name.onchange();
            offset.value=p.hitEnd;
            $('evFind').click();
          };
          $('evFound').after(next);
        }
        centerMatches($('evResult'));
        $('evFound').scrollIntoView({block:'start'});
      });
    }
    async function apply(){
      const stage=$('evStage')?.value||proposal.purpose, reason=$('evReason').value, claim=$('evClaim')?.value||'';
      if(['conflict','resolve','exception'].includes(stage)&&!reason.trim())throw Error('Explain this decision in the private reason.');
      if([claim,reason].some(s=>new TextEncoder().encode(s).length>1200))throw Error('Shorten each field to 1,200 bytes.');
      const result=await spend('apply',{stage,confirmed:true,claim,reason});
      key=proposal.destination.key;
      render('Evidence saved','<p>Refreshing the run…</p>');
      await home(result);
    }
    dialog.oncancel=e=>{e.preventDefault();close();};
    $('evClose').onclick=close;
    $('evContext').textContent=record.graph?.name||'This run';
    dialog.showModal();
    render('Evidence','<p>Loading recorded sources…</p>');
    return perform(home);
  }
  return {banner,bind,open,compare,centerMatches};
})();
