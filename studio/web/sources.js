'use strict';
const Sources=(()=>{
  function controls(n,i,collections){
    if(!Object.hasOwn(collections,n.id)) return '';
    const pin=collections[n.id];
    const modes=pin?['Check against inventory','Prepared JSON']:['Select documents','Check against inventory','Prepared JSON'];
    return `<section class="capture" id="capture${i}">
      <h3>${esc(n.label)}</h3>
      ${field('modeInput'+i,'Input method',modes[0],modes)}
      <div id="selectDocs${i}">
        ${field('request'+i,'What do you want to accomplish?', '',4)}
        <label>Text and Markdown files<input type="file" id="docs${i}" multiple accept=".txt,.md"></label>
        <p>Choose all the originals together. The selection alone cannot detect omitted files.</p>
        <div id="proofBox${i}" class="archive" hidden>
          <label>Original inventory<input type="file" id="inventory${i}" accept=".json,application/json"></label>
          <label>${pin?'Inventory SHA-256 pinned in graph':'Expected inventory SHA-256'}
            <input id="pin${i}" value="${esc(pin)}" ${pin?'readonly':''} spellcheck="false" autocomplete="off"></label>
          <p>Use the full inventory digest kept separately. Studio checks names and bytes. The picker cannot check the original file permissions.</p>
        </div>
        ${button('freeze'+i,'Check selected files')}
        <p id="result${i}" role="status"></p><div id="inspectDocs${i}"></div>
      </div></section>`;
  }
  function bind(i,fields,blocked,update){
    const mode=$('modeInput'+i),raw=$('value'+i),picker=$('docs'+i),request=$('request'+i);
    const result=$('result'+i),preview=$('inspectDocs'+i),freeze=$('freeze'+i);
    const proof=$('proofBox'+i),inventory=$('inventory'+i),pin=$('pin'+i);
    fields.push(mode,picker,request,freeze,inventory,pin);
    const token='files'+i;
    let saved='',serial=0,previous='';
    $('fileInput'+i).before($('capture'+i));
    function invalidate(){
      serial++;
      result.textContent='Check the files to prepare this input.';
      preview.replaceChildren();
      freeze.disabled=false;
      if(mode.value!=='Prepared JSON'){blocked.add(token);raw.value='';}
      update();
    }
    function toggle(){
      const selecting=mode.value!=='Prepared JSON';
      proof.hidden=mode.value!=='Check against inventory';
      $('fileInput'+i).hidden=selecting;
      $('selectDocs'+i).hidden=!selecting;
      serial++;
      freeze.disabled=false;
      if(selecting){
        if(previous==='Prepared JSON') saved=blocked.has(i)?'':raw.value;
        blocked.delete(i);
        invalidate();
      }else{
        raw.value=saved;
        blocked.delete(token);
      }
      previous=mode.value;
      update();
    }
    mode.onchange=toggle;
    request.oninput=picker.onchange=pin.oninput=inventory.onchange=invalidate;
    toggle();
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
        const input={request:request.value,files};
        if(!proof.hidden){
          const selectedInventory=inventory.files[0];
          const expected=pin.value.trim().toLowerCase();
          if(!selectedInventory||!selectedInventory.size||selectedInventory.size>262144)
            throw Error('Choose a Studio inventory JSON file up to 256 KiB.');
          if(!/^[0-9a-f]{64}$/.test(expected)) throw Error('Supply the full expected SHA-256.');
          const bytes=await selectedInventory.arrayBuffer();
          if(!current()) return;
          let text;
          try{text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes);}
          catch{throw Error('Use a UTF-8 inventory.');}
          input.comparison={text,expected};
        }
        const receipt=await api('capture',input);
        if(!current()) return;
        preview.innerHTML=`<details><summary>Review original documents</summary><div class="reading" tabindex="0">${Evidence.documents(receipt.value)}</div></details>
          <details><summary>Review copy · ${esc(receipt.digest.slice(0,12))}</summary><pre>SHA-256 ${esc(receipt.digest)}</pre></details>
          <p>The local Codex route allows 65,536 bytes per prompt including instructions and earlier results. Larger requests will stop without truncation.</p>`;
        result.textContent=(input.comparison?'Inventory matched · ':'Selection only · ')+files.length+(files.length===1?' document · ':' documents · ')+receipt.bytes.toLocaleString()+' bytes · shortened copy rejected';
        raw.value=JSON.stringify(receipt.value);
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
