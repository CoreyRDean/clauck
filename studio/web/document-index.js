'use strict';
// A reading index for untrusted content. A declared reference is never proof
// that a requirement was approved, a test ran or an observation is current.
const DocumentIndex=(()=>{
  const record=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
  const label=key=>key.replace(/([a-z])([A-Z])/g,'$1 $2').replace(/[_-]/g,' ').trim();
  const normalized=key=>key.replace(/[-_ ]/g,'').toLowerCase();
  const idPattern=/^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/;
  const types=Object.freeze({
    requirements:'rule',rules:'rule',criteria:'rule',acceptancecriteria:'rule',
    tests:'test',testcases:'test',acceptancetests:'test',testplan:'test',checks:'test'
  });
  const group=key=>Object.hasOwn(types,normalized(key))?types[normalized(key)]:undefined;
  const idFields={rule:['id','requirementid','ruleid','criterionid'],test:['id','testid','caseid']};
  const references={
    rule:['testid','testids','tests','acceptancetestids','verifiedby'],
    test:['requirementid','requirementids','requirement','requirements','ruleid','ruleids','criterionid','covers']
  };
  const string=(o,fields)=>{
    if(!record(o))return '';
    for(const key of fields){
      const k=Object.keys(o).find(n=>normalized(n)===key&&typeof o[n]==='string'&&o[n].trim());
      if(k!==undefined)return o[k].trim();
    }
    return '';
  };
  function textDocument(value){
    return value.length>=360||/(?:^|[\r\n]) {0,3}(?:#{1,6}\s|~{3}|`{3}|\|.*\|)/.test(value);
  }
  // Record which containers have readable descendants in one pass. Preserve
  // all other fields as ordinary data, including unknown and empty containers.
  function readable(value,containers){
    if(typeof value==='string')return textDocument(value);
    if(!value||typeof value!=='object')return false;
    let found=false;
    for(const key of Object.keys(value)){
      const child=value[key];
      const grouped=group(key)&&Array.isArray(child)&&child.length;
      if(grouped||readable(child,containers)){
        if(!containers)return true;
        found=true;
      }
    }
    if(found)containers.add(value);
    return found;
  }
  function suitable(value){return readable(value);}
  // Scan once. Never split inside a fenced example. Retain all line endings,
  // including the terminator before the next heading and the last blank line.
  function sections(s){
    const cuts=[],lines=s.match(/[^\r\n]*(?:\r\n|\n|\r|$)/g)||[];
    let offset=0,fence=null;
    for(const [i,row] of lines.entries()){
      const line=row.replace(/[\r\n]+$/,'');
      const marker=/^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
      if(marker){
        const m=marker[1];
        if(!fence)fence=m;
        else if(m.startsWith(fence)&&!marker[2].trim())fence=null;
      }
      const heading=!fence&&/^ {0,3}(#{1,6})[ \t]+(.+)$/.exec(line);
      if(heading)cuts.push({start:offset,line:i+1,heading:heading[2].trim(),depth:heading[1].length});
      else if(!fence&&cuts.length){
        const ref=/^ {0,3}(Requirements?|Rules?|Tests?|Test IDs?|Requirement IDs?)\s*:\s*(.+)$/i.exec(line);
        if(ref){
          const top=cuts[cuts.length-1];
          (top.refRows??=[]).push([ref[1],ref[2]]);
        }
      }
      offset+=row.length;
    }
    if(!cuts.length||cuts[0].start!==0)cuts.unshift({start:0,line:1,heading:'',depth:0});
    return cuts.map((row,i)=>({...row,raw:s.slice(row.start,cuts[i+1]?.start)}));
  }
  function typed(row){
    // Only an explicit identifier in the heading identifies a declaration.
    const h=row.heading;
    const m=/^(?:(Requirement|Rule|Test|Case)\s+)?((?:REQ|RULE|R|TEST|TC|T)[-_]?[0-9]+(?:[.-][0-9]+)*)(?=$|[\s:.)—–])/i.exec(h);
    if(!m||!idPattern.test(m[2]))return {};
    const kind=/^T/i.test(m[2])?'test':'rule';
    if(m[1]&&(/^T|^Case/i.test(m[1])!==(kind==='test')))return {};
    const refs=[];
    for(const [k,value] of row.refRows||[]){
      if(/^test/i.test(k)!==(kind==='rule'))continue;
      refs.push(...value.split(/[,; \t]+/).filter(Boolean));
    }
    return {id:m[2],kind,refs,reported:kind==='test'&&
      /(?:^|[\r\n]) {0,3}(?:result|observed|observation|status|actual|outcome)\s*:/i.test(row.raw)};
  }
  function fields(value,kind){
    const title=string(value,['title','name','label','criterion','question','summary','description','text']);
    if(!kind||!record(value))return {title};
    const keys=Object.keys(value);
    const ids=keys.filter(k=>idFields[kind].includes(normalized(k))).map(k=>value[k]);
    const id=ids.length===1&&typeof ids[0]==='string'&&idPattern.test(ids[0])?ids[0]:'';
    const refs=[];
    for(const k of keys){
      if(!references[kind].includes(normalized(k)))continue;
      const targets=Array.isArray(value[k])?value[k]:[value[k]];
      for(const target of targets)refs.push(typeof target==='string'?target:'');
    }
    return {title,id,refs,kind,invalidId:Boolean(ids.length&&!id),
      reported:keys.some(k=>['passed','pass','observed','observation','evidence','result','status','actual','outcome'].includes(normalized(k)))};
  }
  function collect(value){
    const entries=[];
    function add(o){
      const e={kind:'section',id:'',refs:[],links:[],unresolved:[],...o,index:entries.length};
      e.title=(e.title||'Untitled').slice(0,180);
      e.key=JSON.stringify([e.path||null,e.kind,e.id||e.anchor]);
      entries.push(e);
    }
    function document(text,location,name){
      for(const row of sections(text)){
        add({...typed(row),...location,document:true,title:row.heading||name,raw:row.raw,line:row.line,
          depth:row.depth,anchor:row.heading||null});
      }
    }
    function walk(container,path,trail){
      const array=Array.isArray(container);
      Object.entries(container).forEach(([key,v],i)=>{
        const keys=path.concat(array?i:key),steps=trail.concat((array?'item ':'field ')+(i+1));
        const field=keys.map(k=>typeof k==='number'?'Item '+(k+1):label(k)||'Unnamed field').join(' › ');
        const location={field,path:keys,locator:steps.join(', ')};
        const kind=group(key);
        if(typeof v==='string')document(v,location,field);
        else if(Array.isArray(v)&&v.length&&kind){
          v.forEach((row,j)=>{
            const data=fields(row,kind),text=typeof row==='string';
            add({...data,kind,...location,position:j,anchor:j,record:row,document:text,
              raw:text?row:JSON.stringify(row,null,2),invalidId:!data.id,
              title:[data.id,data.title||(!data.id&&(text?row:field+' '+(j+1)))].filter(Boolean).join(' · ')});
          });
        }else if(containers.has(v))walk(v,keys,steps);
        else add({...location,record:v,title:field,raw:JSON.stringify(v,null,2)});
      });
    }
    const containers=new WeakSet();
    if(typeof value==='string')document(value,{field:null},'Document');
    else if(value!==null&&typeof value==='object'&&Object.keys(value).length){
      readable(value,containers);
      walk(value,[],[]);
    }else if(value!==undefined)add({field:null,record:value,title:'Document',raw:JSON.stringify(value,null,2)});
    return entries;
  }
  function byKey(entries,key){
    const map=new Map();
    for(const e of entries){
      const k=key(e);
      // An ambiguous identifier can never resolve to the first matching item.
      map.set(k,map.has(k)?null:e);
    }
    return map;
  }
  // Only show an exact local difference. The rest of each passage remains
  // available below, including further edits, whitespace and line endings.
  function firstDifference(before,now){
    if(before===now)return null;
    function lines(s){return s.matchAll(/[^\r\n]*(?:\r\n|[\r\n]|$)/g);}
    const prior=lines(before),current=lines(now);
    for(let offset=0;;offset++){
      const a=prior.next().value?.[0]||'',b=current.next().value?.[0]||'';
      if(a!==b)return {offset,earlier:a,current:b};
      if(!a)return null;
    }
  }
  function create(value,previous){
    const entries=collect(value);
    const declarations=byKey(entries.filter(e=>e.id),e=>e.kind+'/'+e.id);
    const edges=entries.map(()=>new Set());
    for(const e of entries){
      e.ambiguous=Boolean(e.id&&!declarations.get(e.kind+'/'+e.id));
      for(const id of new Set(e.refs)){
        const match=declarations.get((e.kind==='rule'?'test/':'rule/')+id);
        if(!idPattern.test(id)||!match||e.ambiguous||e.invalidId){
          e.unresolved.push({id,reason:!idPattern.test(id)||e.invalidId?'invalid':
            e.ambiguous||match===null?'ambiguous':'missing'});
        }else{
          edges[e.index].add(match.index);
          edges[match.index].add(e.index);
        }
      }
    }
    for(const e of entries)e.links=[...edges[e.index]];
    const removed=[];
    if(previous!==undefined){
      const current=byKey(entries,e=>e.key),past=collect(previous),earlier=byKey(past,e=>e.key);
      const priorIds=byKey(past.filter(e=>e.id),e=>e.kind+'/'+e.id);
      for(const e of entries){
        const p=earlier.get(e.key);
        if(!current.get(e.key)||p===null||e.invalidId||e.ambiguous||
           (e.id&&priorIds.get(e.kind+'/'+e.id)===null))
          e.change='unclear';
        else if(!p)e.change='added';
        else{
          e.moved=p.index!==e.index;
          e.change=p.raw===e.raw?'same':'changed';
          if(e.change==='changed'){
            e.before=p.raw;
            e.beforeLine=p.line;
            e.first=firstDifference(p.raw,e.raw);
          }
        }
      }
      for(const p of past)if(!current.has(p.key))removed.push(p);
      for(const e of entries){
        e.relatedChanges=e.links.filter(index=>entries[index].change!=='same');
      }
    }
    return {entries,removed};
  }
  function citations(raw,rows,versions){
    const ids=new Set(Array.from(raw.matchAll(/\[(E-[0-9a-f]{12})\]/g),m=>m[1]));
    const pins=new Set(Object.values(versions||{}));
    const matches=[];
    for(const source of ids){
      const hits=[];
      rows?.forEach((row,index)=>{
        if(row.source===source&&typeof row.output==='string'&&row.output&&pins.has(row.output)&&
           row.cited?.length)hits.push(index);
      });
      matches.push({source,index:hits.length===1?hits[0]:null});
    }
    return matches;
  }
  return {suitable,create,sections,firstDifference,citations};
})();
