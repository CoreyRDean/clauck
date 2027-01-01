'use strict';
// A successful Studio read proves contact, not model progress. Only a journal
// entry for this exact attempt supplies a start time.
globalThis.RunPulse=(()=>{
  const root=document.documentElement;
  const starts=new Map();
  let current,selected,strip,title,clock,detail,locate,timer,watchdog,contact,stale=false;

  function eligible(r){
    if(!r?.trace||r.status!=='running'||r.needsBaseline||r.needsRecovery||r.workerWarning||
       r.callHold||r.recoveryReview?.separateHold) return false;
    // A reservation can hold future dispatch while this worker owns a turn.
    return !r.providerHold || (r.workerActive===true&&['busy','prior_attempt'].includes(r.providerHold)&&
      !Object.values(r.states).some(s=>s.status==='uncertain'));
  }

  function age(ms,now){
    if(!Number.isFinite(ms)||ms<=0||ms>now) return '';
    const seconds=Math.floor((now-ms)/1000);
    return seconds<60?seconds+'s':Math.floor(seconds/60)+'m '+String(seconds%60).padStart(2,'0')+'s';
  }
  function elapsed(key,now=Date.now()){
    return stale?'':age(starts.get(key),now);
  }
  function set(el,text){
    if(el.textContent!==text) el.textContent=text;
  }
  function mount(){
    strip=document.createElement('section');
    strip.id='runPulse';
    strip.setAttribute('aria-label','Run activity');
    strip.innerHTML='<div><span class="pulseDial" aria-hidden="true"></span>'+
      '<strong class="cut" role="status"></strong><span class="pulseElapsed" role="timer"></span>'+
      '<button id="locateActive" class="quiet" type="button"></button></div>'+
      '<div class="pulseDetail" aria-live="off"></div>';
    title=strip.querySelector('strong');
    clock=strip.querySelector('.pulseElapsed');
    detail=strip.querySelector('.pulseDetail');
    locate=strip.querySelector('#locateActive');
    locate.onclick=()=>{
      if(!current||stale||!snapshot||run?.id!==current.id) return;
      const key=target(),state=run.states[key];
      if(state?.status==='running'&&state.attempts===current.states[key]?.attempts) seekRun(key);
    };
    document.getElementById('panel').before(strip);
  }
  // A refresh may change which branches are active. Only the user moves
  // the selection. A single active step can still be off screen.
  function target(){
    const keys=Array.from(starts.keys());
    return keys[(keys.indexOf(selected)+1)%keys.length];
  }
  function paint(){
    if(!current) return;
    const now=Date.now();
    const key=starts.has(selected)?selected:starts.keys().next().value;
    const name=current.trace[key]?.label||key;
    const prefix=starts.size>1?starts.size+' running':'Running';
    const text=stale?'Status delayed · Last known running':prefix+' · '+name;
    locate.hidden=stale;
    if(!stale){
      const next=target(),action=key===next?'Show':'Next';
      set(locate,action);
      const hint=action+' running step · '+(current.trace[next]?.label||next);
      if(locate.title!==hint){
        locate.title=hint;
        locate.setAttribute('aria-label',hint);
      }
    }
    set(title,text);
    if(title.title!==text) title.title=text;
    set(clock,elapsed(key,now));
    const last=age(current.events.at(-1)?.time*1000,now);
    const read=age(contact,now);
    set(detail,'Studio read '+(read?read+' ago':'time unknown')+' · Event '+(last?last+' ago':'time unknown'));
    for(const el of document.querySelectorAll('#nodes [data-step-clock]')){
      set(el,elapsed(el.dataset.stepClock,now));
      const label=el.previousElementSibling;
      set(label,stale?'Last seen running':'Running');
      const card=el.closest('.node');
      if(stale) card.setAttribute('aria-describedby','runPulse');
      else if(card.getAttribute('aria-describedby')==='runPulse') card.removeAttribute('aria-describedby');
    }
  }

  // Some WebKit surfaces keep painting text but suspend the CSS timeline.
  // Sample one clock. Use elapsed wall time only while that timeline is frozen.
  let motionTimer,lastFrame,motionClock=false;
  function stopMotion(){
    clearTimeout(motionTimer);
    motionTimer=lastFrame=undefined;
    motionClock=false;
    root.toggleAttribute('data-pulse-clock',false);
  }
  function monitor(){
    if(!current||stale||typeof getComputedStyle!=='function') return;
    if(root.hasAttribute('data-reduce-motion')||matchMedia('(prefers-reduced-motion: reduce)').matches||
       matchMedia('(forced-colors: active)').matches){
      stopMotion();
    }else if(!motionClock){
      const frame=getComputedStyle(strip.querySelector('.pulseDial')).transform;
      if(lastFrame===frame){
        motionClock=true;
        root.toggleAttribute('data-pulse-clock',true);
      }
      lastFrame=frame;
    }
    if(motionClock){
      const now=Date.now();
      for(const el of document.querySelectorAll('.pulseDial'))
        el.style.setProperty('--tick-turn',(now%950)/950+'turn');
      for(const el of document.querySelectorAll('#nodes .node.running > .cardRacer'))
        el.style.setProperty('--tick-lap',String((now%2200)/2200*617.115));
    }
    motionTimer=setTimeout(monitor,motionClock?40:275);
  }
  function select(r,key){
    if(!current||r.id!==current.id) return;
    selected=key;
    paint();
  }
  function lost(){
    if(!current||stale) return;
    stale=true;
    stopMotion();
    root.toggleAttribute('data-run-stale',true);
    if(typeof StudioMotion!=='undefined') StudioMotion.clear();
    paint();
  }
  function stop(){
    stopMotion();
    clearInterval(timer);clearTimeout(watchdog);
    starts.clear();
    strip?.remove();
    current=strip=title=clock=detail=locate=timer=selected=undefined;
    stale=false;
    root.toggleAttribute('data-pulse-active',false);
    root.toggleAttribute('data-run-stale',false);
  }
  function seen(r){
    if(!eligible(r)) return stop();
    if(current!==r){
      if(current?.id!==r.id) selected=undefined;
      starts.clear();
      for(const [key,state] of Object.entries(r.states)){
        if(state.status==='running') starts.set(key,null);
      }
      if(!starts.size) return stop();
      let left=starts.size;
      for(let i=r.events.length-1;i>=0&&left;i--){
        const e=r.events[i];
        if(e.event!=='started'||starts.get(e.node)!==null||
           !Number.isSafeInteger(e.attempt)||e.attempt<1||r.states[e.node].attempts!==e.attempt) continue;
        starts.set(e.node,Number.isFinite(e.time)?e.time*1000:NaN);
        left--;
      }
      current=r;
    }
    contact=Date.now();
    stale=false;
    root.toggleAttribute('data-run-stale',false);
    root.toggleAttribute('data-pulse-active',true);
    if(!strip) mount();
    paint();
    if(motionTimer===undefined) monitor();
    timer??=setInterval(paint,1000);
    clearTimeout(watchdog);
    watchdog=setTimeout(lost,5000);
  }
  window.addEventListener('pagehide',stop);
  return {seen,select,lost,stop,elapsed,eligible,get stale(){return stale;}};
})();
