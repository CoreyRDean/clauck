'use strict';
// Suggest references from the graph definition only. The gate validates real inputs.
const PrefillInventory = (() => {
  const types = new Set(['text','number','boolean','array','object']);
  const formTypes = new Map([['paragraph','text'],['choice','text'],['toggle','boolean'],['multiple','array'],
    ['text','text'],['array','array'],['number','number'],['object','object']]);
  const schemaTypes = new Map([['string','text'],['integer','number'],['number','number'],
    ['boolean','boolean'],['object','object'],['array','array'],['null','null']]);
  const array = value => Array.isArray(value) ? value : [];
  const slug = value => typeof value==='string' && /^[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(value) &&
    !['constructor','prototype','toString','hasOwnProperty'].includes(value);
  const named = (label,key) => typeof label==='string' && label.trim() ? label : key;

  // Ambiguous names in an unfinished edit cannot identify a source.
  function unique(items,key){
    const index = new Map();
    for(const item of array(items)){
      const name = key(item);
      if(slug(name)) index.set(name,index.has(name) ? null : item);
    }
    return [...index.values()].filter(Boolean);
  }

  function list(graph,ports){
    const nodes = new Map(unique(graph?.nodes,n=>n?.id).map(n=>[n.id,n]));
    const edges = array(graph?.edges);
    const rows = [];
    // A large contract can feed many wires. Always retain every direct port.
    let fieldsLeft = 2048;
    for(const edge of unique(ports,e=>e?.port)){
      const source = nodes.get(edge.from);
      if(!source || !types.has(edge.type) || (source.out && !edge.outlet && source.out!==edge.type)) continue;
      const path = '/'+edge.port, origin = named(source.label,source.id);
      rows.push({path,label:edge.port,type:edge.type,origin,kind:'port'});
      if(!fieldsLeft || edge.type!=='object' || edge.outlet) continue;
      function add(parent,key,type,label){
        if(!fieldsLeft || typeof key!=='string' || /[\u0000-\u001f\ud800-\udfff]/u.test(key)) return;
        const child = parent+'/'+key.replaceAll('~','~0').replaceAll('/','~1');
        if([...child].length>512) return;
        fieldsLeft--;
        rows.push({path:child,label:named(label,key||child),type,origin,kind:'field'});
        return child;
      }
      const visited = new WeakSet();
      function fields(schema,parent,depth=0){
        if(depth>=16 || schema?.type!=='object' || !schema.properties || !Array.isArray(schema.required)) return;
        if(visited.has(schema)) return;
        const names = new Set(schema.required);
        if(names.size!==schema.required.length) return;
        visited.add(schema);
        for(const key of names){
          if(!fieldsLeft) break;
          if(typeof key!=='string' || (!depth && !slug(key)) || !Object.hasOwn(schema.properties,key)) continue;
          const part = schema.properties[key];
          const type = schemaTypes.get(part?.type);
          if(!type) continue;
          const child = add(parent,key,type,part.title);
          if(child && type==='object') fields(part,child,depth+1);
        }
        visited.delete(schema);
      }
      let node = source;
      if(node.kind==='review'){
        const target = nodes.get(node.config?.target);
        if(target?.kind!=='agent' || !edges.some(e=>e?.from===target.id && e.to===node.id)) continue;
        node = target;
      }
      const c = node.config;
      if(!c) continue;
      if(node.kind==='human' && ['manual','guided'].includes(c.form?.mode)){
        for(const f of unique(c.form.fields,f=>f?.id)){
          const type = formTypes.get(f.kind);
          if(types.has(type)) add(path,f.id,type,f.label);
        }
      }else if(node.kind==='agent'){
        if(!Object.hasOwn(c,'contract')){
          for(const key of unique(c.fields,key=>key)) add(path,key,'text');
        }else{
          const schema = c.contract?.schema;
          if(c.contract?.version===1 && Array.isArray(c.fields) && Array.isArray(schema?.required) &&
             c.fields.length===schema.required.length && c.fields.every((key,i)=>key===schema.required[i]))
            fields(schema,path);
        }
      }else if(node.kind==='check' && c.op==='schema' && typeof c.arg==='string'){
        let contract;
        try { contract = JSON.parse(c.arg); } catch { continue; }
        if(contract?.version===1) fields(contract.schema,path);
      }else if(node.kind==='script' && c.op==='collect'){
        for(const input of unique(edges.filter(e=>e?.to===node.id),e=>e?.port)){
          if(nodes.has(input.from) && types.has(input.type)) add(path,input.port,input.type);
        }
      }
    }
    return rows;
  }
  return {list};
})();
