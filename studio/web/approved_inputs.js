// Only a deliberate window action reads other runs. Display text never becomes instruction or HTML.
globalThis.ApprovedInputs=(()=>{
  const bytes=n=>n.toLocaleString()+' '+(n===1?'byte':'bytes');
  const date=row=>new Date(row.when*1000).toLocaleString();
  const title=row=>esc(row.name)+' · v'+esc(row.version);
  const short=row=>esc(row.id.slice(0,10));
  const warning=row=>row.exception?'<p class="approvedWarning">An earlier review continued with failed checks. The recorded approval still applies only to this version.</p>':'';

  function slot(n,i,collections){
    if(n.out!=='text'||Object.hasOwn(collections||{},n.id))return '';
    return '<button type="button" class="approvedChoose" id="selectApproved'+i+'" aria-expanded="false" '+
      'aria-controls="approvedPanel'+i+'" aria-label="Use approved text for '+esc(n.label)+'">Use approved text…</button>';
  }

  function bind(i,entry,file,options,fields,update){
    const open=$('selectApproved'+i);
    if(!open||!options)return null;
    const field=$('value'+i),parent=$('fileInput'+i);
    const pane=document.createElement('section'),receipt=document.createElement('div');
    pane.id='approvedPanel'+i;
    pane.className='approvedPanel';
    pane.setAttribute('aria-label','Approved text for '+entry.label);
    receipt.id='approvedReceipt'+i;
    receipt.className='approvedReceipt';
    receipt.setAttribute('role','status');
    receipt.hidden=pane.hidden=true;
    parent.append(receipt,pane);
    fields.push(open);
    let seq=0,selected=null,rows=[],partial=false,lastQuery='',index=0,filter='',shown=null;
    const live=k=>seq===k&&field.isConnected&&$('modal').open&&!field.disabled&&!pane.hidden;
    const current=()=>!selected||same(selected.route,options.destination());
    function focus(el,top=false){
      if(!el?.isConnected)return;
      el.focus({preventScroll:true});
      if(top)pane.scrollIntoView({block:'start'});
      else el.scrollIntoView({block:'nearest'});
    }
    function renderReceipt(){
      receipt.hidden=!selected;
      receipt.replaceChildren();
      open.textContent=selected?'Change source…':'Use approved text…';
      if(!selected)return;
      const row=selected.record;
      receipt.innerHTML='<div><strong>From '+title(row)+'</strong>'+
        '<small>Run '+short(row)+' · '+bytes(row.bytes)+' · '+esc(row.decision.label)+
        ' · Approval #'+row.decision.seq+'</small>'+
        (row.exception?'<small class="approvedWarning">This run continued with failed checks.</small>':'')+
        '<small>Editing separates this input from the approved version.</small></div>'+
        '<button type="button" class="raised">Keep as plain text</button>';
      receipt.querySelector('button').onclick=()=>{
        if(field.disabled)return;
        clear();
        update();
        focus(field);
      };
    }
    function close(restore=true){
      ++seq;
      shown=null;
      rows=[];
      pane.hidden=true;
      pane.replaceChildren();
      open.setAttribute('aria-expanded','false');
      if(restore)focus(open);
    }
    function clear(){
      if(pane.hidden&&!selected)return;
      close(false);
      selected=null;
      renderReceipt();
    }
    function shell(heading,html){
      pane.innerHTML='<div class="approvedTop"><h4 tabindex="-1">'+esc(heading)+'</h4>'+
        '<button type="button" data-close>Cancel</button></div>'+html;
      pane.querySelector('[data-close]').onclick=()=>{close();update();};
    }
    function message(text,error=false,move=true){
      shell('Approved text','<p role="status"></p>'+(error?'<button type="button" class="raised" data-again>Try again</button>':''));
      pane.querySelector('p').textContent=text;
      if(error)pane.querySelector('[data-again]').onclick=load;
      if(move)focus(pane.querySelector('h4'));
    }
    function list(restore=false,move=true){
      ++seq;
      shell('Choose a result','<p>Studio checks the approval and final text when you select a run from this Mac.</p>'+
        (partial?'<p class="approvedWarning">Some saved runs could not be checked. Close and reopen this list to refresh it.</p>':'')+
        (rows.length?'<input type="search" aria-label="Filter approved results" placeholder="Find a Cycle, Cog or run ID">'+
        '<p class="approvedCount" role="status"></p><div class="approvedRows"></div><div class="approvedPages"></div>':
        '<p class="approvedEmpty">No matching results. Choose a run where a person approved the final text or an object containing the exact text field.</p>'));
      if(!rows.length){if(move)focus(pane.querySelector('h4'));return;}
      const query=pane.querySelector('input');
      query.value=lastQuery;
      function draw(){
        filter=query.value.trim().toLocaleLowerCase();
        const choices=rows.filter(r=>[r.name,r.label,r.decision.label,r.id,r.version,r.producer.label,r.sha256]
          .some(s=>s.toLocaleLowerCase().includes(filter)));
        const count=choices.length;
        const n=4;
        if(index>=count)index=0;
        pane.querySelector('.approvedCount').textContent=!count?'No matching versions. Try another name.':
          (index+1)+'–'+Math.min(count,index+n)+' of '+count+' · Most recent first';
        const results=pane.querySelector('.approvedRows');
        results.replaceChildren();
        for(const r of choices.slice(index,index+n)){
          const item=document.createElement('button');
          item.type='button';
          item.dataset.row=r.id;
          item.innerHTML='<span><strong>'+title(r)+'</strong><small>'+esc(r.label)+' · '+bytes(r.bytes)+
            '</small><small>'+esc(date(r))+' · Run '+short(r)+'</small>'+
            (r.exception?'<small class="approvedWarning">Continued with failed checks</small>':'')+'</span><b>Review ›</b>';
          item.onclick=()=>{lastQuery=query.value;preview(r);};
          results.append(item);
        }
        const pages=pane.querySelector('.approvedPages');
        pages.replaceChildren();
        for(const [label,to] of [['Previous',index-n],['Next',index+n]]){
          if(to<0||to>=count)continue;
          const b=document.createElement('button');
          b.type='button';b.textContent=label;
          b.onclick=()=>{index=to;draw();focus(results.querySelector('button'));};
          pages.append(b);
        }
      }
      query.oninput=()=>{index=0;draw();};
      draw();
      const active=restore&&shown?pane.querySelector('[data-row="'+shown+'"]'):null;
      if(move)focus(active||query,!active);
    }
    function review(data,route,stamp,move){
      const {record:r,text,selection}=data;
      const replace=file.raw()!==''&&file.raw()!==text;
      shell('Review the exact text',
        '<p><strong>'+title(r)+'</strong> · '+esc(r.label)+'</p>'+
        '<p>'+esc(r.decision.label)+' · Approval #'+r.decision.seq+
        (r.decision.field?' · Field “'+esc(r.decision.field)+'”':'')+'</p>'+warning(r)+
        '<div class="approvedTop"><strong>'+bytes(r.bytes)+' · UTF-8</strong><small>'+esc(date(r))+'</small></div>'+
        '<pre tabindex="0" aria-label="Full approved text" dir="auto"></pre>'+
        '<details><summary>Source and version</summary><dl>'+
        [['Run',r.id],['Cycle version',r.version],['Cycle digest',r.digest],
         ['Source Cog',r.producer.label+' · '+r.producer.node],['Source version',r.producer.version],
         ['Decision version',r.decision.version],['Output version',r.outputVersion],['Text SHA-256',r.sha256],
         ...(r.parent?[['Earlier run',r.parent.run]]:[])].map(([k,v])=>'<dt>'+esc(k)+'</dt><dd>'+esc(v)+'</dd>').join('')+
        '</dl><small>The byte count and digest describe the saved text. They do not verify a separate file, its behavior or delivery.</small></details>'+
        '<p>Only the text goes into <strong>'+esc(entry.label)+'</strong>. Choose access for the new run. Earlier approvals and permissions stay with the original run.</p>'+
        (replace?'<p class="approvedWarning">This replaces the current input.</p>':'')+
        '<div class="approvedTop"><button type="button" data-back>Back to results</button>'+
        '<button type="button" class="primary" data-use>'+(replace?'Replace input':'Use this text')+'</button></div>');
      pane.querySelector('pre').textContent=text;
      pane.querySelector('[data-back]').onclick=()=>list(true);
      pane.querySelector('[data-use]').onclick=()=>{
        if(!live(stamp))return;
        if(!same(route,options.destination()))return message('The Cycle changed. Review the source again.',true);
        close(false);
        selected={record:r,selection,route};
        renderReceipt();
        options.changed();
        file.accept(text);
        focus(field);
      };
      if(move)focus(pane.querySelector('h4'),true);
    }
    // Responses must not interrupt someone editing a different input.
    const hasFocus=()=>pane.contains(document.activeElement);
    async function preview(r){
      const k=++seq,route=options.destination();
      shown=r.id;
      message('Checking the saved version…');
      try{
        const data=await api('approved-text',{id:r.id,revision:r.revision,target:entry.id,...route});
        if(!live(k))return;
        if(data.record.revision!==r.revision||typeof data.text!=='string'||!same(route,options.destination()))
          throw Error('The selected version changed. Review it again.');
        review(data,route,k,hasFocus());
      }catch(e){if(live(k))message(e.message,true,hasFocus());}
    }
    async function load(){
      if(field.disabled)return;
      file.stopReading();
      const k=++seq;
      pane.hidden=false;
      open.setAttribute('aria-expanded','true');
      lastQuery='';index=0;
      message('Looking for approved results on this Mac…');
      update();
      try{
        const data=await api('approved-text',{});
        if(!live(k))return;
        rows=data.matches;partial=data.incomplete;list(false,hasFocus());
      }catch(e){if(live(k))message(e.message,true,hasFocus());}
    }
    pane.addEventListener('keydown',e=>{
      if(e.key==='Escape'){
        e.stopPropagation();e.preventDefault();
        close();update();
      }
    });
    open.onclick=()=>pane.hidden?load():(close(),update());
    return {clear,close:()=>close(false),selection:()=>selected?.selection,
      problem:()=>!pane.hidden?'Choose a result or cancel the selection.':!current()?'Review the approved text for this version of the Cycle.':'',
      focus:()=>focus(pane.hidden?open:pane.querySelector('h4'))};
  }
  return {slot,bind};
})();
