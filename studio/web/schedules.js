'use strict';
// A dialog owns its requests. Late replies must never reopen or replace another dialog.
function showSchedules(imported=null){
  const localZone=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
  const days=['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
  const triggers={daily:'Daily',weekly:'Weekly',cron:'Advanced cron',manual:'Manual only',
    file_added:'File added',file_changed:'File changed',process_starts:'Process starts',upstream:'After another schedule'};
  const control=(id,text,cls='raised')=>button('sc-'+id,text,cls);
  const pick=(id,label,values,current)=>`<label>${esc(label)}<select id="sc-${id}">${Object.entries(values).map(
    ([value,text])=>`<option value="${esc(value)}" ${value===String(current)?'selected':''}>${esc(text)}</option>`).join('')}</select></label>`;
  const value=id=>$('sc-'+id).value;
  function when(date,zone=localZone){
    const instant=new Date(typeof date==='number'?date*1000:date);
    try{
      return instant.toLocaleString(undefined,{timeZone:zone,weekday:'short',year:'numeric',month:'short',
        day:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'});
    }catch(error){
      // The system can recognize a time zone that the browser does not support.
      if(!(error instanceof RangeError)) throw error;
      return instant.toISOString();
    }
  }
  function cadence(rule){
    if(rule.type!=='cron') return {kind:rule.type};
    const parts=/^(\d{1,2}) (\d{1,2}) \* \* ([0-6]|\*)$/.exec(rule.cron);
    if(!parts) return {kind:'cron'};
    const [,minute,hour,day]=parts;
    return {kind:day==='*'?'daily':'weekly',clock:hour.padStart(2,'0')+':'+minute.padStart(2,'0'),day};
  }
  function describe(rule){
    const {kind,clock,day}=cadence(rule);
    if(rule.type==='cron') return (clock?(kind==='daily'?'Daily':'Every '+days[day])+' at '+clock:rule.cron)+' · '+(rule.timezone??'UTC');
    if(kind==='upstream'&&rule.revision!=null) return triggers[kind]+' · '+rule.id+' · r'+rule.revision;
    const quiet=['file_added','file_changed','process_starts'].includes(kind)?
      (rule.quiet_seconds??(kind==='file_added'?30:0))+'s quiet period':'';
    return [triggers[kind],rule.path||rule.match||rule.id,rule.glob,quiet].filter(Boolean).join(' · ');
  }
  function state(s){
    return s.retired?'Retired':s.paused?'Paused':s.rule.type==='manual'?'Manual':'Enabled';
  }
  const outcomes=new Map(Object.entries({
    idle:'No run yet',reserved:'Reserved',admitted:'Admitted',duplicate:'Duplicate request',
    dispatched:'Dispatched',running:'Running',ready:'Ready',paused:'Run paused',waiting:'Waiting for a decision',
    failed:'Run failed',uncertain:'Outcome unknown',limited:'Attempt limit reached',
    completed:'Completed',halted:'Halted',cancelled:'Stopped',rejected:'Rejected'
  }));
  const outcome=s=>outcomes.get(s.status)||'Status unknown';
  function recovery(s){
    if(s.running&&s.status==='ready'&&s.events.some(e=>e.occurrence===s.occurrence&&
        ['provider_hold','provider_busy'].includes(e.reason))){
      const next=s.paused&&!s.retired?' Resume only enables future triggers.':'';
      return `<div class="sc-recovery"><p>Studio saved this run but could not start it. The blocked start used no model attempt. Check Codex in Settings and review the saved run.${next}</p>${control('current','Open current run')}</div>`;
    }
    if(s.paused&&!s.retired&&s.events.at(-1)?.reason==='provider_hold')
      return '<div class="sc-recovery"><p>Studio paused this schedule because it could not confirm the previous Codex request. Check the request in Settings. Choose Resume to allow future triggers. Missed triggers are skipped.</p></div>';
    if(!s.running) return '';
    const advice={
      failed:'Review the failed step. To change the inputs, stop the run first.',
      uncertain:'Check for prior effects and possible usage before you retry.',
      limited:'Review the attempt limit before allowing more model calls.',
      waiting:'Open the run to find the pending decision.'
    };
    if(!Object.prototype.hasOwnProperty.call(advice,s.status)) return '';
    return `<div class="sc-recovery"><p>${advice[s.status]} Once the run ends, choose Inspect status to make Amend available.</p>
      ${s.occurrence?control('current','Open current run'):''}</div>`;
  }
  function upcoming(s){
    if(off) return 'Scheduler off';
    if(s.paused||s.retired) return 'No new runs';
    if(s.running) return 'New runs blocked until this run ends'+
      (s.next!=null?' · Next trigger time '+when(s.next,s.rule.timezone??'UTC'):'');
    if(s.sourceAvailable===false) return 'Source unavailable';
    if(s.next!=null) return 'Next · '+when(s.next,s.rule.timezone??'UTC');
    return s.rule.type==='manual'?'Run on request':s.rule.type==='cron'?'Time unavailable':'Waiting for event';
  }
  function page(title,html){
    modal(title,'<section id="scheduleWorkspace">'+html+'</section>');
    return $('scheduleWorkspace');
  }
  function invalid(id,message){
    throw Object.assign(Error(message),{field:'sc-'+id});
  }
  function fail(error){
    const alert=$('error');
    alert.hidden=false;
    alert.textContent=error.message;
    const field=error.field&&$(error.field);
    if(field&&!field.hidden&&!field.closest('[hidden]')){
      field.setAttribute('aria-invalid','true');
      field.setAttribute('aria-errormessage','error');
      field.focus();
      return;
    }
    alert.tabIndex=-1;
    alert.focus();
  }
  function action(id,fn){
    const el=$('sc-'+id);
    if(!el) return;
    el.onclick=async()=>{
      if(el.disabled) return;
      el.disabled=true;
      $('error').hidden=true;
      $('scheduleWorkspace').querySelectorAll('[aria-errormessage="error"]').forEach(field=>{
        field.removeAttribute('aria-invalid');
        field.removeAttribute('aria-errormessage');
      });
      try{await fn(el);}
      catch(error){if(el.isConnected) fail(error);}
      finally{el.disabled=false;}
    };
  }
  const automaticHelp='With Studio open and the scheduler on, the timer checks enabled schedules every 15 seconds and starts due runs. When you reopen Studio, one missed occurrence may run.';
  function mode(s){
    if(s.rule.type==='manual') return 'Run now only';
    return s.automatic===true?'Automatic checks allowed':'Manual checks only';
  }
  function grant(s){
    if(off) return '<p>'+mode(s)+' · Turn on the scheduler in Services to start scheduled runs.</p>';
    if(s.retired||s.paused||s.running) return '<p>'+mode(s)+' · Run now unavailable.</p>';
    if(s.rule.type==='manual') return '<p>Use Run now to start this schedule.</p>';
    return '<p><strong>'+mode(s)+'</strong> · '+(s.automatic===true?automaticHelp:
      'Check schedules manually or choose Run now.')+'</p>';
  }
  let rows=[],timerStatus='',hasImports=false,off=false;
  function readStatus(result){
    rows=result.schedules;
    if(result.hasImports!==undefined) hasImports=result.hasImports===true;
    const active=result.automatic===true;
    off=result.scheduler===false;
    const status=off?'Scheduler off · Open Services to allow scheduled runs.':active?'Studio timer running · Checks schedules with automatic runs enabled every 15 seconds.':
      'Studio timer stopped · Automatic checks are off.';
    timerStatus='<p class="sc-timer" role="status">'+status+'</p>'+
      (result.warning?'<p class="bad" role="alert">'+esc(result.warning)+'</p>':'');
  }
  const canCheck=s=>!s.paused&&!s.retired&&s.rule.type!=='manual';
  async function refresh(id){
    const view=page('Schedules','<p role="status">Reading schedules…</p>'+control('refresh','Try again'));
    action('refresh',()=>refresh(id));
    $('sc-refresh').hidden=true;
    try{
      const result=await api('schedule-list',{});
      if(!view.isConnected) return;
      readStatus(result);
      const row=rows.find(s=>s.id===id);
      if(row) detail(row);
      else await list();
    }catch(error){
      if(!view.isConnected) return;
      view.querySelector('p').textContent='Could not read schedules.';
      $('sc-refresh').hidden=false;
      fail(error);
    }
  }
  function list(message=''){
    const ordered=[...rows].sort((a,b)=>Number(a.retired)-Number(b.retired)||
      Number(a.paused)-Number(b.paused)||(a.next??Infinity)-(b.next??Infinity)||a.id.localeCompare(b.id));
    page('Schedules',`<div class="row wrap"><strong class="grow">${esc(graph.name)} · v${esc(graph.version)}</strong>
      ${control('refresh','Refresh','quiet')}${control('new','New schedule','primary')}</div>
      <p>Each schedule uses a fixed copy of the Cycle and its inputs. Editing or importing a Cycle leaves schedules unchanged.</p>
      ${hasImports&&!snapshot&&!parents.length&&!locked?'<div class="row wrap"><span class="grow">Imported times are archived separately.</span>'+control('imports','View imports','quiet')+'</div>':''}
      ${timerStatus}<div role="status">${esc(message)}</div>
      ${ordered.length?ordered.map((s,i)=>`<button class="sc-entry" id="sc-row${i}">
        <span><strong>${esc(s.id)}</strong><small>${esc(s.name)} · v${esc(s.version)}</small></span>
        <span>${esc(describe(s.rule))}<small>${mode(s)}</small><small>${esc(upcoming(s))}</small></span>
        <span>${state(s)}<small>${outcome(s)}</small></span></button>`).join(''):
        '<div class="sc-empty"><h3>No schedules yet</h3><p>Choose New schedule to set a time or event for the open Cycle. Review it before enabling it.</p></div>'}`);
    if(!off&&rows.some(canCheck)){
      $('scheduleWorkspace').insertAdjacentHTML('beforeend','<hr><div class="row wrap"><p class="grow">Check for due runs after reviewing permissions.</p>'+control('tick','Review schedules')+'</div>');
      action('tick',()=>confirmAction('tick'));
    }
    action('refresh',()=>refresh());
    action('imports',()=>ImportedCycles.show());
    action('new',el=>editSchedule(el));
    if(imported?.cron){
      const draft=imported;
      imported=null;
      return editSchedule($('sc-new'),null,draft);
    }
    ordered.forEach((s,i)=>action('row'+i,()=>detail(s)));
  }
  const meta=s=>`<h3>${esc(s.name)} · v${esc(s.version)}</h3>
    <p>Revision ${esc(s.revision)} · Snapshot <code>${esc(s.pin.slice(0,12))}</code></p>
    <strong>${esc(describe(s.rule))}</strong><p>${esc(upcoming(s))}</p>${grant(s)}
    <p>${s.grants.includes('inference')?'Codex · '+esc(s.callLimit)+' attempts per run'+
      (s.grants.includes('usageCredits')?' · Credits allowed':' · Included usage'):'Local steps only'} · ${s.step?'Step once':'Continue to a gate or finish'}</p>`;
  const commands={
    pause:['Pause','Block new runs. Resume keeps this revision’s trigger permissions. Any current run keeps its own controls.'],
    resume:['Resume','Restore the trigger permissions below. Events during the pause are skipped.'],
    retire:['Retire','Stop future triggers and keep this history.'],
    inspect:['Inspect status','Check the current run and record its status. This does not retry work.'],
    fire:['Run now','Start a run using the fixed inputs and permissions below.'],
    tick:['Check and start due runs','Studio will check every schedule listed below and may start due runs']
  };
  function detail(s,message=''){
    const actions=s.retired?[]:s.paused?['resume']:s.running||off?['pause']:['fire','pause'];
    if(s.running) actions.push('inspect');
    if(!s.retired) actions.push('retire');
    const events=s.events.slice().reverse();
    const eventLabel=e=>e.event==='skipped'&&e.reason==='busy'?'Trigger skipped · Previous run unresolved':
      [e.event,e.status].filter(Boolean).join(' · ');
    page(s.id,`<div class="row wrap">${control('back','All schedules','quiet')}<span class="grow"></span>
      ${control('refresh','Refresh')}${!s.running?control('amend','Amend'):''}</div>
      <p role="status">${esc(message)}</p>
      <div class="sc-strip"><strong>${state(s)} · ${outcome(s)}</strong></div>
      ${recovery(s)}${timerStatus}${meta(s)}
      <div class="row wrap">${actions.map(key=>control(key,commands[key][0],key==='retire'?'danger':key==='fire'?'primary':'raised')).join('')}</div>
      <details><summary>Trigger, grants and checkpoint</summary>${showData({rule:s.rule,automatic:s.automatic===true,pin:s.pin,inputDigest:s.inputDigest,grants:s.grants,checkpoint:s.checkpoint,occurrence:s.occurrence})}</details>
      <hr><h3>Recent activity</h3>${events.length?events.map((e,i)=>`<div class="sc-event">
        <details><summary>${esc(eventLabel(e))} · ${esc(when(e.time))} · r${esc(e.revision)}</summary>${showData(e)}</details>
        ${e.occurrence&&e.event!=='reserved'?control('run'+i,'Open run'):''}</div>`).join(''):'<p>No activity yet.</p>'}`);
    action('back',()=>list());
    action('refresh',()=>refresh(s.id));
    action('amend',el=>editSchedule(el,s));
    actions.forEach(key=>action(key,()=>confirmAction(key,s)));
    function linkRun(id,occurrence){
      action(id,async el=>{
        await openRun(occurrence,()=>el.isConnected);
        if(el.isConnected) closeModal();
      });
    }
    if(s.occurrence) linkRun('current',s.occurrence);
    events.forEach((e,i)=>linkRun('run'+i,e.occurrence));
  }
  function confirmAction(key,s){
    const [title,description]=commands[key];
    const reviewed=rows.filter(canCheck);
    const payload=s?{id:s.id,expected:s.checkpoint}:{expected:Object.fromEntries(reviewed.map(r=>[r.id,r.checkpoint]))};
    const effect=key!=='tick'?'':reviewed.some(r=>r.grants.includes('usageCredits'))?
      ' that send data to Codex and use credits.':reviewed.some(r=>r.grants.includes('inference'))?
      ' that send data to Codex.':' on this Mac.';
    page(title+(s?' · '+s.id:''),`<p>${esc(description+effect)}</p>
      ${timerStatus}${s?meta(s):reviewed.map(r=>
        '<hr><strong>'+esc(r.id)+'</strong>'+meta(r)).join('')}
      <div class="row wrap">${control('back','Cancel')}${control('confirm',title,key==='retire'?'raised danger':'primary')}</div>`);
    action('back',()=>s?detail(s):list());
    action('confirm',()=>commit(key,payload));
  }
  // A detached request must not replace a different dialog's validation error.
  function lateNotice(message){
    const dialog=$('modal');
    if(dialog.open) dialog.addEventListener('close',()=>lateNotice(message),{once:true});
    else notify(message);
  }
  async function commit(key,payload){
    const view=$('scheduleWorkspace');
    view.inert=true;
    view.setAttribute('aria-busy','true');
    let result;
    try{
      result=await api('schedule-'+key,{...payload,confirmed:true});
    }catch(error){
      if(!view.isConnected){lateNotice('Schedule request · '+error.message);return;}
      view.inert=false;
      view.removeAttribute('aria-busy');
      $('sc-confirm').hidden=true;
      if(key==='enroll'){
        $('sc-back').insertAdjacentHTML('afterend',control('recheck','Check schedules'));
        action('recheck',()=>refresh(payload.id));
        fail(Error(error.message+' Check schedules before enabling again. Your settings are still available here.'));
        return;
      }
      $('sc-back').textContent='Check schedules';
      action('back',()=>refresh(payload.id));
      fail(Error(error.message+' Check schedules before trying again.'));
      return;
    }
    if(!view.isConnected){lateNotice('Schedule request completed. Check Schedules for details.');return;}
    readStatus(result);
    const selected=rows.find(s=>s.id===payload.id);
    const message=result.admitted.length?'Admitted runs · '+result.admitted.join(', '):
      key==='tick'?'No new runs admitted.':key==='enroll'?'Schedule saved.':'Schedule checked · '+commands[key][0];
    if(selected) detail(selected,message);
    else list(message);
  }
  function readRule(){
    const kind=value('kind');
    if(['daily','weekly','cron'].includes(kind)){
      let cron=value('cron').trim();
      if(kind!=='cron'){
        if(!value('time')) invalid('time','Choose a time.');
        const [hour,minute]=value('time').split(':').map(Number);
        cron=[minute,hour,'*','*',kind==='weekly'?value('day'):'*'].join(' ');
      }
      const timezone=value('zone').trim();
      if(!cron) invalid('cron','Enter a cron expression.');
      if(!timezone) invalid('zone','Enter a time zone, such as UTC.');
      return {type:'cron',cron,timezone};
    }
    if(kind==='manual') return {type:kind};
    if(kind==='upstream'){
      const upstream=rows.find(row=>row.id===value('upstream')&&!row.retired);
      if(!upstream) invalid('upstream','Choose another schedule first.');
      return {type:kind,id:upstream.id,revision:upstream.revision};
    }
    const rule={type:kind};
    if(kind==='process_starts'){
      rule.match=value('process');
      if(!rule.match.trim()) invalid('process','Enter the exact process name.');
    }else{
      rule.path=value('path');
      if(!rule.path.startsWith('/')) invalid('path','Enter an absolute path starting with /.');
      if(kind==='file_added'&&value('glob')) rule.glob=value('glob');
    }
    if(value('quiet')) rule.quiet_seconds=attemptCount('sc-quiet',0,86400);
    return rule;
  }
  async function times(rule){
    const {next,timezone}=await api('schedule-preview',{cron:rule.cron,timezone:rule.timezone});
    if(!next.length) throw Error('No upcoming time found. Check the cron expression.');
    return '<strong>Next trigger times · Preview only</strong>'+next.slice(0,3).map(t=>'<span>'+esc(when(t,timezone))+'</span>').join('');
  }
  function bindTrigger(){
    const root=$('sc-rule'),preview=$('sc-preview');
    let serial=0,timer,lastKind=value('kind');
    function update(){
      const kind=value('kind'),id=++serial;
      clearTimeout(timer);
      if(kind==='manual'||kind!==lastKind) $('sc-automatic').checked=false;
      lastKind=kind;
      root.querySelectorAll('[data-for]').forEach(el=>el.hidden=!el.dataset.for.split(' ').includes(kind));
      if(!['daily','weekly','cron'].includes(kind)){
        preview.textContent=kind==='manual'?'Choose Run now to start a run. This schedule has no automatic trigger.':
          kind==='upstream'?'Follow successful runs of the selected revision. If it changes, amend this schedule to follow the new revision.':
          kind==='process_starts'?'Studio checks running process names. Short-lived processes may go undetected.':
          'Studio checks local '+(kind==='file_added'?'directory entries':'file metadata')+'. The run uses fixed inputs, without file contents.';
        return;
      }
      preview.textContent='Checking times…';
      timer=setTimeout(async()=>{
        if(!root.isConnected) return;
        try{
          const html=await times(readRule());
          if(root.isConnected&&id===serial) preview.innerHTML=html;
        }catch(error){
          if(root.isConnected&&id===serial) preview.textContent=error.message;
        }
      },250);
    }
    root.oninput=update;
    update();
  }
  async function editSchedule(el,s,draft){
    const snapshot=copy(graph);
    const {effects,digest,plan}=await api('validate',{graph:snapshot});
    if(!el.isConnected) return;
    if(draft&&draft.pin!==digest) throw Error('Open the exact imported Cycle to review its time.');
    // Even an empty Agent access policy requires an interactive Studio run.
    const start=snapshot.nodes.find(n=>n.kind==='agent'&&n.config?.startOnRun===true);
    if(start||globalThis.AgentResources?.has(snapshot)){
      const reason=start?'“'+start.label+'” starts independently and requires a manual run.':
        'This Cycle has Agent access settings that require a manual run.';
      throw Error(reason+' Close Schedules and choose Run in Studio to review permissions. No schedule changed.');
    }
    const grants=[...effects];
    if(grants.includes('inference')&&providerChoice.credits) grants.push('usageCredits');
    const inputs=snapshot.nodes.filter(n=>n.kind==='input');
    const r=s?.rule||{type:'cron',cron:draft?.cron||'0 9 * * *',timezone:draft?.timezone||localZone};
    const {kind,clock,day}=cadence(r);
    const available=rows.filter(row=>row.id!==s?.id&&!row.retired);
    const ids=Object.fromEntries([['','Choose a schedule'],...available.map(row=>[row.id,row.id+' · r'+row.revision])]);
    const stem=snapshot.name.replace(/[^a-zA-Z0-9_-]+/g,'-').slice(0,48)||'schedule';
    const title=s?'Amend '+s.id:draft?'Review imported time':'New schedule';
    const view=page(title,`<div id="sc-editor">
      <h3>${esc(snapshot.name)} · v${esc(snapshot.version)}</h3>
      ${draft?'<p>Off · Check the time zone and inputs. No past runs will start. Only a new schedule can use this time.</p>':''}
      <p>Open Cycle · <code>${esc(digest.slice(0,12))}</code> · ${esc(plan.expanded)} steps · ${esc(plan.gates.length)} human gates</p>
      ${s?'<p class="bad">This replaces revision '+esc(s.revision)+' of '+esc(s.name)+' with the open Cycle. Enter all inputs again. Enabling the new revision starts future triggers.</p>':
        field('sc-id','Schedule ID',unique(stem,rows.map(row=>row.id)),undefined,true)+
          '<small>Case-sensitive. Use 1–64 letters A–Z or a–z, digits, underscores or hyphens.</small>'}
      <div id="sc-rule">
        <div class="sc-pair">
          ${pick('kind','Trigger',triggers,kind)}
          <label data-for="daily weekly">Time<input id="sc-time" type="time" value="${esc(clock||'09:00')}"></label>
          <div data-for="weekly">${pick('day','Day of week',days,day==='*'?'1':day||'1')}</div>
          <div data-for="cron">${field('sc-cron','Cron expression',r.cron||'0 9 * * 1-5')}<small>Minute · hour · day · month · weekday</small></div>
          <div data-for="daily weekly cron">${field('sc-zone','Time zone',r.timezone??(r.type==='cron'?'UTC':localZone))}</div>
          <div data-for="process_starts">${field('sc-process','Exact process name',r.match||'')}</div>
          <div data-for="file_added file_changed">${field('sc-path','Absolute path',r.path||'')}</div>
          <div data-for="file_added">${field('sc-glob','Filename pattern',r.glob||'*')}</div>
          <div data-for="file_added file_changed process_starts">${field('sc-quiet','Quiet period in seconds',r.quiet_seconds??'')}<small>Default is 30 seconds for added files and 0 otherwise.</small></div>
          <div data-for="upstream">${pick('upstream','Upstream schedule',ids,r.id||'')}</div>
        </div>
        <div class="sc-strip" id="sc-preview" role="status"></div>
        <label class="sc-opt" data-for="daily weekly cron file_added file_changed process_starts upstream">
          <input type="checkbox" id="sc-automatic" autocomplete="off">
          <span>Allow automatic runs for this revision
            <small>${automaticHelp} Leave unchecked to check triggers yourself.</small>
          </span>
        </label>
      </div>
      <hr><h3>Fixed inputs</h3><p>Studio stores these values locally in plaintext and reuses them for every run.</p>
      ${inputs.map((n,i)=>field('sc-in'+i,n.label+' ('+n.id+') · '+({boolean:'Yes or no',number:'Number',text:'text',object:'Object',array:'List'}[n.out]||n.out),'',2,true)).join('')||'<p>No inputs required.</p>'}
      ${grants.includes('inference')?field('sc-limit','Maximum model attempts per run',String(s?.callLimit??plan.turns)):''}
      <label><input type="checkbox" id="sc-step" ${s?.step?'checked':''}>Pause after the first step</label>
      <div class="row wrap">${control('cancel','Cancel')}${control('review','Review schedule','primary')}</div>
    </div><div id="sc-reviewView" hidden></div>`);
    const editors=inputs.map((n,i)=>{
      const field=$('sc-in'+i), options={type:n.out,label:n.label+' ('+n.id+')'};
      if(['object','array'].includes(n.out)) return window.ValueEditor?.mount(field,options);
      if(['number','boolean'].includes(n.out)) return window.ValueEditor?.mountScalar?.(field,options);
      return null;
    });
    bindTrigger();
    action('cancel',()=>s?detail(s):list());
    function collect(){
      const id=s?.id??value('id');
      if(!/^[a-zA-Z0-9_-]{1,64}$/.test(id)) invalid('id','Use 1–64 letters, numbers, underscores or hyphens for the schedule ID.');
      if(!s&&rows.some(row=>row.id===id)) invalid('id','That ID is in use. Choose another or amend the existing schedule.');
      const rawInputs=Object.fromEntries(inputs.map((n,i)=>{
        const field=$('sc-in'+i),editor=editors[i];
        editor?.sync();
        const problem=field.hidden&&editor?.problem();
        if(problem&&editor.controlId) throw Object.assign(Error(n.label+' · '+problem),{field:editor.controlId});
        if(problem) throw Error(n.label+' · '+problem);
        const raw=field.value;
        if(n.out!=='text'){
          let parsed;
          try{parsed=JSON.parse(raw);}catch{invalid('in'+i,'Enter valid JSON for '+n.label+'.');}
          const type=Array.isArray(parsed)?'array':typeof parsed;
          if(type==='number'&&!Number.isFinite(parsed)) invalid('in'+i,'Enter a finite number for '+n.label+'.');
          if(parsed===null||type!==n.out) invalid('in'+i,n.label+' requires a JSON '+n.out+'.');
        }
        return [n.id,raw];
      }));
      let callLimit=null;
      if(grants.includes('inference')){
        try{callLimit=attemptCount('sc-limit',0);}
        catch(error){invalid('limit',error.message);}
      }
      return {id,revision:s?s.revision+1:1,...(s?{expected:s.checkpoint}:{}),graph:snapshot,rawInputs,
        automatic:value('kind')!=='manual'&&$('sc-automatic').checked,
        grants,step:$('sc-step').checked,callLimit,rule:readRule()};
    }
    action('review',async()=>{
      const payload=collect(),rule=payload.rule;
      const next=rule.type==='cron'?await times(rule):'';
      if(!view.isConnected) return;
      if(!same(payload,collect())) throw Error('Settings changed. Review the new values.');
      const labels={
        haltParent:'Allow nested Halts to stop the entire parent run on every occurrence of this revision.',
        inference:'Allow every run to send inputs, prompts and upstream results to Codex. Attempts count against your allowance.',
        usageCredits:'Allow Codex credit use for every run after included usage.'
      };
      const notice=payload.callLimit===null?'':attemptNotice(payload.callLimit,true);
      const panel=$('sc-reviewView');
      $('sc-editor').hidden=true;
      panel.hidden=false;
      panel.innerHTML=`<h3>${esc(payload.id)} · Revision ${payload.revision}</h3>
        <p>${esc(snapshot.name)} · v${esc(snapshot.version)} · <code>${esc(digest.slice(0,12))}</code></p>
        ${s?'<p class="bad">Replaces '+esc(s.name)+' · '+esc(describe(s.rule))+' · '+state(s)+'. This enables the new revision.</p>':''}
        <strong>${esc(describe(rule))}</strong>
        ${grant(payload)}${payload.automatic?timerStatus:''}
        ${rule.type==='upstream'?'<p>If the upstream revision changes, amend this schedule to follow it.</p>':''}
        ${next?'<div class="sc-strip">'+next+'</div>':''}

        <h3>Inputs for every run</h3>
        ${inputs.map(n=>{
          const raw=payload.rawInputs[n.id];
          const display=n.out==='boolean'?(raw.trim()==='true'?'Yes':'No'):raw;
          return `<p><strong>${esc(n.label)}</strong> · ${esc(n.id)}</p><pre dir="auto">${esc(display)}</pre>`;
        }).join('')||'<p>No inputs required.</p>'}
        ${inputs.length?'<details><summary>Exact input text</summary>'+showData(payload.rawInputs)+'</details>':''}
        <details><summary>Exact trigger and graph</summary>${showData({rule,automatic:payload.automatic,digest,graph:snapshot})}</details>
        <p>${payload.step?'Pause after the first step.':'Run until a gate or completion.'}
          ${grants.includes('inference')?'Model attempts per run · '+payload.callLimit+'.':'Local steps only.'}</p>
        ${notice?'<p class="bad">'+esc(notice)+'</p>':''}
        ${plan.halts?.length?HaltUI.plan(plan.halts):''}
        ${grants.map((g,i)=>`<label><input type="checkbox" id="sc-grant${i}">${esc(labels[g]||g)}</label>`).join('')}
        <p>Human decisions still require review.</p>
        <div class="row wrap sc-decision">${control('back','Edit settings')}${control('confirm',s?'Replace and enable':'Enable schedule','primary')}</div>`;
      function heading(text){
        $('heading').textContent=text;
        $('heading').tabIndex=-1;
        $('heading').focus();
        $('modal').scrollTop=0;
      }
      heading('Review schedule');
      action('back',()=>{panel.hidden=true;$('sc-editor').hidden=false;heading(title);});
      action('confirm',()=>{
        if(grants.includes('inference')&&!!providerChoice.credits!==grants.includes('usageCredits')) throw Error('Provider settings changed. Start a new review.');
        if(!same(graph,snapshot)) throw Error('The open Cycle changed. Start a new review.');
        const missing=grants.findIndex((_,i)=>!$('sc-grant'+i).checked);
        if(missing>=0) invalid('grant'+missing,'Confirm each permission before enabling the schedule.');
        if(!same(payload,collect())) throw Error('Settings changed. Review the new values.');
        return commit('enroll',payload);
      });
    });
  }
  return refresh();
}
