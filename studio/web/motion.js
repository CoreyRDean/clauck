'use strict';
// Animate changes between accepted run reads. Canvas redraws alone carry no evidence.
const StudioMotion=(()=>{
  const root=document.documentElement;
  const allowed=matchMedia('(prefers-reduced-motion: no-preference) and (forced-colors: none)');
  const recent=new Map(), effects=[];
  let timer,disposed=false;

  function clear(){
    clearTimeout(timer);
    for(const el of effects) el.remove();
    effects.length=0;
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
        if(state?.status!=='running'||!prior||!state.attempts||
           (prior.status==='running'&&prior.attempts===state.attempts)) continue;
        for(const port of run.trace[key]?.ports||[]){
          if(port.use==='used'&&port.version&&run.states[port.source]?.version===port.version)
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
    if(skip||document.hidden||!allowed.matches||root.hasAttribute('data-reduce-motion')||
       document.querySelector('dialog[open]')||run.needsBaseline||run.needsRecovery||
       run.providerHold||run.workerWarning||run.callHold||!run.trace||
       !['running','waiting','completed'].includes(run.status)) return;

    if(run.status==='running') trace(run,previous,graph,qualified);
    const finish=run.status==='completed'&&previous.status!=='completed';
    let rings=0;
    const completed=new Map();
    for(const el of document.querySelectorAll('#nodes > [data-node]')){
      const key=qualified(el.dataset.node),state=run.states[key],before=previous.states[key];
      if(!state||!before) continue;
      const done=state.status==='completed'&&run.trace[key]?.verified===true;
      const waiting=state.status==='waiting'&&run.trace[key]?.kind==='human';
      if(finish&&done) completed.set(key,el);
      if(before.status===state.status) continue;
      const running=run.status==='running'&&state.status==='running';
      if(rings<4&&(waiting||running||done&&run.status!=='waiting')){
        decorate(el,'motionRim '+(waiting?'motionDecision':done?'motionDone':'motionStart'));
        rings++;
      }
    }
    if(completed.size){
      // Children can finish in a different order than their canvas positions.
      for(let i=run.events.length-1;i>=0;i--){
        const event=run.events[i],target=completed.get(event.node);
        if(!target||event.event!=='completed'||!event.version||
           event.version!==run.states[event.node].version) continue;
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
    window.removeEventListener('pagehide',hide);
  }
  return {frame,clear,destroy};
})();
