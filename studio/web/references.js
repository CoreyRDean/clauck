'use strict';
window.SourceReferences=(()=>{
  let pending;
  function picked(id,ticket){
    if(!pending || id!==pending.id) return;
    const target=pending;
    pending=null;
    if(target.root.isConnected) return target.finish(ticket);
  }

  function element(tag,text,cls){
    const node=document.createElement(tag);
    if(text!==undefined) node.textContent=text;
    if(cls) node.className=cls;
    return node;
  }
  function button(text,action){
    const node=element('button',text,'raised');
    node.type='button';
    node.onclick=action;
    return node;
  }
  function check(){
    const node=element('input');
    node.type='checkbox';
    node.autocomplete='off';
    return node;
  }
  function size(bytes){
    return bytes.toLocaleString()+(bytes===1?' byte':' bytes');
  }

  function mount(container,notify){
    const picker=window.webkit?.messageHandlers?.studioSources;
    const root=element('div',undefined,'refFiles');
    const actions=element('div',undefined,'refActions');
    const status=element('p');
    status.setAttribute('role','status');
    const review=element('div');
    const list=element('details');
    const title=element('summary');
    const filter=element('input');
    filter.type='search';
    filter.placeholder='Filter by file name';
    filter.setAttribute('aria-label',filter.placeholder);
    const groups=element('div',undefined,'refGroups');
    list.append(title,filter,groups);
    const count=element('p');
    count.setAttribute('role','status');
    const allow=check();
    const permission=element('label',undefined,'refCheck');
    permission.append(allow,'Allow agents to search and read the selected files for this run.');
    review.append(list,count,permission,element('p','If you approve AI use separately, the model can receive file names and excerpts.'));
    review.hidden=true;
    const reset=button('Clear files',()=>{ if(!frozen) clear(); });
    reset.hidden=true;
    const unavailable='Open Studio on your Mac to choose local files.';
    if(picker) actions.append(button('Choose files or folders…',()=>{
      if(frozen||!root.isConnected||pending?.root.isConnected) return;
      if(checking) invalidate('Choose the files again.');
      const id=crypto.getRandomValues(new Uint32Array(4)).join('-');
      reset.hidden=false;
      pending={root,id,finish(ticket){
        reset.hidden=!draft;
        if(ticket===''){
          notify();
          return;
        }
        if(typeof ticket!=='string'||!/^[0-9a-f]{32}$/.test(ticket)){
          invalidate('Cannot open the selection. Choose the files again.');
          return;
        }
        return preview(ticket);
      }};
      notify();
      if(pending?.id!==id||!root.isConnected) return;
      try{ picker.postMessage({id}); }
      catch{
        if(pending?.id!==id) return;
        pending=null;
        reset.hidden=!draft;
        status.textContent='The file picker is unavailable. Try again.';
        notify();
      }
    }));
    else status.textContent=unavailable;
    actions.append(reset);
    root.append(element('p','Choose up to 8 local files, ZIP archives or folders. A new selection replaces the previous one.'),actions,status,review);
    container.replaceChildren(root);

    const initial=picker?'Choose local sources.':unavailable;
    let serial=0, draft=null, inventory=[], problem=initial;
    let frozen=false, checking=false;
    const selected=new Map();
    function busy(flag){
      frozen=Boolean(flag);
      root.inert=frozen;
      if(!frozen) return;
      if(pending?.root===root){
        pending=null;
        reset.hidden=!draft;
        notify();
      }
      if(checking) invalidate('Choose the files again.');
    }
    function invalidate(message,loading=false){
      if(pending?.root===root) pending=null;
      const current=++serial;
      checking=loading;
      draft=null;
      inventory=[];
      selected.clear();
      problem=message;
      status.textContent=message;
      reset.hidden=!checking;
      allow.checked=false;
      allow.disabled=true;
      review.hidden=true;
      list.open=false;
      groups.replaceChildren();
      filter.value='';
      notify();
      return current;
    }
    function clear(){
      invalidate(initial);
      if(picker) status.textContent='';
    }
    async function preview(ticket){
      const current=invalidate('Checking local files…',true);
      if(current!==serial||frozen||!root.isConnected) return;
      try{
        const result=await api('reference-preview',{ticket});
        if(current!==serial||!root.isConnected) return;
        checking=false;
        if(typeof result?.token!=='string'||!result.token.trim()||
           !Number.isSafeInteger(result.maxSelectedBytes)||result.maxSelectedBytes<0||
           !Array.isArray(result.sources)||result.sources.length<1||result.sources.length>8)
          throw Error('Check the source list again.');
        inventory=result.sources.map((source,index)=>{
          const prefix='S'+(index+1);
          const names=new Set();
          const rows=source.entries.map(entry=>{
            if(typeof entry.name!=='string'||!entry.name||names.has(entry.name)||
               typeof entry.reason!=='string'||!Number.isSafeInteger(entry.bytes)||entry.bytes<0)
              throw Error('Check the source list again.');
            names.add(entry.name);
            return {...entry,id:prefix+'/'+entry.name};
          });
          return {caption:prefix+' · '+source.label,rows};
        });
        draft=result;
        const rows=inventory.flatMap(group=>group.rows);
        const available=rows.filter(row=>row.reason==='').length;
        title.textContent='Choose files · '+available+' available · '+(rows.length-available)+' excluded';
        status.textContent=available?'':'No files are available. Review the exclusions or choose other sources.';
        review.hidden=false;
        render();
        update();
      }catch{
        if(current!==serial||!root.isConnected) return;
        invalidate('Cannot check the files. Choose them again.');
      }
    }
    function describeSelection(){
      const total=Array.from(selected.values()).reduce((sum,n)=>sum+n,0);
      count.textContent=selected.size+' selected · '+size(total);
      const query=filter.value.toLowerCase();
      if(query){
        const hidden=Array.from(selected.keys()).filter(id=>!id.slice(id.indexOf('/')+1).toLowerCase().includes(query)).length;
        if(hidden) count.textContent+=' · '+hidden+' hidden by filter';
      }
      return total;
    }
    function update(){
      if(frozen||!draft||!root.isConnected) return;
      const total=describeSelection();
      const over=total>draft?.maxSelectedBytes;
      allow.disabled=!selected.size||over;
      problem=!selected.size?'Select files to share.':!allow.checked?'Approve search and read access.':'';
      if(over){
        problem='Select fewer files. The combined limit is '+size(draft.maxSelectedBytes)+'.';
        status.textContent=problem;
      }else if(draft&&inventory.some(group=>group.rows.some(row=>!row.reason))){
        status.textContent='';
      }
      notify();
    }
    function select(rows,checked){
      if(frozen||!draft) return;
      allow.checked=false;
      for(const row of rows){
        if(row.reason!=='') continue;
        if(checked) selected.set(row.id,row.bytes);
        else selected.delete(row.id);
      }
      update();
    }
    function render(){
      groups.replaceChildren();
      groups.scrollTop=0;
      const query=filter.value.toLowerCase();
      for(const {caption,rows} of inventory){
        const matches=rows.filter(row=>row.name.toLowerCase().includes(query));
        if(!matches.length&&query) continue;
        const eligible=matches.filter(row=>row.reason==='');
        const section=element('div',undefined,'refGroup');
        const all=check();
        const heading=element('label',undefined,'refCheck');
        heading.append(all,element('bdi',caption));
        const action=query?'Select all matches':'Select all available';
        all.setAttribute('aria-label',action+' in '+caption);
        all.disabled=!eligible.length;
        heading.append(element('span',action+' ('+eligible.length+')'));
        section.append(heading);
        const checks=[];
        function sync(){
          const n=eligible.reduce((sum,row)=>sum+Number(selected.has(row.id)),0);
          all.checked=n>0&&n===eligible.length;
          all.indeterminate=n>0&&n<eligible.length;
        }
        sync();
        all.onchange=()=>{
          if(!all.isConnected||all.disabled) return;
          select(eligible,all.checked);
          for(const box of checks) box.checked=all.checked;
          sync();
        };
        let offset=0;
        const more=button('Show more files',()=>appendPage(true));
        function appendPage(focus){
          const page=matches.slice(offset,offset+80);
          more.remove();
          const start=section.childElementCount;
          for(const row of page){
            const item=element('label',undefined,'refCheck');
            const box=check();
            box.disabled=row.reason!=='';
            box.checked=selected.has(row.id);
            box.onchange=()=>{
              if(!box.isConnected||box.disabled) return;
              select([row],box.checked);
              sync();
            };
            if(!box.disabled) checks.push(box);
            const name=element('bdi',row.name);
            if(box.disabled) name.append(element('span','Excluded · '+row.reason));
            item.append(box,name,element('span',size(row.bytes)));
            section.append(item);
          }
          offset+=page.length;
          if(offset<matches.length) section.append(more);
          if(focus){
            const first=section.children[start];
            first.tabIndex=-1;
            first.focus();
          }
        }
        appendPage(false);
        groups.append(section);
      }
      if(!groups.childElementCount) groups.append(element('p','No matching files.'));
    }
    filter.oninput=()=>{
      render();
      describeSelection();
    };
    filter.onkeydown=event=>{
      if(event.key==='Enter') event.preventDefault();
    };
    allow.onchange=update;
    function value(){
      if(pending?.root===root) return {problem:'Finish choosing files.'};
      if(!root.isConnected||problem||!draft||allow.disabled||!allow.checked||!selected.size)
        return {problem:problem||'Check the files again.'};
      return {problem:'',token:draft.token,selected:Array.from(selected.keys()).sort()};
    }
    return {value,clear,busy};
  }
  return {mount,picked};
})();
