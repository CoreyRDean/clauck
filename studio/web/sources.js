'use strict';
const Sources=(()=>{
  function controls(n,i,collections){
    if(!Object.hasOwn(collections,n.id)) return '';
    if(collections[n.id]) return `<p>Use the prepared input for the pinned inventory.</p><pre>${esc(collections[n.id])}</pre>`;
    return `<section class="capture" id="capture${i}">
      <h3>${esc(n.label)}</h3>
      ${field('modeInput'+i,'Input method','Select documents',['Select documents','Prepared JSON'])}
      <div id="selectDocs${i}">
        ${field('request'+i,'What do you want to accomplish?', '',4)}
        <label>Text and Markdown files<input type="file" id="docs${i}" multiple accept=".txt,.md"></label>
        <p>Choose all the originals together. Studio checks the selected files on this Mac. It cannot check for files left out of the selection.</p>
        ${button('freeze'+i,'Check selected files')}
        <p id="result${i}" role="status"></p><div id="inspectDocs${i}"></div>
      </div></section>`;
  }
  function bind(i,fields,blocked,update){
    const mode=$('modeInput'+i),raw=$('value'+i),picker=$('docs'+i),request=$('request'+i);
    const result=$('result'+i),preview=$('inspectDocs'+i),freeze=$('freeze'+i);
    fields.push(mode,picker,request,freeze);
    const token='files'+i;
    let saved='',serial=0, captured='';
    $('fileInput'+i).before($('capture'+i));
    function invalidate(){
      serial++;
      captured='';
      result.textContent='Check the files to prepare this input.';
      preview.replaceChildren();
      freeze.disabled=false;
      if(mode.selectedIndex===0){blocked.add(token);raw.value='';}
      update();
    }
    function toggle(){
      const selecting=mode.selectedIndex===0;
      $('fileInput'+i).hidden=selecting;
      $('selectDocs'+i).hidden=!selecting;
      serial++;
      freeze.disabled=false;
      if(selecting){
        saved=blocked.has(i)?'':raw.value;
        blocked.delete(i);
        raw.value=captured;
        if(!captured) blocked.add(token);
      }else{
        raw.value=saved;
        blocked.delete(token);
      }
      update();
    }
    mode.onchange=toggle;
    request.oninput=picker.onchange=invalidate;
    toggle();
    invalidate();
    click('freeze'+i,async()=>{
      invalidate();
      const id=serial;
      const current=()=>freeze.isConnected&&$('modal').open&&serial===id;
      const selected=[...picker.files];
      if(!request.value.trim()||!selected.length||selected.length>256)
        throw Error('Enter a request and select 1–256 text or Markdown files.');
      if(selected.reduce((sum,f)=>sum+f.size,0)>2000000)
        throw Error('The combined review copy must fit in 2 MB.');
      freeze.disabled=true;
      result.textContent='Checking the selection…';
      const files=[];
      try{
        for(const f of selected){
          const bytes=await f.arrayBuffer();
          if(!current()) return;
          let text;
          try{text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes);}
          catch{throw Error('Use UTF-8 text for '+f.name+'.');}
          const sha256=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
          if(!current()) return;
          files.push({name:f.name,text,sha256});
        }
        const receipt=await api('capture',{request:request.value,files});
        if(!current()) return;
        preview.innerHTML=`<details><summary>Review original documents</summary><div class="reading" tabindex="0">${Evidence.documents(receipt.value)}</div></details>
          <details><summary>Review copy · ${esc(receipt.digest.slice(0,12))}</summary><pre>SHA-256 ${esc(receipt.digest)}</pre></details>
          <p>The local Codex route allows 65,536 bytes per prompt including instructions and earlier results. Larger requests will stop without truncation.</p>`;
        result.textContent=files.length+(files.length===1?' document · ':' documents · ')+receipt.bytes.toLocaleString()+' bytes · shortened copy rejected';
        raw.value=captured=JSON.stringify(receipt.value);
        blocked.delete(token);
        $('error').hidden=true;
        update();
      }catch(e){
        if(current()){
          result.textContent='Input held. Check the selected files and try again.';
          throw e;
        }
      }finally{if(current()) freeze.disabled=false;}
    });
  }
  return {controls,bind};
})();
