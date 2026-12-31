'use strict';
(()=>{
  const theme=document.getElementById('theme'),page=document.documentElement;
  theme.onclick=()=>{
    const light=page.dataset.theme!=='light';
    page.dataset.theme=light?'light':'dark';
    theme.title=light?'Use dark colors':'Use light colors';
    theme.setAttribute('aria-label',theme.title);
  };
  const note=document.getElementById('storeNotice'),inventory=window.clauckPackages;
  const initial=location.hash.slice(1);
  const missing=initial&&initial!=='main'&&!inventory.items.some(r=>r.digest===initial);
  if(missing){
    note.hidden=false;
    note.textContent='That version is unavailable here. Choose an example below to inspect it.';
  }
  let first=true;
  window.ClauckShelf.mount(document.getElementById('shelf'),inventory,{
    initial,
    // A file viewer may treat sibling files as different origins and ignore
    // the download attribute. Save the exact reviewed bytes in that mode.
    download:r=>location.protocol==='file:'?'data:application/json;charset=utf-8,'+encodeURIComponent(r.fileText):r.file,
    selected(r){
      if(!r||!r.digest)return;
      if(first){first=false;if(!initial||missing||initial==='main')return;}
      note.hidden=true;
      if(location.hash.slice(1)!==r.digest){
        try{history.replaceState(null,'','#'+r.digest);}catch{/* Some offline viewers disable URL changes. */}
      }
    }
  });
})();
