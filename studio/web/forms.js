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
  function original(inputs,path,title='Original'){
    if(!path) return '';
    return `<span class="original"><span class="sourceTitle">${esc(title)}</span>
      ${inputs?`<span class="sourceText" tabindex="0">${literal(pointer(inputs,path))}</span>`:'<small>Available at run time</small>'}</span>`;
  }
  // A sample follows the option even while its returned value is being edited.
  const sampleField=Symbol('sampleField');
  const optionKey=(f,o)=>f[sampleField]&&isChoice(f.kind)?o:o.value;
  function question(f,index,candidate,draft,repeated){
    const key='answer'+index, value=startValue(f,candidate.inputs,draft);
    const choices=f.kind==='toggle'?[{label:'Yes',value:true},{label:'No',value:false}]:f.options;
    const multi=f.kind==='multiple';
    const options=choices.map((o,i)=>{
      const keyValue=optionKey(f,o);
      const selected=multi?Array.isArray(value)&&value.includes(keyValue):keyValue===value;
      return `<label class="answerCard">
        <input id="${key}opt${i}" type="${multi?'checkbox':'radio'}" name="${key}" ${selected?'checked':''} value="${i}">
        <span class="optionBody"><strong>${esc(o.label)}</strong>
          ${o.detail?`<span class="detail">${esc(o.detail)}</span>`:''}
          ${original(candidate.inputs,o.source)}
        </span></label>`;
    }).join('');
    const hint=multi?'Choose any that apply.':
      ['object','array'].includes(f.kind)?'Enter a '+kinds[f.kind]+'.':'';
    const returned=choices.map(o=>
      `<div class="outputKey"><bdi>${esc(o.label)}</bdi> → <bdi>${esc(json(o.value))}</bdi>${o.source?`<span> · ${esc(o.source)}</span>`:''}</div>`
    ).join('');
    const multiline=f.kind==='paragraph'||['object','array'].includes(f.kind);
    const label=`<span class="questionText${repeated?' repeatedQuestion':''}">${esc(f.label)}</span>`;
    const placeholder={number:'Enter a number…',object:'{"name": "example"}',array:'["example"]'}[f.kind]||'Write your answer…';
    const described=[f.help,normalized(f.help)!==normalized(hint)&&hint].filter(Boolean).join(' ');
    return `<fieldset id="field${index}" class="question"${described?` aria-describedby="${key}Hint"`:''}>
      <legend>${options?label:`<label for="${key}">${label}</label>`}
        <small>${f.required?'Required':'Optional'}</small></legend>
      ${described?`<p class="detail" id="${key}Hint">${esc(described)}</p>`:''}
      ${options?`<div class="answerGrid">${options}</div>`:
        multiline?`<textarea id="${key}" placeholder="${esc(placeholder)}" rows="${f.kind==='paragraph'?3:5}" ${codeKind(f.kind)?'class="mono"'+exactText:''}>
${esc(value)}</textarea>`:
        `<input type="text" placeholder="${esc(placeholder)}" autocomplete="off" ${f.kind==='number'?'inputmode="decimal"':''} id="${key}" value="${esc(value)}">`}
      <div class="row wrap fieldMeta">
        <details class="answerDetails grow"><summary>Details</summary>
          <div class="mono">${info(f)}</div>
          ${f.source?`<div class="prefill">Initial value from ${esc(f.source)}${original(candidate.inputs,f.source)}</div>`:''}
          ${returned}
        </details>
        ${options?button('clear'+index,'Clear','quiet'):''}</div></fieldset>`;
  }
  function table(inputs,path){
    const rows=pointer(inputs,path);
    const columns=[...new Set(rows.slice(0,20).flatMap(Object.keys))].slice(0,8);
    return `<div class="tableFrame" tabindex="0"><table><caption>Preview of ${rows.length} rows</caption>
      <thead><tr>${columns.map(c=>`<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>
      ${rows.slice(0,20).map(row=>`<tr>${columns.map(c=>`<td>${Object.hasOwn(row,c)?literal(row[c]):'—'}</td>`).join('')}</tr>`).join('')}
      </tbody></table></div><details><summary>All rows and columns</summary>${original(inputs,path)}</details>`;
  }
  const normalized=text=>(text||'').trim().replace(/\s+/g,' ').toLowerCase();
  function render(candidate,draft={},context={}){
    const items=fields(candidate), design=candidate.design;
    const headings=new Set([context.title,context.prompt].map(normalized));
    const repeated=new Set([...headings,...items.map(f=>normalized(f.label))]);
    const uniqueText=text=>text&&!repeated.has(normalized(text))?esc(text):'';
    const headline=design&&uniqueText(design.headline);
    if(headline) repeated.add(normalized(design.headline));
    const overview=design&&uniqueText(design.overview);
    if(overview) repeated.add(normalized(design.overview));
    const intro=headline||overview?`<div class="formIntro"><small>Agent guidance</small>
      ${headline?`<h3>${headline}</h3>`:''}${overview?`<p>${overview}</p>`:''}</div>`:'';
    const blocks=design?design.blocks:items.map(f=>({kind:'field',field:f.id}));
    const html=blocks.map((b,i)=>{
      const title=uniqueText(b.title), text=normalized(b.title)!==normalized(b.text)&&uniqueText(b.text);
      const guidance=title||text?`<div class="formNote"><small>Agent note</small>
        ${title?`<strong>${title}</strong>`:''}${text?`<span>${text}</span>`:''}</div>`:'';
      if(b.kind==='field'){
        const index=items.findIndex(f=>f.id===b.field), f=items[index];
        const comparison=candidate.inputs&&pairOptions(f)?`<div id="formCompare${index}"></div>`:'';
        return guidance+comparison+question(f,index,candidate,draft,headings.delete(normalized(f.label)));
      }
      if(!b.source) return guidance;
      const contents=b.kind==='pair'?`<div class="pair">${original(candidate.inputs,b.source,'First input')}${original(candidate.inputs,b.other,'Second input')}</div>`:
        b.kind==='table'?table(candidate.inputs,b.source):original(candidate.inputs,b.source);
      return guidance+`<div class="formEvidence ${b.kind==='metric'?'metric':''}" id="formEvidence${i}">${contents}</div>
        <details class="answerDetails"><summary>Details</summary><div class="mono">${esc(b.source)}${b.other?' · '+esc(b.other):''}</div></details>`;
    }).join('');
    return `<div class="decisionForm">${intro}${html}</div>`;
  }
  function pairOptions(f){
    const options=f.options.filter(o=>o.source);
    return options.length===2&&options[0].source!==options[1].source?options:null;
  }
  // Mount enhancements away from the answer controls. Retain the original
  // markup if a presenter is missing or cannot display this input.
  function enhance(candidate){
    if(!candidate.inputs) return;
    const pairs=fields(candidate).map(pairOptions);
    const used=new Set();
    function mount(id,draw){
      const host=$(id);
      if(!host) return false;
      const panel=document.createElement('div');
      try{draw(panel);}catch(_){return false;}
      if(!panel.hasChildNodes()) return false;
      host.replaceChildren(panel);
      return true;
    }
    function compare(id,left,right,labels){
      if(typeof Compare==='undefined') return false;
      const a=pointer(candidate.inputs,left), b=pointer(candidate.inputs,right);
      if(typeof a!=='string'||typeof b!=='string') return false;
      return mount(id,el=>Compare.mount(el,a,b,{beforeLabel:labels[0],afterLabel:labels[1]}));
    }
    candidate.design?.blocks.forEach((block,i)=>{
      const id='formEvidence'+i;
      if(block.kind==='pair'){
        const paths=[block.source,block.other];
        const index=pairs.findIndex(options=>options&&options.every(o=>paths.includes(o.source)));
        const labels=index<0?['First input','Second input']:paths.map(path=>pairs[index].find(o=>o.source===path).label);
        if(compare(id,...paths,labels)&&index>=0) used.add(index);
      }else if(['source','table'].includes(block.kind)&&typeof EvidencePresenter!=='undefined'){
        mount(id,el=>EvidencePresenter.mount(el,pointer(candidate.inputs,block.source),{label:'Original input'}));
      }
    });
    pairs.forEach((options,index)=>{
      if(!options) return;
      if(used.has(index)||compare('formCompare'+index,options[0].source,options[1].source,options.map(o=>o.label))){
        for(const source of $('field'+index).querySelectorAll('.optionBody .original')) source.remove();
      }
    });
  }
  // A textarea normalizes CRLF. A checkbox group enumerates in visual
  // order. Preserve untouched input bytes and the supplied selection order.
  const untouched=new WeakMap();
  const editors=new WeakMap();
  function pendingIssue(answer){
    return answer?.hidden && editors.get(answer)?.problem();
  }
  function bindAnswers(candidate,values={},sampleEditors){
    enhance(candidate);
    fields(candidate).forEach((f,i)=>{
      const field=$('field'+i);
      untouched.set(field,startValue(f,candidate.inputs,values));
      field.oninput=()=>untouched.delete(field);
      if(['object','array'].includes(f.kind)&&typeof ValueEditor!=='undefined'){
        const answer=$('answer'+i);
        const previous=sampleEditors?.get(f[sampleField]);
        // Preserve incomplete input through a preview rebuild, even after a reorder.
        if(pendingIssue(previous)){
          previous.id=answer.id;
          // Keep the new fieldset, help text and controls. ValueEditor mounts
          // its panel directly after the textarea.
          const panel=previous.nextElementSibling;
          panel.setAttribute('aria-label',f.label||f.kind);
          answer.replaceWith(previous,panel);
        }else{
          editors.set(answer,ValueEditor.mount(answer,{type:f.kind,label:f.label}));
          sampleEditors?.set(f[sampleField],answer);
        }
      }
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
      if(!f[sampleField]){
        const issue=pendingIssue($('answer'+i));
        if(issue) throw Error(f.label+' · '+issue);
      }
      if(untouched.has(field)) return [f.id,untouched.get(field)];
      if(!isChoice(f.kind)&&f.kind!=='toggle') return [f.id,$('answer'+i).value];
      const selected=[...$('field'+i).querySelectorAll('input:checked')].map(c=>Number(c.value));
      if(f.kind==='toggle') return [f.id,selected.length?selected[0]===0:null];
      const values=selected.map(idx=>optionKey(f,f.options[idx]));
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
  // This is a local type check. The runtime validates real answers in gates.parse.
  function sampleValue(f,value){
    if(value===''||(f.kind==='multiple'&&value?.length===0)) value=null;
    if(value!==null&&codeKind(f.kind)){
      if(value.length>2000000) throw Error('Use less than 2 MB of sample JSON.');
      let keys=0;
      try{
        const source=value;
        value=JSON.parse(source,function(key,item){
          if(typeof item==='number'&&Math.abs(item)>Number.MAX_SAFE_INTEGER)
            throw Error('Use numbers between −9007199254740991 and 9007199254740991.');
          if(item&&typeof item==='object'&&!Array.isArray(item)) keys+=Object.keys(item).length;
          return item;
        });
        // JSON.parse keeps the last occurrence of a key. Count separators
        // outside strings so a duplicate cannot silently change the sample.
        if((source.replace(/"(?:[^"\\]|\\.)*"/g,'').match(/:/g)||[]).length!==keys)
          throw Error('Use each key only once in a JSON object.');
      }catch(error){
        if(error instanceof RangeError) throw Error('Use fewer levels of nested JSON.');
        if(error instanceof SyntaxError) throw Error(f.kind==='number'?'Enter a number.':'Enter valid JSON.');
        throw error;
      }
    }
    if(value===null){
      if(f.required) throw Error('Answer this question to see the sample output.');
      return null;
    }
    if(typeof value==='string'&&!value.trim()) throw Error('Enter more than spaces.');
    const type=Array.isArray(value)?'array':typeof value==='string'?'text':typeof value;
    if(type!==kindLabel(f.kind)) throw Error('Expected '+kinds[f.kind].toLowerCase()+'.');
    return value;
  }
  function design(n){
    const scope=epoch, rev=revision;
    const ports=graph.edges.filter(e=>e.to===n.id);
    const inventory=typeof PrefillInventory==='undefined'?null:PrefillInventory.list(graph,ports);
    const issues=typeof FormIssues==='undefined'?null:FormIssues;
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
        ${field('gatePrompt','Instructions',n.config.prompt,2)}
        <div class="modeLine">${Object.entries(modes).map(([k,m])=>button('mode-'+k,m[0],'')).join('')}</div>
        <p id="modeInfo"></p>
        ${field('guidanceText','Instructions for the agent',draft.instructions,3)}
        <details id="ports"><summary>Inputs · ${ports.length}</summary>
          ${ports.map(e=>`<div class="mono">/${esc(e.port)} · ${esc(e.type)} ← ${esc(e.from)}</div>`).join('')||'Connect an input to this gate on the canvas.'}
          <p>Use /name or /name/key to read a value. Edit port names on the connecting wire.</p></details>
        <datalist id="portNames">${ports.map(e=>`<option value="/${esc(e.port)}">${esc(e.type)}</option>`).join('')}</datalist>
        <section id="fieldMaker"></section>
      </div>
      <div class="previewPane"><div class="row wrap"><span class="caps grow">Interactive preview</span><small>Local only</small></div>
        <h3 id="previewTitle"></h3><p id="previewHint"></p><div id="formPreview"></div>
        <section id="sampleTools">
          <p>Try answers to see the output types. Studio discards these answers when you close the editor.</p>
          <div class="row wrap">${button('checkSample','Check answers')}${button('resetSample','Reset answers','quiet')}</div>
          <p id="sampleStatus" role="status" class="bad"></p>
          <div id="sampleResult" hidden><h3>Sample output</h3>
            <pre id="sampleOutput" aria-label="Sample output" tabindex="0"></pre>
            <small>Studio checks actual answers again at run time.</small></div>
        </section>
      </div></div>
      <div class="row wrap footer">${button('cancelForm','Cancel','')}<span class="grow"></span>
      <small id="formResult"></small>${button('saveForm','Apply form','primary')}</div>`);
    $('modal').classList.add('designer');
    const anchor=$('saveForm');
    unsaved=()=>anchor.isConnected&&(!same(original,draft)||originalPrompt!==$('gatePrompt').value);
    // Keep examples out of the definition. A field retains its answer when
    // renamed or moved, even while two fields have the same output name.
    let samples=new WeakMap(), sampleEditors=new WeakMap();
    $('modal').addEventListener('close',()=>{samples=new WeakMap();sampleEditors=new WeakMap();},{once:true});
    const answerControl=i=>{
      const group=$('field'+i);
      const input=group.querySelector('input, textarea');
      return input.hidden ? group.querySelector('[aria-invalid="true"]')||group.querySelector('[data-ve-action]') : input;
    };
    const tryField=i=>{
      const control=answerControl(i);
      control.focus({preventScroll:true});
      control.scrollIntoView({block:'center'});
    };
    function clearCheck(){
      $('sampleResult').hidden=true;
      $('sampleOutput').textContent='';
      $('sampleStatus').textContent='';
      for(const el of $('content').querySelectorAll('.sampleError')){
        el.hidden=true;
        el.textContent='';
      }
    }
    function checkSample(){
      clearCheck();
      if(focusIssue()) return;
      const output=[];
      let first=null;
      for(const [i,f] of items.entries()){
        const error=$('sampleError'+i);
        const problem=!slug.test(f.id)||['constructor','prototype','toString','hasOwnProperty'].includes(f.id)
          ?'Use an output name that starts with a letter. Use up to 48 letters, numbers, underscores or hyphens. Avoid reserved names.'
          :items.slice(0,i).some(other=>other.id===f.id)?'Give this question a unique output name.':'';
        try{
          if(problem) throw Error(problem);
          const issue=pendingIssue(sampleEditors.get(f));
          if(issue) throw Error(issue);
          const sample=samples.get(f)??null;
          const value=f.kind==='choice'?sample?.value??null:
            f.kind==='multiple'&&sample?sample.map(o=>o.value):sample;
          output.push([f.id,sampleValue(f,value)]);
        }catch(e){
          error.textContent=e.message;
          error.hidden=false;
          first??=()=>{
            if(!problem) return tryField(i);
            editField(i,'fieldId');
            $('authorError').textContent=problem;
            $('authorError').hidden=false;
          };
        }
      }
      if(first){
        $('sampleStatus').textContent='Check '+(items.length-output.length)+' of '+items.length+' fields.';
        first();
        return;
      }
      const result=Object.fromEntries(output);
      const compact=JSON.stringify(result);
      if(new TextEncoder().encode(compact).length>2000000){
        $('sampleStatus').textContent='Reduce the answers to 2 MB or less.';
        return;
      }
      // Avoid expanding a large nested value with indentation.
      $('sampleOutput').textContent=compact.length>10000?compact:json(result);
      $('sampleResult').hidden=false;
      $('sampleOutput').focus();
    }
    function editField(i,focus){
      index=i;
      refresh(focus,true);
      $(focus).scrollIntoView({block:'center'});
    }
    click('checkSample',checkSample);
    click('resetSample',()=>{samples=new WeakMap();sampleEditors=new WeakMap();preview();tryField(0);});
    function preview(){
      clearCheck();
      $('sampleTools').hidden=isAdaptive();
      $('formPreview').oninput=null;
      $('previewTitle').textContent=$('gatePrompt').value||'Your gate instructions';
      $('previewHint').textContent=isAdaptive()?'The agent will design a new set of questions for these inputs at run time. No questions are generated here.':
        draft.mode==='guided'?'The agent adds evidence and arranges these fields at run time.':'Input values appear when the run pauses.';
      $('formResult').textContent=isAdaptive()?'Returns an object':items.length+(items.length===1?' field':' fields')+' · object';
      if(isAdaptive()){
        $('formPreview').innerHTML='<div class="guidance"><small>Agent questions</small>Include input comparisons, open questions or editable settings in your instructions.</div>';
        return;
      }
      const model={form:{fields:items.map((f,i)=>({...f,id:'field'+i,[sampleField]:f}))}};
      const values=Object.fromEntries(items.map((f,i)=>['field'+i,samples.get(f)??null]));
      $('formPreview').innerHTML=render(model,values);
      bindAnswers(model,values,sampleEditors);
      items.forEach((f,i)=>{
        const group=$('field'+i);
        group.querySelector('.fieldMeta .mono').innerHTML=info(f);
        group.querySelector('.fieldMeta').insertAdjacentHTML('beforeend',button('editSample'+i,'Edit','quiet'));
        $('editSample'+i).setAttribute('aria-label','Edit question '+(i+1));
        click('editSample'+i,()=>editField(i,'fieldLabel'));
        group.insertAdjacentHTML('beforeend','<p hidden class="bad sampleError" id="sampleError'+i+'"></p>');
        for(const control of group.querySelectorAll('input, textarea'))
          control.setAttribute('aria-describedby','sampleError'+i);
      });
      $('formPreview').oninput=()=>{
        const answers=raw(model);
        items.forEach((f,i)=>samples.set(f,answers['field'+i]));
        clearCheck();
      };
    }
    function focusIssue(){
      const problem=!isAdaptive()&&issues?.first(items,ports);
      if(!problem) return false;
      editField(problem.index,problem.control);
      return true;
    }
    function explainField(){
      const issue=!isAdaptive()&&issues?.at(items,index,ports);
      $('fieldIssue').hidden=!issue;
      $('fieldIssueText').textContent=issue?.message||'';
      const use=$('useFieldName');
      use.hidden=!issue?.suggestion;
      use.textContent=issue?.suggestion?'Use '+issue.suggestion:'';
      const controls=['fieldId','fieldSource',...items[index].options.map((_,i)=>'optionSource'+i)];
      for(const id of controls){
        const invalid=id===issue?.control;
        $(id).setAttribute('aria-invalid',String(invalid));
        if(invalid){
          const box=$(id).closest?.('.prefillPicker');
          if(box) box.before($('fieldIssue'));
          else $('authorError').after?.($('fieldIssue'));
        }
        $(id).setAttribute('aria-describedby',id===issue?.control?'fieldIssueText':id==='fieldId'?'authorError':'');
      }
    }
    const onText=(id,obj,key)=>{
      $(id).oninput=()=>{
        obj[key]=$(id).value;
        if(['label','id','source'].includes(key)) explainField();
        if(id==='fieldLabel') $('pickField').options[index].textContent=(index+1)+'. '+obj[key];
        preview();
      };
    };
    function refresh(focus,keepPreview=false){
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
        ${button('tryField','Try this question','quiet')}
        ${field('fieldLabel','Question',f.label)}
        <div class="pair">${pick('fieldKind','Answer type',kinds,f.kind)}${field('fieldId','Output name',f.id)}</div>
        <p class="bad sampleError" id="authorError" role="alert" hidden></p>
        <div id="fieldIssue" hidden>
          <span id="fieldIssueText" role="status"></span>
          <button type="button" class="raised" id="useFieldName" hidden></button>
        </div>
        <label><input type="checkbox" id="fieldRequired" ${f.required?'checked':''}>Required</label>
        ${field('fieldHelp','Help text · optional',f.help,2)}
        ${field('fieldSource','Initial value from input · optional',f.source)}
        ${isChoice(f.kind)?`<div class="caps">Options</div>
          <p id="choiceHelp">People choose by <strong>Label</strong>. Studio records the <strong>Returned value</strong> in the answer.
            For example, <strong>Keep</strong> can return <code>keep</code> and <strong>Change</strong> can return <code>change</code>.
            Values are case-sensitive. Changing a label leaves its value unchanged.
            Choosing Change does not request a revision.</p>
          ${f.options.map((o,i)=>`<section class="optionEdit"><div class="pair">
          ${field('optionLabel'+i,'Label',o.label)}${field('optionValue'+i,'Returned value',o.value)}</div>
          ${field('optionDetail'+i,'Description',o.detail,2)}${field('optionSource'+i,'Show original from input',o.source)}
          ${button('removeOption'+i,'Remove option','quiet')}</section>`).join('')}${button('addOption','+ Option')}`:''}
        <hr>${button('deleteField','Remove field','danger')}`;
      function hint(el,label,kind=''){
        el.placeholder=ports.length?'/'+ports[0].port:'/input';
        if(inventory&&typeof PrefillPicker!=='undefined') PrefillPicker.mount(el,inventory,{label,kind});
        else el.setAttribute('list','portNames');
      }
      const use=$('useFieldName');
      click('useFieldName',()=>{
        if(!use.isConnected||$('useFieldName')!==use||items[index]!==f||isAdaptive()) return;
        const suggestion=issues?.at(items,index,ports)?.suggestion;
        if(!suggestion||use.textContent!=='Use '+suggestion) return;
        const input=$('fieldId');
        input.value=suggestion;
        input.oninput();
        input.focus();
      });
      click('tryField',()=>tryField(index));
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
        samples.delete(f);
        sampleEditors.delete(f);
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
          $('optionValue'+i).setAttribute('aria-describedby','choiceHelp');
          hint($('optionSource'+i),'Original for option '+(i+1));
          $('removeOption'+i).disabled=f.options.length<=2;
          click('removeOption'+i,()=>{
            const sample=samples.get(f);
            if(sample===o) samples.delete(f);
            else if(Array.isArray(sample)) samples.set(f,sample.filter(item=>item!==o));
            f.options.splice(i,1);
            refresh('addOption');
          });
        });
      }
      hint($('fieldSource'),'Initial value (optional)',kindLabel(f.kind));
      explainField();
      if(!keepPreview) preview();
      if(focus){
        const input=$(focus);
        const manual=input.closest?.('.prefillManual');
        if(manual){
          manual.closest('.prefillPicker').open=true;
          manual.open=true;
        }
        input.focus();
      }
    }
    $('gatePrompt').oninput=preview;
    $('guidanceText').oninput=e=>draft.instructions=e.target.value;
    for(const k of Object.keys(modes)) click('mode-'+k,()=>{draft.mode=k;refresh();});
    click('cancelForm',()=>{if(canClose()) closeModal();});
    click('saveForm',async()=>{
      const prompt=$('gatePrompt').value;
      if(!prompt.trim()) throw Error('Enter text in the Instructions field.');
      if(focusIssue()) return;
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
