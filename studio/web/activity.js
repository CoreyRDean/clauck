'use strict';

// Local request history only. A bridge response does not establish a run's outcome.
window.Activity=(()=>{
  const labels=new Map(Object.entries({
    'graph-list':'List graphs','graph-read':'Read graph','graph-edit':'Preview graph edits',
    validate:'Check graph',pin:'Calculate graph ID',save:'Save graph','copy-graph':'Copy graph',
    parse:'Check graph data','script-config':'Check transform',form:'Check form',
    contract:'Check output rules',capture:'Check sources',consumers:'Find related graphs',
    'extract-preview':'Preview branch','extract-save':'Save branch','version-save':'Save version',
    updates:'Check versions','update-preview':'Preview update','update-readiness':'Check readiness',
    'legacy-preview':'Preview import','legacy-create':'Save inactive copy',
    'transfer-list':'List imports','transfer-history':'List imported files','transfer-verify':'Check imported files',
    'draft-list':'List drafts','draft-load':'Open draft','draft-save':'Save draft','draft-delete':'Discard draft',
    provider:'Read provider policy',status:'Check Codex access','select-provider':'Choose provider',
    'build-check':'Check request','build-preview':'Preview request',
    build:'Propose edits',proposals:'List proposals',proposal:'Read proposal',
    start:'Start run',inbox:'List runs and decisions',read:'Read run',action:'Run action',
    decision:'Read decision','preview-answers':'Check answers',recover:'Recover run',
    'run-roadmap':'Read run plan','inspect-evidence':'Check evidence',
    defer:'Save answers for later',baseline:'Confirm journal review',report:'Attach review',
    evidence:'Export run evidence',bundle:'Read decision files','approved-bundle':'Read approved archive',
    deliver:'Save private copy',reconcile:'Recheck saved copy',
    'schedule-list':'List schedules','schedule-preview':'Preview schedule',
    'schedule-enroll':'Enable schedule','schedule-pause':'Pause schedule','schedule-resume':'Resume schedule',
    'schedule-retire':'Retire schedule','schedule-inspect':'Inspect schedule','schedule-fire':'Run scheduled Cycle',
    'schedule-tick':'Check active triggers','catalog-sources':'List package sources',
    'catalog-install':'Install package','catalog-connect':'Review or connect registry',
    'catalog-disconnect':'Review or disconnect registry','publish-preview':'Preview package submission',
    'publish-status':'Check submission status','publish-submit':'Submit private draft',
    'catalog-search':'Search catalog','catalog-suggest':'Find suggestions',
    'catalog-review':'Review package','handoff-open':'Open handoff',
    'handoff-list':'List handoffs','handoff-submit':'Submit handoff'
  }));
  const saves=new Set(['save','copy-graph','version-save','extract-save','legacy-create']);
  const actions=new Map(Object.entries({
    pause:'Pause run',resume:'Resume run',step:'Take one step',continue:'Continue run',
    cancel:'Cancel run',retry:'Retry step'
  }));
  const states=new Map(Object.entries({
    started:'Request started',unconfirmed:'Outcome unknown',succeeded:'Request succeeded',
    failed:'Request failed',denied:'Request denied'
  }));
  const hex32=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
  const hex64=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
  const clock=new Intl.DateTimeFormat(undefined,{
    year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',second:'2-digit'
  });

  // The bridge can send microseconds. Parse only the seconds that we display.
  const instant=at=>new Date(at.slice(0,19)+'Z');
  function valid(event){
    if(!event||typeof event.operation!=='string'||!states.has(event.status)||!['mcp','cli'].includes(event.actor)||
       !hex32(event.request_id)||!hex32(event.session_id)||
       (event.run_id!==undefined&&!hex32(event.run_id))||
       (event.schedule_id!==undefined&&!hex64(event.schedule_id))||
       (event.pin!==undefined&&!hex64(event.pin))) return false;
    const at=event.timestamp;
    return typeof at==='string'&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$/.test(at)&&
      Number.isFinite(instant(at).getTime())&&instant(at).toISOString().slice(0,19)===at.slice(0,19);
  }

  function add(parent,tag,text){
    const item=document.createElement(tag);
    if(text) item.textContent=text;
    parent.append(item);
    return item;
  }

  function render(host,data,{open,refresh}={}){
    const previous=host.firstElementChild;
    const active=document.activeElement;
    const restore=active&&host.contains(active)&&active!==host;
    const details=document.createElement('details');
    details.className='activityLog';
    details.open=!!previous?.open;
    const summary=add(details,'summary','Local activity');
    details.onkeydown=event=>{
      if(event.key==='Escape'&&details.open){
        event.stopPropagation();
        details.open=false;
        summary.focus();
      }
    };
    let target=summary;
    function button(parent,label,key,click){
      const control=add(parent,'button',label);
      control.type='button';
      control.dataset.key=key;
      control.onclick=click;
      if(active?.dataset?.key===key) target=control;
      return control;
    }

    const events=Array.isArray(data?.events)?data.events:null;
    const entries=events?.slice(0,50).filter(valid)||[];
    const unavailable=!events||!!data.error;
    const incomplete=data?.partial||entries.length!==Math.min(events?.length||0,50);
    const limited=data?.truncated||events?.length>50;
    const note=add(details,'p');
    note.setAttribute('role','status');
    if(unavailable){
      add(summary,'span',entries.length?'Out of date':'Unavailable');
      note.textContent=entries.length?'Refresh failed. These records may be out of date.':
        'Local activity is unavailable.';
    }else if(incomplete){
      add(summary,'span','Incomplete');
      note.textContent='Some activity records could not be read.';
    }else if(!entries.length){
      note.textContent='No recent requests recorded.';
    }else{
      add(summary,'span',String(entries.length)+(limited?'+':''));
      note.textContent=limited?'Showing the latest '+entries.length+' requests.':'Newest requests first.';
    }
    if(entries.length) note.textContent+=' Check the run for its final result.';
    if(typeof refresh==='function') button(details,'Refresh','refresh',()=>refresh());
    if(entries.length){
      const list=add(details,'ol');
      list.setAttribute('aria-label','Local request history');
      list.setAttribute('role','list');
      list.tabIndex=0;
      list.dataset.key='history';
      if(active?.dataset?.key==='history') target=list;
      for(const event of entries){
        const row=add(list,'li');
        row.dataset.state=event.status;
        const title=event.operation==='action'?actions.get(event.command):labels.get(event.operation);
        add(row,'strong',title||labels.get(event.operation)||'Other request');
        add(row,'span',states.get(event.status));
        const meta=add(row,'div');
        const channel=event.actor==='mcp'?'MCP':'CLI';
        add(meta,'span',channel+' · '+event.session_id.slice(-6));
        add(meta,'time',clock.format(instant(event.timestamp))).dateTime=event.timestamp;
        const request=event.request_id.slice(-6);
        const reference=event.run_id?'Run '+event.run_id.slice(0,8):
          event.pin?'Graph '+event.pin.slice(0,8):
          event.schedule_id?'Schedule '+event.schedule_id.slice(0,8):'';
        add(row,'div','Request '+request+(reference?' · '+reference:''));
        const saved=event.pin&&event.status==='succeeded'&&saves.has(event.operation);
        if(typeof open==='function'&&(event.run_id||saved)){
          const label=event.run_id?'Open run':'Open graph';
          const key=event.session_id+event.request_id+label;
          const control=button(row,label,key,async()=>{
            if(await open(event)&&host.firstElementChild===details){
              details.open=false;
              if(details.contains(document.activeElement)) summary.focus();
            }
          });
          control.setAttribute('aria-label',label+' '+(event.run_id||event.pin).slice(0,8)+', request '+request);
        }
      }
      const scroll=previous?.querySelector?.('ol')?.scrollTop||0;
      host.replaceChildren(details);
      list.scrollTop=scroll;
    }else host.replaceChildren(details);
    if(restore) target.focus();
  }

  return {render};
})();
