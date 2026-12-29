'use strict';
const assert=require('node:assert/strict');
const {test}=require('node:test');
const vm=require('node:vm');
const source=require('node:fs').readFileSync(process.argv[2]||__dirname+'/web/studio.js','utf8');
const original={name:'Example',version:'1.0.0',format:1,edges:[],packages:{},
  nodes:[{id:'child',kind:'cycle',config:{pin:'a'.repeat(64)}}]};
const prior={id:'child',pin:'b'.repeat(64)};
const next={id:'child',pin:'c'.repeat(64)};
const receipt='d'.repeat(64),receipts=[receipt,'e'.repeat(64)];
const saved={receipt,source:original,graph:structuredClone(original),summary:'Choose a format',
  sameInstructions:true,intent:'Collect files\nfiles.json',question:'Which format?',
  attachment:{instructions:'Collect files',raw:'files.json'}};

function harness(initial="builderUpdate=copy(prior);",allow=true){
  const fields={intent:{value:''},mode:{value:'codex'},send:{disabled:false},thread:{},modal:{classList:{add(){}}}};
  const controls=new Map(),requests=[],notices=[];
  function close(){
    for(const c of controls.values()) c.isConnected=false;
    controls.clear();
    fields.modal.open=false;
  }
  const lookup=id=>fields[id]||controls.get(id);
  let prompts=0;
  const ctx={
    location:{hash:''},window:{},sessionStorage:{getItem:()=>null},document:{getElementById:lookup},
    original,prior,notices,confirm:()=>{prompts++;return allow;},close,renderDialog(title,body){
      close();fields.modal.open=true;
      for(const [,id] of body.matchAll(/ id="([^"]+)"/g)) controls.set(id,{isConnected:true});
    },
    request(op,args){
      if(op==='proposals') return {items:receipts.map(receipt=>({receipt,name:'Example',time:1,summary:saved.summary})),warnings:[]};
      assert.equal(op,'proposal');assert.ok(receipts.includes(args.receipt));
      return new Promise((resolve,reject)=>requests.push({resolve,reject,receipt:args.receipt}));
    }
  };
  const studio=vm.runInNewContext(source.replace(/\ninit\(\);\s*$/,'')+`
    graph=copy(original);saved=JSON.stringify(graph);${initial}
    modal=renderDialog;closeModal=close;api=request;
    thread=updateComposer=()=>{};effectChanges=()=>'';
    notify=message=>notices.push(message);
    ({open:proposalLibrary,busy:()=>{preparingBuilder=true},answer:mode=>builderRequest('Text',mode)})
  `,ctx);
  return {
    open:studio.open,busy:studio.busy,fields,lookup,notices,prompts:()=>prompts,
    async choose(reopen=true){
      if(reopen) await studio.open();
      const index=reopen?0:1;
      const pending=lookup('proposal'+index).onclick();
      const respond=requests.shift();
      assert.equal(respond.receipt,receipts[index]);
      return async data=>{
        if(data instanceof Error) respond.reject(data);
        else respond.resolve(structuredClone({...data,receipt:respond.receipt}));
        await pending;
      };
    },
    preview:()=>lookup('previewSaved').onclick(),
    answer:(mode='codex')=>structuredClone(studio.answer(mode))
  };
}

for(const update of [next,undefined]){
  test('same graph restores '+(update?'saved pin':'no pin')+' and question',async()=>{
    const h=harness();
    const reply=await h.choose();
    await reply(update?{...saved,update}:saved);
    await h.preview();
    const payload=h.answer();
    assert.equal(payload.intent,'Collect files\nWhich format?\nText\nfiles.json');
    assert.deepEqual(payload.graph,original);
    assert.deepEqual(payload.update,update);
    assert.equal('update' in h.answer('local'),false);
  });
}
test('late response cannot replace a newer saved question',async()=>{
  const h=harness();
  const late=await h.choose(), current=await h.choose();
  await current({...saved,update:prior});
  await late({...saved,question:'Stale question?',update:next});
  await h.preview();
  assert.deepEqual(h.answer().update,prior);
  assert.equal(h.answer().intent,'Collect files\nWhich format?\nText\nfiles.json');
});
test('latest click wins when first reply arrives first',async()=>{
  const h=harness();
  const first=await h.choose(), second=await h.choose(false);
  await first({...saved,question:'Stale?',update:prior});
  assert.ok(!h.lookup('previewSaved'));
  await second({...saved,update:next});
  await h.preview();
  assert.deepEqual(h.answer().update,next);
});
test('closed dialog ignores a response even with connected controls',async()=>{
  const h=harness();
  const reply=await h.choose();
  h.fields.modal.open=false;
  await reply(saved);
  assert.ok(!h.lookup('previewSaved'));
});
for(const [reason,initial] of Object.entries({
  conversation:"messages=[['You','Unsaved']];",request:"$('intent').value='Request';",
  proposal:"proposal={...graph,name:'Other'};",update:"builderUpdate=copy(prior);"
})){
  test('declining replacement keeps '+reason,async()=>{
    const h=harness(initial,false),before=h.answer();
    const reply=await h.choose();
    await reply({...saved,update:next});
    await h.preview();
    assert.equal(h.prompts(),1);
    assert.deepEqual(h.answer(),before);
    if(reason==='request') assert.equal(h.fields.intent.value,'Request');
  });
}
for(const busy of ['send','preparation']){
  test('cannot reopen during '+busy,async()=>{
    const h=harness();
    if(busy==='send') h.fields.send.disabled=true;
    else h.busy();
    await h.open();
    assert.ok(!h.lookup('proposal0'));
  });
}
test('only current failures reach the error notice',async()=>{
  const h=harness();
  const stale=await h.choose(), current=await h.choose(false);
  await stale(Error('Obsolete'));
  assert.deepEqual(h.notices,[]);
  await current(Error('Unavailable'));
  assert.deepEqual(h.notices,['Unavailable']);
});
test('preparation starting after preview blocks draft replacement',async()=>{
  const h=harness();
  const reply=await h.choose();
  await reply({...saved,update:next});
  h.busy();
  await h.preview();
  assert.deepEqual(h.answer().update,prior);
  assert.equal(h.answer().intent,'Text');
});
test('A completed repair opens the proposal without binding the next request to a pin',async()=>{
  const h=harness();
  const graph=structuredClone(original);
  graph.nodes[0].config.pin=next.pin;
  await (await h.choose())({...saved,graph,question:'',update:next});
  await h.preview();
  assert.deepEqual(h.answer().graph,graph);
  assert.equal(h.answer().update,undefined);
  assert.equal(h.answer().intent,'Text');
});
test('A clarification with reordered keys never becomes an applicable change',async()=>{
  const h=harness();
  await (await h.choose())({...saved,graph:Object.fromEntries(Object.entries(original).reverse()),update:next});
  await h.preview();
  assert.deepEqual(h.answer().update,next);
});
