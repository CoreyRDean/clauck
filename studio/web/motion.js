'use strict';
// Animate changes between accepted run reads. Canvas redraws alone carry no evidence.
const StudioMotion=(()=>{
  const root=document.documentElement;
  const allowed=matchMedia('(prefers-reduced-motion: no-preference)');
  const forced=matchMedia('(forced-colors: active)');
  const recent=new Map(), effects=[];
  let timer,disposed=false;

  function clear(){
    clearTimeout(timer);
    for(const el of effects) el.remove();
    effects.length=0;
  }

  // An unchanged response can reconnect a run without rebuilding its cards.
  function stale(value){
    root.toggleAttribute('data-run-stale',value);
    if(value) clear();
  }

  function decorate(parent,kind,el=document.createElement('span')){
    el.setAttribute('class','studioCue '+kind);
    el.setAttribute('aria-hidden','true');
    parent.append(el);
    effects.push(el);
    return el;
  }

  // Match the receiving port. A completed source alone can feed an inactive branch.
  function trace(run,previous,graph,qualified){
    const targets=new Map();
    for(const node of graph.nodes){
      const path=qualified(node.id);
      let inputs=[path];
      if(node.kind==='cycle'||node.kind==='repeat'){
        const prefix=path+(node.kind==='cycle'?'/':':1/');
        inputs=graph.packages[node.config.pin].nodes.filter(n=>n.kind==='input').map(n=>prefix+n.id);
      }
      const used=new Map();
      for(const key of inputs){
        const state=run.states[key],prior=previous.states[key];
        // A local step can start and finish between reads. Trace that attempt
        // once, and never repeat it when a previously running step finishes.
        const fast=state?.status==='completed'&&run.trace[key]?.verified===true;
        if(!prior||!state?.attempts||(!fast&&state.status!=='running')||
           (['running','completed'].includes(prior.status)&&prior.attempts===state.attempts)) continue;
        for(const port of run.trace[key]?.ports||[]){
          if(port.use==='used'&&port.version&&run.states[port.source]?.version===port.version&&
             run.trace[port.source]?.verified===true)
            used.set(port.port,port);
        }
      }
      if(used.size) targets.set(node.id,used);
    }
    if(!targets.size) return;
    let count=0;
    for(const group of document.querySelectorAll('#wires > g[data-edge]:not(.brokenWire)')){
      const edge=graph.edges[Number(group.dataset.edge)];
      const port=edge&&targets.get(edge.to)?.get(edge.port);
      if(!port||port.condition!==edge.when||
         port.source!==qualified(edge.from)+(edge.outlet?'/'+edge.outlet:'')) continue;
      const shaft=group.querySelector('path.link:not(.direction)');
      if(!shaft) continue;
      const stroke=shaft.cloneNode(false);
      stroke.setAttribute('pathLength','100');
      decorate(group,'motionTrace',stroke);
      if(++count===6) break;
    }
  }

  function frame(previous,run,graph,qualified,skip=false){
    if(disposed) return;
    if(!run?.id||run.id!==previous?.id) return clear();
    if(skip||run.status!==previous.status||run.needsBaseline||run.needsRecovery||
       run.providerHold||run.workerWarning||run.callHold) clear();
    const seq=run.events?.at(-1)?.seq,base=previous.events?.at(-1)?.seq;
    if(!Number.isSafeInteger(seq)||!Number.isSafeInteger(base)||seq<=base||seq<=(recent.get(run.id)||0)) return;
    recent.set(run.id,seq);
    if(recent.size>16) recent.delete(recent.keys().next().value);
    clear();
    if(skip||document.hidden||!allowed.matches||forced.matches||root.hasAttribute('data-reduce-motion')||
       document.querySelector('dialog[open]')||run.needsBaseline||run.needsRecovery||
       run.providerHold||run.workerWarning||run.callHold||!run.trace||
       run.recoveryReview?.separateHold||!['running','waiting','failed','rejected','completed'].includes(run.status)) return;

    const finish=run.status==='completed'&&previous.status!=='completed'&&
      Object.entries(run.states).every(([key,s])=>s.status==='skipped'||
        (s.status==='completed'&&run.trace[key]?.verified===true));
    if(run.status==='running'||finish) trace(run,previous,graph,qualified);
    // Keep a failure or decision visible even after a wide batch completes.
    const failures=[],decisions=[],normal=[];
    const completed=new Map();
    for(const el of document.querySelectorAll('#nodes > [data-node]')){
      const key=qualified(el.dataset.node),state=run.states[key],before=previous.states[key];
      if(!state||!before) continue;
      const done=state.status==='completed'&&run.trace[key]?.verified===true&&
        (run.status==='running'||finish);
      const waiting=state.status==='waiting'&&run.trace[key]?.kind==='human';
      if(before.status===state.status&&before.version===state.version) continue;
      if(finish&&done) completed.set(key,el);
      const running=run.status==='running'&&state.status==='running';
      const failed=state.status==='failed'||state.status==='rejected';
      if(failed&&failures.length<4) failures.push([el,'motionFailure']);
      if(waiting&&decisions.length<4) decisions.push([el,'motionDecision']);
      if((done||running)&&normal.length<4) normal.push([el,done?'motionDone':'motionStart']);
    }
    for(const [el,kind] of failures.concat(decisions,normal).slice(0,4)) decorate(el,'motionRim '+kind);
    if(completed.size){
      // Children can finish in a different order than their canvas positions.
      for(let i=run.events.length-1;i>=0;i--){
        const event=run.events[i],target=completed.get(event.node);
        if(event.event!=='completed') continue;
        if(!target||!event.version||!Number.isSafeInteger(event.seq)||event.seq<=base||
           event.version!==run.states[event.node].version) break;
        const fan=decorate(target,'motionFan');
        for(let n=0;n<5;n++) fan.append(document.createElement('i'));
        break;
      }
    }
    // A single deadline also releases detached layers after a canvas redraw.
    if(effects.length) timer=setTimeout(clear,790);
  }

  const observer=new MutationObserver(clear);
  observer.observe(root,{attributes:true,attributeFilter:['data-reduce-motion']});
  document.addEventListener('visibilitychange',clear);
  document.addEventListener('pointerdown',clear,true);
  allowed.addEventListener('change',clear);
  forced.addEventListener('change',clear);
  window.addEventListener('pagehide',hide);
  function hide(event){
    clear();
    if(!event.persisted) destroy();
  }
  function destroy(){
    disposed=true;
    clear();
    recent.clear();
    observer.disconnect();
    document.removeEventListener('visibilitychange',clear);
    document.removeEventListener('pointerdown',clear,true);
    allowed.removeEventListener('change',clear);
    forced.removeEventListener('change',clear);
    window.removeEventListener('pagehide',hide);
  }
  return {frame,clear,stale,destroy};
})();
