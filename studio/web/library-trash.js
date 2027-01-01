'use strict';
// Only Library supplies a selection. A search or a title is never a delete request.
globalThis.LibraryTrash=(()=>{
  const describe=rows=>rows.length===1?'1 snapshot':rows.length+' snapshots';
  const ids=rows=>rows.map(row=>row.pin).sort();
  const samePins=(a,b)=>JSON.stringify(ids(a))===JSON.stringify(ids(b));
  const summary=item=>`<div class="binIdentity"><strong>${esc(item.name)}</strong>
    <span>v${esc(item.version)}</span><details><summary> ID ${esc(item.pin.slice(0,12))}</summary>
    <code>${esc(item.pin)}</code></details></div>`;
  const openPin=()=>document.body.dataset.savedDigest||'';
  const pendingDraft=()=>dirty()||inspectorDraft||hasJsonDraft()||proposal||repair||edition||
    globalThis.BuilderSteering?.has(messages)||$('intent').value.trim();
  function depends(g,pin){
    return !!g.packages?.[pin]||Object.values(g.packages||{}).some(child=>depends(child,pin));
  }
  function blocked(item){
    if(depends(graph,item.pin)) return 'The open graph pins this snapshot. Keep the dependency in the library.';
    if(openPin()===item.pin&&pendingDraft()) return 'The editor has a draft for this snapshot. Save your work or open another graph first.';
    return item.reason;
  }
  function attach({current,refresh,alive,begin=()=>alive}){
    let detached=null,busy=false;
    const sheet=document.createElement('dialog');
    sheet.className='graphRemoval';
    sheet.setAttribute('aria-labelledby','binTitle');
    function close(){
      const trigger=$('confirmDeleteGraph')?'deleteGraph':'deletedGraphs';
      sheet.close();
      sheet.remove();
      if(!busy&&alive()) $(trigger)?.focus({preventScroll:true});
    }
    const valid=()=>alive()&&sheet.open;
    function present(title,body,footer){
      sheet.innerHTML=`<h2 id="binTitle">${title}</h2><div class="binBody">${body}</div>
        <footer><div class="row">
        ${button('binBack',footer?'Cancel':'Back to graphs','raised')}<span class="grow"></span>${footer}</div></footer>`;
      if(!sheet.isConnected) $('content').append(sheet);
      sheet.showModal();
      $('binBack').focus({preventScroll:true});
      click('binBack',()=>{if(!busy) close();});
    }
    sheet.oncancel=e=>{e.preventDefault();if(!busy) close();};
    const feedback=(message,batch)=>{
      const panel=$('graphReceipt');
      panel.hidden=false;
      panel.innerHTML=`<span role="status" class="grow">${esc(message)}</span>${batch?button('undoGraphDelete','Undo','quiet'):''}`;
      if(batch) click('undoGraphDelete',()=>restore(batch,batch.items));
    };
    const selectedPin=entry=>entry&&entry.origin==='saved'?entry.pin:null;
    async function review(){
      const {chosen,group}=current();
      const selected=selectedPin(chosen);
      if(!selected||busy||!alive()||sheet.open) return;
      const listed=[chosen,...group.filter(e=>e.pin!==selected&&selectedPin(e))];
      const ref={selected,pins:listed.map(e=>e.pin)};
      const button=$('deleteGraph');
      button.disabled=true;
      const owns=begin();
      let preview;
      try{preview=await api('graph-delete-preview',ref);}
      finally{if(button.isConnected) button.disabled=false;}
      if(!owns()||chosen!==current().chosen||group!==current().group||sheet.open) return;
      const rows=preview.items;
      if(rows.length!==listed.length||rows.some((r,i)=>r.pin!==ref.pins[i]||r.name!==listed[i].g.name||
        r.version!==listed[i].g.version||r.modified!==listed[i].modified))
        throw Error('The selected snapshots changed. Reopen Library.');
      const many=rows.length>1;
      present('Delete graph?',`<p>Move this saved snapshot to <strong>Deleted graphs</strong> on this Mac. You can restore it later.</p>
        <div class="binCard">${summary(rows[0])}</div>
        ${many?`<label class="binAll"><input type="checkbox" id="binGroup">
          <span>Delete all ${rows.length} listed snapshots of this graph</span></label>
          <div class="binSiblings">${rows.slice(1).map(summary).join('')}</div>`:''}
        <p class="muted">Studio keeps built-in examples, external files, proposals and run history.</p>
        <p id="binEditor" hidden>Your open copy will stay in the editor as an unsaved graph.</p>
        <p id="binBlock" role="status" class="bad" hidden></p>`,
        '<button id="confirmDeleteGraph" class="danger"></button>');
      const all=$('binGroup');
      function update(){
        const targets=all?.checked?rows:[rows[0]];
        const reason=targets.map(blocked).find(Boolean);
        $('binBlock').hidden=!reason;
        $('binBlock').textContent=reason||'';
        $('binEditor').hidden=!!reason||!targets.some(row=>row.pin===openPin());
        $('confirmDeleteGraph').disabled=!!reason;
        $('confirmDeleteGraph').textContent=all?.checked?'Delete '+describe(targets):'Delete snapshot';
        return reason?null:targets;
      }
      if(all) all.onchange=update;
      update();
      click('confirmDeleteGraph',()=>{
        if(!valid()||busy||current().chosen!==chosen||current().group!==group) return;
        const targets=update();
        if(!targets) return;
        const allListed=!!all?.checked;
        return move({op:'graph-delete',data:{...ref,ticket:preview.ticket,allListed,confirmed:true},
          rows:targets,id:allListed?preview.groupID:preview.singleID});
      });
    }
    async function browse(){
      if(!alive()||busy||sheet.open) return;
      const owns=begin();
      const {groups,warnings}=await api('graph-deleted',{});
      if(!owns()||sheet.open) return;
      const count=groups.reduce((n,g)=>n+g.items.length,0);
      present('Deleted graphs',`${warnings.map(w=>`<p class="bad">${esc(w)}</p>`).join('')}
        ${!count?'<p>No deleted snapshots to restore.</p>':'<p>Restore the original graph files and snapshot IDs. Open drafts stay in place.</p>'}
        ${groups.map((batch,i)=>`<section class="binCard">
          <div class="row wrap"><small class="grow">${esc(new Date(batch.when).toLocaleString())}</small>
          ${!batch.incomplete&&batch.items.length>1?button('binBatch'+i,'Restore all '+batch.items.length,'raised'):''}</div>
          ${batch.items.map((row,j)=>`<div class="binRow">${summary(row)}
            ${button('binRestore'+i+'-'+j,'Restore','quiet')}</div>`).join('')}</section>`).join('')}`,'');
      groups.forEach((batch,i)=>{
        if(batch.items.length>1) click('binBatch'+i,()=>restore(batch,batch.items));
        batch.items.forEach((row,j)=>click('binRestore'+i+'-'+j,()=>restore(batch,[row])));
      });
    }
    function restore(batch,rows){
      return move({op:'graph-restore',id:batch.id,rows,
        data:{id:batch.id,revision:batch.revision,pins:ids(rows),confirmed:true}});
    }
    async function move({op,data,rows,id}){
      if(busy||!alive()) return;
      busy=true;
      const removing=op==='graph-delete';
      const subject=current().chosen;
      const state={pin:openPin(),value:JSON.stringify(graph)};
      // A lost response must not leave a deleted file as the native relaunch target.
      if(removing&&state.pin&&rows.some(row=>row.pin===state.pin)){
        detached=state;
        confirmedSnapshot('');
        saved='';
        renderChrome();
      }
      const controls=[...sheet.querySelectorAll('button,input'),$('undoGraphDelete')].filter(Boolean);
      for(const c of controls) c.disabled=true;
      let error='';
      try{
        try{await api(op,data);}catch(err){error=err.status===400?err.message:'';}
        // Neither a lost reply nor a success status proves which files moved.
        const archive=await api('graph-deleted',{}).catch(()=>null);
        if(!alive()) return;
        const active=await refresh(subject,removing?null:rows[0].pin);
        if(!alive()||!active) return;
        if(detached&&active.has(detached.pin)&&!openPin()&&JSON.stringify(graph)===detached.value){
          confirmedSnapshot(detached.pin);
          saved=detached.value;
          detached=null;
          renderChrome();
        }
        if(!archive) throw Error('Cannot read Deleted graphs.');
        const batch=archive.groups.find(g=>g.id===id);
        const contents=new Set(batch?ids(batch.items):[]);
        const match=removing?batch&&!batch.incomplete&&samePins(batch.items,rows)&&rows.every(row=>!active.has(row.pin)):
          rows.every(row=>active.has(row.pin)&&!contents.has(row.pin))&&(!archive.warnings.length||!!batch);
        if(sheet.open) close();
        if(!match){
          feedback(error||'Could not verify the whole change. Review Library and Deleted graphs.');
        }else{
          feedback(removing?'Moved '+describe(rows)+' to Deleted graphs.':'Restored '+describe(rows)+'.',removing?batch:null);
        }
        if(!removing&&document.activeElement===$('graphSearch')) return;
        const focus=$('graphRows').querySelector('[aria-selected="true"]')||$('graphSearch');
        focus.focus({preventScroll:true});
      }catch(_){
        if(!alive()) return;
        if(sheet.open) close();
        $('graphSearch').focus({preventScroll:true});
        feedback('The result is unknown. Reopen Library and check Deleted graphs before trying again.');
      }finally{
        busy=false;
        for(const c of controls) if(c.isConnected) c.disabled=false;
      }
    }
    click('deleteGraph',review);
    click('deletedGraphs',browse);
  }
  return {attach};
})();
