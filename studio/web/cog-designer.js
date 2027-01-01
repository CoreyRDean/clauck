'use strict';
// Keep editor drafts separate from the Cycle, its Builder history and its undo stack.
globalThis.CogDesigner=(()=>{
  const local=new WeakMap(),templates=new Map(),requests=new Map();
  const blank=kind=>({name:'',version:'1.0.0',inputs:[{port:'input',type:'text',when:'always',required:true}],
    step:{id:'result',kind,label:kind==='agent'?'Reader':'Trim text',out:kind==='agent'?'object':'text',
      config:kind==='agent'?{prompt:'',fields:['result'],access:{tools:[],instructions:[]}}:{op:'trim',arg:''}}});
  const defaultView=()=>({center:{x:390,y:150},view:{x:0,y:0,z:1},cards:[]});
  const resources=access=>[
    ...(access?.tools||[]).map(id=>({kind:'tool',id,digest:''})),
    ...(access?.instructions||[]).map(pin=>({kind:'skill',id:pin.id,digest:pin.digest}))];
  const pinOf=row=>({id:row.id,digest:row.digest});
  const linked=(access,row)=>row.kind==='tool'?!!access?.tools.includes(row.id):
    !!access?.instructions.some(pin=>pin.id===row.id&&pin.digest===row.digest);
  const opts=(values,selection)=>values.map(v=>`<option value="${esc(v)}"${v===selection?' selected':''}>${esc(v)}</option>`).join('');
  const makeInput=(id,label,value,extra='')=>`<label>${esc(label)}<input id="${id}" value="${esc(value)}" ${extra}></label>`;
  const typeMenu=(id,v)=>`<select id="${id}">${opts(types,v)}</select>`;
  const checked=value=>value?' checked':'';
  const selectText=(id,label,value,rows,extra='')=>`<label>${esc(label)}<textarea rows="${rows}" id="${id}" ${extra}>${esc(value)}</textarea></label>`;
  function arrange(layout){
    layout.cards.forEach((row,i)=>{row.x=24;row.y=28+i*120;});
    layout.center={x:356,y:Math.max(38,Math.round((layout.cards.length*120-100)/2))};
  }
  function open({kind,key,original=null,saved=null,quick=false}){
    if(!CogShelf.valid(key))return;
    const isAgent=kind==='agent',source=original?CogShelf.specOf(original):saved?copy(saved.spec):blank(kind);
    const diary=original?local:templates,tag=original||saved?.pin||kind,prior=diary.get(tag);
    const fresh=()=>({spec:copy(source),layout:saved?copy(saved.layout):defaultView()});
    const draft=prior&&same(prior.source,source)&&prior.basis===saved?.layoutPin?prior:{source,basis:saved?.layoutPin,value:fresh(),past:[],future:[],search:'',tab:'skills'};
    diary.set(tag,draft);
    if(saved&&requests.has(saved.pin)){
      // Only unsent text follows the exact saved version. No ticket, reply or local selection can cross targets.
      if(!draft.builder)draft.builder=requests.get(saved.pin);
      requests.delete(saved.pin);
    }
    const resolve=()=>draft.value,config=()=>resolve().spec.step.config;
    const here=()=>CogShelf.valid(key)&&(!original||node(original.id)===original&&current()===original);
    const present=()=>host.isConnected&&$('modal').open;
    let catalog=null,problem='',busy=false,phase='edit',canvas,reviewSeq=0;
    let fitOnOpen=!saved&&prior!==draft;
    for(const r of resources(config().access)){
      const cards=resolve().layout.cards;
      const active=cards.find(row=>r.id===row.id);
      if(active)active.digest=r.digest;
      else cards.push({...r,x:24,y:28+cards.length*120});
    }
    if(fitOnOpen)arrange(resolve().layout);
    modal('Design Cog','<div id="cogEditor"></div>');
    const host=$('cogEditor');
    $('modal').classList.add('cogMode');
    const assistant=isAgent?globalThis.CogBuilder?.create({host,draft,present,here,resolve,
      target:original?'instance':saved?'library':'new',catalog:()=>catalog,owns:()=>diary.get(tag)===draft,redraw:render,
      commit(value,hints){
        const before=copy(resolve());
        draft.value=value;
        // Unbound suggestions stay in this editing session. They never enter a Cog definition or layout.
        if(hints.length)value.ideas=copy(hints);else delete value.ideas;
        fitOnOpen=true;
        commit(before);
        say('Applied to this draft. Undo here or review the saved version separately.');
      }}):null;
    function notices(){
      const v=resolve(),notes=CogShelf.notices(v.spec,catalog);
      if(!v.ideas?.length)return notes;
      const gaps=CogPlan.issues({value:v,hints:v.ideas},catalog).filter(issue=>!notes.includes(issue));
      if(gaps.length)notes.push(...gaps,'These suggestions stay in Designer. Only configured resources and task requirements go with the Cog.');
      return notes;
    }
    function changed(){draft.edits=(draft.edits||0)+1;}
    function say(msg,bad=false){
      if(!present())return;
      const el=$('cogMessage');
      if(!el)return notify(msg);
      el.textContent=msg;
      el.classList.toggle('bad',bad);
    }
    function history(){
      if($('cgUndo'))$('cgUndo').disabled=!draft.past.length||busy;
      if($('cgRedo'))$('cgRedo').disabled=!draft.future.length||busy;
    }
    function commit(before,refresh=true){
      if(!same(before,resolve())){
        changed();draft.past.push(before);draft.future.length=0;
      }
      if(refresh)render();else history();
    }
    function change(fn,refresh=true){
      if(busy||!present()||phase!=='edit')return;
      const before=copy(resolve());
      try{fn(resolve());}catch(e){draft.value=before;say(e.message,true);return;}
      commit(before,refresh);
    }
    function travel(from,to){
      if(!from.length||busy||phase!=='edit')return;
      changed();to.push(copy(resolve()));draft.value=from.pop();render();
    }
    function reset(){
      if(busy)return;
      if(!confirm('Discard this local design draft and reopen the original settings?'))return;
      diary.delete(tag);open({kind,key,original,saved});
    }
    function outType(spec){
      if(!isAgent)spec.step.out=output(spec.step,spec.inputs[0]?.type);
    }
    function switchLink(row){
      change(()=>{
        const c=config(),a=c.access??(c.access={tools:[],instructions:[]});
        if(linked(a,row)){
          if(row.kind==='tool')a.tools=a.tools.filter(id=>id!==row.id);
          else{
            a.instructions=a.instructions.filter(pin=>pin.id!==row.id);
            if(!a.instructions.length)delete a.runTools;
          }
        }else if(row.kind==='tool')a.tools.push(row.id);
        else a.instructions.push(pinOf(row));
      });
      say(linked(config().access,row)?'Connected. Run approval still applies.':'Disconnected. The card stays on this canvas.');
    }
    function add(row,point,connect=false){
      const cards=resolve().layout.cards,prev=cards.find(r=>r.id===row.id);
      if(prev&&row.digest===prev.digest){
        if(connect&&!linked(config().access,prev))switchLink(prev);
        else canvas.reveal(prev);
        return;
      }
      if(prev&&!confirm('Replace the skill pin on this canvas with '+row.digest.slice(0,12)+'? Check the new instructions before running.'))return;
      change(({layout})=>{
        const c=config(),prior=prev&&linked(c.access,prev);
        if(prev)prev.digest=row.digest;
        else layout.cards.push({...row,...(point||{x:24,y:28+120*cards.length})});
        if(prior)c.access.instructions.find(pin=>pin.id===row.id).digest=row.digest;
        else if(connect){
          const a=c.access??(c.access={tools:[],instructions:[]});
          if(row.kind==='tool')a.tools.push(row.id);else a.instructions.push(pinOf(row));
        }
      });
      if(!point)canvas.reveal(prev||cards.at(-1));
      say(linked(config().access,row)?'Connected. Check Properties before applying.':'On the canvas. Connect this card to use it.');
    }
    function remove(row){
      if(linked(config().access,row))return say('Disconnect this card before you remove it.',true);
      change(({layout})=>{layout.cards=layout.cards.filter(r=>r.id!==row.id);});
    }
    function settings(){
      const {spec}=resolve(),a=spec.step.config.access;
      const all=resolve().layout.cards.length,active=resources(a).length;
      const preview=notices();
      const notes=resolve().ideas?.filter(item=>item.kind==='provider'||item.kind==='connection')||[];
      return `<section class="cgAccess"><h3>Resources</h3>
        <strong>${active} connected · ${all-active} inactive</strong>
        <p class="cgRequirements">${esc(CogShelf.requirements(spec))}</p>
        ${preview.length?'<p class="cgAttention">'+esc(preview.join(' '))+'</p>':''}
        ${a?.mcp?'<p>Local accounts stay on this Mac. Edit the MCP connection in Agent resources before saving a reusable copy.</p>':
          `<label class="cgCheck"><input id="cgDefaults" type="checkbox"${checked(!a)}> Use run defaults</label>
          <small>${!a?'Connecting a card switches to selected resources only.':'Choosing defaults disconnects these cards and makes this Agent eligible for the run’s tools.'}</small>
          ${a?.instructions.length?`<label class="cgCheck"><input type="checkbox" id="cgRun"${checked(a.runTools)}>
            Also request working files and web search</label>`:''}`}
        <p>Wires request resources. Review file access, accounts and public research when you run.</p>
        ${notes.length?'<details><summary>Setup notes · This draft only</summary>'+notes.map(r=>
          '<p>'+esc(r.name)+' · '+(r.parked?'Parked':'Suggestion only')+'</p>').join('')+'</details>':''}
        ${globalThis.AgentNeeds?AgentNeeds.editor('cgNeed',spec.step.config.needs):''}
        <details><summary>Connected versions</summary><pre>${esc(json(a?.instructions||[]))}</pre></details></section>`;
    }
    function form(){
      const {spec}=resolve(),s=spec.step,c=s.config;
      return `<h3>Properties</h3>${makeInput('cgLabel','Step label',s.label,'maxlength="160"')}
        ${isAgent?selectText('cgPrompt','Instructions',c.prompt,5)+
          selectText('cgFields','Output fields · one per line',c.fields.join('\n'),2,c.contract?'readonly':'')+
          (c.contract?'<p>This Agent keeps its structured output. Edit the format in the workflow Inspector.</p>':'')+settings():
          `<label>Action<select id="cgOp">${ops.script.split(' ').map(op=>`<option value="${op}"${op===c.op?' selected':''}>${esc(Steps.action({...s,config:{op}})||op)}</option>`).join('')}</select></label>
          ${selectText('cgArg','Argument',c.arg,3)}<small>Use the Inspector for advanced formats.</small>`}
        <section class="cgIO"><div class="row"><h3 class="grow">Inputs</h3>${button('cgAdd','+ Input')}</div>
        ${spec.inputs.map((r,i)=>`<div class="cgInput">
          <div class="row"><input value="${esc(r.port)}" aria-label="Input ${i+1} name" id="cgPort${i}" maxlength="48">
          <button id="cgRemove${i}" aria-label="Remove input ${i+1}" type="button">×</button></div>
          <label>Type${typeMenu('cgType'+i,r.type)}</label>
          ${r.type==='boolean'?`<label>Condition<select id="cgWhen${i}">${opts(['always','true','false','only-true','only-false'],r.when)}</select></label>`:''}
          ${r.type==='text'?`<label class="cgCheck"><input id="cgRequired${i}" type="checkbox"${checked(r.required)}> Require a value</label>`:''}</div>`).join('')||'<p>Add an input before saving.</p>'}
        ${makeInput('cgOutput','Output ID',s.id,'maxlength="48"')}
        ${!isAgent&&['field','program'].includes(c.op)?`<label>Output type${typeMenu('cgOut',s.out)}</label>`:'<p>Output · '+esc(s.out)+'</p>'}
        ${original?'<small>Port changes apply to saved Cogs. The original workflow keeps its wiring.</small>':''}</section>`;
    }
    function bindForm(){
      const {spec}=resolve(),s=spec.step,c=s.config;
      function textField(id,fn){
        const el=$(id);
        let before=null;
        el.oninput=()=>{
          if(!before)before=copy(resolve());
          fn(el.value);canvas?.summary();reviewSeq++;
        };
        el.onblur=()=>{if(before){commit(before,false);before=null;}};
      }
      textField('cgLabel',v=>s.label=v);
      if(isAgent){
        textField('cgPrompt',v=>c.prompt=v);
        globalThis.AgentNeeds?.bind('cgNeed',c.needs,needs=>{
          change(()=>{if(needs)c.needs=needs;else delete c.needs;});
          $('cgProperties').querySelector('.jobNeeds').open=true;
        });
        if(!c.contract)textField('cgFields',v=>c.fields=v.split('\n').map(x=>x.trim()).filter(Boolean));
        if($('cgDefaults'))$('cgDefaults').onchange=event=>change(()=>{
          if(event.target.checked)delete c.access;
          else c.access={instructions:[],tools:[]};
        });
        if($('cgRun'))$('cgRun').onchange=event=>change(()=>{
          if(event.target.checked)c.access.runTools=true;else delete c.access.runTools;
        });
      }else{
        $('cgOp').onchange=e=>change(()=>{c.op=e.target.value;c.arg='';outType(spec);});
        textField('cgArg',v=>c.arg=v);
        if($('cgOut'))$('cgOut').onchange=e=>change(()=>s.out=e.target.value);
      }
      click('cgAdd',()=>{
        change(()=>spec.inputs.push({...blank(kind).inputs[0],port:unique('input',[s.id,...spec.inputs.map(r=>r.port)])}));
        $('cgPort'+(spec.inputs.length-1))?.select();
      });
      spec.inputs.forEach((row,i)=>{
        textField('cgPort'+i,v=>row.port=v);
        $('cgType'+i).onchange=e=>change(()=>{
          row.type=e.target.value;row.when='always';row.required=false;outType(spec);
        });
        if($('cgWhen'+i))$('cgWhen'+i).onchange=e=>change(()=>row.when=e.target.value);
        if($('cgRequired'+i))$('cgRequired'+i).onchange=e=>change(()=>row.required=e.target.checked);
        click('cgRemove'+i,()=>change(()=>{spec.inputs.splice(i,1);outType(spec);}));
      });
      textField('cgOutput',v=>s.id=v);
    }
    function render(){
      if(!present())return;
      globalThis.LongCalls?.place?.();
      if(assistant?.open()){
        canvas?.cancel();canvas=null;phase='edit';reviewSeq++;
        host.onpointerdown=host.onpointermove=host.onpointerup=host.onpointercancel=host.onclick=null;
        return assistant.render();
      }
      const scroll=$('cgProperties')?.scrollTop||0,drawerScroll=$('cgOptions')?.scrollTop||0;
      phase='edit';reviewSeq++;
      const {spec,layout}=resolve();
      $('heading').textContent='Design Cog';
      host.innerHTML=`<div class="cgBar">
        <button type="button" id="cgBack" title="Close and keep this draft in the editor">‹ ${esc(graph.name||'Workflow')}</button>
        ${assistant?button('cgBuild',assistant.label(),'raised'):''}
        <div class="cgTools">${button('cgUndo','Undo','')+button('cgRedo','Redo','')}
        ${isAgent?button('cgArrange','Arrange','')+button('cgFit','Fit',''):''}</div>
        <span class="grow"></span>
        ${original?button('cgApply','Apply to this Cog'):''}
        ${button('cgReview',saved?'Review changes':'Save as Cog…','primary')}</div>
        <div class="cgWork${isAgent?'':' cgSimple'}">
          ${isAgent?`<section id="cgResources" aria-label="Resource drawer">
            <h3>Resources</h3>
            <div class="cgTabs"><button id="cgSkills" type="button">Skills</button><button id="cgTools" type="button">Tools</button></div>
            <input id="cgSearch" type="search" placeholder="Find a resource" value="${esc(draft.search)}" aria-label="Filter resources">
            <small>Drag or click to place a card. Connect it to request access.</small>
            <div id="cgOptions"></div><button type="button" id="cgRefresh">Refresh skills</button></section>
            <div id="cgStage" tabindex="0" aria-label="Cog canvas">
              <div id="cgWorld"><svg id="cgWires" aria-hidden="true" width="1" height="1"></svg>
              <section id="cgCenter" class="cgTile"><div class="cgDrag"><strong>${icon('agent',17)} Agent</strong>
              <span class="cgDot"></span></div><h3 id="cgName"></h3><div id="cgCounts"></div><small id="cgSummary"></small>
              <button type="button" id="cgSelect">Properties</button></section></div>
              <div class="cgZoom">${button('cgMinus','−','')+button('cgScale','100%','')+button('cgPlus','+','')}</div>
            </div>`:'<div class="cgAbout"><strong>Transform</strong><p>Save a local calculation with its input and output types. Transforms use no skills or accounts.</p></div>'}
          <section id="cgProperties" aria-label="Cog properties">${form()}</section>
        </div>
        <div class="cgFoot"><span role="status" id="cogMessage" class="grow">${esc(problem||'Local draft · The workflow stays unchanged until you apply an edit.')}</span>
          ${button('cgReset','Reset draft','')}</div>`;
      click('cgBack',closeModal);
      if(assistant)click('cgBuild',assistant.openBuilder);
      click('cgReset',reset);
      click('cgUndo',()=>travel(draft.past,draft.future));
      click('cgRedo',()=>travel(draft.future,draft.past));
      click('cgReview',review);
      if(original)click('cgApply',apply);
      bindForm();history();
      $('cgProperties').scrollTop=scroll;
      if(isAgent){
        canvas=CogCanvas.mount({draft,resolve,config,linked,change,commit,switchLink,add,remove,say,
          catalog:()=>catalog,refresh:load});
        click('cgArrange',()=>{change(()=>arrange(layout));canvas.fit();});
        if(fitOnOpen)canvas.fit();
        fitOnOpen=false;
        $('cgOptions').scrollTop=drawerScroll;
      }
    }
    async function load(){
      if(!isAgent)return;
      const stamp=++draft.loadId;
      try{
        const data=await api('agent-catalog',{});
        if(!present()||stamp!==draft.loadId)return;
        catalog=data;problem=data.warnings?.join(' ')||'';
      }catch(e){
        if(!present()||stamp!==draft.loadId)return;
        problem='Skills unavailable. '+e.message;
      }
      if(phase==='edit'){
        if(assistant?.open())return assistant.refresh();
        canvas.options();canvas.summary();
        const a=$('cgProperties').querySelector('.cgAccess');
        // A catalog refresh must not discard text or move a focused input.
        const hint=a.querySelector('.cgAttention')||document.createElement('p');
        hint.className='cgAttention';
        hint.textContent=notices().join(' ');
        if(!hint.isConnected)a.append(hint);
        if(problem)say(problem);
      }
      if(phase==='review'&&$('cgReadiness'))$('cgReadiness').textContent=notices().join(' ');
    }
    function stopBusy(v){
      busy=v;host.inert=v;
      if(present()){
        if(v)$('modal').setAttribute('aria-busy','true');else $('modal').removeAttribute('aria-busy');
      }
    }
    async function apply(){
      if(!original||!here()||busy||phase!=='edit')return;
      const {spec}=resolve(),updated=spec.step;
      // The local API sorts object keys. Compare named ports by value, keeping array order and conditions.
      if(!ProposalEdits.equal(spec.inputs,source.inputs)||updated.id!==source.step.id)
        return say('Save this port design as a new Cog, or restore the original input and output names to apply it here.',true);
      if(!same(updated.config.access?.mcp||[],source.step.config.access?.mcp||[]))
        return say('Choose local connections in Agent resources.',true);
      if(proposal||builderUpdate||pendingQuestion()||pendingTask())
        return say('Resolve the pending Cycle proposal or question first. This design stays here.',true);
      const candidate=copy(graph),step=node(original.id,candidate);
      Object.assign(step,{config:copy(updated.config),label:updated.label,out:updated.out});
      stopBusy(true);
      try{
        await api('validate',{graph:candidate});
        if(!present()||!here())return;
        if(proposal||builderUpdate||pendingQuestion()||pendingTask()||!same(CogShelf.specOf(original),source))
          return say('The Cycle changed during review. This design stays here.',true);
        stopBusy(false);
        edit(()=>Object.assign(original,{config:copy(updated.config),label:updated.label,out:updated.out}));
        draft.source=CogShelf.specOf(original);
        draft.past=[];draft.future=[];
        closeModal();
        notify('Updated this step. Save the workflow to keep your changes. Run approval stays separate.');
      }catch(e){say(e.message,true);}
      finally{stopBusy(false);}
    }
    function review(){
      if(!here()||busy)return;
      phase='review';
      if(canvas)canvas.cancel();
      const {spec}=resolve();
      if(saved&&spec.name===saved.spec.name&&!same(spec,saved.spec)&&spec.version===saved.spec.version){
        const numbers=spec.version.split('.').map(Number);
        numbers[2]++;spec.version=numbers.join('.');
      }
      $('heading').textContent=saved?'Review Cog':'Save as Cog';
      host.innerHTML=`<div class="cgReview">
        <div class="cgReviewMain"><div class="cgIdentity">
          ${makeInput('cgNameField','Cog name',spec.name,'maxlength="120" placeholder="Name this Cog"')}
          ${makeInput('cgVersion','Version',spec.version,'placeholder="1.0.0"')}</div>
        <p>${saved?'Keep the name and raise the version to offer an update. Change the name to save a separate Cog.':
           'Save a reusable copy in Library and the drawer. The original Cog in your Cycle stays unchanged.'}</p>
        <h3>${esc(CogShelf.category(kind))} · ${esc(spec.step.label)}</h3>
        <pre>${esc(CogShelf.describe(spec))}</pre>
        <h3>Connected resources</h3><pre>${esc(CogShelf.requirements(spec))}</pre>
        <p id="cgReadiness" class="cgAttention">${esc(notices().join(' '))}</p>
        <div id="cgProof"></div></div>
        <div class="cgReviewEnd"><p id="cogMessage" role="status">Check the contents for private details. Saving grants no access and starts no work.</p>
        <div class="row wrap">${button('cgRevise','Design Cog')}
        <span class="grow"></span>${button('cgSave','Save Cog','primary')}</div></div></div>`;
      const save=$('cgSave');
      let payload=null;
      async function check(){
        const seq=++reviewSeq;
        payload=null;save.disabled=true;$('cgProof').replaceChildren();
        spec.name=$('cgNameField').value;spec.version=$('cgVersion').value;
        const data={spec:copy(spec),layout:copy(resolve().layout),previous:saved&&saved.spec.name===spec.name?saved.pin:''};
        if(data.previous)data.basis=saved.layoutPin;
        if(!spec.name.trim())return say('Enter a name to preview this Cog.');
        say('Checking the Cog…');
        try{
          const response=await api('cog-review',data);
          if(!present()||seq!==reviewSeq||!here())return;
          const {mode,graph:child,before,review,pin}=response;
          if(original&&spec.name===graph.name)throw Error('Choose a name different from the workflow.');
          const message=mode==='layout'?'Save the local layout. The pinned definition stays the same.':
            mode==='version'?'Offer this version for review. Existing pins will stay unchanged.':
            'Only this step and its input definitions enter the library. Check the text for private details.';
          $('cgProof').innerHTML=`<h3>${mode==='version'?'v'+esc(before.version)+' → ':''}v${esc(spec.version)} · ${esc(pin.slice(0,12))}</h3>
            ${before&&mode==='version'?'<details><summary>Compare with the saved version</summary><div class="cgCompare"><pre>'+esc(json(before))+'</pre><pre>'+esc(json(spec))+'</pre></div></details>':''}
            <details><summary>Exact saved definition</summary><pre>${esc(json(child))}</pre></details>
            <details><summary>Canvas saved on this Mac</summary><p>Disconnected cards and the view stay out of the workflow.</p>
            <pre>${esc(json(data.layout))}</pre></details>`;
          const pending=draft.builder;
          if(pending?.text||pending?.question||pending?.plan||pending?.running)
            $('cgProof').insertAdjacentHTML('afterbegin','<p class="cgAttention">Only applied changes enter this version. Unsent requests to Smith stay with it in this window. Proposals and questions stay out.</p>');
          say(message+' No run, access change or publication.');
          payload={...data,review};
          save.textContent=mode==='layout'?'Save local layout':mode==='version'?'Save v'+spec.version:'Save Cog';
          save.disabled=false;
        }catch(e){if(seq===reviewSeq&&present())say(e.message,true);}
      }
      click('cgRevise',render);
      $('cgNameField').oninput=check;
      $('cgVersion').oninput=check;
      click('cgSave',async()=>{
        if(!here()||!payload||busy||save.disabled||save!==$('cgSave'))return;
        stopBusy(true);save.disabled=true;
        try{
          const row=await api('cog-save',payload);
          if(diary.get(tag)===draft){
            const b=draft.builder;
            if(b?.text)requests.set(row.pin,{text:b.text,caret:copy(b.caret),turn:0,tab:'request',
              note:'Recovered your unsent request in this window. Review it against this version.',last:''});
            diary.delete(tag);
          }
          if(present()){stopBusy(false);closeModal();}
          await CogShelf.reload();CycleEditor.refresh();
          if(!here()||$('modal').open)return;
          if($('nodeDrawer')?.clientWidth>=145&&$('nodeDrawer').clientHeight>=200&&!$('nodeDrawer').classList.contains('compact'))
            CogShelf.toggle(true);
          notify('Saved '+row.name+' · v'+row.version+' in Cogs. No workflow changed.');
        }catch(e){
          if(present()){say(e.message,true);save.disabled=false;}
        }finally{stopBusy(false);}
      });
      check();$('cgNameField').select();
    }
    host.onkeydown=e=>{
      if(busy||e.isComposing||phase!=='edit')return;
      const k=e.key.toLowerCase(),cmd=e.metaKey||e.ctrlKey;
      if(assistant?.open()){
        if(cmd&&k==='s')e.preventDefault();
        if(k==='escape'&&!e.defaultPrevented){e.preventDefault();e.stopPropagation();assistant.back();}
        return;
      }
      if(cmd&&k==='s'){e.preventDefault();e.target.blur();return review();}
      if(e.target.matches('input,textarea,select'))return;
      if(cmd&&k==='z'){e.preventDefault();return e.shiftKey?travel(draft.future,draft.past):travel(draft.past,draft.future);}
      if(cmd)return;
      if(k==='f'&&canvas){e.preventDefault();canvas.fit();}
      if(k==='escape'&&canvas?.cancel()){e.preventDefault();e.stopPropagation();}
    };
    draft.loadId=draft.loadId||0;
    if(quick)review();else render();
    load();
  }
  return {open};
})();
