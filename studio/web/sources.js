'use strict';
const Sources=(()=>{
  const local='Local references',proof='Check against inventory',prepared='Prepared JSON';
  function controls(n,i,collections={}){
    if(!Object.hasOwn(collections,n.id)) return '';
    const pin=collections[n.id];
    const modes=pin?[proof,prepared]:[local,'Select documents',proof,prepared];
    return `<section class="capture" id="capture${i}">
      <h3>${esc(n.label)}</h3>
      ${field('modeInput'+i,'Input method',modes[0],modes)}
      <div id="sourceQuestion${i}">
        ${field('request'+i,'What do you want to accomplish?', '',4)}
        ${pin?'':'<div id="references'+i+'"></div>'}
        <div id="selectDocs${i}">
          <label>Text and Markdown files<input type="file" id="docs${i}" multiple accept=".txt,.md"></label>
          <p>Studio checks the selected files automatically. To detect missing files, check against an inventory.</p>
          <div id="proofBox${i}" class="archive" hidden>
            <label>Original inventory<input type="file" id="inventory${i}" accept=".json,application/json"></label>
            <label>${pin?'Inventory SHA-256 pinned in graph':'Expected inventory SHA-256'}
              <input id="pin${i}" value="${esc(pin)}" ${pin?'readonly':''} spellcheck="false" autocomplete="off"></label>
            <p>Use the full inventory digest kept separately. Studio checks names and bytes. The picker cannot check the original file permissions.</p>
          </div>
          ${button('freeze'+i,'Check again')}
          <div id="inspectDocs${i}"></div>
        </div>
        <p id="result${i}" role="status"></p>
      </div>
    </section>`;
  }

  function bind(i,fields,update,localFile){
    const mode=$('modeInput'+i),picker=$('docs'+i),request=$('request'+i);
    const result=$('result'+i),preview=$('inspectDocs'+i),freeze=$('freeze'+i);
    const inventory=$('inventory'+i),pin=$('pin'+i),host=$('references'+i);
    fields.push(mode,picker,request,freeze,inventory,pin);
    let timer,serial=0,copy='',problem='',refs;
    function status(message,ready=false){
      problem=ready?'':message;
      result.textContent=message;
      update();
    }
    function refreshReference(){
      if(mode.value!==local) return;
      const issue=!request.value.trim()?'Enter what you want to accomplish.':refs.value().problem;
      status(issue||'Selected files ready for this run.',!issue);
    }
    function invalidate(){
      if(timer!==undefined) clearTimeout(timer);
      timer=undefined;
      serial++;
      copy='';
      preview.replaceChildren();
      freeze.disabled=false;
    }
    async function inspect(){
      invalidate();
      const id=serial;
      const current=()=>freeze.isConnected&&$('modal').open&&serial===id;
      const comparing=mode.value===proof;
      freeze.disabled=true;
      status('Checking the selection…');
      try{
        const receipt=await captureSelection({
          request:request.value,files:picker.files,expected:pin.value,current,
          inventory:comparing?inventory.files[0]||null:undefined
        });
        if(!current()||!receipt) return;
        preview.innerHTML=`<details><summary>Review original documents</summary><div class="reading" tabindex="0">${Evidence.documents(receipt.value)}</div></details>
          <details><summary>Review copy · ${esc(receipt.digest.slice(0,12))}</summary><pre>SHA-256 ${esc(receipt.digest)}</pre></details>
          <p>Codex allows 65,536 bytes per prompt including instructions and earlier results. Larger requests stop without truncation.</p>`;
        copy=JSON.stringify(receipt.value);
        status((comparing?'Inventory matched · ':'Selection only · ')+picker.files.length+
          (picker.files.length===1?' document · ':' documents · ')+receipt.bytes.toLocaleString()+' bytes',true);
      }catch(error){
        if(current()) status(error.message||'Check the selected files again.');
      }finally{if(current()) freeze.disabled=false;}
    }
    function schedule(delay=false){
      invalidate();
      if(mode.value===prepared){status('',true);return;}
      if(mode.value===local){refreshReference();return;}
      if(!request.value.trim()){status('Enter what you want to accomplish.');return;}
      if(!picker.files.length){status('Choose text or Markdown files.');return;}
      if(!delay) return inspect();
      status('Waiting to check the selection…');
      timer=setTimeout(inspect,300);
    }
    function toggle(){
      const native=mode.value===local;
      $('fileInput'+i).hidden=mode.value!==prepared;
      $('sourceQuestion'+i).hidden=mode.value===prepared;
      $('proofBox'+i).hidden=mode.value!==proof;
      $('selectDocs'+i).hidden=native;
      if(host){
        host.hidden=!native;
        if(native&&!refs) refs=SourceReferences.mount(host,refreshReference);
        if(!native) refs?.clear();
      }
      localFile.cancel();
      return schedule();
    }
    mode.onchange=toggle;
    request.oninput=pin.oninput=()=>schedule(true);
    picker.onchange=inventory.onchange=freeze.onclick=()=>schedule();
    toggle();
    return {
      active:()=>mode.value!==prepared,
      raw:()=>mode.value===local?request.value:copy,
      problem:()=>problem,
      focus:()=>{
        if(!request.value.trim()) return request.focus();
        if(mode.value===local) return host.querySelector('button,input:not(:disabled),textarea')?.focus();
        if(mode.value===proof&&picker.files.length) return (inventory.files.length?pin:inventory).focus();
        picker.focus();
      },
      references:()=>mode.value===local?refs.value():null,
      busy:flag=>refs?.busy(flag)
    };
  }

  async function captureSelection({request,files,inventory,expected,current}){
    if(!current()) return;
    if(!request?.trim()) throw Error('Enter what you want to accomplish.');
    const selected=Array.from(files||[]);
    if(!selected.length||selected.length>256)
      throw Error('Select 1–256 text or Markdown files.');
    let total=0;
    const names=new Set();
    for(const file of selected){
      const {name,size}=file;
      if(!/^.+\.(md|txt)$/i.test(name)||/[\/\\\u0000-\u001f\u007f]/.test(name))
        throw Error('Choose .txt or .md files with plain filenames.');
      if(names.has(name)) throw Error('Choose only one file named '+name+'.');
      names.add(name);
      if(!size) throw Error(name+' is empty. Choose a file that contains text.');
      total+=size;
    }
    if(total>2000000) throw Error('The combined review copy must fit in 2 MB.');
    const proof=inventory!==undefined;
    if(proof){
      if(!inventory) throw Error('Choose the original Studio inventory JSON file.');
      if(!inventory.size||inventory.size>262144)
        throw Error('Choose a nonempty Studio inventory up to 256 KiB.');
      expected=(expected||'').trim().toLowerCase();
      if(!/^[0-9a-f]{64}$/.test(expected)) throw Error('Supply the full expected SHA-256.');
    }

    const decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
    async function read(file){
      let bytes;
      try{ bytes=await file.arrayBuffer(); }
      catch{ throw Error('Could not read '+file.name+'. Select it again.'); }
      if(!current()) return;
      if(bytes.byteLength!==file.size) throw Error(file.name+' changed. Select it again.');
      let text;
      try{ text=decoder.decode(bytes); }
      catch{ throw Error('Use UTF-8 text for '+file.name+'.'); }
      if(text.includes('\0')) throw Error(file.name+' contains a null character. Choose a text file.');
      return {bytes,text};
    }

    const input={request,files:[]};
    try{
      for(const file of selected){
        const source=await read(file);
        if(!source||!current()) return;
        const digest=await crypto.subtle.digest('SHA-256',source.bytes);
        if(!current()) return;
        const sha256=Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,'0')).join('');
        input.files.push({name:file.name,text:source.text,sha256});
      }
      if(proof){
        const original=await read(inventory);
        if(!original||!current()) return;
        input.comparison={text:original.text,expected};
      }
      const receipt=await api('capture',input);
      if(current()) return receipt;
    }catch(error){
      if(current()) throw error;
    }
  }
  return {controls,bind};
})();
