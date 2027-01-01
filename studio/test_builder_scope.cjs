'use strict';
// Run with node studio/test_builder_scope.cjs. Only synthetic in-memory previews.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,'');
const fields={modal:{open:false}},previews=[],sent=[];
let html='';
const context=vm.createContext({
  window:{},location:{},document:{getElementById:id=>fields[id]},sessionStorage:{getItem:()=>null},
  dialog(title,body){
    html=body;
    fields.modal.open=true;
    for(const [,id] of body.matchAll(/ id="([^"]+)"/g)) fields[id]={value:'',checked:false};
  },
  close(){fields.modal.open=false;},
  request(op,data){
    assert.equal(op,'build-preview');
    return new Promise(resolve=>previews.push({data,resolve}));
  },
  send:data=>sent.push(data)
});
const run=code=>vm.runInContext(code,context);
run(fs.readFileSync(__dirname+'/web/proposal-edits.js','utf8'));
run(source);
run(`
  api=request;modal=dialog;closeModal=close;
  const leaf={...empty(),name:'<Editor>',version:'1.0.0'};
  const nested=(id,child)=>({...empty(),name:'Group',
    nodes:[{kind:'cycle',id,label:id,config:{pin:'key'}}],packages:{key:child}});
  graph=nested('outer',nested('inner',leaf));
  library=[{...leaf,name:'Unrelated'}, {...leaf,name:'Report formatter'}, {...leaf,name:'Draft'},
    {...leaf,name:'Standalone',nodes:[{kind:'agent',config:{startOnRun:true}}]}];
  savedPins=['a'.repeat(64),'b'.repeat(64),null,'c'.repeat(64)];
  const payload={graph,intent:'Use the report formatter inside <Editor>'};
  const choices=builderChoices(payload);
  reviewBuilderRequest(payload,send,choices);
`);
function select(field,value){
  fields[field].value=value;
  fields[field].onchange();
}
function tick(){return new Promise(resolve=>setImmediate(resolve));}
function done(preview,material){
  preview.resolve({bytes:1,packages:0,retained:[],prompt:material,schema:{},ticket:material,material});
  return tick();
}
(async()=>{
  assert.equal(previews.length,0,'Nested edits require an explicit target');
  assert.match(html,/Match · outer → inner · &lt;Editor&gt;/);
  assert.match(html,/Possible match · Report formatter/);
  assert.doesNotMatch(html,/Draft|Standalone/);
  select('editPath','0');
  const stale=previews.shift();
  assert.deepEqual(Array.from(stale.data.path),['outer','inner']);
  assert.ok(!('reuse' in stale.data));
  fields.shareConfig.checked=true;fields.shareConfig.onchange();
  await done(previews.shift(),'shared');
  await done(stale,'old');
  assert.equal(fields.outbound.textContent,'shared');
  fields.shareLarge.checked=true;fields.shareLarge.onchange();
  const large=previews.shift();
  assert.equal(large.data.shareLarge,true);
  select('editPath','root');
  const root=previews.shift();
  assert.equal(root.data.share,false);
  assert.equal(root.data.shareLarge,false);
  assert.ok(!('path' in root.data));
  await done(large,'large');
  assert.equal(fields.confirmSend.disabled,true);
  await done(root,'root');
  select('reusePin','0');
  const selected=previews.shift();
  assert.equal(selected.data.reuse,'b'.repeat(64));
  assert.ok(!JSON.stringify(selected.data).includes('Unrelated'));
  await fields.confirmSend.onclick();
  assert.equal(sent.length,0);
  await done(selected,'reviewed');
  fields.reusePin.value='1';
  await fields.confirmSend.onclick();
  assert.equal(sent.length,0,'Selection must match the reviewed request');
  fields.reusePin.value='0';
  await fields.confirmSend.onclick();
  assert.equal(sent.length,1);
  assert.equal(sent[0].material,'reviewed');
  assert.equal(sent[0].reuse,'b'.repeat(64));
  run(`
    graph.nodes.push({kind:'agent',id:'author',label:'<Author>',config:{prompt:'Private guidance'}},
                     {kind:'agent',id:'reader',label:'Reader',config:{prompt:'Read the draft'}});
    const focused={...payload,intent:'Revise the reader instructions'};
    const requestOptions=builderChoices(focused);
    reviewBuilderRequest(focused,send,requestOptions);
  `);
  assert.match(html,/&lt;Author&gt;/);
  assert.equal(run('requestOptions.tasks[0].id'),'reader');
  assert.equal(fields.editTask.value,'','Ranking is local only');
  assert.equal(previews.length,0);
  select('editPath','0');
  const old=previews.shift();
  fields.shareConfig.checked=true;fields.shareConfig.onchange();
  const full=previews.shift();
  select('editTask','author');
  const author=previews.shift();
  assert.equal(author.data.taskOnly,'author');
  assert.equal(fields.workflowContext.hidden,true);
  assert.equal(fields.taskText.textContent,'Private guidance');
  assert.equal(author.data.share,false);
  assert.ok(!('path' in author.data));
  select('editTask','reader');
  const reader=previews.shift();
  assert.equal(reader.data.taskOnly,'reader');
  assert.equal(fields.taskText.textContent,'Read the draft');
  await done(full,'all');
  await done(old,'old graph');
  await done(author,'old preview');
  assert.equal(fields.outbound.textContent,'');
  assert.equal(fields.confirmSend.disabled,true);
  await done(reader,'wrong scope');
  assert.equal(fields.confirmSend.disabled,true);
  assert.match(fields.outboundInfo.textContent,/does not match/);
  select('editTask','');
  assert.equal(fields.workflowContext.hidden,false);
  assert.equal(fields.taskText.textContent,'');
  assert.equal(fields.shareConfig.checked,false);
  assert.equal(previews.length,0);
  select('editTask','reader');
  const current=previews.shift();
  current.resolve({bytes:9,retained:[],packages:0,prompt:'Only this',ticket:'one',
    schema:{},material:'just reader',taskOnly:'reader'});
  await tick();
  assert.equal(fields.confirmSend.disabled,false);
  fields.editTask.value='author';
  await fields.confirmSend.onclick();
  assert.equal(sent.length,1);
  fields.editTask.value='reader';
  await fields.confirmSend.onclick();
  assert.equal(sent.length,2);
  assert.equal(sent[1].taskOnly,'reader');
  assert.equal(sent[1].material,'just reader');
  run(`
    const original=copy(graph);
    const changed=copy(graph);
    changed.nodes[2].config.prompt='Revised <input>';
    const answer={graph:changed,taskOnly:'reader'};
    checkTaskReply(answer,graph,'reader');
  `);
  assert.match(run('taskCompare(taskChanges.get(answer.graph))'),/Revised &lt;input&gt;/);
  for(const edit of [
    "data.taskOnly='author'","delete data.taskOnly","data.question='OK?'",
    "data.graph.nodes[2].config.prompt='Read the draft'",
    "data.graph.nodes[2].config.access={runTools:true}",
    "data.graph.nodes[1].config.prompt='Elsewhere'",
    "data.graph.packages={}","data.graph.nodes.reverse()"
  ]){
    assert.throws(()=>run(`{ const data=copy(answer); ${edit}; checkTaskReply(data,graph,'reader'); }`),/does not match/);
    assert.equal(run('same(graph,original)'),true);
  }
  run(`
    messages=[['Question','Which?','Original',null,null,revision,'codex','reader']];
    revision++;
    reviewBuilderRequest({...focused,taskOnly:'reader'},send,requestOptions);
  `);
  assert.equal(previews.length,0);
  assert.equal(fields.confirmSend.disabled,true);
  assert.match(fields.outboundInfo.textContent,/workflow changed/);
  run("endContinuation()");
  assert.equal(run("pendingTask()"),undefined);
  console.log('Builder scope checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
