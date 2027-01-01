'use strict';
// Show the assembled configuration. Never look up a catalog, read private input,
// change a selection or infer a live grant from the text of a task.
globalThis.AgentRoles=(()=>{
  const count=(n,label,many=label+'s')=>n+' '+(n===1?label:many);
  const canonical=key=>key.replace(/:\d+\//g,'/');
  const clean=value=>'<bdi>'+esc(value)+'</bdi>';
  const field=(label,value)=>'<dt>'+label+'</dt><dd>'+clean(value)+'</dd>';
  const name=(definitions,key)=>definitions.get(key)?.step.label||key;
  const roles=work=>[...work.definitions.values()].filter(r=>['agent','review'].includes(r.step.kind));
  const terms={list_sources:'List files',search_sources:'Search text',read_source:'Read files'};

  function index(work){
    const calls=new Map(),originals=new Map(),cues=new Map();
    for(const item of work.plan.calls||[]){
      const key=canonical(item.node);
      calls.set(key,(calls.get(key)||0)+item.turns);
    }
    for(const [path,tools] of Object.entries(work.recipients))originals.set(canonical(path),tools);
    for(const item of work.findings){
      if(!cues.has(item.node))cues.set(item.node,new Set());
      cues.get(item.node).add(item.code);
    }
    const candidates=Object.entries(work.plan.collections||{}).filter(([,pin])=>pin==='');
    const dynamic=[...work.definitions.values()].some(r=>r.step.kind==='dynamic');
    return {calls,originals,cues,inputs:!dynamic?candidates.map(([id])=>id):[]};
  }
  function describe(row,work,lookup,live){
    const {step,key}=row,c=step.config,access=c.access;
    const review=step.kind==='review';
    const run=!review&&AgentTools.allowsRun(access);
    const tools=lookup.originals.get(key)||[];
    const guidance=access?.instructions||[],connected=access?.mcp||[];
    const pins=guidance.map(i=>i.id+' · '+i.digest.slice(0,10));
    const cues=lookup.cues.get(key)||new Set();
    const limited=!review&&AgentTools.suppliedOnly(c.prompt);
    const research=!limited&&(cues.has('research_setup')||cues.has('research_path'));
    const original=tools.length>0&&lookup.inputs.length>0;
    const namesOnly=tools.length===1&&tools[0]==='list_sources';
    const needsID=tools.length===1&&tools[0]==='read_source';
    const route=Object.hasOwn(work.passages,key)?work.passages[key]?.routes?.[0]:null;
    const mode=review?'Review':!access?'Run defaults':run?'Run tools':tools.length||connected.length?'Selected tools':'No tools';
    const summary=[mode,original&&live?'':original?(namesOnly?'Names only':needsID?'Read by ID':'Originals eligible'):
      tools.length?'No originals input':'',pins.length?count(pins.length,'pin'):''].filter(Boolean);
    const note=row.skipped?(live?'':'Skipped on this route'):limited&&run?'Check private scope':
      limited?'Task may limit sources':research?(live?'Research task':'Check research access'):review?'Checks '+name(work.definitions,key.slice(0,-step.id.length)+c.target):
      row.issues[0]?.name||'';
    const conditions=[key.includes('/')?'In a Cycle':'',row.conditional?'Conditional':'',note].filter(Boolean);
    const inputs=row.incoming.map(w=>w.from+(w.outlet?' / '+w.outlet:'')+' → '+w.port+' · '+w.type+
      (w.when==='always'?'':' · '+w.when));
    const planned=lookup.calls.get(key)||0;
    const dest=row.next.map(id=>name(work.definitions,id));
    const fields=review?count(c.criteria.length,'check')+' · returns the reviewed draft on success':
      c.fields.map(k=>k+' · '+(c.contract?.schema.properties[k].type||'text')).join(', ');
    const source=tools.length?tools.map(t=>terms[t]||t).join(', ')+
      (original?' · select in Run via '+lookup.inputs.join(', '):' · no selectable Local references input'):
      'No direct file tools for originals';
    const extra=[];
    if(review)extra.push('Check this Review separately. It can use selected originals even if the writer has no tools.');
    if(limited)extra.push('The task may restrict outside research. Check the supplied text before adding tools.'+
        (run?' Run tools can still include public search. Review recipients.':''));
    if(research)extra.push(run?'For new public research, approve a topic and choose the researcher in Run, or approve exact searches.':
      'For new research, check the supplied evidence or a suitable connection. Exa needs run tools and separate approval.');
    if(namesOnly&&original)extra.push('List files gives names and IDs. It cannot read a passage.');
    if(needsID&&original)extra.push('Read files needs an exact ID. Give it an ID or review List files or Search text.');
    if(route)extra.push('Possible earlier passage from '+route.source+' through '+route.port+
      (route.conditional?' on a conditional route':'')+'. Confirm the actual text in Evidence.');
    if(row.issues.some(i=>i.code==='reader'||i.code==='no_input')&&!route&&!limited)
      extra.push('Supply the passage or check the file input and reader together.');
    const calls=planned?count(planned,'planned model call')+' before retries or revisions':'No model call in this plan';
    return {summary:summary.join(' · '),conditions:conditions.join(' · '),review,extra,
      details:field('Step',key+' · '+calls)+
        (review?'':field('Task instructions',c.prompt?.trim()?'Prompt set in the Agent':'Prompt missing')+
          field('Tool choice',access?(tools.length||run||connected.length?'Selected for this Agent':'None selected · Run defaults off'):'Run defaults'))+
        field('Receives',inputs.join('\n')||'No incoming wires')+
        field('Returns',fields)+(dest.length?field('Feeds',dest.join(', ')):'')+
        (c.needs&&globalThis.AgentNeeds?field('Requirements',AgentNeeds.describe(c.needs)):'')+
        field('Originals',source)+field('Run tools',run?'Eligible for working files and Exa in Run':'No working files or Exa')+
        (connected.length?field('Connections',connected.map(m=>m.server+' · '+m.tools.map(t=>t.name).join(', ')).join('\n')):'')+
        (review?'':field('Extra guidance',pins.length?pins.join('\n'):'No skills or AGENTS.md selected'))};
  }
  function view(work,mode){
    const rows=roles(work);
    if(!rows.length)return '';
    const lookup=index(work);
    const other=[...lookup.originals.keys()].some(k=>!['agent','review'].includes(work.definitions.get(k)?.step.kind));
    const n=rows.filter(r=>r.step.kind==='review').length;
    const counts=[rows.length>n?count(rows.length-n,'Agent'):'',n?count(n,'Review'):''].filter(Boolean).join(' · ');
    const linked=rows.some(r=>r.step.config.access?.instructions?.length||r.step.config.access?.mcp?.length);
    return '<details class="agentRoles"><summary>Tools by role <span>'+counts+'</span></summary>'+
      '<p>Check permissions in Run and actual calls in Evidence. A filename or link alone gives no contents. Exa returns excerpts.</p>'+
      (other?'<p>Other step types can also receive originals. Review all recipients in Run.</p>':'')+
      (linked?'<p>Check local versions before starting. Guidance grants no tools. A listed connection may be unavailable.</p>':'')+
      rows.map((row,i)=>{
        const info=describe(row,work,lookup,mode==='run');
        const action=mode==='proposal'?!info.review&&'Compare tools':mode==='edit'&&
          (row.key.includes('/')?'Inspect parent Cycle':info.review?'Inspect Review':'Inspect Agent tools');
        return '<details class="agentRole"><summary>'+clean(row.step.label)+
          '<span>'+esc(info.summary)+'</span>'+(info.conditions?'<small>'+clean(info.conditions)+'</small>':'')+'</summary>'+
          '<dl>'+info.details+'</dl>'+info.extra.map(p=>'<p>'+clean(p)+'</p>').join('')+
          (action?'<button type="button" class="raised" data-inspect-role="'+i+'">'+action+'</button>':'')+
          '</details>';
      }).join('')+'</details>';
  }
  function bind(el,work,open){
    const rows=roles(work);
    for(const button of el.querySelectorAll('[data-inspect-role]')){
      const row=rows[Number(button.dataset.inspectRole)];
      if(row)button.onclick=guard(()=>{if(button.isConnected)return open(row);});
    }
  }
  // Distinguish the editable setup from the saved configuration and actual use.
  function choice(row,tools,form){
    const review=row.step.kind==='review';
    const defaults=!review&&AgentTools.allowsRun(row.step.config.access);
    const web=form.web,summary=[],detail=[];
    const skip=row.skipped;
    const focus=web?.agents.get(row.key);
    const canSearch=defaults&&web&&!skip;
    if(skip)return {summary:'Skipped on this route',detail:'Check the active route before changing access.'};
    if(canSearch){
      const topic=web.mode==='topic',off=web.mode==='off';
      const selected=topic?!!focus:web.mode==='exact';
      const status=off?'Web off':topic&&!focus?'Outside search group':
        !selected?'No searches set':!web.reviewed?'Search needs review':
        topic?'Topic reviewed':'Exact terms reviewed';
      summary.push(status);
      if(!selected)detail.push(off?'Public search is off.':topic?
        'This Agent is outside the group, including for suggested terms.':
        'Choose a public topic to let Agents search, or enter exact terms. A checked box alone allows no searches.');
      else if(topic)detail.push(focus+' · '+(web.reviewed?'Up to '+count(web.limit,'search','searches')+' per attempt.':
        'Check the topic, group and budget. Confirm sharing in Agent tools.'));
      else detail.push(count(web.terms,'exact term')+' · '+(web.reviewed?'No other searches.':'Review sharing in Agent tools.'));
      detail.push(web.files?'Run folder on · read and write.':'Run folder off.');
    }
    if(form.files&&tools.length){
      const reads=tools.includes('read_source'),search=tools.includes('search_sources');
      const access=reads?tools.length===1?'Read by ID':'Read files':search?'Search passages':'Names only';
      summary.push(access+' · '+(form.count?count(form.count,'file'):'No confirmed originals'));
      if(!form.count)detail.push('Local references need a confirmed selection in Inputs.');
    }else if(form.files&&!tools.length)detail.push('No direct access to originals.');
    if(!summary.length)summary.push(review?'No run folder or Exa':defaults?'Run tools unavailable':'No run folder or Exa');
    return {summary:summary.join(' · '),detail:detail.join(' '),search:!!canSearch,
      source:!!(form.files&&tools.length)};
  }

  function mount(root,work,read,active){
    const panel=root.querySelector('.agentRoles');
    if(!panel)return ()=>{};
    const lookup=index(work),rows=roles(work);
    const make=(tag,parent,cls)=>{
      const item=document.createElement(tag);
      item.className=cls;parent.append(item);return item;
    };
    const say=(field,text)=>{if(field.textContent!==text) field.textContent=text;};
    const headline=make('span',panel.querySelector('summary'),'roleNow');
    const note=make('p',panel,'roleState');
    panel.querySelector('summary').after(note);
    const focus=el=>{
      for(let p=el.parentElement;p;p=p.parentElement)if(p.tagName==='DETAILS')p.open=true;
      el.focus({preventScroll:true});el.scrollIntoView({block:'center',behavior:'instant'});
    };
    const back=document.createElement('button');
    back.type='button';back.className='quiet roleReturn';
    back.textContent='Back to role';
    const links=[...panel.querySelectorAll('.agentRole')].map((section,i)=>{
      const row=rows[i],summary=section.querySelector('summary');
      const label=make('span',summary,'roleNow');
      const body=document.createElement('div');body.className='roleChoices';
      summary.after(body);
      const detail=make('p',body,'roleDetail');
      const commands=make('div',body,'roleActions');
      function jump(title,which){
        const btn=make('button',commands,'raised');
        btn.type='button';btn.textContent=title;btn.dataset.roleGo=which;
        btn.onclick=()=>{
          if(!btn.isConnected||!active())return;
          const target=read().target(which,row.key);
          if(!target?.isConnected||target.disabled)return;
          back.setAttribute('aria-label','Back to role · '+row.step.label);
          back.onclick=()=>{
            if(!back.isConnected||!active()||!section.isConnected)return;
            back.remove();
            focus(btn.hidden?summary:btn);
          };
          (target.closest('label')||target).after(back);
          focus(target);
        };
        return btn;
      }
      const links=new Map();
      function show(kind,title,visible){
        if(visible&&!links.has(kind))links.set(kind,jump(title,kind));
        if(links.has(kind))links.get(kind).hidden=!visible;
        return !!visible;
      }
      const tools=lookup.originals.get(row.key)||[];
      return form=>{
        const data=choice(row,tools,form);
        say(label,data.summary);say(detail,data.detail);
        detail.hidden=!data.detail;
        const search=show('search','Review search',data.search);
        const files=show('files','Review originals',data.source);
        const fix=show('reader','Review reader',!row.skipped&&form.target('reader',row.key));
        const input=show('input','Find file setup',!row.skipped&&form.target('input',row.key));
        body.hidden=!data.detail&&!search&&!files&&!fix&&!input;
      };
    });
    function refresh(){
      if(!root.isConnected||!active())return;
      const form={...read()},web=form.web;
      if(!lookup.inputs.length)form.files=false;
      const status=web?.mode==='topic'?(web.reviewed?count(web.agents.size,'Agent')+' on a reviewed topic':'Topic needs review'):
        web?.mode==='exact'?(web.reviewed?count(web.terms,'exact term')+' reviewed':'Terms need review'):
        web?.mode==='empty'?'No searches set':web?'Web off':'';
      const docs=form.files?(form.count?count(form.count,'original')+' selected':'No confirmed originals'):'';
      say(headline,[status,docs].filter(Boolean).join(' · '));
      headline.hidden=!headline.textContent;
      const budget=form.limit===0?'At zero attempts no model can run.':
        form.limit===null?'Check the attempt limit.':
        form.limit<work.plan.turns?'The attempt limit may stop later steps.':'';
      say(note,[budget,form.pending?'Review Agent access before starting.':'',
        form.permission?'Codex permission selected.':'Codex permission still needed.',
        'These are settings for this run. Check Evidence for actual use.'].filter(Boolean).join(' '));
      for(const update of links)update(form);
    }
    refresh.dispose=()=>back.remove();
    return refresh;
  }
  return {view,bind,choice,mount};
})();
