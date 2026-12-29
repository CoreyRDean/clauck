'use strict';
// One declarative renderer for previews and actual decisions. No model-supplied
// actions, DOM identifiers, executable content or external resources.
const Forms = (() => {
  const modes = {
    manual: ['Your form', 'You choose the questions and order. This gate uses no model turns.'],
    guided: ['Agent layout', 'Keep your exact fields. An agent arranges the evidence and questions using one model turn per attempt.'],
    adaptive: ['Agent questions', 'An agent designs questions and a layout from the gate and its inputs. Output keys can vary. One model turn per attempt.']
  };
  const kinds = {
    choice:'Choose one', multiple:'Choose several', text:'Short answer', paragraph:'Long answer',
    toggle:'Yes or no', number:'Number', object:'JSON object', array:'JSON array'
  };
  const isChoice = kind => ['choice','multiple'].includes(kind);
  const codeKind = kind => ['object','array','number'].includes(kind);
  const fields = candidate => candidate.form.fields.length ? candidate.form.fields : candidate.design.fields;
  const pointer = (inputs,path) => path.slice(1).split('/').reduce((value,key)=>
    value[key.replaceAll('~1','/').replaceAll('~0','~')],inputs);
  const literal = value => esc(typeof value==='string'?value:json(value));
  const kindLabel = kind => ({toggle:'boolean',choice:'text',multiple:'array',paragraph:'text'})[kind]||kind;
  const info = f => `${esc(f.id)} · ${kindLabel(f.kind)}${f.required?'':' or null'}`;
  function startValue(f,inputs,values){
    if(Object.hasOwn(values,f.id)) return values[f.id];
    if(!inputs||!f.source) return null;
    const value=pointer(inputs,f.source);
    return value!==null&&codeKind(f.kind)?json(value):value;
  }
  function original(inputs,path){
    if(!path) return '';
    return `<span class="original"><span class="sourceTitle">Original · ${esc(path)}</span>
      ${inputs?`<span class="sourceText" tabindex="0">${literal(pointer(inputs,path))}</span>`:'<small>Available at run time</small>'}</span>`;
  }
  function question(f,index,candidate,draft){
    const key='answer'+index, value=startValue(f,candidate.inputs,draft);
    const choices=f.kind==='toggle'?[{label:'Yes',value:true},{label:'No',value:false}]:f.options;
    const multi=f.kind==='multiple';
    const options=choices.map((o,i)=>{
      const selected=multi?Array.isArray(value)&&value.includes(o.value):o.value===value;
      return `<label class="answerCard">
        <input id="${key}opt${i}" type="${multi?'checkbox':'radio'}" name="${key}" ${selected?'checked':''} value="${i}">
        <span class="optionBody"><strong>${esc(o.label)}</strong>
          ${o.detail?`<span class="detail">${esc(o.detail)}</span>`:''}
          ${original(candidate.inputs,o.source)}
          ${f.kind==='toggle'?'':`<span class="outputKey">Returns ${esc(json(o.value))}</span>`}
        </span></label>`;
    }).join('');
    const multiline=f.kind==='paragraph'||['object','array'].includes(f.kind);
    const label=`<span class="questionText">${esc(f.label)}</span>`;
    return `<fieldset id="field${index}" class="question">
      <legend>${options?label:`<label for="${key}">${label}</label>`}
        <small>${f.required?'Required':'Optional'}</small></legend>
      ${f.help?`<p class="detail">${esc(f.help)}</p>`:''}
      ${f.source?`<details class="prefill"><summary>Initial value from ${esc(f.source)}</summary>${original(candidate.inputs,f.source)}</details>`:''}
      ${options?`<div class="answerGrid">${options}</div>`:
        multiline?`<textarea id="${key}" rows="${f.kind==='paragraph'?3:5}" ${codeKind(f.kind)?'class="mono" spellcheck="false"':''}>
${esc(value)}</textarea>`:
        `<input type="text" autocomplete="off" ${f.kind==='number'?'inputmode="decimal"':''} id="${key}" value="${esc(value)}">`}
      <div class="row wrap fieldMeta"><span class="mono grow">${info(f)}</span>
        ${multi?'<small>Choose any that apply</small>':''}
        ${options?button('clear'+index,'Clear','quiet'):''}</div></fieldset>`;
  }
  function table(inputs,path){
    const rows=pointer(inputs,path);
    const columns=[...new Set(rows.slice(0,20).flatMap(Object.keys))].slice(0,8);
    return `<div class="tableFrame" tabindex="0"><table><caption>Original · ${esc(path)} · Preview of ${rows.length} rows</caption>
      <thead><tr>${columns.map(c=>`<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>
      ${rows.slice(0,20).map(row=>`<tr>${columns.map(c=>`<td>${Object.hasOwn(row,c)?literal(row[c]):'—'}</td>`).join('')}</tr>`).join('')}
      </tbody></table></div><details><summary>All rows and columns</summary>${original(inputs,path)}</details>`;
  }
  function render(candidate,draft={}){
    const items=fields(candidate), design=candidate.design;
    const blocks=design?design.blocks:items.map(f=>({kind:'field',field:f.id}));
    const html=blocks.map(b=>{
      const title=b.title?`<strong>${esc(b.title)}</strong>`:'';
      const guidance=title||b.text?`<div class="guidance"><small>Agent note</small>${title}${b.text?`<span>${esc(b.text)}</span>`:''}</div>`:'';
      let contents='';
      if(b.kind==='field'){
        const index=items.findIndex(f=>f.id===b.field);
        contents=question(items[index],index,candidate,draft);
      }else if(b.kind==='pair'){
        contents=`<div class="pair">${original(candidate.inputs,b.source)}${original(candidate.inputs,b.other)}</div>`;
      }else if(b.kind==='table') contents=table(candidate.inputs,b.source);
      else if(b.source) contents=`<div class="${b.kind==='metric'?'metric':''}">${original(candidate.inputs,b.source)}</div>`;
      return guidance+contents;
    }).join('');
    return `<div class="decisionForm">${design?`<div class="guidance intro"><small>Agent guidance · ${modes[candidate.form.mode][0]}</small>
      <h3>${esc(design.headline)}</h3><span>${esc(design.overview)}</span></div>`:''}${html}</div>`;
  }
  // A textarea normalizes CRLF. A checkbox group enumerates in visual
  // order. Preserve untouched input bytes and the supplied selection order.
  const untouched=new WeakMap();
  function bindAnswers(candidate,values={}){
    fields(candidate).forEach((f,i)=>{
      const field=$('field'+i);
      untouched.set(field,startValue(f,candidate.inputs,values));
      field.oninput=()=>untouched.delete(field);
      if(!$('clear'+i)) return;
      click('clear'+i,()=>{
        const controls=$('field'+i).querySelectorAll('input');
        for(const input of controls) input.checked=false;
        controls[0].dispatchEvent(new Event('input',{bubbles:true}));
        controls[0].focus();
      });
    });
  }
  function raw(candidate){
    return Object.fromEntries(fields(candidate).map((f,i)=>{
      const field=$('field'+i);
      if(untouched.has(field)) return [f.id,untouched.get(field)];
      if(!isChoice(f.kind)&&f.kind!=='toggle') return [f.id,$('answer'+i).value];
      const selected=[...$('field'+i).querySelectorAll('input:checked')].map(c=>Number(c.value));
      if(f.kind==='toggle') return [f.id,selected.length?selected[0]===0:null];
      const values=selected.map(idx=>f.options[idx].value);
      return [f.id,f.kind==='multiple'?values:values[0]??null];
    }));
  }
  const option = i => ({label:'Option '+i,value:'option_'+i,source:'',detail:''});
  const blank = (id,kind) => ({id,label:kind==='choice'?'Which do you prefer?':'Your question',
    kind,help:'',source:'',required:true,options:isChoice(kind)?[option(1),option(2)]:[]});
  function summary(n){
    const form=n.config.form;
    return `<section class="formSummary"><h3>${form?modes[form.mode][0]:'Artifact approval'}</h3>
      <p>${form?modes[form.mode][1]:'Forward the original input unchanged after approval.'}</p>
      ${form?`<div class="mono">${form.fields.map(info).join('<br>')||'object · runtime fields'}</div>`:''}
      ${locked?'':button('designForm',form?'Edit form':'Design a form','raised')+(form?button('useApproval','Use approval instead','quiet'):'')}</section>`;
  }
  function mount(n){
    if(!$('designForm')) return;
    click('designForm',()=>design(n));
    if($('useApproval')) click('useApproval',()=>{
      if(!confirm('Remove these fields and forward the original input on approval? This requires a single input.')) return;
      edit(()=>{delete n.config.form;propagate(graph);});
    });
  }
  let unsaved=null;
  function canClose(){
    return !unsaved||!unsaved()||confirm('Discard your form edits?');
  }
  function design(n){
    const scope=epoch, rev=revision;
    const ports=graph.edges.filter(e=>e.to===n.id);
    const draft=copy(n.config.form||{version:1,mode:'manual',instructions:'',fields:[]});
    const items=draft.fields;
    if(!items.length) items.push(blank('choice','choice'));
    let index=0;
    const stash=new Map();
    const original=copy(draft);
    const originalPrompt=n.config.prompt;
    const isAdaptive=()=>draft.mode==='adaptive';
    const pick=(id,title,values,selected)=>`<label>${esc(title)}<select id="${id}">${Object.entries(values)
      .map(([v,text])=>`<option value="${v}" ${v===selected?'selected':''}>${esc(text)}</option>`).join('')}</select></label>`;
    modal('Design a human gate',`<div class="formTools">
      <div class="author">
        ${field('gatePrompt','What do you need from the person?',n.config.prompt,2)}
        <div class="modeLine">${Object.entries(modes).map(([k,m])=>button('mode-'+k,m[0],'')).join('')}</div>
        <p id="modeInfo"></p>
        ${field('guidanceText','Instructions for the agent',draft.instructions,3)}
        <details id="ports"><summary>Inputs · ${ports.length}</summary>
          ${ports.map(e=>`<div class="mono">/${esc(e.port)} · ${esc(e.type)} ← ${esc(e.from)}</div>`).join('')||'Connect an input to this gate on the canvas.'}
          <p>Use /name or /name/key to read a value. Edit port names on the connecting wire.</p></details>
        <datalist id="portNames">${ports.map(e=>`<option value="/${esc(e.port)}">${esc(e.type)}</option>`).join('')}</datalist>
        <section id="fieldMaker"></section>
      </div>
      <div class="previewPane"><div class="row"><span class="caps grow">Interactive preview</span><small>Local only</small></div>
        <h3 id="previewTitle"></h3><p id="previewHint"></p><div id="formPreview"></div>
      </div></div>
      <div class="row wrap footer">${button('cancelForm','Cancel','')}<span class="grow"></span>
      <small id="formResult"></small>${button('saveForm','Apply form','primary')}</div>`);
    $('modal').classList.add('designer');
    const anchor=$('saveForm');
    unsaved=()=>anchor.isConnected&&(!same(original,draft)||originalPrompt!==$('gatePrompt').value);
    function preview(){
      $('previewTitle').textContent=$('gatePrompt').value||'Your gate instructions';
      $('previewHint').textContent=isAdaptive()?'The agent will design a new set of questions for these inputs at run time. No questions are generated here.':
        draft.mode==='guided'?'Your fields stay fixed. Evidence and layout are generated at run time.':'Try the fields here. Referenced originals appear when the run pauses.';
      $('formResult').textContent=isAdaptive()?'Returns an object':items.length+' fields · object';
      if(isAdaptive()){
        $('formPreview').innerHTML='<div class="guidance"><small>Agent questions</small>Include input comparisons, open questions or editable settings in your instructions.</div>';
        return;
      }
      // Use position, not the editable key, for identity during a rename.
      const model={form:{fields:items.map((f,i)=>({...f,id:'field'+i}))}};
      $('formPreview').innerHTML=render(model);
      items.forEach((f,i)=>$('field'+i).querySelector('.fieldMeta .mono').innerHTML=info(f));
      bindAnswers(model);
    }
    const onText=(id,obj,key)=>{
      $(id).oninput=()=>{
        obj[key]=$(id).value;
        if(id==='fieldLabel') $('pickField').options[index].textContent=(index+1)+'. '+obj[key];
        preview();
      };
    };
    function refresh(focus){
      const f=items[index];
      for(const k of Object.keys(modes)){
        const b=$('mode-'+k);
        b.setAttribute('aria-pressed',String(k===draft.mode));
        b.classList.toggle('active',k===draft.mode);
      }
      $('modeInfo').textContent=modes[draft.mode][1];
      $('guidanceText').parentElement.hidden=draft.mode==='manual';
      $('fieldMaker').hidden=isAdaptive();
      $('fieldMaker').innerHTML=`<div class="row editOrder"><select class="grow" id="pickField" aria-label="Question">
        ${items.map((a,i)=>`<option value="${i}" ${i===index?'selected':''}>${i+1}. ${esc(a.label)}</option>`).join('')}</select>
        ${button('up','↑')+button('down','↓')+button('addField','+ Field')}</div>
        ${field('fieldLabel','Question',f.label)}
        <div class="pair">${pick('fieldKind','Answer type',kinds,f.kind)}${field('fieldId','Output name',f.id)}</div>
        <label><input type="checkbox" id="fieldRequired" ${f.required?'checked':''}>Required</label>
        ${field('fieldHelp','Help text · optional',f.help,2)}
        ${field('fieldSource','Initial value from input · optional',f.source)}
        ${isChoice(f.kind)?`<div class="caps">Options</div>${f.options.map((o,i)=>`<section class="optionEdit"><div class="pair">
          ${field('optionLabel'+i,'Label',o.label)}${field('optionValue'+i,'Returned value',o.value)}</div>
          ${field('optionDetail'+i,'Description',o.detail,2)}${field('optionSource'+i,'Show original from input',o.source)}
          ${button('removeOption'+i,'Remove option','quiet')}</section>`).join('')}${button('addOption','+ Option')}`:''}
        <hr>${button('deleteField','Remove field','danger')}`;
      const hint=el=>{el.setAttribute('list','portNames');el.placeholder=ports.length?'/'+ports[0].port:'/input';};
      hint($('fieldSource'));
      $('pickField').onchange=e=>{index=Number(e.target.value);refresh('pickField');};
      $('up').setAttribute('aria-label','Move question up');
      $('down').setAttribute('aria-label','Move question down');
      $('up').disabled=index===0;
      $('down').disabled=index===items.length-1;
      $('deleteField').disabled=items.length===1;
      $('addField').disabled=items.length>=24;
      for(const [id,d] of [['up',-1],['down',1]]) click(id,()=>{
        items.splice(index,1);index+=d;items.splice(index,0,f);refresh('pickField');
      });
      click('deleteField',()=>{
        if(!confirm('Remove this question and its options?')) return;
        items.splice(index,1);index=Math.min(index,items.length-1);refresh('pickField');
      });
      click('addField',()=>{
        items.push(blank(unique('answer',items.map(a=>a.id)),'text'));index=items.length-1;
        refresh('fieldLabel');$('fieldLabel').select();
      });
      $('fieldRequired').onchange=e=>{f.required=e.target.checked;preview();};
      $('fieldKind').onchange=e=>{
        if(isChoice(f.kind)) stash.set(f,f.options);
        f.kind=e.target.value;
        f.options=isChoice(f.kind)?(stash.get(f)||[option(1),option(2)]):[];
        refresh('fieldKind');
      };
      for(const k of ['Label','Id','Help','Source']) onText('field'+k,f,k.toLowerCase());
      if(isChoice(f.kind)){
        $('addOption').disabled=f.options.length>=24;
        click('addOption',()=>{
          let i=f.options.length+1;
          while(f.options.some(o=>o.value===option(i).value||o.label===option(i).label)) i++;
          f.options.push(option(i));refresh('optionLabel'+(f.options.length-1));
        });
        f.options.forEach((o,i)=>{
          for(const k of ['Label','Value','Detail','Source']) onText('option'+k+i,o,k.toLowerCase());
          hint($('optionSource'+i));
          $('removeOption'+i).disabled=f.options.length<=2;
          click('removeOption'+i,()=>{f.options.splice(i,1);refresh('addOption');});
        });
      }
      preview();
      if(focus) $(focus).focus();
    }
    $('gatePrompt').oninput=preview;
    $('guidanceText').oninput=e=>draft.instructions=e.target.value;
    for(const k of Object.keys(modes)) click('mode-'+k,()=>{draft.mode=k;refresh();});
    click('cancelForm',()=>{if(canClose()) closeModal();});
    click('saveForm',async()=>{
      const prompt=$('gatePrompt').value;
      if(!prompt.trim()) throw Error('Describe the decision first.');
      if(isAdaptive()&&(n.config.form?.fields.length||!same(original.fields,items))&&
         !confirm('Agent questions replace your authored fields. Apply this change?')) return;
      const payload={...draft,fields:isAdaptive()?[]:items,instructions:draft.mode==='manual'?'':draft.instructions};
      const sent=json(draft);
      anchor.disabled=true;
      try{
        const {form}=await api('form',{form:payload,ports:ports.map(e=>e.port)});
        if(!anchor.isConnected) return;
        if(epoch!==scope||rev!==revision||json(draft)!==sent||$('gatePrompt').value!==prompt||locked||node(n.id)!==n)
          throw Error('Something changed. Review your edits and apply again.');
        edit(()=>{n.config.form=form;n.config.prompt=prompt;propagate(graph);});
        closeModal();
      }finally{anchor.disabled=false;}
    });
    refresh('gatePrompt');
  }
  return {render,bindAnswers,raw,summary,mount,canClose};
})();
