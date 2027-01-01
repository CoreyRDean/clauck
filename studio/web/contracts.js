'use strict';
// Edit the declared object in one undoable step. Send advanced JSON to the
// same parser used at run time before changing the graph, including duplicates.
const Contracts = (() => {
  let description;
  function runtime(){
    return description?`<p class="runtime"><strong>${esc(description.adapter)} · ${esc(description.model)}</strong><br>
      ${esc(description.effort)} effort · ${esc(description.speed)} speed · CLI ${esc(description.version)} · ${description.tools?'tools enabled':'no tools by default'}</p>`:'';
  }
  function summary(n){
    const c=n.config;
    return `<div class="formSummary">
      ${n.kind==='agent'?runtime():''}
      ${c.contract?'<strong>Output contract · v1</strong>'+c.fields.map(key=>`<div class="mono">${esc(key)} · ${esc(c.contract.schema.properties[key].type)}</div>`).join('')+
        '<details><summary>Full specification</summary>'+showData(c.contract)+'</details>':''}
      ${locked?'':button('setContract',n.kind==='check'?'Design schema check':c.contract?'Edit output contract':'Set output types','raised edit')}
    </div>`;
  }
  const object = (names,properties) => ({version:1,schema:{type:'object',required:names,properties,additionalProperties:false}});
  const fieldTypes=['string','boolean','integer','number','object','array','null'];
  const first = type => type==='array'?{type,items:{type:'string'}}:type==='object'?object(['value'],{value:{type:'string'}}).schema:{type};
  function referenceFormat(document,policy,evidence){
    const text=()=>first('string');
    const record=fields=>object(Object.keys(fields),fields).schema;
    const list=items=>({type:'array',items});
    const fields={revision:text()};
    if(document)fields.document=text();
    else{
      fields.requirements=list(record({id:text(),text:text()}));
      fields.tests=list(record({id:text(),requirements:list(text()),expected:text(),
        method:{type:'string',enum:['manual','automated']}}));
      if(evidence)fields.evidence=list(record({id:text(),test:text(),revision:text(),observation:text()}));
    }
    if(policy)fields.policy=text();
    fields.conflicts=list(text());
    return object(Object.keys(fields),fields);
  }
  function mount(n){
    if(!locked) click('setContract',()=>open(n));
  }
  function open(n){
    const c=n.config,isAgent=n.kind==='agent',at=revision;
    const parent=node(graph.edges.find(e=>e.to===n.id)?.from);
    const producer=parent?.kind==='review'?node(parent.config.target):parent;
    const suggested=producer?.kind==='agent'?producer.config.contract:null;
    const initial=isAgent?c.contract:(c.arg?null:suggested);
    const names=initial?.schema.required||(isAgent?c.fields:['value']);
    let rows=names.map(key=>({key,spec:copy(initial?.schema.properties[key]||first('string'))}));
    const attach=initial?.schema?copy(initial.schema):{};
    let extras={...attach};
    let raw=!isAgent&&!!c.arg, pending=false;
    let text=raw?c.arg:'';
    let policy=false,evidence=false;
    const title=isAgent?'Define agent output':'Check incoming data';
    function collect(){
      const keys=rows.map(row=>row.key);
      if(!keys.length||new Set(keys).size!==keys.length||!keys.every(k=>slug.test(k)))
        throw Error('Choose distinct names starting with a letter. Use letters, numbers, hyphens and underscores.');
      const result=object(keys,Object.fromEntries(rows.map(r=>[r.key,r.spec])));
      result.schema={...extras,...result.schema};
      return result;
    }
    function paint(focus){
      modal(title,`<p>${isAgent?'Every field is required. The agent must return exactly this object.':
        'Only matching objects continue. Choose a field type. Open Nested fields and JSON for lists and limits.'}</p>
        <div class="row wrap">${button('editRows','Fields',raw?'raised':'active')}
        ${button('advancedSchema','Nested fields and JSON',raw?'active':'raised')}<span class="grow"></span><span class="caps">Version 1</span>
        ${!isAgent&&suggested?button('useUpstream','Copy upstream contract','raised'):''}</div>
        ${isAgent?`<details class="proofFields"><summary>Start from a reference format</summary>
          <p>Use with Match an approved reference. Preview a format here before applying it to the Agent.</p>
          <label class="check"><input id="refPolicy" type="checkbox" ${policy?'checked':''}>Include the approved policy</label>
          <label class="check"><input id="refEvidence" type="checkbox" ${evidence?'checked':''}>Include evidence records in the test plan</label>
          <div class="row wrap">${button('refPlan','Test plan','raised')}${button('refDocument','Marked document','raised')}</div>
          </details>`:''}
        ${raw?field('schemaJSON','Contract JSON',text,16):`<div id="schemaRows">${rows.map(({key,spec},i)=>
        `<div class="schemaRow">
        ${field('key'+i,'Field '+(i+1),key)}${field('type'+i,'Type',spec.type,fieldTypes)}
        <button id="deleteKey${i}" class="danger" aria-label="Remove field ${i+1}">${icon('close')}</button>
        ${Object.keys(spec).length>1?`<details><summary>Constraints for field ${i+1}</summary>${showData(spec)}</details>`:''}</div>`).join('')}</div>
        ${button('newKey','Add field','raised')}<p>Open Nested fields and JSON to set allowed values, limits, or the fields of an object. New arrays hold strings.</p>`}
        <div class="footer row wrap">${isAgent&&c.contract?button('toStrings','Use text only','danger'):''}
        <span class="grow"></span>${button('applyContract','Apply contract','primary')}</div>`);
      $('modal').classList.add('designer');
      const sourceField=raw?$('schemaJSON'):null;
      const editor=raw?globalThis.ValueEditor?.mount(sourceField,{type:'object',label:'Contract'}):null;
      if(focus) $(sourceField?.hidden?'advancedSchema':focus)?.focus();
      const host=$('applyContract');
      function active(){return host.isConnected&&$('modal').open&&revision===at&&current()===n&&!locked;}
      async function verify(apply){
        if(pending||!active()) return;
        // An incomplete guided edit leaves the previous valid JSON in the hidden field.
        // Visible JSON can exceed the editor limits. Let the runtime validate it.
        if(sourceField?.hidden&&editor?.problem()) throw Error(editor.problem());
        const source=raw?sourceField.value:json(collect());
        pending=true;
        const container=$('content');
        const enabled=[...container.querySelectorAll('button:not(:disabled),input:not(:disabled),textarea:not(:disabled),select:not(:disabled)')];
        enabled.forEach(el=>el.disabled=true);
        try{
          const validated=await api('contract',{raw:source});
          if(!active()) return;
          if(!apply){
            rows=validated.schema.required.map(key=>({key,spec:validated.schema.properties[key]}));
            extras=validated.schema;
            raw=false;
            paint();
            return;
          }
          edit(()=>{
            if(isAgent){c.contract=validated;c.fields=[...validated.schema.required];}
            else c.arg=JSON.stringify(validated);
            propagate(graph);
          });
          closeModal();
        }catch(error){
          if(active()) throw error;
        }finally{pending=false;enabled.forEach(el=>el.disabled=false);}
      }
      if(isAgent){
        $('refPolicy').onchange=e=>policy=e.target.checked;
        $('refEvidence').onchange=e=>evidence=e.target.checked;
        for(const id of ['refPlan','refDocument'])click(id,()=>{
          if(!active()||pending||!confirm('Replace the fields in this preview? Only Apply contract changes the Agent.'))return;
          const format=referenceFormat(id==='refDocument',policy,evidence);
          rows=format.schema.required.map(key=>({key,spec:format.schema.properties[key]}));
          extras={};raw=false;paint('key0');
        });
      }
      click('applyContract',()=>verify(true));
      click('advancedSchema',()=>{if(!raw){text=json(collect());raw=true;paint('schemaJSON');}});
      click('editRows',()=>raw&&verify(false));
      if($('useUpstream')) click('useUpstream',()=>{
        if(confirm('Replace this draft with the connected agent’s output contract?')){
          text=json(suggested);raw=true;paint('schemaJSON');
        }
      });
      if($('toStrings')) click('toStrings',()=>{
        if(!confirm('Discard draft edits and remove constraints? The original field names will all return text.')) return;
        edit(()=>{delete c.contract;});
        closeModal();
      });
      if(raw) return;
      $('newKey').disabled=rows.length>=50;
      click('newKey',()=>{rows.push({key:unique('field',rows.map(r=>r.key)),spec:first('string')});paint('key'+(rows.length-1));});
      rows.forEach((r,i)=>{
        $('key'+i).oninput=e=>r.key=e.target.value;
        $('type'+i).onchange=e=>{
          if(Object.keys(r.spec).length>1&&!confirm('Changing this type will reset its existing constraints. Continue?')){
            e.target.value=r.spec.type;
            return;
          }
          r.spec=first(e.target.value);
          paint('type'+i);
        };
        $('deleteKey'+i).disabled=rows.length===1;
        click('deleteKey'+i,()=>{rows.splice(i,1);paint('key'+Math.min(i,rows.length-1));});
      });
    }
    paint();
  }
  return {summary,mount,runtime,route:data=>{description=data;}};
})();
