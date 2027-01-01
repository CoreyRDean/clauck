'use strict';
// Navigation hints from one accepted, local Inbox frame. Keys include exact
// decision identities. Keep them in the window, never in markup or preferences.
window.StudioDashboardItems=(()=>{
  const text=x=>typeof x==='string'&&x.trim().length>0;
  const id=x=>typeof x==='string'&&/^[0-9a-f]{32}$/.test(x);
  const digest=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x);
  const seq=x=>Number.isSafeInteger(x)&&x>0;
  const time=x=>Number.isFinite(x)&&x>=0;
  const modes=new Map([
    ['approval','Decision pending'],['manual','Form pending'],['adaptive','Questions pending'],
    ['guided','Layout review pending'],['api','API review pending'],['program','Script review pending'],
    ['dynamic','Plan review pending']
  ]);
  const reasons=new Map([
    ['failed','Step failed'],['revision','Revision needed'],['proposal','Plan needs correction'],
    ['evidence','Source needed'],['limited','Attempt limit reached'],['uncertain','Outcome uncertain']
  ]);
  const rank={waiting:0,attention:1,completed:2};

  function suggestion({run:r,waits,issues,receipts}){
    if(!r||r.stale||r.available===false||!digest(r.digest)||!text(r.name)||!text(r.version)||!/^\d+\.\d+\.\d+$/.test(r.version)||
        !seq(r.seq)||!time(r.when)||!seq(r.total)||!Number.isSafeInteger(r.done)||r.done<0||r.done>r.total||
        r.active!==0||r.recovery!==false||r.baseline!==false||r.halt)return;
    const binding=[r.id,r.digest,r.seq,r.status,r.when,r.name,r.version,r.total,r.done];
    function row(kind,message,fields={}){
      return {kind,key:JSON.stringify(binding),id:r.id,pin:r.digest,digest:r.digest,seq:r.seq,status:r.status,
        when:r.when,title:r.name,detail:message+' · v'+r.version+' · Run '+r.id.slice(0,8),
        actionLabel:kind==='completed'?'View run':'View step',...fields};
    }
    if(r.status==='completed'){
      const receipt=receipts[0];
      if(receipts.length!==1||!digest(receipt.ticket)||receipt.unread!==true||waits.length||
          issues.length||r.done!==r.total)return;
      binding.push(receipt.ticket);
      return row('completed','Run completed');
    }
    if(receipts.length||!['waiting','failed','limited','paused','uncertain'].includes(r.status)||
        !waits.length&&!issues.length||waits.length+issues.length>r.total-r.done)return;

    // One card per run. A sibling change invalidates the old destination too.
    const seen=new Set();
    const claim=x=>{
      if(!text(x.node)||!text(x.label)||seen.has(x.node))return false;
      seen.add(x.node);
      return true;
    };
    if(!waits.every(w=>seq(w.seq)&&w.seq<=r.seq))return;
    waits.sort((a,b)=>a.seq-b.seq);
    let last=0;
    for(const w of waits){
      if(!claim(w)||!modes.has(w.mode)||!id(w.token)||w.seq===last||
          w.name!==r.name||!time(w.arrival)||!(w.expiresAt===null||time(w.expiresAt)))return;
      last=w.seq;
      binding.push(['wait',w.node,w.label,w.mode,w.seq,w.token,w.expiresAt,w.arrival]);
    }
    for(const f of issues){
      if(!claim(f)||!reasons.has(f.reason)||f.seq!==r.seq)return;
      const expected=['limited','evidence'].includes(f.reason)?'ready':f.reason==='uncertain'?'uncertain':'failed';
      if(f.status!==expected)return;
      binding.push(['issue',f.node,f.label,f.status,f.reason]);
    }
    const f=issues.find(x=>x.status===r.status||x.reason===r.status||
      r.status==='waiting'&&x.reason==='evidence')||(r.status==='paused'?issues[0]:null);
    if(f)return row('attention',reasons.get(f.reason)+' · '+f.label,
      {node:f.node,reason:f.reason,stepStatus:f.status});
    if(issues.length||!['waiting','paused'].includes(r.status))return;
    const w=waits[0];
    return row('waiting',modes.get(w.mode)+' · '+w.label,{node:w.node,mode:w.mode,stepStatus:'waiting'});
  }

  function rows(snapshot){
    if(!snapshot||snapshot.stale||snapshot.available===false||snapshot.mode==='rehearsal'||
        !['runs','items','failures','finished','queue','warnings'].every(k=>Array.isArray(snapshot[k]))||
        snapshot.warnings.length)return [];
    const groups=new Map();
    for(const r of snapshot.runs){
      if(!id(r?.id))return [];
      groups.set(r.id,groups.has(r.id)?null:{run:r,waits:[],issues:[],receipts:[]});
    }
    for(const q of snapshot.queue){
      if(!id(q?.id))return [];
      groups.delete(q.id);
    }
    if(snapshot.waitingCalls!==undefined){
      if(!Array.isArray(snapshot.waitingCalls))return [];
      for(const c of snapshot.waitingCalls){
        if(c?.kind==='builder')continue;
        if(!id(c?.id))return [];
        groups.delete(c.id);
      }
    }
    for(const [key,list] of [['items','waits'],['failures','issues'],['finished','receipts']]){
      for(const entry of snapshot[key]){
        if(!id(entry?.id))return [];
        groups.get(entry.id)?.[list].push(entry);
      }
    }
    const result=[],prefixes=new Map();
    for(const group of groups.values()){
      const item=group&&suggestion(group);
      if(!item)continue;
      const prefix=item.id.slice(0,8);
      prefixes.set(prefix,(prefixes.get(prefix)||0)+1);
      result.push(item);
    }
    for(const item of result){
      if(prefixes.get(item.id.slice(0,8))>1)item.detail+=item.id.slice(8);
    }
    return result.sort((a,b)=>rank[a.kind]-rank[b.kind]||b.when-a.when||a.id.localeCompare(b.id));
  }
  function current(snapshot,key){
    return rows(snapshot).find(item=>item.key===key)||null;
  }
  return {rows,current};
})();
