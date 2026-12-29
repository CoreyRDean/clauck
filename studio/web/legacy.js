'use strict';

// Read a conversion from the source down to each decision. The input map,
// editable prompt and line-by-line exclusions all refer to the same file.
window.openLegacyImport = function({preview,create}){
  const fingerprint=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
  const labels=new Map([
    ['preserved','Read from file'],['changed','Changes in Studio'],
    ['unsupported','Unsupported'],['unresolved','Could not map']
  ]);
  function validatePreview(plan){
    // At most 256 declarations, 254 extra input rows and five review notes.
    // The backend recomputes all review IDs and the source digest before saving.
    if(!plan||!fingerprint(plan.sha256)||plan.enabled!==false||plan.schedule!==null||
       typeof plan.body!=='string'||typeof plan.name!=='string'||typeof plan.description!=='string'||
       !Array.isArray(plan.inputs)||plan.inputs.length>255||
       !plan.inputs.every((r,i)=>r&&r.id==='Input'+(i+1)&&typeof r.name==='string'&&
         (r.default===null||typeof r.default==='string'))||
       !Array.isArray(plan.review)||!plan.review.length||plan.review.length>515||
       !plan.review.every((r,i)=>r&&r.id==='R'+(i+1)&&labels.has(r.status)&&
         typeof r.source==='string'&&typeof r.destination==='string'))
      throw Error('Studio could not verify the review. Reopen the importer and check the file.');
  }
  modal('Import Markdown',`
    <div class="legacyReview">
      <p>Choose a Clauck Markdown job to review locally. Studio leaves the original job and its schedule unchanged.</p>
      <label>Markdown file · up to 512 KB
        <input type="file" id="legacyFile" accept=".md,.markdown,text/markdown" aria-describedby="legacyStatus">
      </label>
      <p id="legacyStatus" role="status">Remove secrets first. Use UTF-8 and put --- on its own line before and after the job settings.</p>
    </div>`);
  const file=$('legacyFile');
  file.focus();
  file.onchange=async()=>{
    const selected=file.files[0];
    if(!selected) return;
    file.disabled=true;
    $('legacyStatus').textContent='Reading the selected file…';
    try{
      if(!selected.size) throw Error('This file is empty. Choose a Markdown job with settings and a prompt.');
      if(selected.size>512000) throw Error('This file exceeds 512 KB. Choose a smaller Markdown job.');
      const bytes=new Uint8Array(await selected.arrayBuffer());
      if(!file.isConnected||!$('modal').open) return;
      if(bytes.length!==selected.size) throw Error('The file changed while Studio read it.');
      let binary='';
      for(let i=0;i<bytes.length;i+=8192) binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
      const source=btoa(binary);
      const plan=await preview(source);
      if(!file.isConnected||!$('modal').open) return;
      validatePreview(plan);
      showReview(selected.name,selected.size,source,plan);
    }catch(error){
      if(!file.isConnected||!$('modal').open) return;
      file.value='';
      file.disabled=false;
      $('legacyStatus').textContent=error.message+' Choose the file again after you correct it.';
      file.focus();
    }
  };

  function showReview(filename,size,source,plan){
    const omitted=plan.review.filter(r=>r.status==='unsupported').length;
    const unresolved=plan.review.filter(r=>r.status==='unresolved').length;
    function explanation(r){
      if(r.status!=='unsupported') return r.destination;
      const key=r.source.split(':',1)[0].trim();
      if(['model','effort','complexity','max_turns','max_budget_usd'].includes(key))
        return 'The draft ignores the original model settings and cost limits. Check access and attempt limits before running.';
      if(['run_once','max_runs','valid_after','expires_after','debounce_seconds'].includes(key))
        return 'The draft omits this restriction. Check timing and limits before adding any schedule.';
      if(key==='cwd') return 'Studio will not open this folder. Supply the required content as input.';
      return r.destination;
    }
    function defaultLabel(value){
      if(value===null) return 'No default';
      if(value==='') return 'Empty default';
      if(value.length>120) return 'Long default · review the full declaration below';
      return 'Default '+esc(JSON.stringify(value));
    }
    const mappings=plan.inputs.map(input=>`<li>
      <span><bdi>${esc(input.name)}</bdi>
      <small>${defaultLabel(input.default)}</small></span>
      <span>→ <code>${esc(input.id)}</code> · text</span></li>`).join('');
    const rows=plan.review.map((r,i)=>{
      const long=r.source.length>400;
      const source=esc(r.source);
      return `
        <label class="legacyChange">
          <input type="checkbox" required ${long?'aria-describedby="legacySource'+i+'"':''}>
          <span><strong>${esc(r.id)} · ${labels.get(r.status)}</strong>
          ${long?'Full declaration below':'<code dir="auto">'+source+'</code>'}
          <span>${esc(explanation(r))}</span></span>
        </label>
        ${long?'<pre id="legacySource'+i+'" tabindex="0" dir="auto">'+source+'</pre>':''}`;
    }).join('');
    modal('Review Markdown import',`
      <form id="legacyDraft" class="legacyReview originalUnit" autocomplete="off">
        <p><bdi>${esc(filename)}</bdi> · ${size} bytes · Manual draft · No permissions granted</p>
        <div class="legacyNotice">Creating a draft does not run or schedule it. Studio leaves the original job and its schedule unchanged.</div>
        <p>Unsupported items (${omitted}) · Unmapped declarations (${unresolved})</p>
        ${unresolved?'<p>Check duplicate names and malformed entries in a copy of the file. Choose Change file to review the corrected copy. Unknown settings stay out.</p>':''}
        <details><summary>Original file fingerprint</summary><p>This identifies the selected bytes. The graph keeps the prompt and input labels. Keep your source file separately.</p><code>SHA-256 ${esc(plan.sha256)}</code></details>
        <label>Cycle name<input id="legacyName" required maxlength="120"></label>
        ${plan.description?'<p dir="auto">'+esc(plan.description)+'</p>':''}
        <h3>Run inputs</h3><p>Enter these values each time you run the draft. Studio ignores defaults.</p>
        ${mappings?'<ul>'+mappings+'</ul>':'<label>Name the required text input (Input1)<input id="legacyInput" required maxlength="160" placeholder="Observation"></label>'}
        <p id="legacyPromptHelp">Use the input IDs, such as Input1, in the prompt. Replace any references to environment variables.</p>
        <label>Agent prompt<textarea id="legacyPrompt" aria-describedby="legacyPromptHelp" required rows="6"${exactText}></textarea></label>
        <label>Output fields · separate names with commas
          <input id="legacyFields" aria-describedby="legacyFieldsHelp" required${exactText} placeholder="summary, evidence">
        </label>
        <small id="legacyFieldsHelp">Enter 1–50 unique names for the agent’s reply. Start with A–Z or a–z. Use up to 48 letters, digits, underscores or hyphens per name.</small>
        <h3>Confirm each mapping or exclusion</h3>
        <p>Check each item to accept the change or exclusion. Checking an excluded setting leaves it out of the draft.</p>
        <button type="button" id="legacyNext">Go to first unchecked item</button>
        ${rows}
        <p id="legacyIssue" role="alert" tabindex="-1" class="bad" hidden></p>
        <div class="legacyActions">
          <button type="button" id="legacyBack">Change file</button>
          <span role="status" id="legacyCount"></span>
          <button type="submit" class="primary">Create draft</button>
        </div>
      </form>`);
    const form=$('legacyDraft'),prompt=$('legacyPrompt'),issue=$('legacyIssue');
    let clearError=()=>{};
    function correct(field,message){
      field.closest('label').after(issue);
      issue.textContent=message;
      issue.hidden=false;
      field.setAttribute('aria-invalid','true');
      const help=field.getAttribute('aria-describedby')||'';
      field.setAttribute('aria-describedby',(help+' legacyIssue').trim());
      clearError=field.oninput=()=>{
        issue.hidden=true;
        field.removeAttribute('aria-invalid');
        if(help) field.setAttribute('aria-describedby',help);
        else field.removeAttribute('aria-describedby');
        field.oninput=null;
        clearError=()=>{};
      };
      field.focus();
    }
    $('legacyName').value=plan.name;
    prompt.value=plan.body;
    // The browser normalizes line endings. Keep the source bytes in unchanged prompts.
    const original=prompt.value;
    const checks=[...form.querySelectorAll('[type=checkbox]')];
    const next=$('legacyNext');
    next.onclick=()=>checks.find(c=>!c.checked)?.focus();
    const progress=()=>{
      next.disabled=checks.every(c=>c.checked);
      $('legacyCount').textContent=checks.filter(c=>c.checked).length+' of '+checks.length+' reviewed';
    };
    form.onchange=progress;
    progress();
    $('legacyBack').onclick=()=>window.openLegacyImport({preview,create});
    form.onsubmit=async event=>{
      event.preventDefault();
      if(form.inert||!form.isConnected||!$('modal').open||!form.reportValidity()) return;
      clearError();
      const fields=$('legacyFields');
      const choices={
        sha256:plan.sha256,name:$('legacyName').value.trim(),
        prompt:prompt.value===original?plan.body:prompt.value,
        fields:fields.value.split(',',51).map(s=>s.trim()),
        inputs:plan.inputs.length?plan.inputs.map(i=>i.name):[$('legacyInput').value.trim()],
        accepted:plan.review.filter((r,i)=>checks[i].checked).map(r=>r.id)
      };
      if(!choices.name) return correct($('legacyName'),'Enter a Cycle name.');
      if(!choices.inputs[0]) return correct($('legacyInput'),'Enter a label for Input1.');
      if(!choices.prompt.trim()) return correct(prompt,'Enter a prompt for the agent.');
      if(choices.fields.length>50) return correct(fields,'Use up to 50 output names.');
      const seen=new Set();
      for(const [i,name] of choices.fields.entries()){
        const label='Output '+(i+1);
        if(!name) return correct(fields,label+' is empty. Enter a name or remove the extra comma.');
        if(['constructor','prototype','toString','hasOwnProperty'].includes(name))
          return correct(fields,label+' uses a reserved name. Choose a different name.');
        if(seen.has(name)) return correct(fields,label+' repeats an earlier name. Use each name only once.');
        if(!/^[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(name))
          return correct(fields,label+' needs a valid name. Use the format below the field.');
        seen.add(name);
      }
      issue.hidden=true;
      form.inert=true;
      try{
        const saved=await create(source,choices);
        if(!form.isConnected||!$('modal').open) return;
        if(!saved||saved.sourceDigest!==plan.sha256||!fingerprint(saved.digest)||
           saved.enabled!==false||saved.schedule!==null)
          throw Error('Studio could not verify the saved draft.');
        modal('Markdown draft saved',`
          <div class="legacyReview">
            <p><bdi>${esc(choices.name)}</bdi> is in Graphs → My graphs.</p>
            <div class="legacyNotice">No run or schedule started. The original job is unchanged.</div>
            <details><summary>Source and draft fingerprints</summary>
              <p>Original file · <bdi>${esc(filename)}</bdi></p><code>${esc(saved.sourceDigest)}</code>
              <p>Saved graph</p><code>${esc(saved.digest)}</code>
            </details>
            <button type="button" class="primary" id="legacyDone">Done</button>
          </div>`);
        $('legacyDone').onclick=closeModal;
      }catch(error){
        if(!form.isConnected||!$('modal').open) return;
        form.inert=false;
        form.querySelector('.legacyActions').before(issue);
        issue.hidden=false;
        issue.textContent=error.message+' If the save result is unclear, check My graphs before trying again.';
        issue.focus();
        issue.scrollIntoView({block:'center'});
      }
    };
  }
};
