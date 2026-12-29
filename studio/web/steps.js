'use strict';
const Steps=(()=>{
  let rules, filename;
  function documentNames(contract){
    rules=contract;
    filename=new RegExp('^(?:'+rules.pattern+')$');
  }
  const actions={
    identity:['Pass through','Pass one value through without changing it.'],
    join:['Join text','Combine text inputs in connection order. Choose what goes between them.','Separator'],
    template:['Write from a template','Insert any connected input where you need it.','Text template'],
    upper:['Make uppercase','Convert letters to uppercase. Other characters stay as they are.'],
    lower:['Make lowercase','Convert letters to lowercase. Other characters stay as they are.'],
    trim:['Trim whitespace','Remove spaces and line breaks at both ends of the text.'],
    append:['Add text at the end','Add the same text on each pass.','Text to add'],
    collect:['Group inputs','Create an object with one field for each connected input.'],
    bundle:['Pack inputs into a ZIP','Make one JSON file per input and add a file list.'],
    documents:['Choose files for a ZIP','Choose each filename and which part of an input it contains.'],
    dependencies:['Check a task plan','Read a list of tasks. Check the order, dependencies and owner conflicts.','Field containing the tasks'],
    program:['Combine several actions','Build an ordered series of local calculations or use fixed values.'],
    field:['Read one field','Choose a field in the incoming object. Set the output type to match it.','Field name'],
    contains:['Contains text','Check for an exact, case-sensitive phrase.','Text to find'],
    equals:['Equals text','Compare all the text, including case and spaces.','Expected text'],
    count:['Count items','Count Unicode code points in text, items in a list or fields in an object. One emoji can count as several code points.'],
    fixture:['Look up a value','Match an exact text input to a saved result.'],
    nonempty:['Has a value','Stop if the input is empty.'],
    sources:['Verify source files','Check every source against its inventory. Optionally require a specific inventory.','Inventory SHA-256 (optional)'],
    schema:['Matches a format','Check the incoming fields and their types against the expected format.']
  };
  const advanced=['documents','fixture','program'];
  const kindsWithControls=['script','check','loop'];
  const label=n=>n.kind==='repeat'?'loop':CycleEditor.returnValue?.(n)?'Cycle output':n.kind;
  function action(n){
    const value=CycleEditor.returnValue?.(n);
    return value?'Return '+value.output.id+' from '+value.source.label:actions[n.config.op]?.[0]||'';
  }
  const incoming=n=>graph.edges.filter(e=>e.to===n.id);
  function simplePreview(op){
    return ({upper:'Fox → FOX',lower:'Fox → fox',trim:'“  A note  ” → “A note”',count:'“Note” → 4'})[op];
  }
  function initial(n,op){
    const names=incoming(n).map(e=>e.port);
    if(op==='program'){
      const id=unique('value',names);
      return JSON.stringify({version:1,steps:[{let:id,op:'literal',args:[''],type:'text'}],result:id});
    }
    if(op==='documents'){
      const used=new Set(rules.reserved.map(name=>name.toLowerCase()));
      const names=incoming(n).map(e=>{
        const ext=e.type==='text'?'.txt':'.json';
        let name=e.port+ext;
        for(let i=2;used.has(name.toLowerCase());i++)name=e.port+'-'+i+ext;
        used.add(name.toLowerCase());
        return [name,'/'+e.port];
      });
      return JSON.stringify({version:1,documents:Object.fromEntries(names)});
    }
    if(op==='fixture')return '{"Example":{"result":""}}';
    if(op==='template')return names.map(name=>'{'+name+'}').join(' ');
    if(op==='dependencies')return 'tasks';
    return '';
  }
  function count(n){
    const {op,arg}=n.config;
    try{
      const v=JSON.parse(arg);
      const say=(n,word)=>n+' '+word+(n===1?'':'s');
      if(op==='documents')return say(Object.keys(v.documents).length,'file');
      if(op==='program')return say(v.steps.length,'action');
      if(op==='fixture')return say(Object.keys(v).length,'example');
    }catch(_){return 'Needs attention';}
  }
  function summary(n){
    if(n.kind==='repeat')return '<p>Run the pinned Cycle several times. Its output becomes the next input. Set zero to pass the input through.</p>';
    if(!kindsWithControls.includes(n.kind))return '';
    const {op,arg}=n.config,[title,hint,prompt]=actions[op]||[],links=incoming(n);
    const insert=(id,text)=>`<button class="raised edit" id="${id}">${esc(text)}</button>`;
    const rich=advanced.includes(op);
    const rows=op==='template'?5:['append','contains','equals','join'].includes(op)?2:false;
    const part=op==='program'?'actions':op==='fixture'?'examples':'files';
    const chips=op==='template'?links.map((e,i)=>insert('usePort'+i,'+ '+e.port)).join(''):
      op==='join'?['Space','Comma','New line','None'].map((text,i)=>insert('useSpace'+i,text)).join(''):'';
    const help=op==='equals'||op==='contains'?(n.kind==='check'?' A mismatch stops this step.':' The result is true or false.'):'';
    return `<div class="stepConfig">
      <label>${n.kind==='check'?'Rule':n.kind==='loop'?'Repeat this action':'Action'}
        <select id="cfg-op">${ops[n.kind].split(' ').map(id=>`<option value="${id}" ${op===id?'selected':''}>${esc(actions[id][0])}</option>`).join('')}</select>
      </label>
      <p>${esc(hint+help)}</p>
      ${simplePreview(op)?`<div class="sampleLine">${esc(simplePreview(op))}</div>`:''}
      ${rich?`<div class="row configAction"><strong>${esc(count(n))}</strong><span class="grow"></span>${button('editContents',(locked?'View ':'Edit ')+part+'…')}</div>`:''}
      ${prompt?field('cfg-arg',prompt,arg,rows,true):''}
      ${chips?`<div class="row wrap insertInputs">${chips}</div>`:''}
      ${op==='contains'?'<p id="phraseProblem" class="bad" role="status" hidden>Enter text in Text to find. Spaces alone are not enough.</p>':''}
      ${op==='collect'&&links.length?`<div class="inputSummary">${links.map(e=>`<div>${esc(e.port)}<span>${esc(e.type)}</span></div>`).join('')}</div>`:''}
      ${n.kind==='loop'?'<p>Run up to the chosen number of passes. With a stop phrase, the step fails if the result still lacks that phrase at the limit.</p>':''}
    </div>`;
  }
  // Inactive arguments belong only to this editing scope. They never enter
  // the graph, history snapshots, or another graph with matching node IDs.
  const drafts=new WeakMap();
  function changeAction(n,next){
    const c=n.config;
    let state=drafts.get(n);
    if(!state||state.scope!==epoch||state.graph!==graph||state.config!==c||state.kind!==n.kind){
      state={scope:epoch,graph,config:c,kind:n.kind,values:new Map()};
      drafts.set(n,state);
    }
    state.values.set(c.op,{arg:c.arg,out:n.out});
    const previous=state.values.get(next);
    c.arg=previous?.arg??initial(n,next);
    c.op=next;
    if(next==='program')n.out=previous?.out??'text';
    if(next==='field'&&previous)n.out=previous.out;
    propagate(graph);
  }
  function mount(n){
    if(!kindsWithControls.includes(n.kind))return;
    const conf=n.config,op=conf.op,scope=epoch,owner=graph;
    const active=()=>scope===epoch&&owner===graph&&current()===n&&n.config===conf&&conf.op===op;
    // Discard events queued by controls replaced during selection or undo.
    function guardControl(el,event){
      const handler=el[event];
      el[event]=e=>{
        if(active()&&$(el.id)===el)return handler(e);
      };
    }
    bind('cfg-op',next=>{
      if(op!==next)changeAction(n,next);
    },true);
    guardControl($('cfg-op'),'onchange');
    if($('editContents')){
      click('editContents',()=>open(n));
      guardControl($('editContents'),'onclick');
    }
    const input=$('cfg-arg');
    if(!input)return;
    function showProblem(text){
      if(op!=='contains')return;
      // Match the runtime's Python str.strip() without changing the criterion.
      const blank=!/[^\p{White_Space}\u001c-\u001f]/u.test(text);
      $('phraseProblem').hidden=!blank;
      input.setAttribute('aria-invalid',String(blank));
      input.setAttribute('aria-describedby','phraseProblem');
    }
    showProblem(conf.arg);
    live('cfg-arg',text=>{conf.arg=text;showProblem(text);});
    guardControl(input,'oninput');
    guardControl(input,'onblur');
    function paste(text,replace=false){
      if(!active()||input!==$('cfg-arg'))return;
      input.focus();
      if(replace)input.select();
      input.setRangeText(text,input.selectionStart,input.selectionEnd,'end');
      input.dispatchEvent(new Event('input'));
    }
    if(op==='join')[' ',', ','\n',''].forEach((v,i)=>click('useSpace'+i,()=>paste(v,true)));
    if(op==='template')incoming(n).forEach((e,i)=>click('usePort'+i,()=>paste('{'+e.port+'}')));
  }

  function palette(){
    const blocks=[
      ['input','Input','Collect a value when the workflow starts.'],
      ['agent','Agent','Ask a model for structured results.'],
      ['script','Script','Transform, combine or package data locally.'],
      ['check','Check','Require a value, a match or a format.'],
      ['review','Independent review','Evaluate an agent’s work against criteria.'],
      ['human','Human gate','Ask for a decision or collect answers.'],
      ['loop','Loop','Repeat an action or a Cycle.'],
      ['cycle','Cycle','Reuse a specific version of another graph.']
    ];
    modal('Add node',`<div class="grid stepPalette">${blocks.map(([kind,title,desc])=>
      `<button class="item" id="new-${kind}">${tile(kind)}<span><strong>${title}</strong><small>${desc}</small></span></button>`).join('')}</div>`);
    for(const [kind] of blocks) click('new-'+kind,()=>kind==='loop'?loopChooser():kind==='cycle'?chooseChild(kind):newNode(kind));
  }
  function loopChooser(){
    modal('What should repeat?',`<div class="stepPalette loopChoices">
      <button class="item" id="loopAction">${tile('script')}<span><strong>A text action</strong><small>Change text up to 25 times. Stop early when it contains a phrase.</small></span></button>
      <button class="item" id="loopCycle">${tile('cycle')}<span><strong>A whole Cycle</strong><small>Feed its result back as the next input for a fixed number of passes.</small></span></button>
      </div>${button('backPalette','Back','quiet')}`);
    click('loopAction',()=>newNode('loop'));
    click('loopCycle',()=>chooseChild('repeat'));
    click('backPalette',palette);
    $('loopAction').focus();
  }

  function documents(root,raw,links,publish){
    const data=ProgramEditor.parse(raw);
    if(ProgramEditor.kind(data?.version)!=='number'||data.version.token!=='1'||ProgramEditor.kind(data.documents)!=='object'||
       Object.keys(data).length!==2)throw Error('Check the document list in Advanced.');
    const list=Object.entries(data.documents).map(([name,path])=>{
      if(typeof path!=='string'||!path.startsWith('/')) throw Error('Invalid file source. Check Advanced.');
      const [port,...fields]=path.slice(1).split('/');
      const simple=fields.every(k=>/^[\w-]+$/.test(k));
      return {name,port,field:fields.join(simple?'.':'/'),simple,emptyKey:!simple&&fields.length===1&&!fields[0]};
    });
    root.innerHTML=`<div class="row fileHead"><p class="grow">Choose the name and source for each file. Studio adds a guide and a manifest.</p>
      ${locked?'':button('addFile','Add file','raised')}</div>
      <div id="fileList"></div><p role="status" class="bad" id="fileError"></p>`;
    const clip=s=>String(s||'').slice(0,58);
    function write(initial=false){
      const filenames=new Set(rules.reserved.map(n=>n.toLowerCase()));
      const docs=Object.create(null);
      let problem='';
      for(const item of list){
        const {name,port,field,simple,emptyKey}=item;
        if(filename.exec(name)?.[0]!==name){problem=rules.hint;break;}
        if(filenames.has(name.toLowerCase())){
          problem=name+' is already in this ZIP. Choose another name.';break;
        }
        filenames.add(name.toLowerCase());
        const edge=links.find(e=>e.port===port);
        if(!edge){problem='Choose a connected input for '+name+'.';break;}
        if(simple&&field&&!/^[\w-]+(\.[\w-]+)*$/.test(field)){
          problem='Use field names separated by dots, like notes.title. Advanced supports other keys.';break;
        }
        if(field&&!['object','array'].includes(edge.type)){
          problem=port+' is '+edge.type+'. Clear its field path to include the whole value.';break;
        }
        if(!field&&!emptyKey&&!name.endsWith('.json')&&edge.type!=='text'){
          problem='Choose a text field for '+name+' or save the entire input as .json.';break;
        }
        docs[name]='/'+port+(!field&&!emptyKey?'':'/'+(simple?field.replaceAll('.','/'):field));
      }
      if(!list.length)problem='Add at least one file.';
      if(list.length>rules.maximum)problem='Keep up to '+rules.maximum+' files in one ZIP.';
      $('fileError').textContent=problem;
      publish(problem?null:initial?raw:JSON.stringify({version:1,documents:docs}));
      if(problem&&initial)$('stepSource').disabled=false;
    }
    function draw(){
      $('fileList').innerHTML=list.map(({name,port,field:part,simple,emptyKey},i)=>{
        const edge=links.find(e=>e.port===port);
        const source=node(edge?.from);
        return `<div class="docLine">
          <label>Filename<input id="fileName${i}" aria-label="File ${i+1} name" value="${esc(name)}"${exactText}></label>
          <label>Input<select id="filePort${i}" aria-label="File ${i+1} input">${edge?'':'<option value="">Choose…</option>'}
          ${links.map(e=>`<option value="${esc(e.port)}" ${port===e.port?'selected':''}>${esc(e.port)} · ${esc(e.type)}</option>`).join('')}</select></label>
          <label>${simple?'Field path':'Path after input'}<input id="fileField${i}" aria-label="File ${i+1} field path" value="${esc(part)}" placeholder="${emptyKey?'Empty key':'Entire input'}"${exactText}></label>
          ${locked?'':`<button id="removeFile${i}" class="danger" aria-label="Remove file ${i+1}">${icon('close')}</button>`}
          <small id="fromFile${i}">${source?'From '+esc(clip(source.label)):'Connect an input'}</small></div>`;
      }).join('');
      list.forEach((item,i)=>{
        if(locked)return;
        $('fileName'+i).oninput=e=>{item.name=e.target.value;write();};
        $('fileField'+i).oninput=e=>{item.field=e.target.value;item.emptyKey=false;e.target.placeholder='Entire input';write();};
        $('filePort'+i).onchange=e=>{
          item.port=e.target.value;
          const source=node(links.find(l=>l.port===item.port)?.from);
          $('fromFile'+i).textContent=source?'From '+clip(source.label):'Connect an input';
          write();
        };
        click('removeFile'+i,()=>{
          list.splice(i,1);draw();write();
          ($('fileName'+Math.min(i,list.length-1))||$('addFile')).focus();
        });
      });
      if(locked)root.querySelectorAll('input,select').forEach(el=>{
        el.title=el.value;
        if(el instanceof HTMLInputElement)el.readOnly=true;else el.disabled=true;
      });
      else $('addFile').disabled=list.length>=128;
    }
    if(!locked)click('addFile',()=>{
      let index=1;
      while(list.some(d=>d.name.toLowerCase()==='file'+index+'.json'))index++;
      list.push({name:'File'+index+'.json',port:links[0]?.port||'',field:'',simple:true});
      draw();write();$('fileName'+(list.length-1)).select();
    });
    draw();
    if(!locked)write(true);
  }

  function open(n){
    const scope=epoch,rev=revision,c=n.config,op=c.op,edges=incoming(n);
    const unchanged=()=>scope===epoch&&rev===revision&&current()===n&&n.config===c&&c.op===op;
    const ports=Object.fromEntries(edges.map(e=>[e.port,e.type]));
    let raw=c.arg,valid=true,advanced=false,checking=false;
    const title={documents:'Files in the ZIP',fixture:'Lookup examples',program:'Local actions'}[op];
    modal(title,`<div id="stepWorkspace"></div>
      <div id="stepFooter">
        <p role="alert" class="bad" id="stepIssue"></p>
        <div class="row wrap">${button('stepSource','Advanced','quiet')}<span class="grow"></span>
          ${button('cancelStep',locked?'Done':'Cancel','quiet')}${locked?'':button('applyStep','Apply changes','primary')}</div>
      </div>`);
    $('modal').classList.add('stepsDialog');
    const workspace=$('stepWorkspace'),sourceButton=$('stepSource'),apply=$('applyStep'),message=$('stepIssue');
    function publish(value){
      valid=value!==null&&!workspace.querySelector('[data-incomplete]');
      if(valid)raw=value;
      if(apply)apply.disabled=!valid||checking;
      $('stepSource').disabled=!valid||checking;
      message.textContent='';
    }
    function draw(){
      workspace.replaceChildren();
      $('stepSource').textContent=advanced?'Back to editor':'Advanced';
      if(advanced){
        workspace.innerHTML=field('stepRaw','Configuration JSON',raw,14);
        $('stepRaw').className='mono';
        $('stepRaw').readOnly=locked;
        $('stepRaw').oninput=e=>publish(e.target.value);
        return;
      }
      try{
        if(op==='documents') documents(workspace,raw,edges,publish);
        if(op==='program'&&!ProgramEditor.mount(workspace,raw,ports,publish,locked)){
          valid=false;if(apply)apply.disabled=true;
        }
        if(op==='fixture'){
          const data=ProgramEditor.parse(raw);
          if(ProgramEditor.kind(data)!=='object'||Object.values(data).some(v=>ProgramEditor.kind(v)!=='object'))
            throw Error('Each example needs an input and an object result.');
          ProgramEditor.fields(workspace,data,()=>publish(ProgramEditor.encode(data)),locked,true);
        }
      }catch(error){
        message.textContent=error.message+' Open Advanced to inspect the source.';
        valid=false;if(apply)apply.disabled=true;
      }
    }
    click('stepSource',()=>{advanced=!advanced;publish(raw);draw();});
    click('cancelStep',closeModal);
    if(apply)click('applyStep',async()=>{
      if(checking||!valid||locked||!workspace.isConnected||!$('modal').open)return;
      if(!unchanged())throw Error('The draft changed. Reopen this step.');
      checking=apply.disabled=true;
      $('stepSource').disabled=true;workspace.inert=true;
      const text=raw;
      try{
        const answer=await api('script-config',{op,arg:text,ports});
        if(!workspace.isConnected||!$('modal').open)return;
        if(!unchanged()||locked||text!==raw)throw Error('The draft changed. Reopen this step.');
        closeModal();
        edit(()=>{n.config.arg=text;n.out=answer.out;propagate(graph);});
      }catch(error){
        if(message.isConnected){message.textContent=error.message;message.scrollIntoView({block:'nearest'});}
      }finally{checking=false;workspace.inert=false;apply.disabled=false;sourceButton.disabled=!valid;}
    });
    draw();
  }
  return {summary,mount,palette,label,action,documentNames};
})();
