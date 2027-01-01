'use strict';
// Results come from the recorded top-level ports. A working copy has no approval authority.
const RunOutputs=(()=>{
  const ready=r=>r?.status==='completed'&&!r.needsBaseline&&!r.needsRecovery;
  function skippedEnd(r){
    if(!ready(r)||r.finalOutputs?.length||!r.graph?.nodes||!r.graph.edges) return false;
    const used=new Set(r.graph.edges.map(e=>e.from));
    const ends=r.graph.nodes.filter(n=>!['input','halt'].includes(n.kind)&&!used.has(n.id));
    return ends.length&&ends.every(n=>r.states?.[n.id]?.status==='skipped')?ends[0].id:null;
  }
  function behavior(name,report){
    const flag=report?.runtimeTested;
    if(!/\.html?$/i.test(name)&&typeof flag!=='boolean')return '';
    const claim=flag===true?'The script reports a runtime test. ':
      flag===false?'The script reports no runtime test. ':'';
    return '<small>'+claim+'File evidence alone cannot confirm behavior. Test the controls on this exact version.</small>';
  }
  function collected(r,output){
    const result=r.collectedResult,states=r.states,trace=r.trace;
    const valid=(key,version)=>!!version&&trace[key]?.verified&&
      states[key]?.status==='completed'&&states[key].version===version;
    if(!result||result.output!==output||!valid(output,result.version)||
       !valid(result.collector,result.collectorVersion)||!Array.isArray(result.items)) return '';
    const equal=(a,b)=>a!==undefined&&JSON.stringify(a)===JSON.stringify(b);
    const has=(value,field)=>value!=null&&Object.prototype.hasOwnProperty.call(value,field);
    const wired=(key,w)=>w&&valid(w.source,w.version)&&trace[key].ports?.some(edge=>
      edge.port===w.port&&edge.use==='used'&&edge.source===w.source&&edge.version===w.version);
    // Walk exactly the recorded wires. An equal value at another port has no authority.
    let root=output;
    if(!Array.isArray(result.forwarding)) return '';
    for(const edge of result.forwarding){
      if(!wired(root,edge)||trace[root].forwardPort!==edge.port||
         !equal(states[root].output,states[edge.source].output)) return '';
      root=edge.source;
    }
    if(root!==result.collector) return '';
    function linked(route,item,path,checks){
      if(!Array.isArray(route)||!route.length) return false;
      let key=root;
      const names=[],fields=[];
      for(const edge of route){
        if(!wired(key,edge)) return false;
        const value=states[key].output, input=states[edge.source].output;
        if(!!edge.collected!==!!trace[key].collects||edge.field!==trace[key].selectedField) return false;
        if(edge.collected){
          if(!has(value,edge.port)||!equal(value[edge.port],input)) return false;
          if(!fields.length) names.push(edge.port);
          else if(fields.shift()!==edge.port) return false;
        }else if(edge.field!=null){
          if(!has(input,edge.field)||!equal(value,input[edge.field])) return false;
          fields.unshift(edge.field);
        }else{
          if(!equal(value,input)) return false;
          if(trace[key].checkRule==='text_receipt'&&typeof value==='string')checks.add(key);
          else if(trace[key].forwardPort!==edge.port)return false;
        }
        key=edge.source;
      }
      return key===item.gate&&equal(fields,item.fields)&&names.length>0&&names.join('.')===path;
    }
    const cards=result.items.map((item,i)=>{
      const {gate,source,version,seq,ports,routes,fields}=item;
      const event=r.events[seq-1],checks=new Set();
      if(!valid(gate,version)||trace[gate].kind!=='human'||!valid(source,item.sourceVersion)||
         event?.event!=='approve'||event.seq!==seq||event.node!==gate||event.version!==version||
         !trace[gate].ports?.some(w=>w.use==='used'&&w.source===source&&w.version===item.sourceVersion)||
         !Array.isArray(ports)||!ports.length||!Array.isArray(routes)||routes.length!==ports.length||
         !routes.every((route,j)=>linked(route,item,ports[j],checks))) return '';
      const approved=states[gate].output;
      if(!equal(approved,states[source].output)||!Array.isArray(fields)) return '';
      let value=approved;
      for(const field of fields){
        if(!has(value,field)) return '';
        value=value[field];
      }
      const paths=ports.map(p=>'<bdi>'+esc(p)+'</bdi>').join(', ');
      const sourceLink=button('childSource'+i,'From '+trace[source].label,'quiet');
      const decision=button('childApproval'+i,'Approved at '+trace[gate].label+' · #'+seq,'quiet');
      const files=(item.receipts||[]).map((f,j)=>{
        const check=trace[f.check];
        if(!checks.has(f.check)||!valid(f.check,f.checkVersion)||!valid(f.claim,f.claimVersion)||
            check.checkRule!=='text_receipt'||!item.sha256||check.textSHA256!==item.sha256||
            check.receiptName!==f.name||!check.ports?.some(w=>w.use==='used'&&
              w.source===f.claim&&w.version===f.claimVersion)) return '';
        const read=r.events[f.observation-1];
        const observed=trace[f.claim].kind==='agent'&&f.observation>seq&&read?.seq===f.observation&&read.node===f.claim&&
          read.event==='work-tool'&&read.attempt===states[f.claim].attempts&&
          read.record?.tool==='read_file'&&read.record.ok===true;
        const file='<bdi>'+esc(f.name)+'</bdi>';
        return '<div class="resultFileProof">'+(observed?
          'Working file '+file+' matched at read #'+f.observation+'. Current contents unknown.':
          'The supplied receipt for '+file+' matches the text. No independent file read confirmed.')+
          behavior(f.name)+
          '<div>'+button('childProof'+i+'-'+j,'Comparison · '+check.label,'quiet')+
          button('childRead'+i+'-'+j,observed?'Read · '+trace[f.claim].label:'Receipt · '+trace[f.claim].label,'quiet')+
          '</div></div>';
      }).join('');
      // A Script reports its own activity. A matching record is not an independent file observation.
      const reports=(item.reports||[]).map((f,j)=>{
        const after=r.events[f.seq-1], check=trace[f.check], script=trace[f.node];
        if(!valid(f.node,f.version)||script.kind!=='program'||!valid(f.receipt,f.receiptVersion)||
           trace[f.receipt].kind!=='program'||!valid(f.check,f.checkVersion)||check.checkRule!=='text_receipt'||
           f.seq<=seq||after?.seq!==f.seq||after.event!=='completed'||after.version!==f.version||after.node!==f.node||
           !wired(root,{port:f.port,source:f.node,version:f.version})||
           !wired(f.node,{port:f.stdin,source:gate,version})||
           !check.ports?.some(w=>w.use==='used'&&w.source===f.receipt&&w.version===f.receiptVersion)) return '';
        const report=states[f.node].output, before=states[f.receipt].output;
        if(!before||!report||!equal(report,states[root].output[f.port])||
           !check.textSHA256||check.textSHA256!==before.sha256||check.receiptName!==f.name||
           before.name!==f.name||before.bytesMatch!==true||!equal(states[f.check].output,before.readback)) return '';
        if(!Array.isArray(f.material)||!f.material.length) return '';
        let body=approved;
        for(const key of f.material){
          if(!has(body,key)) return '';
          body=body[key];
        }
        if(!equal(before.readback,body)) return '';
        const matches=report.bytesMatch===true&&['path','bytes','sha256'].every(k=>equal(before[k],report[k]))&&
          ['readback','name'].every(k=>!has(report,k)||equal(before[k],report[k]));
        if(matches!==(f.status==='consistent')) return '';
        const name='<bdi>'+esc(f.name)+'</bdi>';
        const summary=matches?'The script reported a match for '+name+' at #'+f.seq+'.':
          '<strong class="bad">The script report for '+name+' differs from the approved record.</strong>';
        return '<div class="resultFileProof">'+summary+' Studio did not independently check the file.'+
          behavior(f.name,matches?report:null)+
          '<div>'+button('childReport'+i+'-'+j,'Report · '+script.label,'quiet')+
          button('childReceipt'+i+'-'+j,'Earlier check · '+check.label,'quiet')+'</div>'+
          '<details class="resultText"><summary>Approved file details</summary>'+
          '<small>Checked text · <bdi>'+esc(f.material.join('.'))+'</bdi></small>'+
          '<small>Recorded location</small><code dir="auto">'+esc(before.path)+'</code>'+
          '<small>'+esc(before.bytes)+' bytes · SHA-256</small><code>'+esc(before.sha256)+'</code>'+
          '<small>Current contents unknown.</small></details></div>';
      }).join('');
      const sample=typeof value==='string'?value.slice(0,1200):'';
      return '<div class="resultPart"><strong>Approved '+(ports.length===1?'item':'items')+' · '+paths+'</strong>'+
        (fields.length?'<small>Field in the approved record · <bdi>'+esc(fields.join('.'))+'</bdi></small>':'')+
        ((files+reports)||'<small>No local file read confirmed for this item.</small>')+decision+
        '<details class="resultText"><summary>View approved item</summary>'+
        '<small>Approved version <span class="mono">'+esc(version.slice(0,12))+'</span></small>'+sourceLink+
        (sample?'<pre dir="auto" tabindex="0">'+esc(sample)+'</pre>'+
          (value.length>1200?'<small>Excerpt. Open Outputs for the full value.</small>':''):
          '<small>Open Outputs to inspect this value.</small>')+
        (item.sha256?'<small>'+esc(item.bytes)+' bytes · SHA-256</small><code>'+esc(item.sha256)+'</code>':'')+
        '</details></div>';
    }).join('');
    const from=output===root?'':button('resultCollector','Collected by '+trace[root].label,'quiet');
    return cards?'<div class="resultCollection">'+cards+from+'</div>':'';
  }
  function lead(r){
    if(!ready(r)) return '';
    const files=r.finalOutputs||[],sets=reviewed(r);
    if(!files.length) return skippedEnd(r)?'':
      '<p class="resultLead">This run finished without a final output. Inspect the last step for details.</p>';
    const matches=sets.length===1&&files.length===1?sets[0]:null;
    const names=matches?matches.names:files.map(x=>x.name);
    const key=matches?.archive.node||files[0].node;
    const state=r.states[key],info=r.trace[key];
    if(!info?.verified||state?.status!=='completed'||!state.version)
      return '<p class="resultLead bad" role="alert">Studio could not check this result. Refresh the run.</p>';
    const proof=r.resultApprovals?.length===1&&files.length===1?r.resultApprovals[0]:null;
    const gate=proof&&r.states[proof.node],event=proof&&r.events[proof.seq-1];
    const exact=proof&&proof.output===key&&proof.outputVersion===state.version&&
      gate?.status==='completed'&&gate.version===proof.version&&r.trace[proof.node]?.verified&&
      event?.seq===proof.seq&&event.event==='approve'&&event.version===proof.version&&event.node===proof.node;
    const source=files.length===1?button('resultSource','From '+info.label,'quiet'):'';
    const title=names.length===1?esc(names[0]):names.length+' outputs';
    const text=files.length===1&&!matches&&typeof state.output==='string'?state.output:null;
    const preview=text===null?'':'<details class="resultText"><summary>Read text</summary>'+
      '<pre dir="auto" tabindex="0">'+esc(text.slice(0,1200))+'</pre>'+
      (text.length>1200?'<small>Excerpt. Open Outputs for the full file.</small>':'')+'</details>';
    const parts=!exact&&files.length===1&&!matches?collected(r,key):'';
    const decision=exact?button('resultDecision','Approved at '+r.trace[proof.node].label+' · #'+proof.seq,'quiet')+
      (proof.field?'<small>Field in the approved record · <bdi>'+esc(proof.field)+'</bdi></small>':''):
      files.length===1?(parts||'No matching approval confirmed.'):'Check each output for its own decision.';
    const delivery=r.deliveryWarning?'Check the private export receipts. Delivery is unconfirmed.':
      r.deliveryIds?.length?'Private export recorded. Delivery is unconfirmed.':'No delivery confirmed.';
    const exception=r.events.some(e=>e.event==='review-exception');
    const origin=source+(files.length===1?'<small>Result <span class="mono">'+esc(state.version.slice(0,12))+'</span></small>':'');
    const status='<small class="resultDelivery">'+(parts&&delivery==='No delivery confirmed.'?'No external delivery confirmed.':delivery)+'</small>';
    return '<section id="resultLead" class="resultLead" aria-label="Saved result">'+
      '<div class="row wrap"><h3 dir="auto">'+title+'</h3><small>'+(parts?'Collection · ':'')+'v'+esc(r.graph.version)+'</small></div>'+
      (names.length>1?'<small>'+names.slice(0,3).map(n=>'<bdi>'+esc(n)+'</bdi>').join(' · ')+
        (names.length>3?' · '+(names.length-3)+' more':'')+'</small>':'')+
      preview+(parts?status:origin)+'<div>'+decision+'</div>'+
      (exception?'<strong class="bad">The run continued with failed checks.</strong>':'')+
      (parts?origin:status)+
      (typeof snapshot!=='undefined'&&snapshot?.intent?button('resultBack','Back to draft','quiet'):'')+'</section>';
  }
  function actions(r){
    if(!ready(r)) return '';
    const count=r.finalOutputs?.length||0,sets=reviewed(r);
    const total=sets.reduce((n,item)=>n+item.names.length,0);
    const label=total&&sets.length===count?total+(total===1?' file':' files'):count;
    const skipped=skippedEnd(r);
    return (skipped?'<p role="status">No final output on this route. All final steps were skipped.</p>':'')+
      button('runResults',count?'Outputs · '+label:'Outputs','primary')+
      button('jumpEvidence','Private evidence','quiet');
  }
  function row(r,item,i){
    const state=r.states[item.node],info=r.trace[item.node];
    if(!info?.verified||state?.status!=='completed')
      return '<p class="bad">Studio could not verify this result. Reopen the run.</p>';
    const value=item.document?state.output.documents[item.document]:state.output;
    const text=typeof value==='string'&&!item.name.endsWith('.json')?value:json(value);
    const sample=text.length>16000?text.slice(0,16000)+'…':text;
    return '<details class="outputItem"'+(r.finalOutputs.length===1?' open':'')+'><summary>'+
      '<bdi>'+esc(item.name)+'</bdi> <small>'+esc(info.label)+'</small></summary>'+
      '<pre dir="auto" tabindex="0">'+esc(sample)+'</pre>'+
      (text!==sample?'<small>Preview only. The saved file contains the full result.</small>':'')+
      button('outputStep'+i,'Go to step','quiet')+'</details>';
  }
  // Names come from the verified documents operation. Never infer a packet from object keys.
  function renderFiles(host,names,values,scope){
    host.classList.add('resultFiles');
    const count=names.length;
    const entries=[];
    const fragment=document.createDocumentFragment();
    const status=document.createElement('span');
    if(count>6){
      const label=document.createElement('label');
      label.className='fileFilter';
      const search=document.createElement('input');
      search.type='search';
      search.placeholder='Find a file';
      search.setAttribute('aria-label','Find a file by name');
      status.setAttribute('role','status');
      status.textContent=count+' files';
      label.append(search,status);
      fragment.append(label);
      search.oninput=()=>{
        const query=search.value.toLowerCase().trim();
        for(const e of entries) e.row.hidden=!e.name.toLowerCase().includes(query);
        const matches=entries.filter(e=>!e.row.hidden).length;
        status.textContent=matches?matches+' of '+count:'No matches';
      };
      search.onkeydown=event=>{
        if(event.key!=='Enter'||event.isComposing) return;
        event.preventDefault();
        event.stopPropagation();
        const match=entries.find(e=>!e.row.hidden);
        if(match){
          match.row.open=true;
          match.title.focus();
        }
      };
    }
    for(const name of names){
      const index=entries.length;
      const row=document.createElement('details'),title=document.createElement('summary');
      row.className='resultFile';
      title.textContent=name;
      row.append(title);
      const render=()=>{
        if(!row.open||row.childElementCount>1) return;
        const value=values[name],formatted=name.endsWith('.json');
        const body=document.createElement('pre');
        body.tabIndex=0;
        body.dir='auto';
        body.textContent=formatted?json(value):value;
        const controls=document.createElement('div');
        controls.className='row wrap';
        const select=document.createElement('button');
        select.type='button';
        select.className='quiet';
        select.textContent=formatted?'Select formatted text':'Select text';
        select.onclick=()=>{
          body.focus({preventScroll:true});
          const range=document.createRange();
          range.selectNodeContents(body);
          const selection=window.getSelection();
          selection.removeAllRanges();
          selection.addRange(range);
        };
        const hint=document.createElement('small');
        hint.textContent=formatted?'JSON formatted for reading. Saved files keep the original bytes.':'Copy with ⌘C or Ctrl+C. Save the file for exact line breaks.';
        controls.append(select,hint);
        if(typeof DocumentReader!=='undefined'&&!formatted&&typeof value==='string'){
          const prior=scope?.previous?.value?.documents;
          const matched=prior&&Object.hasOwn(prior,name)&&typeof prior[name]==='string';
          DocumentReader.offer(controls,{title:name,value,file:true,stamp:scope?.stamp||'File preview',
            key:scope&&JSON.stringify([...scope.key,index]),
            exit:scope?.exit,previous:matched?{value:prior[name],digest:scope.previous.digest,
              occurrence:scope.previous.occurrence}:null});
        }
        row.append(controls,body);
      };
      row.ontoggle=render;
      row.open=count===1;
      render();
      entries.push({name,row,title});
      fragment.append(row);
    }
    host.replaceChildren(fragment);
  }
  function reviewed(r){
    return (r.reviewedFiles||[]).filter(({archive:a})=>
      (!r.resultApprovals||r.resultApprovals.some(p=>p.node===a.gate&&p.output===a.node&&
        p.version===r.states[a.gate]?.version&&p.outputVersion===r.states[a.node]?.version&&
        r.events[p.seq-1]?.node===a.gate&&r.events[p.seq-1]?.version===p.version&&r.events[p.seq-1]?.event==='approve'))&&
      r.trace[a.gate]?.verified&&r.trace[a.node]?.verified&&
      r.states[a.gate]?.status==='completed'&&r.states[a.node]?.status==='completed'&&
      r.states[a.node]?.output?.sha256===a.sha256&&r.states[a.gate]?.output?.sha256===a.sha256);
  }
  function handoff(r,sets){
    return sets.map(({archive:a,names},i)=>'<section class="reviewedSet">'+
      '<div class="row wrap"><h3 class="grow">Reviewed files · '+names.length+'</h3>'+
      button('reviewShow'+i,'Save files & show in Finder','primary')+'</div>'+
      '<small>Approved at '+esc(r.trace[a.gate].label)+' · ZIP '+esc(a.sha256.slice(0,12))+'</small>'+
      '<div id="resultFiles'+i+'"></div>'+
      '<p>Edit a copy in a private folder on this Mac. Your changes stay separate from the approved ZIP.</p>'+
      '<div role="status" class="fileReceipt" id="reviewReceipt'+i+'"></div>'+
      '<button class="quiet" id="reviewFresh'+i+'" hidden>Save a fresh copy</button></section>').join('');
  }
  function view(r){
    if(!ready(r)) return '';
    const files=r.finalOutputs||[],sets=reviewed(r);
    const folders=files.length?'<p>Edit a copy on this Mac. The saved result stays in Studio. The copy excludes the run log and carries no approval.</p>'+
      '<div class="row wrap">'+button('outputShow','Save & show in Finder','primary')+
      '<button class="quiet" id="outputFresh" hidden>Save a fresh copy</button></div>'+
      '<div role="status" id="outputReceipt"></div>'+
      '<div class="outputItems">'+files.map((item,i)=>row(r,item,i)).join('')+'</div>':
      '<p>No final outputs on this route. Select a step to inspect it.</p>'+
      (skippedEnd(r)?'<p>To stop if a result is missing, select the skipped final step in the editor and choose <strong>Require this result</strong>.</p>':'');
    return '<section id="outputShelf"><bdi>'+esc(r.graph.name)+'</bdi>'+handoff(r,sets)+
      (sets.length?'<details class="rawOutputs"'+(files.length>sets.length?' open':'')+
        '><summary>All final step outputs · '+files.length+'</summary>'+folders+'</details>':folders)+
      (r.approvedBundles?.length?button('goApproved','View reviewed archives','raised'):'')+'</section>';
  }
  function jump(id){
    const el=$(id);
    if(!el) return;
    el.tabIndex=-1;
    el.focus({preventScroll:true});
    el.scrollIntoView({block:'start'});
  }
  async function show(r,fresh,archive=null,i=0){
    const shelf=$('outputShelf'),host=$(archive?'reviewReceipt'+i:'outputReceipt'),
      btn=$(archive?'reviewShow'+i:'outputShow'),copy=$(archive?'reviewFresh'+i:'outputFresh');
    if(!shelf||r!==run||!ready(r)||btn.disabled) return;
    btn.disabled=copy.disabled=true;
    host.textContent='';
    const spinner=globalThis.StudioWait?.start(host,'Checking output files');
    try{
      const data=await api('show-outputs',{id:r.id,digest:r.digest,expected:r.events.at(-1).seq,
        confirmPrivate:true,fresh,...(archive?{archive}:{})});
      if(shelf!==$('outputShelf')||r!==run) return;
      const title=data.created?'Saved a private copy.':data.matches?'Found the saved copy.':
        'The working copy changed. Your edits are untouched.';
      host.innerHTML='<p>'+title+(data.shown?'':' Open this folder manually.')+'</p><pre tabindex="0">'+esc(data.path)+'</pre>';
      btn.textContent=fresh?'Show original copy in Finder':'Show in Finder';
      copy.hidden=false;
    }catch(e){
      if(shelf!==$('outputShelf')||r!==run) return;
      host.textContent=e.message;
      copy.hidden=false;
    }finally{spinner?.stop();btn.disabled=copy.disabled=false;}
  }
  function open(r){
    if(r!==run||!ready(r)) return;
    modal('Outputs',view(r));
    reviewed(r).forEach(({archive,names},i)=>{
      renderFiles($('resultFiles'+i),names,r.states[archive.node].output.documents,{
        stamp:'Approved ZIP · '+archive.sha256.slice(0,12),exit:'Back to outputs',
        key:['approved',r.id,archive.gate,r.states[archive.gate].version,archive.node,archive.sha256]
      });
      click('reviewShow'+i,()=>show(r,false,archive,i));
      click('reviewFresh'+i,()=>show(r,true,archive,i));
    });
    if($('outputShow')){
      click('outputShow',()=>show(r,false));
      click('outputFresh',()=>show(r,true));
    }
    (r.finalOutputs||[]).forEach(({node},i)=>{
      if($('outputStep'+i)) click('outputStep'+i,()=>{
        if(r!==run) return;
        closeModal();seekRun(node);jump('stepPath');
      });
    });
    if($('goApproved')) click('goApproved',()=>{closeModal();jump('approvedBundle0');});
  }
  function bind(r){
    const go=key=>{
      if(r!==run||!key||!r.trace[key]?.verified) return;
      seekRun(key);jump('stepPath');
    };
    if($('resultBack')) click('resultBack',()=>{
      if(r!==run||!snapshot?.intent) return;
      const original=snapshot.intent;
      $('return')?.click();
      if(!snapshot&&$('intent')?.value===original) $('intent').focus();
    });
    if($('resultSource')) click('resultSource',()=>go(reviewed(r)[0]?.archive.node||r.finalOutputs[0].node));
    if($('resultDecision')) click('resultDecision',()=>go(r.resultApprovals[0].node));
    if($('resultCollector')) click('resultCollector',()=>go(r.collectedResult.collector));
    if(Array.isArray(r.collectedResult?.items)) r.collectedResult.items.forEach((item,i)=>{
      const link=(id,key)=>{if($(id)) click(id,()=>go(key));};
      link('childSource'+i,item.source);
      link('childApproval'+i,item.gate);
      item.reports?.forEach((f,j)=>{
        link('childReport'+i+'-'+j,f.node);
        link('childReceipt'+i+'-'+j,f.check);
      });
      item.receipts?.forEach((f,j)=>{
        link('childProof'+i+'-'+j,f.check);
        link('childRead'+i+'-'+j,f.claim);
      });
    });
    if($('runResults')) click('runResults',()=>open(r));
    if($('jumpEvidence')) click('jumpEvidence',()=>jump('runEvidenceHeading'));
  }
  return {lead,actions,bind,view,renderFiles,skippedEnd};
})();
