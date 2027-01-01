'use strict';
// Local versions are immutable. The origin pin, not a display name, identifies an update.
const CycleEditor=(()=>{
  let branch=null, generation=0, versions=new Map();
  const sinks=g=>g.nodes.filter(n=>n.kind!=='halt'&&!g.edges.some(e=>e.from===n.id));
  const outputOf=g=>{const ends=sinks(g);return ends.length===1?ends[0].out:'object';};
  function ports(n,g=graph){
    const child=pinned(n)?g.packages[n.config.pin]:null;
    return child?{ins:child.nodes.filter(k=>k.kind==='input'),outs:sinks(child)}:{ins:[],outs:[]};
  }
  // Recognize what the wire does. Saved graphs have no extraction history.
  function returnValue(n,g=graph){
    if(n?.kind!=='script'||n.config?.op!=='identity'||n.config.arg!==''||n.config.target) return null;
    const links=g.edges.filter(e=>e.to===n.id||e.from===n.id);
    const [wire]=links;
    if(links.length!==1||wire.to!==n.id||wire.port!=='value'||wire.when!=='always'||wire.type!==n.out) return null;
    const source=g.nodes.find(step=>step.id===wire.from);
    if(source?.kind!=='cycle') return null;
    const child=g.packages?.[source.config?.pin];
    if(!child?.nodes||!child.edges) return null;
    const internal=new Set(child.edges.map(edge=>edge.from));
    const outputs=child.nodes.filter(step=>step.kind!=='halt'&&!internal.has(step.id));
    const output=outputs.find(step=>step.id===n.id);
    if(!output||output.out!==n.out||source.out!==(outputs.length>1?'object':output.out)) return null;
    if(wire.outlet!==(outputs.length>1?output.id:undefined)) return null;
    return {source,output};
  }
  function alias(e){
    const {ins}=ports(node(e.to));
    return ins.length===1&&ins[0].id!==e.port?ins[0].id:'';
  }
  function inputLabel(e){
    const expected=alias(e);
    return expected?expected+' (alias '+e.port+')':e.port;
  }
  function aliasSummary(aliases,digest){
    const items=aliases??graph.edges.filter(alias).map(e=>({node:e.to,port:e.port,expected:alias(e)}));
    if(!items.length) return '';
    return '<h3>Cycle input aliases</h3>'+items.map(item=>{
      const scope=item.graphDigest&&item.graphDigest!==digest?'Nested graph '+item.graphDigest.slice(0,12)+' · ':'';
      return '<p>'+esc(scope+item.node+'.'+item.expected+' receives the wire saved as '+item.port)+'.</p>';
    }).join('')+'<p>To replace an alias, select the wire and choose the pinned input in the inspector. For a nested graph, edit a new version of that graph.</p>';
  }
  function inputField(e){
    if(!pinned(node(e.to))) return field('port','Input name',e.port);
    const {ins}=ports(node(e.to)),expected=alias(e);
    const old=ins.some(p=>p.id===e.port)?'':`<option selected disabled value="">${esc(expected?'Alias '+e.port+' → '+expected:e.port+' · missing')}</option>`;
    return `<label>Cycle input<select id="port">${old}${ins.map(p=>
      `<option ${e.port===p.id?'selected':''} value="${esc(p.id)}">${esc(p.id+' · '+p.out)}</option>`).join('')}</select></label>`+
      (expected?'<p>Choose '+esc(expected)+' to replace the saved alias.</p>':'');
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
  function describe(p,other,marker){
    const list=(values,peer)=>Object.entries(values).map(([k,v])=>{
      const state=!peer?'':!Object.hasOwn(peer,k)?marker:peer[k]!==v?'Type changed':'';
      return `<div class="io"><code>${esc(k)}</code><small>${esc(v)}</small>
        ${state?`<span class="portDelta">${state}</span>`:''}</div>`;
    }).join('')||'<small>None</small>';
    return `<div class="interfaces"><div><h3>Inputs</h3>${list(p.inputs,other?.inputs)}</div><div><h3>Outputs</h3>${list(p.outputs,other?.outputs)}</div></div>`;
  }
  function canRestore(n){
    const before=past.at(-1);
    return !!n&&!!before&&!before.repair&&!locked&&!snapshot&&!saving&&repair?.id===n.id&&
      repair.pin===n.config.pin&&node(n.id,before.graph)?.config.pin===repair.previous;
  }
  function summary(n){
    if(repair?.id===n.id&&pinned(n)&&!locked){
      return `<div class="broken repairSummary"><strong>Unsaved repair</strong>
        <p id="repairDetail">${esc(repair.error)}</p>
        <p>Save and Run stay off until the parent passes validation.</p>
        ${canRestore(n)?button('restorePin','Restore previous pin','raised'):'<p>Undo reverses one edit at a time.</p>'}
        ${button('retryRepair','Check wiring again')}</div>`;
    }
    const value=returnValue(n);
    if(value) return `<p><strong>Cycle output · <bdi>${esc(n.id)}</bdi></strong></p>
      <p>The parent keeps this output from <bdi>${esc(value.source.label)}</bdi> under its original name.
      This step does not repeat the work inside the Cycle.</p>`;
    const updates=next(n), pc=ports(n);
    const version=pinned(n)&&graph.packages[n.config.pin]?.version;
    const interfaceInfo=pinned(n)?`<div class="portSummary">${version?`v${esc(version)} · `:''}${pc.ins.length} in · ${pc.outs.length} out</div>`:'';
    return `${updates&&!locked?button('reviewUpdate','Review update · v'+updates.version,'updateAction'):''}${interfaceInfo}${pinned(n)&&n.config.limit!==0?globalThis.HaltUI?.notice(graph.packages[n.config.pin])||'':''}`;
  }
  function mount(n){
    if($('retryRepair')) click('retryRepair',()=>{if(finishInspectorEdit()&&node(n.id)===n) return track();});
    if($('restorePin')) click('restorePin',()=>{
      if(node(n.id)!==n||!finishInspectorEdit()||!canRestore(n)) return;
      if(!allowGraphEdit()) return;
      travel(past,future);
      focusSelection();
      notify('Previous pin restored. Saved versions are unchanged.');
    });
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
        `<label><input type="checkbox" data-member="${esc(n.id)}" ${branch.keys.has(n.id)?'checked':''}><span>${esc(n.label)}<small>${esc(n.id)} · ${esc(Steps.label(n))}</small></span></label>`).join('')}</div>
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
    const retained=report.graph.nodes.filter(n=>args.selected.includes(n.id)&&returnValue(n,report.graph));
    const returns=retained.length?`<p>The parent keeps ${retained.length===1?'this named output':'these named outputs'} ·
      ${retained.map(n=>`<code>${esc(n.id)}</code>`).join(', ')}.
      Each passes a value through without repeating the work inside the Cycle.</p>`:'';
    modal('Save a reusable Cycle',`<div class="kicker">Private on this Mac · v1.0.0</div>
      <h2>${esc(child.name)}</h2><p>${report.steps} ${report.steps===1?'step moves':'steps move'} into this Cycle.
      <b>${esc(graph.name)}</b> will use a pinned version.</p>
      ${returns}
      ${globalThis.HaltUI?.notice(child)||''}
      ${describe(report.ports)}
      <p>${report.effects.includes('inference')?'Requests inference when run.':'Runs without inference.'} Saving grants no permissions.</p>
      <details><summary>Steps and exact definition</summary>${showData(child)}</details>
      <p>Undo restores this parent. The new Cycle remains in Library for reuse.</p>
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
    if(globalThis.CogShelf?.known(pin)){
      leaveChild();
      if(!locked&&current()?.config.pin===pin)return CogShelf.openSaved(pin);
      return;
    }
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
  function allowGraphEdit(){
    if(preparingBuilder||$('send')?.disabled) throw Error('Wait for Smith to finish.');
    return !(proposal||builderUpdate)||confirm('Discard the pending Smith proposal or repair request and change this draft?');
  }
  const routeName=e=>e.from+(e.outlet?'.'+e.outlet:'')+' → '+e.to+'.'+e.port;
  function wireImpact(base,result,old,candidate){
    const {id,before,after}=result;
    const step=base.nodes.find(n=>n.id===id);
    const incoming=base.edges.filter(e=>e.to===id), outgoing=base.edges.filter(e=>e.from===id);
    // A single input accepts a saved alias. Multiple inputs match the exact port.
    const input=(ports,e)=>{
      const keys=Object.keys(ports);
      return keys.length===1?keys[0]:Object.hasOwn(ports,e.port)?e.port:null;
    };
    const label=(g,key)=>g.nodes?.find(n=>n.id===key)?.label||'';
    const port=(g,key,type)=>`${label(g,key)?'<bdi>'+esc(label(g,key))+'</bdi> · ':''}<code>${esc(key)}</code> · ${esc(type)}`;
    const rows=[];
    let reassigned=false,missingField=false;
    function row(e,previous,next,hint){
      const from=label(base,e?.from||id),to=e?(label(base,e.to)||e.to):'Parent result';
      rows.push(`<li><strong><bdi>${esc(from||e?.from||id)}</bdi> → <bdi>${esc(to)}</bdi></strong>
        <code dir="ltr">${esc(e?routeName(e):id+' → parent result')}</code>
        <dl><dt>Current</dt><dd>${previous}</dd><dt>Proposed</dt><dd>${next}</dd></dl>
        <p>${esc(hint)}</p></li>`);
    }
    const ins=Object.keys(after.inputs),outs=Object.keys(after.outputs);
    const repeat=step.kind==='repeat';
    const invalidRepeat=repeat&&(ins.length!==1||outs.length!==1||after.inputs[ins[0]]!==after.outputs[outs[0]]);
    for(const e of incoming){
      const was=input(before.inputs,e),now=input(after.inputs,e);
      const ambiguous=ins.length===1&&incoming.length>1;
      if(!ambiguous&&was===now&&before.inputs[was]===after.inputs[now]&&label(old,was)===label(candidate,now)) continue;
      const type=after.inputs[now];
      let hint;
      if(ambiguous) hint='Choose one parent wire for the single input. Disconnect the others in the repair draft.';
      else if(!now) hint='In the repair draft, select this wire and choose a matching Cycle input. No replacement was selected.';
      else if(type!==e.type) hint='This wire carries '+e.type+'. The proposed input needs '+type+'. Connect a compatible value in the repair draft.';
      else if(ins.length>1&&was!==now){
        reassigned=true;
        hint='The saved port now matches a different input. Check the assignment in the repair draft.';
      }else if(now!==e.port) hint='The wire keeps its saved name. It maps to the only input. To replace the alias, select the wire after updating and choose '+now+' under Cycle input.';
      else hint='The saved wire matches this input. Check whether the value still has the intended meaning.';
      row(e,port(old,was,before.inputs[was]),now?port(candidate,now,type):'No matching input',hint);
    }
    const prior=Object.keys(before.outputs);
    // An added output is evidence of a change, not proof of a rename.
    const added=outs.filter(key=>!Object.hasOwn(before.outputs,key));
    const addition=added.length===1?' · Added '+port(candidate,added[0],after.outputs[added[0]]):'';
    const whole=(g,keys,ports)=>keys.length===1?port(g,keys[0],ports[keys[0]]):'Whole result · object';
    for(const e of outgoing.length?outgoing:[null]){
      if(e?.outlet){
        const key=e.outlet;
        if(!Object.hasOwn(after.outputs,key)){
          row(e,port(old,key,before.outputs[key]),'No matching output'+addition,
            'This wire needs a new source. No replacement was selected.');
          continue;
        }
        if(before.outputs[key]!==after.outputs[key]) continue; // Listed under repairs.
        if(label(old,key)!==label(candidate,key)) row(e,port(old,key,before.outputs[key]),
          port(candidate,key,after.outputs[key]),'This wire still selects the same named output.');
        continue;
      }
      // A whole-object wire can still fit while its reader loses a field.
      const reader=e&&base.nodes.find(n=>n.id===e.to);
      if(prior.length>1&&outs.length>1&&reader?.kind==='script'&&reader.config.op==='field'){
        const key=reader.config.arg;
        if(Object.hasOwn(before.outputs,key)&&!Object.hasOwn(after.outputs,key)){
          missingField=true;
          row(e,port(old,key,before.outputs[key]),'Missing field <code>'+esc(key)+'</code>'+addition,
            'The wire still carries an object. Change Field name on the receiving step before running it.');
          continue;
        }
      }
      const single=prior.length===1&&outs.length===1;
      const fieldsMatch=prior.length===outs.length&&prior.every(key=>before.outputs[key]===after.outputs[key]);
      if(fieldsMatch&&(!single||label(old,prior[0])===label(candidate,outs[0]))) continue;
      const hint=before.type!==after.type?'The result type changes. Check every step that uses it.':
        !single?'The result fields change. Check the steps that read those fields.':
        e?'This wire takes the whole result. The output type stays the same, so the wire needs no change. Check the child steps for changes to the value.':
          'The parent still returns this step’s value under the same step ID. Its type stays the same.';
      row(e,whole(old,prior,before.outputs),whole(candidate,outs,after.outputs),hint);
    }
    const note=repeat&&step.config.limit===0?'<p>With zero repeats, the input passes through. Studio still checks the child interface.</p>':'';
    return {invalidRepeat,reassigned,missingField,html:rows.length?`<section class="updateWires"><h3>Affected parent connections</h3>${note}<ul>${rows.join('')}</ul></section>`:''};
  }
  function conflictSummary(result,problems,{invalidRepeat,missingField}){
    if(!result.error&&missingField) return '<p class="broken">The parent passes validation, but a step reads a missing field. Fix it before running the draft.</p>';
    if(!result.error) return '<p class="fitNotice">The parent passes validation with this version.</p>';
    const inputs=Object.entries(result.after.inputs);
    const incoming=graph.edges.filter(e=>e.to===result.id);
    const missing=inputs.filter(([key])=>!incoming.some(e=>inputs.length===1||e.port===key));
    const routes=problems.map(i=>{
      const route=routeName(i);
      const fix=i.from===result.id&&i.outlet&&!Object.hasOwn(result.after.outputs,i.outlet)?
        ' Select this wire in the repair draft and choose a compatible Source output.':'';
      return `<li><code>${esc(route)}</code>${i.message===result.error?'':' · '+esc(i.message)}${fix}</li>`;
    });
    return `<div class="broken"><strong>Wiring needs repair</strong><p>${esc(result.error)}</p>
      ${invalidRepeat?'<p>Repeat requires one input and one output of the same type. Keep the current pin or choose a compatible child version. Changing the wires alone cannot fix this.</p>':missing.map(([key,type])=>`<p>Connect a value of type <code>${esc(type)}</code> to <code>${esc(key)}</code>.</p>`).join('')}
      ${routes.length?'<p>Related connections</p><ul>'+routes.join('')+'</ul>':''}
      <p>Keep the current pin or edit a draft. You can save or run the draft after it passes validation.</p></div>`;
  }
  async function review(n,pin){
    if(locked||snapshot) return;
    if(saving) throw Error('Wait for the save to finish, then review the update.');
    if(repair) throw Error('Finish or undo the current repair first.');
    const scope=epoch,rev=revision,id=n.id,previous=n.config.pin,base=copy(graph);
    const updateTitle=globalThis.CogShelf?.known(previous)?'Review Cog update':'Review Cycle update';
    const switching=!!$('chooseVersion');
    const unchanged=()=>scope===epoch&&rev===revision&&!locked&&!snapshot&&!saving&&!repair&&node(id)?.config.pin===previous&&same(graph,base);
    // Replacing the old controls also discards consent for the old port mapping.
    modal(updateTitle,`<p role="status">Checking connections for ${esc(id)}…</p>${button('cancelUpdate','Keep current')}`);
    const pending=$('cancelUpdate');
    const reviewing=()=>pending.isConnected&&$('modal').open;
    click('cancelUpdate',closeModal);
    let result;
    try{result=await api('update-preview',{graph:base,id,pin});}
    catch(error){
      if(!reviewing()) return;
      closeModal();
      throw error;
    }
    if(!reviewing()) return;
    const proposed=result.graph?.nodes?.find(step=>step.id===id);
    if(!unchanged()||result.id!==id||result.previous!==previous||result.pin!==pin||
       proposed?.config?.pin!==pin||proposed.kind!==n.kind||!result.graph.packages?.[pin]||
       result.graph.packages[pin].version!==result.toVersion||graph.packages[previous]?.version!==result.fromVersion){
      closeModal();
      throw Error('The update changed. Review it again.');
    }
    const old=graph.packages[result.previous],candidate=result.graph.packages[pin];
    const chain=versions.get(result.previous)||[];
    const problems=result.conflicts.map(item=>{const e=graph.edges[item.index];return {...item,port:e.port,from:e.from,outlet:e.outlet,to:e.to};});
    const impact=wireImpact(base,result,old,candidate);
    const verdict=conflictSummary(result,problems,impact);
    const consent=result.changes.length>0||impact.reassigned;
    // Do not promise that an incompatible or skipped input will receive a value.
    const warnings=result.changes.map(message=>
      (result.error||n.kind==='repeat'&&n.config.limit===0)&&message.startsWith('The same wire will feed')?
        'The child input changed. Check its intended use before continuing.':message);
    modal(updateTitle,`<div class="row wrap updateHeading">
      <div class="grow"><div class="kicker">${esc(id)} · only this instance</div><h2>${esc(old.name)}</h2></div>
      <b>v${esc(result.fromVersion)} → v${esc(result.toVersion)}</b>
      ${chain.length>1?field('chooseVersion','Update to',pin,chain.map(v=>v.pin)):''}</div>
      ${globalThis.HaltUI?.notice(candidate)||''}
      ${impact.html}
      <div class="updateChecks">${verdict}${consent?'<div class="broken">'+warnings.map(x=>'<p>'+esc(x)+'</p>').join('')+
        '<label><input type="checkbox" id="acceptPorts"> I checked how these values will be used</label></div>':''}</div>
      <div class="comparePorts"><div>Current${describe(result.before,result.after,'Removed')}</div><div>Proposed${describe(result.after,result.before,'Added')}</div></div>
      <p>Requested effects · ${esc(result.priorEffects.join(', ')||'none')} → ${esc(result.effects.join(', ')||'none')}</p>
      <details><summary>Inspect changes and exact pins</summary><pre>${esc(result.previous+'\n'+pin)}</pre>${diff(old,candidate)}
        <details><summary>Current definition</summary>${showData(old)}</details><h3>Proposed definition</h3>${showData(candidate)}</details>
      <p class="updateScope">Only <bdi>${esc(id)}</bdi> changes in this draft. Other instances, saved versions and previous runs keep their pins. Use Undo to return to the previous pin before making other edits.</p>
      <div class="row wrap updateActions">${button('cancelUpdate','Keep current','')}<span class="grow"></span>
      ${result.error?button('askRepair','Draft Codex repair…')+button('draftRepair','Edit wiring in draft','primary'):button('applyUpdate','Update pin in draft','primary')}</div>`);
    $('modal').classList.add('reader');
    if($('chooseVersion')){
      [...$('chooseVersion').options].forEach((o,i)=>o.textContent='v'+chain[i].version);
      $('chooseVersion').onchange=guard(e=>review(n,e.target.value));
      if(switching) $('chooseVersion').focus();
    }
    const cancel=$('cancelUpdate');
    const check=()=>{
      const picker=$('chooseVersion');
      if(!unchanged()||!cancel.isConnected||!$('modal').open||(picker&&picker.value!==pin))
        throw Error('The parent or selection changed. Review the update again.');
    };
    click('cancelUpdate',closeModal);
    if($('acceptPorts')){
      const confirm=$(result.error?'draftRepair':'applyUpdate');
      confirm.disabled=true;
      $('acceptPorts').onchange=e=>{confirm.disabled=!e.target.checked;};
    }
    if(result.error) click('askRepair',()=>{
      check();
      if(preparingBuilder||$('send').disabled) throw Error('Wait for Smith to finish.');
      if((proposal||builderUpdate||messages.length||$('intent').value)&&
        !confirm('Replace the current conversation, proposal and request with a Codex repair draft? Nothing will be sent.')) return;
      closeModal();
      builderEpoch++;messages=[];proposal=null;
      $('mode').value='codex';updateComposer(false);thread();$('thread').hidden=true;
      builderUpdate={id:n.id,pin};
      $('intent').value='Update '+n.id+' to v'+candidate.version+' ('+pin+'). Repair its connections. Keep all other behavior and approvals. '+result.error;
      globalThis.BuilderDock?.open();
      $('intent').dispatchEvent(new Event('input'));
      $('intent').focus();
      notify('Review the request before sending. The current pin is unchanged.');
    });
    click(result.error?'draftRepair':'applyUpdate',()=>{
      check();
      if(consent&&!$('acceptPorts')?.checked) throw Error('Check the port changes before continuing.');
      if(!allowGraphEdit()) return;
      closeModal();
      edit(()=>{
        // Limit the edit to the reviewed instance. Siblings can still use the old pin.
        const target=node(id);
        target.config.pin=pin;
        target.out=proposed.out;
        graph.packages[pin]=candidate;
        if(!graph.nodes.some(step=>pinned(step)&&step.config.pin===previous)) delete graph.packages[previous];
        selection=id;
        repair=result.error?{id,previous,pin,error:result.error,conflicts:problems}:null;
      });
      focusSelection();refresh();
      notify(result.error?'Repair draft. Inspect the connections or restore the previous pin.':'Draft now uses v'+candidate.version+'. Save the parent to keep this change.');
    });
  }
  let validation=0;
  function track(){
    if(!repair) return;
    // Undo and Redo restore the repair before incrementing the revision.
    if($('restorePin')&&!canRestore(node(repair.id))){
      $('restorePin').disabled=true;
      $('restorePin').textContent='Undo later edits first';
    }
    const request=++validation,scope=epoch,current=repair,draft=copy(graph);
    const active=()=>request===validation&&scope===epoch&&current===repair&&same(draft,graph);
    return api('validate',{graph:draft}).then(()=>{
      if(!active()) return;
      repair=null;renderChrome();draw();
      if($('retryRepair')===document.activeElement||!$('panel').contains(document.activeElement)) renderPanel();
      else $('repairDetail')?.closest('.repairSummary')?.remove();
      notify('Wiring repaired. The parent passes validation.');
    },error=>{
      if(!active()) return;
      repair.error=error.message;
      const culprit=repair.error.split(':')[0];
      repair.conflicts=[];
      if(!graph.edges.some(e=>issuesFor(e))) repair.conflicts=graph.edges.filter(e=>e.to===culprit).map(e=>({...e,message:repair.error}));
      if($('repairError')) $('repairError').textContent=repair.error;
      if($('repairDetail')) $('repairDetail').textContent=repair.error;
      draw();
    });
  }
  // Keep the saved-run fork separate. This menu is for editable steps only.
  let dismissMenu,menuVersion=0;
  function actions(e,id,index){
    e.preventDefault();
    if(e.repeat||e.isComposing||locked||snapshot||drag||$('modal').open||!finishInspectorEdit()) return;
    dismissMenu?.();
    const wire=index!==undefined,comments=globalThis.CanvasComments;
    const room=globalThis.CanvasRoom;
    const ground=!wire&&!id&&room?.expanded;
    const spot=ground?room.location(e):null;
    if(ground&&!spot) return notify('Choose a point closer to the Cycle.');
    const surface=e.target.closest('#stage,#outline');
    const anchor=ground?surface:e.target.closest(wire?'[data-edge]':'[data-node]');
    const step=ground?graph:wire?graph.edges[index]:node(id);
    if(!step||!anchor?.isConnected||!surface||(wire&&!comments)) return;
    const target=wire?{kind:'edge',...step}:{kind:'node',id};
    const title=ground?'Canvas':wire?comments.label(target):step.label;
    if(branch) return notify('Finish or cancel packaging before choosing another action.');
    const scope=epoch,rev=revision,version=++menuVersion,layout=room?.expanded;
    const current=()=>version===menuVersion&&scope===epoch&&rev===revision&&
      !locked&&!snapshot&&!branch&&layout===room?.expanded&&(ground?graph:wire?graph.edges[index]:node(id))===step;
    const blocked=parents.length?'Return to the main Cycle first.':repair?'Repair the Cycle first.':'';
    const noBranch=saving?'Wait for the save to finish.':
      step.kind==='input'&&!graph.edges.some(edge=>edge.from===id)?'Connect a Cog to this input first.':'';
    const items=ground?[['plus','Add Cog','Place the Cog here.',!saving,()=>room.drawer(spot)]]:wire?[]:[
      ['play','Run to here',blocked||'Review inputs and permissions for a new run.',!blocked,
        ()=>showRunSheet(copy(graph),null,{id,current})],
      ['check','Try this step safely',blocked||'Use samples without model calls or a new run.',
        !!globalThis.Rehearsal?.available(),()=>Rehearsal.open(id)],
      ['cycle','Package a branch',noBranch||'Choose Cogs to reuse in a Cycle.',!noBranch,()=>begin(id)]
    ];
    if(layout&&!ground) items.unshift(['sliders','Inspect',wire?'Edit this connection.':'Edit this Cog beside the canvas.',
      true,()=>room.inspect(wire?index:id)]);
    if(comments&&!ground) items.push(['comment','Add comment','Private to this Cycle version.',true,
      ()=>comments.open(target,anchor)]);
    const menu=document.createElement('div');
    menu.id='nodeActions';
    menu.setAttribute('role','menu');
    menu.setAttribute('aria-label','Actions for '+title);
    menu.innerHTML='<div class="cut" aria-hidden="true">'+esc(title)+'</div>'+
      items.map(([symbol,label,hint,enabled],i)=>
        '<button type="button" role="menuitem" tabindex="-1" aria-label="'+label+'" aria-describedby="actionHint'+i+'" aria-disabled="'+!enabled+'">'+
        icon(symbol,17)+'<span>'+label+'<small id="actionHint'+i+'">'+hint+'</small></span></button>').join('');
    document.body.append(menu);
    const bounds=surface.getBoundingClientRect(),card=anchor.getBoundingClientRect();
    const keyboard=!!e.key||(!e.clientX&&!e.clientY);
    const x=Math.max(0,bounds.left)+4,y=Math.max(0,bounds.top)+4;
    const right=Math.min(innerWidth,bounds.right)-4,bottom=Math.min(innerHeight,bounds.bottom)-4;
    menu.style.maxWidth=Math.max(1,right-x)+'px';
    menu.style.maxHeight=Math.max(1,bottom-y)+'px';
    const where=spot|| (keyboard?{clientX:card.left+16,clientY:card.top+24}:e);
    menu.style.left=Math.max(x,Math.min(where.clientX,right-menu.offsetWidth))+'px';
    menu.style.top=Math.max(y,Math.min(where.clientY,bottom-menu.offsetHeight))+'px';

    const buttons=[...menu.querySelectorAll('button')],events=new AbortController();
    function close(restore=false){
      events.abort();
      dismissMenu=null;
      menu.remove();
      if(restore) (anchor.isConnected?anchor:surface).focus({preventScroll:true});
    }
    dismissMenu=close;
    buttons.forEach((button,i)=>{
      button.onclick=guard(()=>{
        if(!menu.isConnected||!items[i][3]) return;
        close(true);
        if(!current()||$('modal').open) return;
        return items[i][4]();
      });
    });
    menu.onkeydown=event=>{
      event.stopPropagation();
      if(event.isComposing) return;
      const key=event.key,index=buttons.indexOf(document.activeElement);
      if(key==='Tab') return close(true);
      if(['Enter',' '].includes(key)){
        if(event.repeat) event.preventDefault();
        return;
      }
      event.preventDefault();
      if(key==='Escape') return close(true);
      if(key==='Home'||key==='End') buttons[key==='Home'?0:buttons.length-1].focus();
      if(key==='ArrowDown'||key==='ArrowUp')
        buttons[(index+(key==='ArrowDown'?1:-1)+buttons.length)%buttons.length].focus();
    };
    const options={capture:true,signal:events.signal};
    for(const type of ['pointerdown','focusin','scroll'])
      window.addEventListener(type,event=>{if(!menu.contains(event.target)) close();},options);
    for(const type of ['blur','resize']) window.addEventListener(type,()=>close(),{signal:events.signal});
    (buttons.find((_,i)=>items[i][3])||buttons[0]).focus({preventScroll:true});
  }
  function init(){
    for(const el of [$('stage'),$('outline')]){
      el.oncontextmenu=guard(e=>{
        const id=e.target.closest('[data-node]')?.dataset.node;
        if(id&&locked&&snapshot) return forkContext(e,id);
        const index=e.target.closest('[data-edge]')?.dataset.edge;
        if(!locked&&index!==undefined) return actions(e,null,Number(index));
        if(!id&&!locked&&globalThis.CanvasRoom?.expanded&&el===$('stage')&&!e.target.closest('[data-return]')) return actions(e,null);
        if(!id||locked) return;
        return actions(e,id);
      });
    }
    window.addEventListener('focus',refresh);
  }
  return {init,refresh,actions,outputOf,ports,returnValue,wireType,summary,mount,begin,panel,toggle,next,editNext,
    inputLabel,inputField,aliasSummary,changedVersion,issuesFor,selectOutlet,track,remember,review,
    reset:()=>{branch=null;},active:()=>!!branch,chosen:id=>!!branch?.keys.has(id)};
})();
