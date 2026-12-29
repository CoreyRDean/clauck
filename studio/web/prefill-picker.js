'use strict';
// The path input owns the draft. A choice only previews a replacement.
const PrefillPicker=(()=>{
  function mount(input,rows,{label='Initial value',kind=''}={}){
    function add(parent,tag,cls='',text=''){
      const el=document.createElement(tag);
      el.className=cls;
      el.textContent=text;
      if(tag==='button') el.type='button';
      parent.append(el);
      return el;
    }
    const box=document.createElement('details');
    box.className='prefillPicker';
    const summary=add(box,'summary');
    function describe(){
      summary.textContent=label+' · '+(input.value||'Choose a source');
      summary.setAttribute('aria-label',summary.textContent);
    }
    describe();
    const search=add(box,'input');
    search.type='search';
    search.autocomplete='off';
    search.placeholder='Find a name, type or path';
    search.setAttribute('aria-label','Search sources for '+label);
    search.hidden=rows.length<8;
    const status=add(box,'small','prefillStatus');
    status.setAttribute('role','status');
    const options=add(box,'div','prefillOptions');
    const more=add(box,'button','prefillMore raised','Show more sources');
    more.hidden=true;
    const actions=add(box,'div','prefillActions');
    const apply=add(actions,'button','prefillApply primary');
    const clear=add(actions,'button','prefillClear raised','Clear path');
    const caveat=' Values are checked when this step runs.';
    let selected,base,limit;
    function update(){
      const current=input.value;
      apply.textContent=current?'Replace path':'Use path';
      apply.disabled=!selected||selected.path===current;
      clear.disabled=!current;
      if(selected){
        status.textContent='Selected '+selected.path+(kind&&selected.type!==kind?
          ' · Source type is '+selected.type+'. This question expects '+kind+'.':'.')+caveat;
      }
    }
    function render(){
      const query=search.value.trim().toLowerCase();
      const matches=query?rows.filter(row=>[row.label,row.origin,row.path,row.type]
        .some(value=>value.toLowerCase().includes(query))):rows;
      options.replaceChildren();
      more.hidden=matches.length<=limit;
      status.textContent=!rows.length?'No sources listed. Connect an input or enter a path manually.':
        !matches.length?'No matches. Try a different name or path.':
        'Showing '+Math.min(limit,matches.length)+' of '+matches.length+' sources.'+caveat;
      const markers=[];
      for(const row of matches.slice(0,limit)){
        const choice=add(options,'button','prefillChoice');
        const symbol=add(choice,'span','prefillIcon');
        const text=add(choice,'span');
        add(text,'b','',row.label);
        add(text,'small','',row.origin+' · '+row.type);
        add(text,'code','',row.path);
        function mark(){
          const active=selected===row;
          choice.setAttribute('aria-pressed',String(active));
          symbol.innerHTML=icon(active?'check':row.kind==='port'?'input':'list');
        }
        mark();
        choice.onclick=()=>{
          if(!choice.isConnected||!box.open) return;
          selected=row;
          for(const refresh of markers) refresh();
          update();
        };
        markers.push(mark);
      }
      update();
    }
    function reset(){
      describe();
      base=input.value;
      selected=null;
      limit=20;
      if(box.open) render();
      else update();
    }
    function commit(path){
      if(!box.open||!box.isConnected||!input.isConnected||input.disabled||input.readOnly) return;
      if(base!==input.value){reset();return;}
      if(typeof path!=='string'||/[\r\n]/.test(path)||path===base) return;
      input.value=path;
      box.open=false;
      input.dispatchEvent(new Event('input',{bubbles:true}));
      summary.focus();
    }
    // Native toggle events can coalesce when the disclosure closes and reopens.
    summary.onclick=()=>{selected=null;update();};
    box.ontoggle=()=>{search.value='';reset();};
    search.oninput=event=>{event.stopPropagation();reset();};
    more.onclick=()=>{
      const first=limit;
      limit+=20;
      render();
      options.children[first]?.focus();
    };
    apply.onclick=()=>{if(selected) commit(selected.path);};
    clear.onclick=()=>commit('');
    input.addEventListener('input',reset);
    update();
    const field=input.parentElement;
    field.after(box);
    const manual=add(box,'details','prefillManual');
    add(manual,'summary','','Enter a path manually');
    manual.append(field);
    add(manual,'small','','Use /port/key or /port/0. In a key, type ~1 for / and ~0 for ~.');
    return box;
  }
  return {mount};
})();
