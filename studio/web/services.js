'use strict';
// The connection belongs to the stdio client. The timer belongs to this window.
const LocalServices=(()=>{
  function readings(data){
    if(!data) return {scheduler:'Unknown',mcp:'Unknown'};
    const {scheduler,worker,counts:c,mcp,connected}=data;
    const timer=!scheduler?'Off':!worker?'Stopped':!c?'Unknown':
      !c.total?'Idle':c.total===c.paused?'Paused':!c.automatic?'Idle':
      c.automatic===c.busy?'Busy':'On';
    return {scheduler:timer,mcp:!mcp?'Off':connected==null?'Unknown':connected?'Live':'Idle'};
  }

  function detail(data){
    if(!data) return {scheduler:'Check the workspace and refresh.',mcp:'Access could not be verified.'};
    const {scheduler,worker,counts:c,mcp,connected}=data;
    let text='';
    if(!scheduler){
      text='Scheduled runs are blocked, including Run now and CLI checks. Turning on skips missed triggers. ';
      if(!worker) text+='The timer stopped. Inspect schedules and runs before reopening Studio. ';
    }
    else if(!worker) text='The timer stopped. Check schedules and runs before reopening Studio. Manual starts remain available. ';
    else text='Studio checks automatic schedules every 15 seconds while open. Turning off also blocks Run now and CLI checks. ';
    if(!c) text+='Studio could not read the schedule journal. Check the workspace.';
    else if(!c.total) text+='No schedules yet.';
    else {
      text+=c.automatic+' automatic · '+c.paused+' paused.';
      if(c.busy) text+=' '+c.busy+' waiting for a prior run to finish or be inspected.';
      if(c.models) text+=' Automatic schedules that can send data to Codex after permission checks · '+c.models+'.';
      if(c.credits) text+=' Allowed to use credits · '+c.credits+'.';
      if(!scheduler&&c.paused) text+=' Paused schedules stay paused.';
    }
    const connection=connected==null?'Studio could not verify client connections. ':connected?'A local client has an open stdio connection. ':'No connected client detected. ';
    return {scheduler:text,mcp:connection+(mcp?
      'MCP is on. Clients start the Studio CLI with the mcp argument. Turning off blocks new tool requests.':
      'Turning on lets local clients read data, edit Cycles and start permitted runs. Existing clients can send requests again.')};
  }

  function start(){
    const trigger=$('services'),panel=$('servicePanel'),note=$('serviceNote');
    let timer,reading=false,writing=false,last=null,review=null,serial=0;
    const keys=['scheduler','mcp'];
    function paint(data,reset=false){
      const labels=readings(data),copy=detail(data);
      if(reset||!panel.open) review=data?.revision;
      const stale=panel.open&&data&&review!==data.revision;
      for(const key of keys){
        const state=$(key+'State'),action=$(key+'Switch');
        state.textContent=labels[key];
        state.dataset.state=labels[key].toLowerCase();
        $(key+'Reading').textContent=labels[key];
        $(key+'Detail').textContent=copy[key];
        action.disabled=!!(!data||writing||stale||(key==='scheduler'&&!data.scheduler&&!data.counts));
        action.textContent=data?(data[key]?'Turn off':'Turn on'):'Unavailable';
        action.setAttribute('aria-label',action.textContent+' '+(key==='mcp'?'MCP':'scheduler'));
        action.dataset.enabled=String(data?.[key]===true);
      }
      const title='Local services · Scheduler '+labels.scheduler+' · MCP '+labels.mcp;
      trigger.title=title;
      trigger.setAttribute('aria-label',title);
      if(stale) note.textContent='Settings or schedules changed. Refresh to review them.';
      $('refreshServices').disabled=writing;
      last=data;
    }
    function later(){
      clearTimeout(timer);
      if(!document.hidden) timer=setTimeout(()=>refresh(),panel.open?2500:5000);
    }
    async function refresh(reset=false){
      if(writing||reading||document.hidden) return;
      clearTimeout(timer);
      reading=true;
      const ticket=serial;
      try{
        const next=await requestStudio('services',{});
        if(ticket===serial&&!writing){
          if(reset||!last) note.textContent='';
          paint(next,reset||!last);
        }
      }catch{
        if(ticket===serial&&!writing){
          paint(null);
          note.textContent='Could not check services. Refresh before changing them.';
        }
      }finally{
        reading=false;
        later();
      }
    }
    async function toggle(key){
      const action=$(key+'Switch');
      if(!last||action.disabled||writing||!panel.open) return;
      writing=true;
      serial++;
      clearTimeout(timer);
      const enabled=!last[key],expected=review;
      note.textContent='Saving…';
      paint(last);
      try{
        const next=await api('set-service',{service:key,enabled,expected,confirmed:true});
        writing=false;
        paint(next,true);
        note.textContent=(key==='mcp'?'MCP':'Scheduler')+(enabled?' turned on.':' turned off.');
      }catch{
        writing=false;
        paint(null);
        note.textContent='Change unconfirmed. Refresh to check the saved setting.';
      }
      if(panel.open) (action.disabled?$('refreshServices'):action).focus();
      later();
    }
    for(const key of keys) $(key+'Switch').onclick=()=>toggle(key);
    trigger.onclick=()=>{
      $('manageSchedules').hidden=locked||parents.length>0||!!snapshot||!!repair||CycleEditor.active();
      if(!writing) note.textContent='';
      paint(last,true);
      panel.showModal();
      refresh();
    };
    $('servicesDone').onclick=()=>panel.close();
    $('refreshServices').onclick=()=>refresh(true);
    $('manageSchedules').onclick=()=>{
      panel.close();
      showSchedules();
    };
    panel.onkeydown=e=>e.stopPropagation();
    panel.onclose=()=>{
      if(!$('modal').open) trigger.focus();
      later();
    };
    panel.onclick=e=>{
      if(e.target!==panel) return;
      const r=panel.getBoundingClientRect();
      if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom) panel.close();
    };
    document.addEventListener('visibilitychange',()=>document.hidden?clearTimeout(timer):refresh());
    refresh();
  }
  return {start,readings,detail};
})();
document.addEventListener('DOMContentLoaded',LocalServices.start);
