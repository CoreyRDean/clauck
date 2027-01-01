'use strict';
// A delayed reply and a canvas edit have a common starting graph. If only
// presentation changed on one side, replay that side with graph-edit. Keep
// one complete set of wiring, settings and child pins, never splice two.
globalThis.ProposalEdits=(()=>{
  function equal(a,b){
    if(a===b)return true;
    if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;
    const keys=Object.keys(a);
    return keys.length===Object.keys(b).length&&keys.every(k=>
      Object.prototype.hasOwnProperty.call(b,k)&&equal(a[k],b[k]));
  }
  const fixed=n=>({id:n.id,kind:n.kind,out:n.out,config:n.config});
  const core=g=>({format:g.format,version:g.version,nodes:g.nodes.map(fixed),edges:g.edges,packages:g.packages});
  const index=g=>new Map(g.nodes.map(n=>[n.id,n]));
  const position=n=>({x:n.x,y:n.y});
  function preview(base,current,reply,preferReply=false){
    const canvasOnly=equal(core(base),core(current));
    const replyOnly=equal(core(base),core(reply));
    if(!canvasOnly&&!replyOnly)
      return {reason:'Both versions changed how the workflow runs. Compare the steps and connections before revising.'};
    // Prefer the current graph as the exact starting revision when possible.
    const source=replyOnly?current:reply;
    const target=JSON.parse(JSON.stringify(source));
    const incoming=index(replyOnly?reply:current),nodes=index(target);
    const changes=[],conflicts=[];
    function field(original,mine,theirs,description,write){
      if(equal(original,theirs)||equal(mine,theirs))return;
      if(!equal(original,mine)){
        conflicts.push({description,canvas:replyOnly?mine:theirs,reply:replyOnly?theirs:mine});
        if(replyOnly!==preferReply)return;
      }
      write(theirs);
    }
    field(base.name,source.name,replyOnly?reply.name:current.name,'workflow name',name=>{
      changes.push({op:'rename',name});
      target.name=name;
    });
    for(const original of base.nodes){
      const id=original.id,from=incoming.get(id),to=nodes.get(id);
      if(!to||!equal(fixed(to),fixed(original))){
        // A changed ID, type or config might name a different recipient.
        if(!equal(position(from),position(original))||from.label!==original.label)
          return {reason:'The step “'+id+'” changed or disappeared. Review its purpose before using the earlier edit.'};
        continue;
      }
      field(original.label,to.label,from.label,id+' label',label=>{
        changes.push({op:'update',id,fields:{label}});
        to.label=label;
      });
      field(position(original),position(to),position(from),id+' position',value=>{
        changes.push({op:'move',id,...value});
        Object.assign(to,value);
      });
    }
    return {source,target,changes,conflicts,unchanged:equal(current,target),usesReply:!replyOnly};
  }

  // Include control flow around a decision. Keeping the same gate and its
  // immediate links alone does not rule out a new path around it.
  const controls=new Set(['human','review','check','dynamic','halt']);
  function guards(g){
    const result=new Map();
    for(const n of g.nodes){
      const child=['cycle','repeat'].includes(n.kind)&&g.packages[n.config.pin];
      if(controls.has(n.kind)||child&&guards(child).size)
        result.set(n.id,{...fixed(n),label:n.label});
    }
    return result;
  }
  function decisions(before,after){
    const prior=guards(before);
    if(!prior.size)return [];
    const next=guards(after),risks=[];
    for(const [id,node] of prior){
      if(!next.has(id))risks.push(node.label+' ('+id+') · removed or replaced');
      else if(!equal(node,next.get(id)))risks.push(node.label+' ('+id+') · decision changed');
    }
    // The order of serialized edges does not change a destination port.
    const connections=g=>[...g.edges].sort((a,b)=>{
      const left=a.to+' '+a.port,right=b.to+' '+b.port;
      return left<right?-1:left>right?1:0;
    });
    if(!equal(connections(before),connections(after)))risks.push('Connections changed. Check that every required route still reaches its decision.');
    return risks;
  }
  async function checked(plan,api,current){
    if(!current()||plan.reason||plan.unchanged)throw Error('Review the current graph again.');
    const {digest}=await api('validate',{graph:plan.source});
    if(!current()||!digest)throw Error('The graph changed during comparison.');
    if(!plan.changes.length)return plan.target;
    const result=await api('graph-edit',{graph:plan.source,expected:digest,changes:plan.changes});
    if(!current()||result.previous!==digest||!equal(result.graph,plan.target))
      throw Error('The proposed changes no longer match. Compare again.');
    return result.graph;
  }
  return {preview,checked,decisions,equal};
})();
