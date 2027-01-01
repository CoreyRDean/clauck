'use strict';
// Keep the evidence reader separate from the editable graph and active runs.
// All strings from the file are text. Nothing in the archive can become a control.
const ArchiveReader=(()=>{
  function open(){
    if($('modal').open&&!$('inspectGraphArchive')) return;
    modal('Open evidence ZIP',`<p>Check a completed run on this Mac. The file includes earlier responses and private notes. Opening it will not import work, repeat calls or grant permission.</p>
      <label>Private evidence ZIP · up to 3 MB<input type="file" accept=".zip,application/zip" id="archiveFile"></label>
      <label>Expected SHA-256 · optional<input id="archiveDigest"${exactText} placeholder="Paste the digest you saved separately"></label>
      <p>Without a separate digest, the file can only be checked for internal consistency. Use the command-line verifier for larger archives.</p>
      <div class="row archiveActions"><span class="grow" role="status" id="archiveStatus"></span>${button('verifyArchive','Check contents','primary')}</div>`);
    const file=$('archiveFile'), digest=$('archiveDigest'), verify=$('verifyArchive'), status=$('archiveStatus');
    const active=()=>verify.isConnected&&$('modal').open;
    function update(){
      verify.disabled=!file.files.length;
      verify.textContent=digest.value.trim()?'Match digest and check':'Check contents';
      $('error').hidden=true;
    }
    update();
    digest.oninput=file.onchange=update;
    click('verifyArchive',async()=>{
      const item=file.files[0], expected=digest.value.trim().toLowerCase();
      if(!item||item.size<1||item.size>3000000) throw Error('Choose an evidence ZIP up to 3 MB.');
      if(expected&&!/^[0-9a-f]{64}$/.test(expected)) throw Error('Use the full 64-character SHA-256.');
      status.textContent='Checking files and replaying local steps…';
      file.disabled=digest.disabled=verify.disabled=true;
      try{
        const bytes=new Uint8Array(await item.arrayBuffer());
        if(!active()) return;
        let data='';
        // Independent blocks must contain a multiple of three bytes.
        for(let i=0;i<bytes.length;i+=12288) data+=btoa(String.fromCharCode(...bytes.subarray(i,i+12288)));
        const proof=await api('inspect-evidence',{data,expected});
        if(!active()) return;
        const hash=await crypto.subtle.digest('SHA-256',bytes);
        if(!active()) return;
        const local=Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('');
        if(proof.sha256!==local||proof.bytes!==item.size||proof.matched!==!!expected||(expected&&expected!==local))
          throw Error('The file changed. Check the original and its digest.');
        show(proof);
      }catch(error){
        if(!active()) return;
        status.textContent='';
        file.disabled=digest.disabled=verify.disabled=false;
        throw error;
      }
    });
  }

  function show(proof){
    const r=JSON.parse(proof.journal);
    const calls=r.events.filter(e=>e.event==='inference');
    const decisions=r.events.filter(e=>['approve','respond','revise','retry','refresh','extend'].includes(e.event));
    const active=proof.nodes.flatMap(n=>(r.states[n.key].reviews||[]).map(c=>({...c,node:n.key})));
    const old=r.events.filter(e=>e.event==='invalidated').flatMap(e=>
      (e.previous.reviews||[]).map(c=>({...c,node:e.node})));
    const simulated=calls.filter(e=>e.provenance.simulated||e.provenance.synthetic).length;
    const identified=calls.filter(e=>e.provenance.callDigest).length;
    const failed=r.events.filter(e=>e.event==='error').length;
    const versions=r.events.filter(e=>e.event==='revise').length;
    const archives=proof.bundles.map((a,i)=>`<article class="archive"><strong>Recorded approval · ${esc(a.gates.join(", "))}</strong>
      <p>${esc(a.bytes.toLocaleString())} bytes · ${esc(a.node)}</p><div class="mono">${esc(a.sha256)}</div>
      <details><summary>Read approved documents</summary><div id="approvedDocs${i}"></div></details></article>`).join('');
    const sections=['Overview','Checks','Decisions','Steps','Journal'];
    let roadmap;
    if(proof.roadmaps.length) sections.push('Roadmap');
    modal('Run evidence',`<div class="replayHead"><div class="caps">Read only · ${proof.matched?'Matches supplied SHA-256':'Internal checks only'}</div>
      <h3>${esc(r.graph.name)}</h3><p>${esc(r.id)} · Protocol ${esc(r.protocol??1)} · ${proof.bytes.toLocaleString()} bytes</p>
      <div class="mono">${esc(proof.sha256)}</div></div>
      <div id="archivePages" class="row viewTabs wrap">${sections.map((s,i)=>button('archivePage'+i,s,'')).join('')}</div>
      <div tabindex="0" class="reading" aria-label="Evidence details" id="archiveView"></div>
      <div class="row archiveActions"><p class="grow">Local records cannot prove who acted, what was billed or whether the judgments were correct.</p>
      ${button('archiveAgain','Open another')}</div>`);
    $('modal').classList.add('reader');
    const view=$('archiveView');
    function page(index){
      sections.forEach((s,i)=>{
        const el=$('archivePage'+i);
        el.classList.toggle('active',i===index);
        el.setAttribute('aria-pressed',String(i===index));
      });
      view.replaceChildren();
      view.scrollTop=0;
      const stat=(num,label)=>`<div><strong>${num}</strong><p>${label}</p></div>`;
      if(index===0){
        view.innerHTML=`<div class="proofStats">${stat(active.length,'Current checks')}${stat(old.length,'Superseded checks')}
          ${stat(versions,'Revisions')}${stat(calls.length,'Model responses')}</div>
          ${active.some(c=>!c.pass)?'<p class="bad">An operator continued with failed checks. Review the findings before using these results.</p>':''}
          <p>Manifest, graph, decisions and run history agree. Final active deterministic outputs reproduced. Model calls were not repeated.</p>
          <p>${identified} responses carry call identifiers. ${simulated} are marked simulated. ${failed} error events remain in the journal.</p>
          ${archives}<details><summary>Graph version and grants</summary>
          <p class="mono">${esc(r.digest)}</p>${showData(r.grants)}</details><details><summary>Original inputs</summary>${showData(r.inputs)}</details>`;
        proof.bundles.forEach((a,i)=>{
          const docs=a.documents;
          const box=$('approvedDocs'+i);
          box.innerHTML=Object.keys(docs).map(name=>'<details><summary>'+esc(name)+'</summary></details>').join('');
          [...box.children].forEach((item,j)=>item.ontoggle=()=>{
            if(!item.open||item.children.length!==1) return;
            const text=document.createElement('pre'), value=docs[Object.keys(docs)[j]];
            text.textContent=value;
            item.append(text);
          });
        });
      }else if(index===1){
        view.innerHTML=`<div class="row wrap">${button('currentChecks','Current · '+active.length)}${button('retiredChecks','Superseded · '+old.length)}</div>
          <label>Find a check<input type="search" id="filterChecks" placeholder="Search text, evidence, feedback or step"></label>
          <p role="status" id="countChecks"></p><div id="showChecks"></div>`;
        let retired=false;
        const update=()=>{
          const q=$('filterChecks').value.toLowerCase().trim();
          const matches=(retired?old:active).filter(c=>[c.node,c.criterion,c.evidence,c.feedback].some(v=>v.toLowerCase().includes(q)));
          $('currentChecks').setAttribute('aria-pressed',String(!retired));
          $('retiredChecks').setAttribute('aria-pressed',String(retired));
          $('countChecks').textContent=retired?'Superseded · '+matches.length+' found. These no longer apply.':'Current · '+matches.length+' found.';
          $('showChecks').innerHTML=matches.length?assessments(matches):'';
        };
        $('filterChecks').oninput=update;
        click('currentChecks',()=>{retired=false;update();});
        click('retiredChecks',()=>{retired=true;update();});
        update();
      }else if(index===2){
        view.innerHTML=decisions.map(e=>{
          const approval=['approve','respond'].includes(e.event);
          const current=approval&&e.version===r.states[e.node]?.version;
          const stage=approval?(current?'Current':'Superseded'):'Recorded';
          const name=({approve:'Approval',respond:'Form answer',revise:'Revision requested',retry:'Retry',refresh:'Window renewed',extend:'Budget change'})[e.event];
          return `<details><summary>${e.seq} · ${esc(name)} · ${esc(e.node)} · ${stage}</summary>
            ${e.note?'<blockquote>'+esc(e.note)+'</blockquote>':''}${showData(e)}</details>`;
        }).join('')||'<p>No operator decisions recorded.</p>';
      }else if(index===3){
        view.innerHTML=proof.nodes.map(n=>`<details><summary>${esc(n.label)} · ${esc(n.key)} · ${esc(n.kind)} · ${esc(r.states[n.key].status)}</summary></details>`).join('');
        [...view.children].forEach((item,i)=>item.ontoggle=()=>{
          if(item.open&&item.children.length===1){
            const pre=document.createElement('pre');
            pre.textContent=json(r.states[proof.nodes[i].key]);
            item.append(pre);
          }
        });
        const hint=document.createElement('p');
        hint.textContent='Formatted step data. Open Journal to read the exact record.';
        view.prepend(hint);
      }else if(index===5){
        if(!roadmap){
          roadmap=document.createElement('div');
          Roadmap.mount(roadmap,proof.roadmaps,{run:r.id,graph:r.digest,evidence:proof.sha256});
        }
        view.append(roadmap);
      }else{
        const text=document.createElement('pre');
        text.textContent=proof.journal;
        view.append(text);
      }
    }
    sections.forEach((s,i)=>click('archivePage'+i,()=>page(i)));
    click('archiveAgain',()=>{closeModal();open();});
    page(0);
  }
  return {open};
})();
