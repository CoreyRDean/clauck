'use strict';
// Run with node studio/test_inspector.cjs. Simulate DOM events and record API calls.
const assert=require('node:assert/strict');
const vm=require('node:vm'), fs=require('node:fs');
const elements=new Map(), calls=[], listeners={};
const document={body:{dataset:{}},getElementById:id=>elements.get(id)};
function mount(html){
  for(const id of ['smithWrite','smithWriting','smithWritingBody']) elements.delete(id);
  for(const [,id,value] of html.matchAll(/ id="([^"]+)"(?: value="([^"]*)")?/g)) element(id,value);
  for(const [,id,value] of html.matchAll(/<textarea id="([^"]+)"[^>]*>\n?([\s\S]*?)<\/textarea>/g))
    elements.get(id).value=value.replace(/\r\n?/g,'\n');
  for(const [,id,attrs,body] of html.matchAll(/<select id="([^"]+)"([^>]*)>([\s\S]*?)<\/select>/g)){
    const select=elements.get(id);
    select.disabled=/\bdisabled\b/.test(attrs);
    select.options=Array.from(body.matchAll(/<option ([^>]*)>/g),([,text])=>({
      value:text.match(/value="([^"]*)"/)[1],selected:/\bselected\b/.test(text),disabled:/\bdisabled\b/.test(text)
    }));
    select.value=(select.options.find(o=>o.selected)||select.options[0])?.value||'';
  }
}
function element(id,value=''){
  const control={id,value,isConnected:true,classList:{toggle(){}},
    setSelectionRange(start,end,direction='none'){Object.assign(this,{selectionStart:start,selectionEnd:end,selectionDirection:direction});},
    setAttribute(key,v){this[key]=v;},focus(){document.activeElement=this;},
    blur(){document.activeElement=null;this.onchange?.({target:this});this.onblur?.();},
    querySelectorAll(){return [];},closest(){return this;},matches(){return true;},insertAdjacentHTML(_,html){mount(html);},
    set innerHTML(html){if(id==='panel'){for(const e of elements.values()) if(e.onchange)e.isConnected=false;
      elements.delete('cfg-target');elements.delete('revisionHelp');mount(html);}}
  };
  elements.set(id,control);
  return control;
}
const window={addEventListener(type,fn){listeners[type]=fn;}};
const env=vm.createContext({TextEncoder,window,document,location:{},sessionStorage:{getItem(){}},calls,
  CycleEditor:{aliasSummary:()=>'',summary:()=>'',mount(){},panel(){},track(){},reset(){},refresh(){},issuesFor:()=>'',inputLabel:e=>e.port},Steps:{label:()=>'',summary:()=>'',mount(){}},
  Forms:{summary:()=>'',mount(){}},GraphLibrary:{duplicate(){calls.push('duplicate');}},clearTimeout,setTimeout:()=>0});
const run=code=>vm.runInContext(code,env);
for(const id of 'panel status inspectTab runsTab save undo redo modal toast send'.split(' ')) element(id);
run(fs.readFileSync(__dirname+'/web/returns.js','utf8'));
run(fs.readFileSync(process.argv[2]||__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  render=panel=>{if(panel!==false)renderPanel();};
  queueDraftCheck=()=>{};
  api=async op=>{calls.push(op);return {digest:'test',effects:[],plan:{}};};
  modal=title=>calls.push(title);
  planSummary=()=>'';
  graph.nodes=[{id:'A',kind:'repeat',label:'Repeat',out:'text',config:{pin:'abc',limit:2}},
    {id:'B',kind:'human',label:'Approve',out:'text',config:{prompt:'OK?'}}];
  selection='A';saved=JSON.stringify(graph);render();
`);
const get=document.getElementById;
function type(id,value){
  const field=get(id);field.focus();field.value=value;field.oninput?.();
  return field;
}
(async()=>{
  type('cfg-limit','257').blur();
  await run('validate()');
  assert.deepEqual(calls,[],'Validate must not submit the previous graph');
  assert.equal(get('cfg-limit').value,'257');
  assert.equal(get('cfg-limit')['aria-invalid'],'true');
  assert.equal(run('current().config.limit'),2);
  assert.equal(run('past.length'),0);
  const rejected=get('cfg-limit');
  run('renderPanel()');
  assert.equal(get('cfg-limit'),rejected);
  for(const type of ['pointerdown','click','submit']){
    const event={type,target:element('library'),preventDefault(){this.prevented=true;},
      stopImmediatePropagation(){this.stopped=true;}};
    run('guardInspectorAction')(event);
    assert.ok(event.prevented&&event.stopped);
  }
  await run('save()');
  await run('startDialog()');
  await run("key({key:'s',metaKey:true,shiftKey:true,target:$('cfg-limit'),preventDefault(){}})");
  assert.notEqual(await window.studioUpdateReadiness(),'ready:');
  assert.deepEqual(calls,[]);
  type('cfg-limit','25').blur();
  assert.equal(run('current().config.limit'),25);
  assert.equal(run('past.length'),1);
  await run('validate()');
  assert.deepEqual(calls.splice(0),['validate','Graph is valid']);
  type('id','B').blur();
  assert.equal(get('id').value,'B');
  await get('revertField').onclick();
  assert.equal(get('id').value,'A');
  assert.equal(run('past.length'),1);
  run("selection='B';render()");
  for(const kind of ['script','check','human']){
    run("current().kind='"+kind+"';render()");
    assert.equal(get('cfg-target'),undefined,kind+' without an upstream agent');
    assert.equal(get('revisionHelp'),undefined);
  }
  assert.equal(get('cfg-expiresAfter')['aria-describedby'],'decisionWindowHelp');
  assert.ok(get('decisionWindowHelp'));
  type('cfg-expiresAfter','604801');
  await run('validate()');
  assert.deepEqual(calls,[]);
  assert.equal(get('cfg-expiresAfter').value,'604801');
  await get('revertField').onclick();
  assert.equal(get('cfg-expiresAfter').value,'');
  assert.equal(window.studioInspectorPending,false);
  // If typing starts while Validate waits, ignore the response for the old value.
  run("api=()=>new Promise(resolve=>window.resolve=resolve)");
  const checking=run('validate()');
  type('cfg-expiresAfter','0');
  window.resolve({effects:[],plan:{},digest:'stale'});
  await checking;
  assert.deepEqual(calls,[]);
  type('cfg-expiresAfter','1').blur();
  assert.equal(run('current().config.expiresAfter'),1);
  type('cfg-expiresAfter','1.5').blur();
  assert.equal(get('cfg-expiresAfter')['aria-invalid'],'true');
  assert.equal(run('current().config.expiresAfter'),1);
  type('cfg-expiresAfter','604800').blur();
  assert.equal(run('current().config.expiresAfter'),604800);
  type('cfg-expiresAfter','').blur();
  assert.equal(run("'expiresAfter' in current().config"),false);
  // A disconnected target stays visible until the user repairs or clears it.
  run(`
    const writer=id=>({id,kind:'agent',label:id,out:'object',config:{prompt:'Draft',fields:['text']}});
    graph.nodes.push(writer('Draft'),writer('draft'),writer('Other'));
    graph.edges=[{from:'Draft',to:'draft'},{from:'draft',to:'B'}];
    current().config.target='Other';
    render();
  `);
  const target=()=>get('cfg-target');
  assert.equal(target().value,'Other');
  assert.ok(target().options.find(o=>o.value==='Other').disabled);
  assert.deepEqual(target().options.filter(o=>!o.disabled).map(o=>o.value),['','Draft','draft']);
  for(const kind of ['script','check']){
    run("current().kind='"+kind+"';render()");
    assert.equal(target().value,'Other');
    assert.deepEqual(target().options.filter(o=>!o.disabled).map(o=>o.value),['','Draft','draft']);
  }
  run("current().kind='human';render()");
  type('cfg-target','Draft').blur();
  assert.equal(run('current().config.target'),'Draft');
  run("graph.edges=[];render()");
  assert.equal(target().value,'Draft');
  assert.equal(target().disabled,false);
  type('cfg-expiresAfter','-1').blur();
  run('renderPanel()');
  assert.equal(get('cfg-expiresAfter').value,'-1');
  assert.equal(target().value,'Draft');
  await get('revertField').onclick();
  const before=run('past.length');
  type('cfg-target','').blur();
  assert.equal(run("'target' in current().config"),false);
  assert.equal(run('past.length'),before+1);
  assert.equal(get('revisionHelp'),undefined);
  assert.equal(target(),undefined,'An unrelated agent is not a revision target');
  run('travel(past,future)');
  assert.equal(target().value,'Draft');
  run(`
    graph.nodes.push({id:'judge',kind:'review',label:'Review',out:'object',config:{criteria:['Clear'],target:'Draft'}});
    graph.edges=[{from:'Draft',to:'judge',port:'artifact'},{from:'draft',to:'judge',port:'context'}];
    selection='judge';render();
  `);
  assert.equal(target().value,'Draft');
  assert.ok(target().disabled);
  assert.deepEqual(target().options.map(o=>o.value),['','Draft']);
  run("graph.edges=[];current().config.target='';render()");
  assert.ok(target().disabled);
  assert.equal(target().value,'','Review still needs an author');
  run(`
    graph=empty();
    graph.nodes=[{id:'src',kind:'input',label:'Source',config:{},out:'object'},
      {id:'gen',kind:'dynamic',label:'Dynamic Cycle',config:copy(kinds.dynamic[1]),out:'array'},
      {id:'last',kind:'script',label:'Next',config:{op:'identity',arg:''},out:'array'}];
    selection='gen';
    connect(graph,'src','gen');connect(graph,'gen','last');render();
  `);
  assert.equal(get('dynamicGenerator').value,'folders');
  assert.equal(get('out').disabled,true);
  assert.equal(run("node('last').out"),'array');
  assert.throws(()=>run("connect(graph,'src','gen')"),/one input/);
  type('dynamicGenerator','agent').blur();
  assert.equal(get('out').disabled,false);
  for(const out of ['number','boolean','object','array','text']){
    type('out',out).blur();
    assert.equal(run("node('last').out"),out);
    assert.equal(run('graph.edges[0].type'),'object');
    assert.equal(run('graph.edges[1].type'),out);
  }
  for(const [id,bad,good] of [['dynamicSteps','0','1'],['dynamicIterations','1.5','0'],
                              ['dynamicSteps','257','256'],['dynamicIterations','257','256'],
                              ['dynamicGoal','  ','Write a short plan']]){
    type(id,bad).blur();
    assert.equal(get(id)['aria-invalid'],'true');
    type(id,good).blur();
    assert.equal(window.studioInspectorPending,false);
  }
  type('dynamicGuidance','Use plain words.').blur();
  for(const id of ['allowInference','allowScripts','allowHalt']){
    get(id).checked=true;
    get(id).onchange();
  }
  const agent=JSON.parse(run("JSON.stringify(current().config)"));
  assert.deepEqual(agent,{goal:'Write a short plan',guidance:'Use plain words.',generator:'agent',
    maxSteps:256,maxIterations:256,allowInference:true,allowScripts:true,allowHalt:true});
  type('dynamicGenerator','folders').blur();
  assert.equal(run("node('last').out"),'array');
  assert.ok(run("!current().config.allowInference&&!current().config.allowScripts&&!current().config.allowHalt"));
  run('travel(past,future)');
  assert.deepEqual(JSON.parse(run("JSON.stringify(current().config)")),agent);
  assert.equal(run("node('last').out"),'text');
  // Only the editable root Agent can offer an Instructions draft.
  let request,opened=0,resumed=0,closed=0;
  env.Contracts={summary:()=>'',mount(){}};
  run("api=op=>calls.push(op); graph=empty(); graph.nodes=[writer('A'),writer('B')]; selection='A'; past=[]; render()");
  assert.equal(get('smithWrite'),undefined);
  env.SmithWriting={open(ctx){opened++;request=ctx;},close(){closed++;request?.cancel();},resume(){resumed++;}};
  for(const setup of ['parents=[{}]','locked=true','snapshot={}',"current().kind='human'"]){
    run(setup+';render()');
    assert.equal(get('smithWrite'),undefined,setup);
    run("parents=[];locked=false;snapshot=null;current().kind='agent'");
  }
  run('render()');
  const prompt=()=>get('cfg-prompt'),start=()=>get('smithWrite').onclick();
  assert.ok(get('smithWritingBody'));
  assert.equal(get('smithWrite')['aria-controls'],'smithWritingBody');
  const f=type('cfg-prompt','one 😁 two');
  f.setSelectionRange(4,6,'backward');
  f.onpointerdown({button:2});
  f.setSelectionRange(0,0);
  f.oncontextmenu({preventDefault(){assert.fail('Keep the native menu');}});
  for(const key of ['F10','ContextMenu']){
    let prevented=false;
    f.focus();
    f.onkeydown({key,shiftKey:key==='F10',preventDefault(){prevented=true;}});
    assert.ok(prevented);
    assert.equal(document.activeElement,get('smithWrite'));
  }
  assert.equal(opened,0);
  f.focus();
  await start();
  assert.deepEqual([request.start,request.end,request.direction,request.text],[4,6,'backward','😁']);
  assert.equal(run('past.length'),1,'typing is committed separately');
  f.focus();
  await start();
  assert.equal(resumed,1);
  document.querySelector=()=>({});
  assert.ok(request.valid(),'An unrelated dialog must not invalidate the reply');
  assert.equal(request.ready(),false);
  assert.equal(request.apply('Draft'),false);
  delete document.querySelector;
  assert.equal(request.ready(),true);
  assert.equal(request.apply('x\ry'),false);
  assert.equal(request.apply('\ud800'),false);
  assert.ok(request.apply('A\nB'));
  assert.equal(prompt().value,'one A\nB two');
  assert.equal(document.activeElement,prompt());
  assert.deepEqual([prompt().selectionStart,prompt().selectionEnd],[4,7]);
  assert.equal(request.apply('again'),false);
  assert.equal(run('past.length'),2);
  run('travel(past,future)');
  assert.equal(prompt().value,'one 😁 two');
  assert.equal(request.valid(),false);
  const tries=opened;
  prompt().setSelectionRange(5,5);
  await start();
  prompt().setSelectionRange(0,0);
  prompt().oncompositionstart();
  await start();
  prompt().oncompositionend();
  run("current().config.prompt='one\\r two';render()");
  prompt().setSelectionRange(0,0);
  await start();
  assert.equal(opened,tries);
  run("current().config.prompt='Draft';render()");
  prompt().setSelectionRange(2,2);
  await start();
  assert.equal(request.text,'');
  assert.match(request.problem('🐝'.repeat(500000)),/2 MB/);
  assert.equal(request.apply('  '),false);
  assert.ok(request.apply('x'));
  assert.equal(prompt().value,'Drxaft');
  for(const state of ['locked=true','snapshot={}','drag={}','epoch++','revision++','proposal={}',
      'saving=true','parents=[{}]',"selection='B'","$('cfg-prompt').disabled=true",'render()']){
    prompt().setSelectionRange(0,1);
    await start();
    assert.ok(request.valid(),state);
    run(state);
    assert.equal(request.apply('wrong'),false,state);
    run("locked=false;snapshot=null;drag=null;proposal=null;saving=false;parents=[];selection='A';render()");
    assert.equal(prompt().value,'Drxaft');
  }
  prompt().setSelectionRange(0,1);
  await start();
  const count=closed;
  prompt().setSelectionRange(2,2);
  prompt().onselectionchange();
  prompt().setSelectionRange(0,1);
  assert.equal(closed,count+1);
  assert.equal(request.apply('late'),false);
  await start();
  const cancelled=request;
  request.cancel();
  assert.equal(request.apply('cancelled'),false);
  await start();
  cancelled.cancel();
  assert.equal(request.valid(),true,'stale cancellation cannot affect the new request');
  type('cfg-prompt','changed').blur();
  run('travel(past,future)');
  assert.equal(request.apply('late'),false);
  run("current().config={prompt:'',fields:['text'],startOnRun:true,access:{tools:[],instructions:[]}};render()");
  prompt().setSelectionRange(0,0);
  await start();
  assert.match(request.problem('Add {topic}'),/placeholder/);
  assert.equal(request.apply('Add {topic}'),false);
  assert.equal(request.apply('Draft an example'),true);
  assert.equal(prompt().value,'Draft an example');
  assert.deepEqual(calls,[]);
  console.log('Inspector regression checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
