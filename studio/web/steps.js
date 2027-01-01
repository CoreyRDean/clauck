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
    not_contains:['Does not contain text','Require the exact, case-sensitive phrase to be absent.','Text to find'],
    equals:['Equals text','Compare all the text, including case and spaces.','Expected text'],
    not_equals:['Does not equal text','Check whether the text differs, including case and spaces.','Text to exclude'],
    equals_input:['Inputs are equal','Compare two values of the same type. Case, spaces and list order count.'],
    not_equals_input:['Inputs are different','Look for a difference between two values of the same type. Case, spaces and list order count.'],
    contains_input:['First input contains second','Search the first text for the second. Case and spaces count. The second text must be nonblank.'],
    not_contains_input:['First input does not contain second','Check that the first text excludes the second. Case and spaces count. The second text must be nonblank.'],
    count:['Count items','Count Unicode code points in text, items in a list or fields in an object. One emoji can count as several code points.'],
    fixture:['Look up a value','Match an exact text input to a saved result.'],
    result:['Require a result','Stop if the preceding step was skipped or returned blank text, an empty list or an empty object. Zero and false count. Connect one input with Always.'],
    coverage_v1:['Match an approved reference','Compare a test plan or marked document with a separate approval. A match passes the draft through. A mismatch returns to the author for your review.'],
    text_receipt:['Match a text receipt','Connect the original text and the receipt object from a different step. Use Always on both wires. A match passes the text through.','Exact file name, including the extension'],
    questions:['Check the review questions','Require draft and questions as the only two text fields. Check the number of nonblank questions before the first decision.','Number of questions'],
    nonempty:['Has a value','Stop on empty text, lists or objects. Spaces, zero and false count as values.'],
    empty:['Does not have a value','Accept only empty text, lists or objects. Spaces, zero and false count as values.'],
    sources:['Verify source files','Check every source against its inventory. Optionally require a specific inventory.','Inventory SHA-256 (optional)'],
    schema:['Matches a format','Check the incoming fields and their types against the expected format.']
  };
  const advanced=['documents','fixture','program'];
  const kindsWithControls=['script','check','loop'];
  function label(n){
    if(CycleEditor.returnValue?.(n))return 'Cycle output';
    if(n.kind==='cycle'&&globalThis.CogShelf?.known(n.config.pin))return 'Cog';
    return ({api:'API call',dynamic:'Dynamic Cycle',halt:'Halt',program:'Script',script:'Transform',repeat:'Loop',loop:'Text loop'})[n.kind]||n.kind;
  }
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
    if(op==='questions')return '1';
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
  function coverageInputs(links){
    const inputs=[['approved','Person approval'],['draft','Authoring Agent']].map(([id,role])=>{
      const link=links.find(e=>e.port===id);
      return '<div>'+role+'<span>'+esc(link?link.from+(link.when==='always'?'':' · Use Always'):'Connect '+id)+'</span></div>';
    });
    return '<div class="inputSummary">'+inputs.join('')+'</div>'+
      '<details class="proofFields"><summary>How to prepare the inputs</summary>'+
      '<p>Send an object to a Person for approval. Connect that approval to the author and to this Check. Connect the author directly to this Check. Use Always on all three wires.</p>'+
      '<p>In the Agent’s output contract, choose a reference format. Include the same revision and policy. Use an empty conflicts list only after resolving every conflict.</p>'+
      '<p>For a plan, give each requirement and test its own ID. Link every requirement to a test with an expected result and method. Evidence is optional.</p>'+
      '<p>For a document, include each approved term on its own line, for example <code>[size] Two samples.</code> Studio compares those lines exactly. Review the surrounding text separately.</p></details>';
  }
  function coverageDetail(info){
    const c=info.coverage;
    if(!c||info.ports?.length!==2)return '';
    const rows=[];
    for(const [name,label] of [['approved','Approved input'],['draft','Draft']]){
      const p=info.ports.find(w=>w.port===name);
      if(!p||p.use!=='used'||!p.source||!/^[0-9a-f]{64}$/.test(p.version))return '';
      rows.push('<div>'+label+'<span>'+esc(p.source)+' · '+esc(p.version.slice(0,12))+'</span></div>');
    }
    const valid=n=>Number.isSafeInteger(n)&&n>0;
    const counts=valid(c.terms)?'Approved lines · '+c.terms:
      valid(c.requirements)&&valid(c.tests)&&Number.isSafeInteger(c.manual)&&c.manual>=0&&c.manual<=c.tests?
      'Requirements · '+c.requirements+' · Tests · '+c.tests+' · Manual · '+c.manual+
        (valid(c.evidence)?' · Evidence records · '+c.evidence:''):'';
    return counts?'<p>'+counts+'</p><div class="inputSummary">'+rows.join('')+'</div>':'';
  }
  function receiptInputs(links){
    const inputs=[['text','Original text'],['object','Receipt']].map(([type,role])=>{
      const wires=links.filter(e=>e.type===type);
      const value=wires.length?wires.map(e=>e.from+(e.outlet?' · '+e.outlet:'')+(e.when==='always'?'':' · Use Always')).join(', '):'Connect '+type;
      return '<div>'+role+'<span>'+esc(value)+'</span></div>';
    });
    return '<div class="inputSummary">'+inputs.join('')+'</div>'+
      '<details class="proofFields"><summary>Required receipt fields</summary>'+
      '<p><code>name</code> must match exactly. Set <code>bytesMatch</code> to the actual Boolean comparison result. Only true passes.</p>'+
      '<p>Include the UTF-8 byte count in <code>bytes</code>, the lowercase digest in <code>sha256</code> and the full text read back in <code>readback</code>.</p>'+
      '<p>Studio compares these inputs locally. It cannot confirm who read the file or where it was delivered.</p></details>';
  }
  function comparison(n,links){
    const pair=links.map((edge,i)=>{
      const role=['First','Second'][i]||'Extra';
      const source=edge.from+(edge.outlet?' · '+edge.outlet:'');
      return '<div>'+role+' · '+esc(source)+'<span>'+esc(edge.type)+'</span></div>';
    }).join('');
    const hint=links.length>2?'Remove extra connections. Use exactly two inputs.':
      links.length===2&&links[0].type!==links[1].type?'Choose two outputs of the same type.':
      links.length===2?'':'Select a source, choose Connect, then choose this step as the destination. Repeat for the second source.';
    return (hint?'<p>'+hint+'</p>':'')+
      (pair?'<div class="inputSummary">'+pair+'</div>':'')+
      (links.length===2&&!locked?button('swapInputs','Swap inputs','raised edit'):'');
  }
  function stopLabel(rule){
    const value=JSON.stringify(rule.value);
    if(rule.op==='field')return rule.field+' equals '+value;
    if(rule.op==='contains')return 'the text contains '+value;
    if(rule.op==='atLeast')return 'the number reaches '+value+' or higher';
    return 'the result is '+value;
  }
  function editStop(n){
    if(!n.config.until&&n.config.limit===0){
      $('cfg-limit').focus();
      throw Error('Set at least one pass before choosing Repeat until.');
    }
    const rev=revision,scope=epoch,rule=n.config.until,type=n.out;
    const object=type==='object',number=type==='number';
    const bool=type==='boolean'||(object&&typeof rule?.value==='boolean');
    modal('When should the loop stop?',`
      <label>Run the Cycle<select id="loopMode">
        <option value="count">Repeat a fixed number of times</option>
        <option value="until" selected>Repeat until a condition is met</option>
      </select></label>
      <div id="loopTest">
        ${object?field('loopKey','Top-level result field',rule?.field||'',false,true)+
          '<label>Field must equal<select id="loopKind"><option value="text">Exact text</option><option value="bool" '+(bool?'selected':'')+'>True or false</option></select></label>':''}
        ${object||type==='boolean'?field('loopBool','Required value',String(bool&&rule?rule.value:true),['true','false']):''}
        ${type==='boolean'?'':field('loopValue',number?'Result is at least this whole number':object?'Exact text · case-sensitive':'Result contains · case-sensitive',
          bool?'':rule?.value??'',number?false:2,true)}
        <p>Check the result after each pass, including the first. A match returns that result and skips all later passes.
        ${object?'A missing field or a different type does not match.':''}
        If nothing matches, the loop fails. You can inspect the last result.</p>
      </div>
      <p>Pass limit · ${esc(n.config.limit)}. Change this in the Inspector.</p>
      <p id="loopError" class="bad" role="alert"></p>
      <div class="row wrap">${button('cancelLoop','Cancel','quiet')}${button('saveLoop','Apply','primary')}</div>`);
    const mode=$('loopMode'),key=$('loopKey'),value=$('loopValue'),truth=$('loopBool'),kind=$('loopKind');
    function toggle(){
      const until=mode.value==='until',boolean=type==='boolean'||kind?.value==='bool';
      $('loopTest').hidden=!until;
      if(value)value.closest('label').hidden=boolean;
      if(truth)truth.closest('label').hidden=!boolean;
      $('loopError').textContent='';
    }
    mode.onchange=toggle;
    if(kind)kind.onchange=toggle;
    toggle();
    click('cancelLoop',()=>{closeModal();$('loopCondition')?.focus();});
    click('saveLoop',()=>{
      if(locked||snapshot||rev!==revision||scope!==epoch||n!==current()||!mode.isConnected)
        throw Error('The graph changed. Reopen the loop.');
      const fail=(el,message)=>{ $('loopError').textContent=message;el.focus(); };
      const until=mode.value==='until';
      let next;
      if(until){
        if(key&&(!slug.test(key.value)||['constructor','prototype','toString','hasOwnProperty'].includes(key.value)))
          return fail(key,'Use a field ID starting with a letter, up to 48 characters.');
        const boolean=type==='boolean'||kind?.value==='bool';
        if(number&&(!/^-?(0|[1-9]\d*)$/.test(value.value)||!Number.isSafeInteger(Number(value.value))))
          return fail(value,'Enter a whole number from −9007199254740991 to 9007199254740991.');
        if(!number&&!boolean&&!value.value.trim())
          return fail(value,'Enter nonblank text to look for.');
        next={op:object?'field':number?'atLeast':boolean?'equals':'contains',
          value:boolean?truth.value==='true':number?Number(value.value):value.value};
        if(object)next.field=key.value;
      }
      closeModal();
      edit(()=>{
        if(next)n.config.until=next;else delete n.config.until;
      });
      $('loopCondition')?.focus();
    });
    mode.focus();
  }
  function loopSummary(n){
    const child=graph.packages[n.config.pin];
    if(!child)return '<p class="bad">The Cycle for this loop is missing.</p>';
    const input=child.nodes.find(step=>step.kind==='input'),output=sink(child);
    if(!input||!output)return '<p class="bad">Choose a Cycle with one input and one output.</p>';
    const source=node(incoming(n)[0]?.from);
    return `<div class="loopFlow">
      <strong>Repeat <bdi>${esc(child.name)}</bdi></strong>
      <p>${source?'Start with the result from <bdi>'+esc(source.label)+'</bdi>.':'Connect a '+esc(input.out)+' value to start.'}
      Each pass sends <bdi>${esc(output.label)}</bdi> (<code>${esc(output.id)}</code>) back to <bdi>${esc(input.label)}</bdi> (<code>${esc(input.id)}</code>) for the next pass.</p>
      ${n.config.until?`<p><strong>Repeat until ${esc(stopLabel(n.config.until))}.</strong> Check after each pass. The first match becomes the result. No match at the limit fails the loop.</p>`:
      '<p>Repeat a fixed number of times. Use the last result. At 0 passes the input goes through unchanged.</p>'}
      ${n.out==='array'?'<p>Lists support fixed counts only.</p>':locked?'':button('loopCondition',n.config.until?'Edit stop condition…':'Repeat until…','raised edit')}
      ${GraphLibrary.usesModel(child)?'<p><strong>Each pass can use model allowance.</strong></p>':''}
    </div>`;
  }
  function scriptSummary(n){
    const c=n.config,links=incoming(n),ports=new Set(links.map(e=>e.port));
    const stdin=c.stdin==='@all'?'All inputs as JSON':c.stdin==='@none'?'Empty':c.stdin;
    const missing=[c.stdin,...c.argv].some(k=>k!=='@none'&&k!=='@all'&&!ports.has(k));
    const issue=!links.length?'Connect an input to make this step runnable.':
      missing?'A binding is disconnected. Edit the script to choose a connected input.':'';
    return '<section class="scriptSummary"><strong>'+(c.language==='python'?'Python':'Bash')+
      ' · '+esc(c.timeout)+' s</strong>'+
      '<p>Runs as your Mac user. Code can read files, change your system and use the network.</p>'+
      '<div class="inputSummary"><div>stdin<span>'+esc(stdin)+'</span></div>'+
      '<div>argv<span>'+esc(c.argv.join(' · ')||'None')+'</span></div>'+
      '<div>stdout<span>'+esc(n.out)+' · '+esc(c.maxBytes)+' bytes</span></div></div>'+
      (issue?'<p class="bad">'+issue+'</p>':'')+
      button('editScript',locked?'View script':'Edit script','raised')+'</section>';
  }
  function openScript(n){
    if(!finishInspectorEdit()||$('modal').open||current()!==n)return;
    const conf=n.config,owner=graph,scope=epoch,rev=revision;
    const ports=Object.fromEntries(incoming(n).map(e=>[e.port,e.type]));
    const dialog=$('modal'),events=new AbortController();
    modal((locked?'View':'Edit')+' script · '+n.label,'<div id="scriptWorkspace"></div>');
    dialog.classList.add('stepsDialog');
    const workspace=$('scriptWorkspace');
    const open=()=>dialog.open&&workspace===$('scriptWorkspace');
    function requireCurrent(){
      if(!open()||locked||snapshot||scope!==epoch||rev!==revision||owner!==graph||current()!==n||n.config!==conf)
        throw Error('The graph changed. Reopen the script before applying edits.');
    }
    async function commit({config,out}){
      requireCurrent();
      if(out!=='boolean'&&graph.edges.some(e=>e.from===n.id&&e.when!=='always'))
        throw Error('Conditional wires need a Boolean output. Change the wire condition first.');
      const result=await api('program-config',{node:{...n,config,out},ports});
      requireCurrent();
      if(result.ok!==true)throw Error('Could not verify the script settings.');
      edit(()=>{n.config=config;n.out=out;propagate(graph);});
      closeModal();
      $('editScript')?.focus();
    }
    const view=LocalScriptEditor.mount(workspace,n,ports,locked?null:commit);
    function protect(event){
      if(open()&&view.dirty()&&!confirm('Discard your unapplied script edits?')){
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }
    const capture={capture:true,signal:events.signal};
    dialog.addEventListener('cancel',protect,capture);
    $('close').addEventListener('click',protect,capture);
    dialog.addEventListener('close',()=>events.abort(),{once:true});
    view.focus();
  }

  function summary(n){
    if(n.kind==='halt')return HaltUI.editor(n);
    if(n.kind==='program')return scriptSummary(n);
    if(n.kind==='repeat')return loopSummary(n);
    if(!kindsWithControls.includes(n.kind))return '';
    const {op,arg}=n.config,[title,hint,prompt]=actions[op]||[],links=incoming(n);
    const insert=(id,text)=>`<button class="raised edit" id="${id}">${esc(text)}</button>`;
    const rich=advanced.includes(op);
    const paired=pairOps.includes(op);
    const rows=op==='template'?5:['append','join',...textTests].includes(op)?2:false;
    const part=op==='program'?'actions':op==='fixture'?'examples':'files';
    const chips=op==='template'?links.map((e,i)=>insert('usePort'+i,'+ '+e.port)).join(''):
      op==='join'?['Space','Comma','New line','None'].map((text,i)=>insert('useSpace'+i,text)).join(''):'';
    const help=paired||textTests.includes(op)?(n.kind==='script'?' The result is true or false.':
      paired?' On success, pass the first input through. Otherwise this step fails.':' A mismatch stops this step.'):'';
    return `<div class="stepConfig">
      <label>${n.kind==='check'?'Rule':n.kind==='loop'?'Repeat this text action':'Action'}
        <select id="cfg-op">${ops[n.kind].split(' ').map(id=>`<option value="${id}" ${op===id?'selected':''}>${esc(actions[id][0])}</option>`).join('')}</select>
      </label>
      <p>${esc(hint+help)}</p>
      ${n.kind==='check'&&['contains','not_contains','contains_input','not_contains_input','result','nonempty'].includes(op)?
        '<p class="proofHint">'+esc(ruleLimit(op))+'</p>':''}
      ${paired?comparison(n,links):op==='text_receipt'?receiptInputs(links):op==='coverage_v1'?coverageInputs(links):''}
      ${simplePreview(op)?`<div class="sampleLine">${esc(simplePreview(op))}</div>`:''}
      ${rich?`<div class="row configAction"><strong>${esc(count(n))}</strong><span class="grow"></span>${button('editContents',(locked?'View ':'Edit ')+part+'…')}</div>`:''}
      ${prompt?field('cfg-arg',prompt,arg,rows,true):''}
      ${chips?`<div class="row wrap insertInputs">${chips}</div>`:''}
      ${['contains','not_contains'].includes(op)?'<p id="phraseProblem" class="bad" role="status" hidden>Enter text in Text to find. Spaces alone are not enough.</p>':''}
      ${op==='collect'&&links.length?`<div class="inputSummary">${links.map(e=>`<div>${esc(e.port)}<span>${esc(e.type)}</span></div>`).join('')}</div>`:''}
      ${n.kind==='loop'?`${op==='append'?'':'<p>For a one-time change, use Transform. More passes usually give the same result.</p>'}
      <p>A stop phrase ends the loop as soon as it appears, even in the starting text. If it is still missing at the limit, the step fails.</p>`:''}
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
    if(next==='coverage_v1'){
      const links=incoming(n),roles=links.map(e=>coveragePort(node(e.from)));
      if(links.some((e,i)=>!roles[i]||e.when!=='always'||e.type!=='object'||e.outlet)||
          new Set(roles).size!==roles.length)
        throw Error('Keep only the Person approval and authoring Agent. Use Always on both object inputs.');
      links.forEach((e,i)=>e.port=roles[i]);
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
    if(n.kind==='repeat'&&$('loopCondition')){
      click('loopCondition',()=>{if(!locked&&current()===n&&finishInspectorEdit())editStop(n);});
      return;
    }
    if(n.kind==='halt')return HaltUI.bindEditor(n);
    if(n.kind==='program'){
      click('editScript',()=>openScript(n));
      return;
    }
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
    if(pairOps.includes(op)&&!locked&&$('swapInputs')){
      click('swapInputs',()=>edit(()=>{
        const edges=graph.edges,links=incoming(n);
        if(links.length!==2)throw Error('Connect two inputs first.');
        const [first,second]=links.map(edge=>edges.indexOf(edge));
        [edges[first],edges[second]]=[edges[second],edges[first]];
        propagate(graph);
      }));
      guardControl($('swapInputs'),'onclick');
    }
    if($('editContents')){
      click('editContents',()=>open(n));
      guardControl($('editContents'),'onclick');
    }
    const input=$('cfg-arg');
    if(!input)return;
    function showProblem(text){
      if(!['contains','not_contains'].includes(op))return;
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
      ['input','Input','Collect a value when the run starts.'],
      ['agent','Agent','Ask a model for structured results.'],
      ['halt','Halt','Stop the entire run, even from a nested Cycle.'],
      ['program','Script','Run Bash or Python as your Mac user.'],
      ['api','API call','Map an HTTPS request and try a sample response.'],
      ['script','Transform','Change, combine or package values once.'],
      ['check','Check','Require a value, a match or a format.'],
      ['review','Independent review','Evaluate an agent’s work against criteria.'],
      ['human','Human gate','Ask for a decision or collect answers.'],
      ['loop','Loop','Repeat a whole Cycle. Each result feeds the next pass.'],
      ['dynamic','Dynamic Cycle','Review a folder plan, checklist or custom Cycle before it runs.'],
      ['cycle','Cycle','Reuse a specific version of another Cycle.']
    ];
    modal('Add Cog',`<div class="grid stepPalette">${blocks.map(([kind,title,desc])=>
      `<button class="item" id="new-${kind}">${tile(kind)}<span><strong>${title}</strong><small>${desc}</small></span></button>`).join('')}</div>`);
    if(globalThis.CogShelf&&$('content')?.querySelector?.('.stepPalette')){
      $('content').querySelector('.stepPalette').insertAdjacentHTML('beforeend',
        `<button class="item" id="new-cog">${tile('cycle')}<span><strong>Cogs</strong>
          <small>Design or reuse one configured step.</small></span></button>`);
      click('new-cog',CogShelf.show);
    }
    for(const [kind] of blocks) click('new-'+kind,()=>kind==='loop'?chooseChild('repeat'):kind==='cycle'?chooseChild(kind):newNode(kind));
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
  function ruleLimit(op){
    if(op==='result'||op==='nonempty')
      return 'Presence only. A receipt with bytesMatch set to false can pass. Use Match a text receipt to compare the contents.';
    if(op==='coverage_v1')return 'Matches the approved revision, declared test plan or marked lines. Check the meaning, execution and delivery separately.';
    if(op==='text_receipt')return 'Compares the name, match flag, byte count, SHA-256 and readback with supplied text. File origin, delivery and behavior remain unverified.';
    if(op==='schema')return 'A valid format can still contain a failed result.';
    if(op==='sources')return 'Matching the supplied inventory cannot establish what an Agent read.';
    if(op==='questions')return 'The question count leaves answer quality open.';
    if(op==='empty')return 'Tests emptiness only.';
    if(op.includes('contains'))return 'Text only. Matching tags can hide broken code. Test syntax, launch and interaction separately.';
    return 'Compares supplied values. It does not check how they were produced.';
  }
  function proofList(work){
    const checks=[...work.definitions.values()].filter(({step})=>step.kind==='check');
    if(!checks.length)return '';
    const groups=new Map();
    for(const {key,step} of checks){
      const op=step.config.op;
      if(!groups.has(op))groups.set(op,[]);
      groups.get(op).push(step.label+' · '+key);
    }
    return '<details class="setupReview proofList"><summary>What the checks cover · '+checks.length+'</summary>'+
      '<small>Planned rules only. A simulation, a review and a human decision give different evidence.</small>'+
      [...groups].map(([op,names])=>'<div class="setupCompact"><strong>'+esc(actions[op]?.[0]||op)+'</strong>'+
        '<p>'+esc(ruleLimit(op))+'</p><small>'+names.map(esc).join('<br>')+'</small></div>').join('')+'</details>';
  }
  function checkDetail(info,state){
    const op=info.checkRule;
    if(info.kind!=='check'||!op||!actions[op])return '';
    const coverage=op==='coverage_v1'?coverageDetail(info):'';
    const pinned=(op!=='coverage_v1'||!!coverage)&&state.status==='completed'&&info.verified===true&&typeof state.version==='string'&&
      info.ports?.length&&info.ports.every(p=>p.use==='used')&&
      (op!=='text_receipt'||info.ports.length===2&&/^[0-9a-f]{64}$/.test(info.textSHA256));
    const heading=pinned?'Local check · '+state.version.slice(0,12):state.status==='failed'?'Local check failed':'Rule only · No confirmed match';
    const proof=op==='coverage_v1'?(pinned?coverage:''):op==='text_receipt'?'<p>Expected file · <bdi>'+esc(info.receiptName)+'</bdi></p>'+
      (pinned?'<p>Text SHA-256 · <code>'+esc(info.textSHA256)+'</code></p>':''):'';
    return '<section class="proofDetail" aria-label="Check evidence"><small>'+esc(heading)+'</small><strong>'+
      esc(actions[op][0])+'</strong>'+proof+'<p>'+esc(ruleLimit(op))+'</p></section>';
  }
  return {summary,mount,palette,label,action,documentNames,stopLabel,proofList,checkDetail};
})();
