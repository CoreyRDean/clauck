'use strict';
// Local guidance for output names and input references. The server validates the whole form.
const FormIssues=(()=>{
  const reserved=new Set(['constructor','prototype','toString','hasOwnProperty']);
  const valid=name=>typeof name==='string'&&/^[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(name)&&!reserved.has(name);
  const question=(field,index)=>'Question '+(index+1)+(field.label?' “'+field.label+'”':'');

  function suggest(items,id){
    const stem=valid(id)?id:'answer';
    const used=new Set(items.map(f=>f.id));
    for(let n=2;;n++){
      const suffix='_'+n;
      const candidate=stem.slice(0,48-suffix.length)+suffix;
      if(!used.has(candidate)) return candidate;
    }
  }

  function reference(path,ports){
    if(path==='') return null;
    if(typeof path!=='string'||!path.startsWith('/')) return 'Start the path with / or leave it empty.';
    if(path.length>1024||Array.from(path).length>512) return 'Use up to 512 characters in the path.';
    if(/~(?![01])/.test(path)) return 'Use ~0 for a tilde and ~1 for a slash in a key.';
    const parts=path.slice(1).split('/');
    if(parts.length>32) return 'Use up to 32 parts in the path.';
    // Only the wire name must be a slug. Nested keys can include spaces and empty strings.
    const wire=parts[0];
    if(!valid(wire)) return 'Start the path with a valid input name after /.';
    if(ports&&!ports.includes(wire)) return 'The input /'+wire+' is not connected.';
    return null;
  }

  function inspect(items,index,ports,priorOnly){
    const field=items[index];
    if(!field) return null;
    const name=question(field,index);
    const id=field.id;
    const other=items.findIndex((f,i)=>f.id===id&&(priorOnly?i<index:i!==index));
    if(!valid(id)||other!==-1){
      const suggestion=suggest(items,id);
      const reason=other!==-1
        ?name+' and '+question(items[other],other)+' share the output name “'+id+'”.'
        :reserved.has(id)?name+' uses a reserved output name.'
        :name+' needs an output name. Start with a letter and use up to 48 letters, digits, underscores or hyphens.';
      return {index,control:'fieldId',message:reason+' Try “'+suggestion+'”.',suggestion};
    }
    const wires=ports==null?null:[...new Set(ports.map(p=>typeof p==='string'?p:p.port).filter(valid))];
    const sources=[field,...(field.options||[])];
    for(const [i,item] of sources.entries()){
      const reason=reference(item.source,wires);
      if(!reason) continue;
      const target=i?name+', option '+i+(item.label?' “'+item.label+'”':''):name;
      const hint=!wires?'':wires.length?' Available inputs include '+wires.map(p=>'/'+p).join(', ')+'.'
        :' No inputs are connected. Connect a wire or clear the path.';
      return {index,control:i?'optionSource'+(i-1):'fieldSource',
        message:target+' has an invalid input path. '+reason+hint,suggestion:null};
    }
    return null;
  }

  function first(items,ports){
    // Resolve duplicate names before paths, so focus and the inline hint agree.
    let pathIssue=null;
    for(let i=0;i<items.length;i++){
      const issue=inspect(items,i,ports,true);
      if(issue?.control==='fieldId') return issue;
      if(issue&&!pathIssue) pathIssue=issue;
    }
    return pathIssue;
  }
  return {first,at:(items,index,ports)=>inspect(items,index,ports,false)};
})();
