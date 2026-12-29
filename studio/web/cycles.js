'use strict';
// Local versions are immutable. The origin pin, not a display name, identifies an update.
const CycleEditor=(()=>{
  let branch=null, generation=0, versions=new Map();
  const sinks=g=>g.nodes.filter(n=>!g.edges.some(e=>e.from===n.id));
  const outputOf=g=>{const ends=sinks(g);return ends.length===1?ends[0].out:'object';};
  function ports(n,g=graph){
    const child=pinned(n)?g.packages[n.config.pin]:null;
    return child?{ins:child.nodes.filter(k=>k.kind==='input'),outs:sinks(child)}:{ins:[],outs:[]};
  }
  function wireType(e,g=graph){
    const source=node(e.from,g);
    return e.outlet?ports(source,g).outs.find(o=>o.id===e.outlet)?.out:source?.out;
  }
  const next=n=>!snapshot&&pinned(n)?versions.get(n.config.pin)?.at(-1):null;
  function refresh(){
    const scope=epoch, seq=++generation;
    if(snapshot) return;
    const pins=Object.keys(graph.packages);
    if(!pins.length) return;
    api('updates',{pins}).then(({updates})=>{
      if(scope!==epoch||seq!==generation) return;
      let change=false;
      for(const [pin,list] of Object.entries(updates)){
        if(!same(versions.get(pin)||[],list)) change=true;
        versions.set(pin,list);
      }
      if(change){
        draw();
        if(pinned(current())&&!$('panel').contains(document.activeElement)&&!branch) renderPanel();
      }
    }).catch(error=>{if(scope===epoch) notify(error.message);});
  }
  function describe(p){
    const list=values=>Object.entries(values).map(([k,v])=>`<div class="io"><code>${esc(k)}</code><small>${esc(v)}</small></div>`).join('');
    return `<div class="interfaces"><div><h3>Inputs</h3>${list(p.inputs)}</div><div><h3>Outputs</h3>${list(p.outputs)}</div></div>`;
  }
  function summary(n){
    const updates=next(n), pc=ports(n);
    const interfaceInfo=pinned(n)?`<div class="portSummary">${pc.ins.length} in · ${pc.outs.length} out</div>`:'';
    return `${updates&&!locked?button('reviewUpdate','Review update · v'+updates.version,'updateAction'):''}${interfaceInfo}`;
  }
  function mount(n){
    if($('reviewUpdate')) click('reviewUpdate',()=>review(n,next(n).pin));
    if($('extractCycle')) click('extractCycle',()=>begin(n.id));
  }
  function begin(id){
    if(locked||saving||!node(id)) return;
    document.activeElement?.blur();
    if(!node(id)) return;
    const reachable=new Set([id]);
    for(let i=0;i<graph.nodes.length;i++){
      const prior=reachable.size;
      for(const e of graph.edges) if(reachable.has(e.from)) reachable.add(e.to);
      if(prior===reachable.size) break;
    }
    const keys=graph.nodes.filter(n=>reachable.has(n.id)&&n.kind!=='input').map(n=>n.id);
    if(!keys.length) throw Error('Connect a step after this input before making a Cycle.');
    branch={id,keys:new Set(keys),name:node(id).label.slice(0,103)+' branch'};
    selection=id;tab='inspect';pending='';
    render();
    $('cycleName').focus();$('cycleName').select();
  }
  function panel(){
    if(!branch||locked) return false;
    $('panel').innerHTML=`<div class="kicker">New Cycle</div><h2>Package a branch</h2>
      <p>Choose the steps to move. Run inputs stay in the parent. Their values flow into the Cycle.</p>
      ${field('cycleName','Cycle name',branch.name)}
      <div class="row"><h3 class="grow" id="stepCount"></h3>${button('chooseAll','All','')}${button('chooseNone','Clear','')}</div>
      <div class="branchList" role="group" aria-label="Steps to package">${graph.nodes.filter(n=>n.kind!=='input').map(n=>
        `<label><input type="checkbox" data-member="${esc(n.id)}" ${branch.keys.has(n.id)?'checked':''}><span>${esc(n.label)}<small>${esc(n.id)} · ${esc(n.kind)}</small></span></label>`).join('')}</div>
      <div class="row wrap">${button('cancelBranch','Cancel','')}<span class="grow"></span>${button('previewCycle','Preview Cycle','primary')}</div>`;
    const count=()=>{
      $('stepCount').textContent=branch.keys.size+' selected';
      $('previewCycle').disabled=!branch.keys.size||!branch.name.trim();
      draw();
    };
    $('cycleName').oninput=e=>{branch.name=e.target.value;count();};
    const inputs=[...$('panel').querySelectorAll('[data-member]')];
    const change=()=>{branch.keys=new Set(inputs.filter(x=>x.checked).map(x=>x.dataset.member));count();};
    for(const el of inputs) el.onchange=change;
    for(const [id,chosen] of [['chooseAll',true],['chooseNone',false]]) click(id,()=>{inputs.forEach(x=>x.checked=chosen);change();});
    count();
    click('previewCycle',preview);
    click('cancelBranch',()=>{branch=null;render();focusSelection();});
    return true;
  }
  function toggle(id){
    if(!branch) return false;
    if(node(id)?.kind==='input'){notify('Run inputs stay in the parent.');return true;}
    if(branch.keys.has(id)) branch.keys.delete(id); else branch.keys.add(id);
    const top=$('panel').scrollTop;
    render();$('panel').scrollTop=top;
    return true;
  }
  async function preview(){
    const current=branch,scope=epoch,rev=revision;
    const args={graph:copy(graph),selected:[...branch.keys],name:branch.name.trim()};
    const sameScope=()=>current===branch&&scope===epoch&&rev===revision&&same(graph,args.graph)&&
      same([...branch.keys],args.selected)&&branch.name.trim()===args.name;
    let report;
    try{report=await api('extract-preview',args);}
    catch(error){
      if(sameScope()){
        modal('Adjust the branch','<p class="bad">'+esc(error.message)+'</p>'+button('adjustCycle','Back to selection'));
        click('adjustCycle',closeModal);
      }
      return;
    }
    if(!sameScope()) return;
    const child=report.graph.packages[report.pin];
    modal('Save a reusable Cycle',`<div class="kicker">Private on this Mac · v1.0.0</div>
      <h2>${esc(child.name)}</h2><p>${report.steps} steps will become one pinned node in <b>${esc(graph.name)}</b>.</p>
      ${describe(report.ports)}
      <p>${report.effects.length?'Requests inference when run.':'Runs without inference.'} Saving grants no permissions.</p>
      <details><summary>Steps and exact definition</summary>${showData(child)}</details>
      <p>Undo restores this parent. The new Cycle remains in Graphs for reuse.</p>
      <div class="row wrap">${button('adjustCycle','Edit selection','')}<span class="grow"></span>${button('createCycle','Save & collapse','primary')}</div>`);
    click('adjustCycle',closeModal);
    click('createCycle',async()=>{
      if(!sameScope()) throw Error('The graph changed. Preview the branch again.');
      const button=$('createCycle');
      button.disabled=true;
      saving=true;renderChrome();
      try{
        const created=await api('extract-save',{...args,preview:report.preview});
        remember(child,created.pin);
        if(button!==$('createCycle')||!$('modal').open||!sameScope()) return notify('Cycle saved separately. The parent is unchanged.');
        closeModal();branch=null;
        edit(()=>{graph=created.graph;selection=created.id;});
        focusSelection();
        notify('Saved v1.0.0. Save the parent to keep its pin.');
      }finally{saving=false;button.disabled=false;renderChrome();}
    });
  }
  function remember(child,digest){
    if(!savedPins.includes(digest)){library.push(copy(child));savedPins.push(digest);}
  }
  function editNext(){
    if(!locked||snapshot||!parents.length||parents.at(-1).locked) return;
    const pin=node(parents.at(-1).selection,parents.at(-1).graph).config.pin;
    if(versions.get(pin)?.length) throw Error('A later version already exists. Review it in the parent first.');
    edition=copy(graph);
    graph=copy(graph);
    const [major,minor,patch]=graph.version.split('.').map(Number);
    graph.version=major+'.'+minor+'.'+(patch+1);
    locked=false;saved='';past=[];future=[];
    switchScope();
    notify('Editing v'+graph.version+'. Save to offer an update. Existing pins stay unchanged.');
  }
  function changedVersion(child,pin,prior){
    remember(child,pin);
    edition=null;locked=true;past=[];future=[];
    versions.set(prior,[{pin,version:child.version}]);
    switchScope();
    notify('Version saved. Return to the parent to review the update.');
  }
  function issuesFor(e){
    if(!e) return '';
    if(e.outlet&&!wireType(e)) return 'Output '+e.outlet+' is missing';
    if(wireType(e)!==e.type) return 'Expected '+e.type+' · received '+wireType(e);
    const ins=ports(node(e.to)).ins;
    if(ins.length>1&&!ins.some(p=>p.id===e.port&&p.out===e.type)) return 'Check Cycle input '+e.port;
    if(ins.length===1&&ins[0].out!==e.type) return 'Expected '+ins[0].out;
    return repair?.conflicts?.find(item=>item.to===e.to&&item.port===e.port)?.message||'';
  }
  function selectOutlet(wire){
    const values=ports(node(wire.from)).outs;
    if(!values.length||node(wire.from).kind!=='cycle') return '';
    const current=wire.outlet||'';
    const options=[['','Whole result · '+node(wire.from).out],...values.map(n=>[n.id,n.id+' · '+n.out])];
    if(current&&!options.some(([id])=>id===current)) options.push([current,current+' · missing']);
    return `<label>Source output<select id="outlet">${options.map(([id,label])=>
      `<option ${current===id?'selected':''} value="${esc(id)}">${esc(label)}</option>`).join('')}</select></label>`;
  }
  async function review(n,pin){
    const scope=epoch,rev=revision;
    const result=await api('update-preview',{graph,id:n.id,pin});
    if(scope!==epoch||rev!==revision||locked) return;
    const old=graph.packages[result.previous],candidate=result.graph.packages[pin];
    const chain=versions.get(result.previous)||[];
    const problems=result.conflicts.map(item=>{const e=graph.edges[item.index];return {...item,port:e.port,from:e.from,to:e.to};});
    const verdict=result.error?`<div class="broken"><b>Repair needed</b><p>${esc(result.error)}</p>
      ${problems.map(i=>`<p>${esc(i.from+' → '+i.to+'.'+i.port+' · '+i.message)}</p>`).join('')}</div>`:
      '<p class="fitNotice">The parent passes validation with this version.</p>';
    modal('Review Cycle update',`<div class="kicker">${esc(n.id)} · only this instance</div>
      <h2>${esc(old.name)}</h2><div class="row wrap"><b>v${esc(result.fromVersion)} → v${esc(result.toVersion)}</b>
      ${chain.length>1?field('chooseVersion','Update to',pin,chain.map(v=>v.pin)):''}</div>
      ${verdict}${result.changes.length?'<div class="broken">'+result.changes.map(x=>'<p>'+esc(x)+'</p>').join('')+
        '<label><input type="checkbox" id="acceptPorts"> I checked how these values will be used</label></div>':''}<div class="comparePorts"><div>Current${describe(result.before)}</div><div>Proposed${describe(result.after)}</div></div>
      <p>Requested effects · ${esc(result.priorEffects.join(', ')||'none')} → ${esc(result.effects.join(', ')||'none')}</p>
      <details><summary>Inspect changes and exact pins</summary><pre>${esc(result.previous+'\n'+pin)}</pre>${diff(old,candidate)}
        <h3>Proposed definition</h3>${showData(candidate)}</details>
      <p>Existing runs and other instances keep their pins. You can undo this change.</p>
      <div class="row wrap">${button('cancelUpdate','Keep current','')}<span class="grow"></span>
      ${result.error?button('askRepair','Ask builder…')+button('draftRepair','Edit wiring in draft','primary'):button('applyUpdate','Update this pin','primary')}</div>`);
    $('modal').classList.add('reader');
    if($('chooseVersion')){
      [...$('chooseVersion').options].forEach((o,i)=>o.textContent='v'+chain[i].version);
      $('chooseVersion').onchange=guard(e=>review(n,e.target.value));
    }
    const check=()=>{if(scope!==epoch||rev!==revision||locked||node(n.id)?.config.pin!==result.previous)
      throw Error('The parent changed. Check the update again.');};
    click('cancelUpdate',closeModal);
    if($('acceptPorts')){
      const confirm=$(result.error?'draftRepair':'applyUpdate');
      confirm.disabled=true;
      $('acceptPorts').onchange=e=>{confirm.disabled=!e.target.checked;};
    }
    if(result.error) click('askRepair',()=>{
      check();closeModal();
      if($('intent').value.trim()&&!confirm('Replace the current unsent builder request?')) return;
      $('mode').value='codex';$('mode').onchange();
      builderUpdate={id:n.id,pin};
      $('intent').value='Update '+n.id+' to v'+candidate.version+' ('+pin+'). Repair its connections. Keep all other behavior and approvals. '+result.error;
      $('intent').dispatchEvent(new Event('input'));
      $('intent').focus();
      notify('Review the request before sending. The current pin is unchanged.');
    });
    click(result.error?'draftRepair':'applyUpdate',()=>{
      check();closeModal();
      edit(()=>{
        graph=result.graph;selection=n.id;
        repair=result.error?{id:n.id,error:result.error,conflicts:problems}:null;
      });
      focusSelection();refresh();
      notify(result.error?'Unsaved repair. Select a red connection to edit it.':'Updated to v'+candidate.version+'. Undo to restore the previous pin.');
    });
  }
  function track(){
    if(!repair) return;
    const rev=revision,scope=epoch;
    api('validate',{graph}).then(()=>{
      if(rev!==revision||scope!==epoch||!repair) return;
      repair=null;renderChrome();draw();
      if(!$('panel').contains(document.activeElement)) renderPanel();
      notify('Wiring repaired. The parent passes validation.');
    }).catch(error=>{
      if(rev!==revision||scope!==epoch||!repair) return;
      repair.error=error.message;
      const culprit=repair.error.split(':')[0];
      repair.conflicts=[];
      if(!graph.edges.some(e=>issuesFor(e))) repair.conflicts=graph.edges.filter(e=>e.to===culprit).map(e=>({...e,message:repair.error}));
      if($('repairError')) $('repairError').textContent=repair.error;
      draw();
    });
  }
  function init(){
    for(const el of [$('stage'),$('outline')]){
      el.oncontextmenu=guard(e=>{
        const id=e.target.closest('[data-node]')?.dataset.node;
        if(!id||locked) return;
        e.preventDefault();
        begin(id);
      });
    }
    window.addEventListener('focus',refresh);
  }
  return {init,refresh,outputOf,ports,wireType,summary,mount,begin,panel,toggle,next,editNext,
    changedVersion,issuesFor,selectOutlet,track,remember,review,
    reset:()=>{branch=null;},active:()=>!!branch,chosen:id=>!!branch?.keys.has(id)};
})();
