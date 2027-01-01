'use strict';

// A revision is an operator decision. It does not add an input to the agent.
const Returns = (() => {
  const reasons = new Map([
    ['check','On failure'], ['script','On failure'],
    ['human','Before approval'], ['review','After a failed review']
  ]);

  function rows(graph){
    const nodes=new Map(graph.nodes.map(n=>[n.id,n]));
    const parents=new Map(graph.nodes.map(n=>[n.id,[]]));
    for(const e of graph.edges) if(nodes.has(e.from)) parents.get(e.to)?.push(e.from);

    function upstream(source,id){
      const seen=new Set([source.id]);
      for(const next of seen){
        for(const parent of parents.get(next)){
          if(parent===id) return true;
          seen.add(parent);
        }
      }
      return false;
    }

    const result=[];
    for(const source of graph.nodes){
      const id=source.config?.target,reason=reasons.get(source.kind);
      if(!id||!reason) continue;
      const candidate=nodes.get(id);
      const target=candidate?.kind==='agent'&&upstream(source,id)?candidate:null;
      result.push({source,target,reason});
    }
    return result;
  }

  function activate(event){
    const control=event.target.closest('[data-return]');
    if(!control) return false;
    const id=control.dataset.return;
    if(node(id)){
      select(id);
      focusSelection();
    }
    return true;
  }

  // Keep focus on a return while browsing. Enter or Space selects its source.
  function browse(event,sign){
    const list=$('outline');
    if(!list.querySelector('[data-return]')) return false;
    const controls=[...list.querySelectorAll('button[data-node],button[data-edge],button[data-return]')];
    const start=controls.indexOf(event.target.closest('button')||list.querySelector('.active'));
    const next=controls[start<0?0:(start+sign+controls.length)%controls.length];
    if(next?.dataset.return) next.focus();
    else if(event.target.closest('[data-return]')&&next){
      select(next.dataset.node??Number(next.dataset.edge));
      focusSelection();
    }else return false;
    return true;
  }

  // Return routes use the card border, separate from the data ports.
  function paths(rows, selected) {
    const counts = new Map();
    function route(a,b,lane) {
      // Try both sides of the row, then both sides of the column.
      const vertical = Math.abs(a.y-b.y)>Math.abs(a.x-b.x);
      // A second pass fits narrow 24-unit gutters between arranged cards.
      for (const gap of [20+12*(lane%4),14]) for (const elbow of [false,true]) for (const side of [vertical,!vertical]) {
        const u = side?'y':'x', v = side?'x':'y';
        const size = side?208:118;
        const point = (p,q) => side?[q,p]:[p,q];
        const start = a[u]+(side?84:104);
        const end = b[u]+(side?84:104)+(side?9:14)*(lane%3);
        if (!elbow && Math.abs(start-end)<18) continue;
        for (const sign of [1,-1]) {
          const offset = sign>0?size:0;
          const from = a[v]+offset, to = b[v]+offset;
          const h = (sign>0?Math.max(from,to):Math.min(from,to))+sign*gap;
          const tip = to+sign*3;
          let p = [point(start,from),point(start,h),point(end,h),point(end,tip)];
          let arrow = [point(end-5,tip+sign*8),p[3],point(end+5,tip+sign*8)];
          // On a dense grid, use one row gap and one column gap.
          if (elbow) {
            const direction = start>end?1:-1;
            const border = b[u]+(direction>0?(side?118:208):0);
            const bend = border+direction*gap;
            const level = b[v]+(side?104:84);
            const tipU = border+direction*3;
            if (Math.abs(level-from-sign*gap)<18 || Math.abs(bend-start)<18) continue;
            p = [point(start,from),point(start,from+sign*gap),point(bend,from+sign*gap),
                 point(bend,level),point(tipU,level)];
            arrow = [point(tipU+direction*8,level-5),p[4],point(tipU+direction*8,level+5)];
          }
          const candidate = {d:'M'+p.join(' L'),arrow:'M'+arrow.join(' L')};
          const blocked = p.slice(1).some(([x,y],i)=>{
            const [x0,y0] = p[i];
            return graph.nodes.some(n=>!(i===0 && n===a) && !(i===p.length-2 && n===b) &&
              Math.min(x,x0)<n.x+214 && Math.max(x,x0)>n.x-6 &&
              Math.min(y,y0)<n.y+124 && Math.max(y,y0)>n.y-6);
          });
          if (!blocked) return candidate;
        }
      }
      // If every exit is blocked, the badges and outline still identify both ends.
      return null;
    }
    return rows.map(({source,target,reason})=>{
      if (!source || !target || ![source.x,source.y,target.x,target.y].every(Number.isFinite)) return '';
      const lane = counts.get(target.id)||0;
      counts.set(target.id,lane+1);
      const path = route(source,target,lane);
      if (!path) return '';
      const related = source.id===selected || target.id===selected;
      const title = source.id+' → '+target.id+' · '+reason+' · Request a revision manually';
      return `<g data-return="${esc(source.id)}" class="revisionRoute${related?' related':''}">
        <title>${esc(title)}</title>
        <path class="revisionTrail" d="${path.d}"/>
        <path class="revisionTip" d="${path.arrow}"/>
        <path class="hit" d="${path.d}"/></g>`;
    }).join('');
  }

  function returnBadge(rows,n){
    const name=step=>step.label||step.id;
    const route=rows.find(r=>r.source.id===n.id);
    if(route){
      if(!route.target) return {text:'Fix return',label:'Choose an upstream agent for the manual return.',broken:true};
      return {text:'↩ Manual',label:route.reason+' · Manual return to '+name(route.target)};
    }
    if(n.kind!=='agent') return null;
    const incoming=rows.filter(r=>r.target?.id===n.id);
    if(!incoming.length) return null;
    const sources=incoming.map(r=>name(r.source));
    return {text:'↩ '+sources.length+(sources.length===1?' route':' routes'),
      label:'Manual return from '+sources.join(', ')};
  }

  function badgeLabel(rows,n){
    const badge=returnBadge(rows,n);
    return badge?' · '+badge.label:'';
  }

  function badgeMarkup(rows,n){
    const badge=returnBadge(rows,n);
    return badge?`<span class="returnBadge${badge.broken?' returnInvalid':''}" aria-hidden="true" title="${esc(badge.label)}">${esc(badge.text)}</span>`:'';
  }

  function outlineMarkup(rows,selected){
    if(!rows.length) return '';
    const name=n=>n.label&&n.label!==n.id
      ? `<bdi>${esc(n.label)}</bdi> <small>(${esc(n.id)})</small>`
      : `<bdi>${esc(n.id)}</bdi>`;
    return '<hr><h2>Manual revisions</h2>'+
      '<p>You decide whether to ask for a revision. The agent must have contributed to the result. Select a row to inspect the step.</p>'+
      rows.map(({source,target,reason})=>{
        const issue=target?'':'Choose an upstream agent.';
        const kind=source.kind[0].toUpperCase()+source.kind.slice(1);
        const destination=target?name(target):esc(source.config?.target||'Missing agent');
        return `<button type="button" class="item returnRow" data-return="${esc(source.id)}" aria-pressed="${source.id===selected}">
          <span>${kind} · ${name(source)} · ${esc(reason)}</span>
          <span>${issue?'Target':'Return to agent'} · ${destination}</span>
          ${issue?`<strong>Needs attention · ${esc(issue)}</strong>`:''}
        </button>`;
      }).join('');
  }

  function inspectorMarkup(rows,n){
    const incoming=n.kind==='agent';
    const related=rows.filter(({source,target})=>(incoming?target:source)?.id===n.id);
    if(!related.length) return '';
    const links=related.map(({source,target,reason})=>{
      if(!target){
        const id=source.config?.target;
        const repair=source.kind==='review'?'Connect the agent to this review.':'Choose an upstream agent.';
        return `<li><p class="bad">${esc(reason)} · Invalid revision target${id?' “'+esc(id)+'”':''}. ${repair}</p></li>`;
      }
      const other=incoming?source:target;
      return `<li><button type="button" class="item" data-return="${esc(other.id)}">
        <small>${esc(reason)}</small>
        <span>Inspect <bdi>${esc(other.label||other.id)}</bdi>${other.label&&other.label!==other.id?' · <bdi>'+esc(other.id)+'</bdi>':''}</span>
      </button></li>`;
    }).join('');
    const limit=related.some(row=>row.target)?
      '<p>You can request a revision if the agent contributed to this result. Each agent has 2 standard revisions per run. At a human decision or after a failed review you can allow one more for the current draft. Revisions and checks count toward the attempt limit and can use more of your allowance.</p>':'';
    return `<hr><section class="revisionPaths">
      <h3 class="caps">${incoming?'Revision requests from':'Revision request to'}</h3>
      <ul>${links}</ul>${limit}
    </section>`;
  }

  return {rows, paths, badgeMarkup, badgeLabel, inspectorMarkup, outlineMarkup, activate, browse};
})();
