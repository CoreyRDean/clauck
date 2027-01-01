'use strict';
// Render only text from the run. A matching inventory checks the files in
// this submission. It cannot establish that the author selected every file.
const Evidence=(()=>{
  function documents(value){
    return `<p class="caps">Owner request</p><div class="document">${esc(value.ownerRequest)}</div>
      <p>${value.units.length} sources match the supplied inventory. Check for omissions.</p>
      <div class="archive"><span class="caps">Measured inventory SHA-256</span><div class="mono">${esc(value.inventorySHA)}</div>
      ${value.expectedInventorySHA?'<p>Expected SHA-256 recorded in this input</p><div class="mono">'+esc(value.expectedInventorySHA)+'</div>':
        '<p>The input includes no separate expected digest. Check for a pin on the source check.</p>'}
      ${value.scope?'<p>Input note · '+esc(value.scope)+'</p>':''}</div>
      ${value.units.map((u,i)=>`<details class="sourceDoc"><summary>${i+1} · ${esc(u.name)} · ${new TextEncoder().encode(u.text).length} bytes</summary>
        <div class="document">${esc(u.text)}</div><div class="mono">SHA-256 ${esc(u.sha256)}</div></details>`).join('')}
      <details><summary>Full input with inventory</summary>${showData(value)}</details>`;
  }
  function originals(items){
    return items.map(input=>`<article class="originalUnit"><h3>${esc(input.label)}</h3>
      <p class="mono">${esc(input.key)} · ${esc(input.digest.slice(0,12))}</p>
      ${input.collection?documents(input.value):documentView(input.value)}
      <details><summary>Source record</summary>${showData({sha256:input.digest,version:input.version})}</details></article>`).join('');
  }
  function changes(view){
    const previous=view.previous;
    const record=v=>v!==null&&!Array.isArray(v)&&typeof v==='object'?v:{value:v};
    const before=record(previous.value),after=record(view.candidate);
    const keys=[...new Set([...Object.keys(before),...Object.keys(after)])];
    const changed=keys.filter(k=>!same(before[k],after[k])||Object.hasOwn(before,k)!==Object.hasOwn(after,k));
    const field=(obj,k)=>Object.hasOwn(obj,k)?documentView(obj[k]):'<p>Absent</p>';
    return `<p>Revised at <strong>${esc(previous.target)}</strong>. Earlier decisions on this step no longer apply.</p>
      ${previous.note?`<blockquote>${esc(previous.note)}</blockquote>`:''}
      <h3>Changed fields · ${changed.length} of ${keys.length}</h3>
      ${changed.map((k,i)=>`<details class="oldNew" ${i?'':'open'}><summary>${esc(k)}</summary>
        <div class="pair"><div><span class="caps">Previous</span>${field(before,k)}</div>
        <div><span class="caps">Current</span>${field(after,k)}</div></div></details>`).join('')}
      <details><summary>Previous · ${esc(previous.digest.slice(0,12))} · ${esc(previous.oldStatus)}</summary>
        <p class="mono">SHA-256 ${esc(previous.digest)}</p>${showData(previous.value)}</details>`;
  }
  function support(items){
    return items.map(s=>'<details><summary>Supporting evidence · '+esc(s.node)+'</summary>'+
      '<p class="mono">Version '+esc(s.version)+'</p>'+documentView(s.value)+'</details>').join('');
  }
  return {documents,originals,changes,support};
})();
