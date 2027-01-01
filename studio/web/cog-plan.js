'use strict';
// The model proposes job requirements. A local edit selects real resources. A run grants access.
globalThis.CogPlan=(()=>{
  const run=['working_files','search_web','choose_searches'];
  const normalize=name=>name.trim().toLowerCase();
  const key=r=>r.kind+' '+normalize(r.name);
  const config=p=>p.value.spec.step.config;
  const usesRun=a=>!a||a.runTools===true;
  const actual=(p,r)=>r.kind==='tool'?!!config(p).access?.tools.includes(r.id):
    !!config(p).access?.instructions.some(pin=>pin.id===r.id&&pin.digest===r.digest);
  function need(c,id,level){
    const needs={...c.needs};
    if(level==='remove')delete needs[id];
    else{
      if(id==='search_web')delete needs.choose_searches;
      if(id==='choose_searches')delete needs.search_web;
      needs[id]=level;
    }
    if(Object.keys(needs).length)c.needs=needs;else delete c.needs;
  }
  function proposal(value,previous,result){
    const p={value:copy(previous?.value||value),hints:copy(previous?.hints||value.ideas||[]),summary:result.summary||''};
    const {spec}=p.value,d=result.design;
    spec.step.label=d.label;spec.step.id=d.output;
    if(!ProposalEdits.equal(spec.inputs,d.inputs))spec.inputs=copy(d.inputs);
    Object.assign(config(p),{prompt:d.prompt,fields:copy(d.fields)});
    for(const item of result.suggestions||[]){
      const row={...item,parked:item.level==='remove'};
      p.hints=p.hints.filter(it=>key(it)!==key(row));
      if(row.kind==='capability'){
        need(config(p),row.name,row.level);
        if(!row.parked&&['search_web','choose_searches'].includes(row.name))
          for(const old of p.hints)if(old.kind==='capability'&&['search_web','choose_searches'].includes(old.name))old.parked=true;
      }
      if(row.kind==='provider'&&!row.parked)for(const old of p.hints)if(old.kind==='provider')old.parked=true;
      p.hints.push(row);
    }
    return p;
  }
  function switchRun(p){
    const c=config(p),a=c.access;
    if(a?.mcp)throw Error('Local MCP connections and run tools cannot be combined.');
    if(!a)c.access={instructions:[],tools:[]};
    else if(a.runTools)delete a.runTools;
    else if(a.instructions.length)a.runTools=true;
    else if(!a.tools.length)delete c.access;
    else throw Error('Keep selected file tools with a skill or use run defaults in Properties.');
  }
  function switchCard(p,row){
    const c=config(p),{cards}=p.value.layout;
    const placed=cards.find(r=>r.id===row.id);
    if((placed&&placed.digest!==row.digest)||c.access?.instructions.some(r=>r.id===row.id&&r.digest!==row.digest))
      throw Error('This canvas retains another version. Review a pin change in the manual designer.');
    if(!placed){
      const y=cards.reduce((pos,r)=>Math.max(pos,r.y+120),28);
      cards.push({id:row.id,kind:row.kind,digest:row.digest,x:24,y});
    }
    const a=c.access??(c.access={tools:[],instructions:[]});
    if(row.kind==='tool'){
      if(actual(p,row))a.tools=a.tools.filter(id=>id!==row.id);
      else a.tools.push(row.id);
    }else if(actual(p,row)){
      a.instructions=a.instructions.filter(item=>item.id!==row.id);
      if(!a.instructions.length)delete a.runTools;
    }else a.instructions.push({id:row.id,digest:row.digest});
  }
  // Offer an explicit, local preview. Only use uniquely matched installed versions.
  // No account selection, pin upgrades or implicit switch to broad run defaults.
  function connections(p,catalog){
    const preview=copy(p),c=config(preview),items=[];
    for(const item of preview.hints){
      if(item.parked||item.level!=='required'||item.kind!=='skill')continue;
      const choices=matches(item,catalog);
      if(choices.length!==1)continue;
      const r=choices[0];
      if(actual(preview,r)||!/^[a-f0-9]{64}$/.test(r.digest)||
        c.access?.instructions.some(pin=>pin.id===r.id)||
        preview.value.layout.cards.some(row=>row.id===r.id&&row.digest!==r.digest))continue;
      switchCard(preview,r);
      items.push(r.id+' · '+r.digest.slice(0,12));
    }
    if(c.access){
      const required=Object.keys(c.needs||{}).filter(id=>c.needs[id]==='required');
      for(const id of required){
        if(!Object.hasOwn(CogShelf.toolNames,id)||c.access.tools.includes(id))continue;
        switchCard(preview,{id,kind:'tool',digest:''});
        items.push(CogShelf.toolNames[id]);
      }
      if(!c.access.mcp&&c.access.instructions.length&&!usesRun(c.access)&&required.some(id=>run.includes(id))){
        switchRun(preview);
        items.push('Run tools');
      }
    }
    return {items,value:preview.value};
  }
  function newPins(before,after){
    const pins=v=>v.spec.step.config.access?.instructions||[];
    return pins(after).filter(r=>!pins(before).some(t=>t.id===r.id&&t.digest===r.digest));
  }
  function gaps(c){
    const a=c.access;
    return Object.entries(c.needs||{}).filter(([,level])=>level==='required').flatMap(([id])=>{
      const supported=run.includes(id)||Object.hasOwn(CogShelf.toolNames,id);
      const ready=run.includes(id)?usesRun(a):!a||a.tools.includes(id);
      if(supported&&ready)return [];
      const issue=AgentNeeds.issue(id,supported?'restricted':'unsupported');
      return [issue.name+'. '+issue.reason];
    });
  }
  function issues(p,catalog){
    const problems=gaps(config(p));
    for(const item of p.hints){
      if(item.parked||item.level!=='required'||item.kind==='capability')continue;
      if(item.kind==='skill'&&matched(p,item,catalog))continue;
      if(item.kind==='provider'&&normalize(item.name)==='codex')continue;
      problems.push(item.name+' needs setup. '+(item.kind==='skill'?'Choose an exact version.':
        item.kind==='connection'?'Choose the account and operations in Agent resources.':'Only the workspace provider can run.'));
    }
    return problems;
  }
  function matches(item,catalog){
    const name=normalize(item.name);
    return (catalog?.instructions||[]).filter(r=>r.kind==='skill'&&
      (normalize(r.id)===name||normalize(r.name)===name));
  }
  function matched(p,item,catalog){
    return matches(item,catalog).some(r=>actual(p,r));
  }
  return {proposal,connections,need,usesRun,switchRun,switchCard,actual,newPins,issues,gaps,matches,matched};
})();
