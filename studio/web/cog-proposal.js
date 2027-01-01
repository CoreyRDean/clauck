'use strict';
// A view of the candidate. Only the review action copies it into Cog Designer.
globalThis.CogProposal=(()=>{
  const policy=()=>providerChoice.credits?'Credits allowed after included usage':
    providerChoice.reserve?'Keep '+providerChoice.reserve+'% available · Credits off':'Included usage only · Credits off';
  const connection=(p,id)=>p.hints.find(r=>r.kind==='capability'&&r.name===id);
  const pinName=r=>r.id+' · '+r.digest.slice(0,12);
  const tags=r=>`<small>${esc(r.reason)} ${esc(r.data)}</small>`;
  function board(p,catalog,edit){
    const {step,inputs}=p.value.spec,c=step.config,a=c.access;
    const rows=[],actions=[];
    function action(label,fn,title=''){
      return edit?`<button type="button" data-plan="${actions.push(fn)-1}" title="${esc(title||label)}">${esc(label)}</button>`:'';
    }
    function row(title,status,why,control='',state=''){
      rows.push(`<section class="cbNode ${state}"><small>${esc(status)}</small><strong>${esc(title)}</strong>
        ${why}${control?`<div class="row wrap">${control}</div>`:''}</section>`);
    }
    const match=edit?CogPlan.connections(p,catalog):null;
    const preview=match?.items.length?`<small>${match.items.map(esc).join(' · ')}</small>
      ${action('Preview connections',()=>{p.value=match.value;},'Add these matches to the proposal only')}`:'';
    const on=CogPlan.usesRun(a),changeRun=!a?.mcp&&(!a||a.instructions.length||!a.tools.length);
    const inherited=!a,runTitle=inherited?'Run defaults':on?'Run tools with selected skills':
      !a.tools.length&&!a.instructions.length&&!a.mcp?'No tools selected':'Selected resources only';
    row(runTitle,'Tool selection',inherited?
      '<small>Eligible for approved originals, working files and public search. Choosing a card replaces these defaults.</small>':
      '<small>'+(on?'Eligible for approved working files and public search.':
        'Working files and web search are off.')+' '+(a?.mcp?'The existing local connection stays in place.':
          !changeRun?'To combine selected file tools with run tools, also choose a skill.':
            !on&&!a.instructions.length?'Run defaults also allow approved originals.':'')+'</small>',
      changeRun?action(on?'Exclude run tools':a.instructions.length?'Include run tools':'Use run defaults',()=>CogPlan.switchRun(p)):'',
      on?'live':'idle');
    for(const [id,level] of Object.entries(c.needs||{})){
      const h=connection(p,id),file=Object.hasOwn(CogShelf.toolNames,id);
      const ready=file?inherited||a.tools.includes(id):['working_files','choose_searches','search_web'].includes(id)&&on;
      const op=file&&!inherited&&!ready?action('Connect',()=>CogPlan.switchCard(p,{kind:'tool',id,digest:''})):'';
      row(AgentNeeds.describe({[id]:level}),'Task requirement · '+(ready?'Run approval needed':'Needs setup'),
        h&&!h.parked?tags(h):`<small>${esc(AgentNeeds.scope[id])}</small>`,
        op+action('Remove requirement',()=>CogPlan.need(c,id,'remove')),ready?'live':'setup');
    }
    for(const card of p.value.layout.cards){
      const active=CogPlan.actual(p,card),skill=card.kind==='skill';
      const missing=skill&&!catalog?.instructions?.some(r=>r.id===card.id&&r.digest===card.digest);
      row(skill?card.id:CogShelf.toolNames[card.id],(skill?'Skill':'Originals')+' · '+
        (active?(missing?'Check version':'Connected'):'Inactive'),
        skill?`<small title="${esc(card.digest)}">${esc(card.digest.slice(0,12))} · Guides the Agent. Supplies no tools.</small>`:
          `<small>${esc(AgentNeeds.scope[card.id])}</small>`,
        !active&&missing?'':action(active?'Disconnect':'Connect',()=>CogPlan.switchCard(p,card)),
        active?missing?'setup':'live':'idle');
    }
    if(a?.mcp)for(const m of a.mcp)row(m.server,'Existing local connection',
      `<small>${m.tools.length} selected · Manage this account separately in Agent resources.</small>`,'','live');
    for(const h of p.hints){
      if(h.kind==='capability'&&!h.parked&&c.needs?.[h.name])continue;
      let note='',controls='',linked=false,title=h.name;
      if(h.kind==='skill'){
        const choices=CogPlan.matches(h,catalog);
        linked=CogPlan.matched(p,h,catalog);
        if(linked&&h.parked){
          note='The suggestion is parked. Disconnect the pin separately to remove it.';
          for(const r of choices)if(CogPlan.actual(p,r))
            controls+=action('Disconnect '+pinName(r),()=>CogPlan.switchCard(p,r),r.digest);
        }else note=linked?'See the connected pin.':choices.length?'Choose the exact version below.':
          'No exact local match. Choose an installed skill in the comparison or use manual design.';
        if(!h.parked&&!linked)for(const r of choices)
          controls+=action('Connect '+pinName(r),()=>CogPlan.switchCard(p,{...r,kind:'skill'}),r.digest);
      }else if(h.kind==='connection'){
        note=h.parked?'No connection will be added. Existing accounts stay unchanged.':
          'Choose the local account and tools in Agent resources after insertion. A name cannot identify an account.';
      }else if(h.kind==='provider'){
        linked=h.name.trim().toLowerCase()==='codex';
        note=linked?'Uses the workspace provider.':'Provider switching is unavailable here. Applying this draft cannot change the provider.';
      }else{
        title=AgentNeeds.describe({[h.name]:h.level==='remove'?'removed':'inactive'});
        note='The requirement is inactive. Change actual access separately.';
      }
      const parked=h.parked||h.kind==='capability';
      if(h.kind!=='capability'&&!linked)controls+=action(parked?'Reconsider':'Park suggestion',()=>{
        h.parked=!h.parked;
        if(h.level==='remove'&&!h.parked)h.level='optional';
      });
      row(title,h.kind+' · '+(parked&&linked&&h.kind==='skill'?'Parked · Still connected':parked?'Parked':linked?'Matched':h.level+' · Needs setup'),
        tags(h)+'<small>'+esc(note)+'</small>',controls,parked?'idle':linked?'live':'setup');
    }
    $('cbMap').innerHTML=`<div class="cbRoot"><strong>${icon('agent',17)} ${esc(step.label||'New Agent')}</strong>
      <span>${inputs.length} ${inputs.length===1?'input':'inputs'} → ${esc(step.id)} · ${esc(c.fields.join(', '))}</span>
      <small>${esc(providerChoice.label||'Workspace provider')} · One model attempt per pass before retries</small>
      ${preview}</div><div class="cbLinks">${rows.join('')}</div>`;
    for(const b of $('cbMap').querySelectorAll('[data-plan]'))b.onclick=()=>{
      if(b.isConnected)edit(actions[Number(b.dataset.plan)],b);
    };
  }
  function properties(p,before,catalog,edit,phase){
    const {spec}=p.value,s=spec.step,c=s.config,old=before.spec.step.config;
    const comparing=phase!=='Current';
    const choices=(catalog?.instructions||[]).filter(r=>r.kind==='skill'&&!CogPlan.actual(p,r));
    const prior=comparing?`<details id="cbExact"><summary>Exact changes</summary>${diff(before.spec,spec)}</details>`:'';
    const access=!same(old.access,c.access);
    const info=new Set([...CogPlan.issues(p,catalog),...CogShelf.notices(spec,catalog)]);
    const picker=edit&&choices.length?`<label>Local skill version<select id="cbSkill">
      <option value="">Choose a pin…</option>${choices.map((r,i)=>
        `<option value="${i}" title="${esc(r.digest)}">${esc(pinName(r))}</option>`).join('')}</select></label>
      ${button('cbConnect','Connect skill','')}`:'';
    const body=$('cbCompare');
    body.innerHTML=`<h3>${phase} properties</h3>
      ${p.summary?`<p>${esc(p.summary)}</p>`:''}
      ${comparing?`<details><summary>Current instructions</summary><pre>${esc(old.prompt||'None')}</pre></details>`:''}
      <strong>${esc(s.label)}</strong><pre>${esc(c.prompt||'No instructions yet')}</pre>
      <strong>Inputs and output</strong><pre>${esc(CogShelf.describe(spec))}</pre>
      ${c.contract?'<small>The structured output stays locked.</small>':''}
      <strong>${access?'Changed access':'Resource selection'}</strong>
      ${access?`<small>Before</small><pre>${esc(CogShelf.requirements(before.spec))}</pre><small>After</small>`:''}
      <pre>${esc(CogShelf.requirements(spec))}</pre>
      ${[...info].map(v=>`<p class="cgAttention">${esc(v)}</p>`).join('')}
      <p>${esc(policy())}. Choosing skills can increase context. Search may use a separate tool budget.</p>
      ${picker}${edit?AgentNeeds.editor('cbNeed',c.needs):''}${prior}
      <details><summary>Full definition</summary><pre>${esc(json(spec))}</pre></details>`;
    if(!edit)return;
    if($('cbSkill')){
      const select=$('cbSkill'),connect=$('cbConnect');
      connect.disabled=true;select.onchange=()=>connect.disabled=!select.value;
      connect.onclick=()=>{
        if(connect.isConnected&&select.value)edit(()=>CogPlan.switchCard(p,choices[Number(select.value)]),connect);
      };
    }
    AgentNeeds.bind('cbNeed',c.needs,needs=>edit(()=>{
      if(needs)c.needs=needs;else delete c.needs;
    },document.activeElement));
  }
  return {board,properties,policy};
})();
