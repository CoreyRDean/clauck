'use strict';
// Original text is fetched only for the selected record. It never enters the
// editor, a prompt, a trigger or the current Runs timeline.
const ImportedCycles=(()=>{
  function page(title,body){
    modal(title,'<section id="transferView">'+body+'</section>');
    return $('transferView');
  }
  const alive=view=>view.isConnected&&$('modal').open;
  const buttonFor=(id,label)=>button(id,label,'quiet');
  function failure(view,message){
    if(!alive(view)) return;
    $('error').hidden=false;
    $('error').textContent=message;
  }
  function openGraph(item,schedule){
    if(snapshot||parents.length||locked||saving||inspectorDraft||repair||CycleEditor.active())
      throw Error('Finish the current edit before opening a different Cycle.');
    const g=library[savedPins.indexOf(item.pin)];
    if(!g) throw Error('The saved Cycle is unavailable. You can still read its history.');
    if(!same(g,graph)){
      if(preparingBuilder||$('send').disabled) throw Error('Wait for the current proposal to finish.');
      if((dirty()||proposal||$('intent').value.trim())&&!confirm('Close this draft and the conversation with Smith? Saved graphs stay in your library.')) return;
      closeModal();
      loadGraph(g);
    }else closeModal();
    if(schedule) showSchedules(item);
  }
  async function show(){
    const view=page('Imports','<p role="status">Reading imports…</p>');
    try{
      const data=await api('transfer-list',{});
      if(alive(view)) list(data);
    }catch(e){failure(view,e.message);}
  }
  function list(data){
    const view=page('Imports',`<div class="row wrap">${buttonFor('importBack','All graphs')}<span class="grow"></span>${button('readOld','Import Markdown…')}</div>
      <p>Open an editable Cycle or inspect the originals. Old runs stay read-only. Times are off until you review and enable a new schedule.</p>
      ${data.unreadable?'<p role="alert" class="bad">Some imports could not be read. Check the private backup.</p>':''}
      ${!data.batches.length?'<h3>No archived imports here yet</h3><p>Choose Import Markdown to review an individual older Cycle.</p>':''}
      ${data.batches.map((batch,i)=>`<section><div class="row wrap"><h3 class="grow">${esc(batch.label)}</h3>
        ${buttonFor('verifyImport'+i,'Check all files')}</div>
        <div role="status" id="checkedImport${i}"></div>
        ${batch.items.map((item,j)=>`<button class="importRow" id="im-${i}-${j}"><span><strong>${esc(item.name)}</strong>
        <small>${item.pin?'Saved Cycle':'Archive only'}${item.cron?' · Archived time':''}</small></span>
        <span>${item.logs?item.logs+' log'+(item.logs===1?'':'s'):item.files+' file'+(item.files===1?'':'s')} ›</span></button>`).join('')}
        ${batch.settings.length?`<details><summary>How settings moved</summary><ul>${batch.settings.map(s=>'<li>'+esc(s)+'</li>').join('')}</ul></details>`:''}
      </section>`).join('')}`);
    click('importBack',libraryModal);
    click('readOld',importLegacy);
    data.batches.forEach((b,i)=>click('verifyImport'+i,async()=>{
      const control=$('verifyImport'+i), status=$('checkedImport'+i);
      control.disabled=true;
      status.textContent='Checking the original files…';
      try{
        const result=await api('transfer-verify',{batch:b.batch});
        if(alive(view)) status.textContent=result.verified+(result.verified===1?' file matches':' files match')+' the original import.';
      }catch(e){
        if(alive(view)) status.textContent='Could not verify every file. Check your private backup before relying on this copy.';
      }finally{control.disabled=false;}
    }));
    data.batches.forEach((b,i)=>b.items.forEach((item,j)=>click('im-'+i+'-'+j,async()=>{
      try{
        const {records}=await api('transfer-history',{batch:b.batch,key:item.key});
        if(alive(view)) detail(data,b,item,records);
      }catch(e){failure(view,e.message);}
    })));
  }
  function detail(data,b,item,records,filter='',initial=15){
    const view=page(item.name,`<div class="row wrap">${buttonFor('allImports','‹ Imports')}<span class="grow"></span>
      ${item.pin?button('openImport','Open Cycle','primary'):''}</div>
      <p>${esc(item.note)}</p>
      ${item.cron?`<div class="importTime"><b>Archived time</b><p>${esc(item.cron)} · ${esc(item.timezone)}</p><p>This time is inactive. Open Schedules to check any new schedules you created.</p>${button('oldTime','Review time…')}</div>`:''}
      <h3>Original files</h3><p>Private records from the previous installation. Exit codes come from its logs.</p>
      <label>Find a file<input type="search" id="importSearch" placeholder="Name, stage or date" autocomplete="off" spellcheck="false"></label>
      <p id="importCount" role="status"></p><div id="importRecords"></div>
      ${buttonFor('moreRecords','Show more')}`);
    click('allImports',()=>list(data));
    if(item.pin) click('openImport',()=>openGraph(item,false));
    if(item.cron) click('oldTime',()=>openGraph(item,true));
    const text={definition:'Original',previous:'Previous copy',settings:'Settings',log:'Log',state:'State'};
    const time=r=>new Date(r.time*1000).toLocaleString();
    const sorted=records.slice().sort((a,b)=>Number(b.kind==='definition')-Number(a.kind==='definition')||b.time-a.time||a.id-b.id);
    let limit=initial;
    $('importSearch').value=filter;
    function draw(){
      const original=$('importSearch').value;
      const q=original.trim().toLowerCase();
      const all=sorted.filter(r=>[r.name,text[r.kind],time(r)].join(' ').toLowerCase().includes(q));
      const visible=all.slice(0,limit);
      $('importCount').textContent=visible.length+' of '+all.length+' indexed files';
      $('moreRecords').hidden=visible.length===all.length;
      $('importRecords').innerHTML=visible.map(r=>`<button class="importRow" id="record${r.id}">
        <span><strong>${esc(r.name)}</strong><small>${text[r.kind]} · ${esc(time(r))}${r.exit===null?'':' · Exit '+r.exit}</small></span>
        <span>Inspect ›</span></button>`).join('');
      visible.forEach(r=>click('record'+r.id,async()=>{
        const body=page('Original file',`${buttonFor('backFile','‹ '+item.name)}<h3>${esc(r.name)}</h3>
          <p>${r.bytes} bytes · Read-only</p><details><summary>SHA-256</summary><code>${r.sha256}</code></details>
          <pre dir="auto" tabindex="0" id="originalContent" role="region" aria-label="Original text">Checking file…</pre>`);
        click('backFile',()=>{
          detail(data,b,item,records,original,limit);
          $('record'+r.id)?.focus();
        });
        try{
          const result=await api('transfer-preview',{batch:b.batch,id:r.id,sha256:r.sha256});
          if(alive(body)) $('originalContent').textContent=result.text;
        }catch(e){
          if(alive(body)) $('originalContent').textContent='Preview unavailable';
          failure(body,e.message);
        }
      }));
    }
    $('importSearch').oninput=()=>{limit=15;draw();};
    click('moreRecords',()=>{limit+=25;draw();});
    if(alive(view)) draw();
  }
  return {show};
})();
