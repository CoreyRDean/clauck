'use strict';
// Synthetic canvas and local API. Exercise the real menu, thread and handoff handlers.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const clone=x=>JSON.parse(JSON.stringify(x));
const calls=[],handoffs=[],notices=[],ids={};
class Element {
  constructor(dataset={}){
    Object.assign(this,{dataset,style:{},children:[],isConnected:true,offsetWidth:324,offsetHeight:210});
  }
  set innerHTML(html){
    this.html=html;
    this.parts={};
    for(const q of ['textarea','select','.commentHistory','.commentError']){
      if(html.includes(q.startsWith('.')?q.slice(1):'<'+q)) this.parts[q]=new Element();
    }
    this.buttons=[...html.matchAll(/<button\b[^>]*>/g)].map(([tag])=>{
      const op=/data-op="(\w+)"/.exec(tag)?.[1],el=new Element({op});
      if(op) this.parts['[data-op='+op+']']=el;
      el.parentElement={dataset:{message:'0'}};
      return el;
    });
  }
  append(el){if(el.id) ids[el.id]=el; this.children.push(el);el.parent=this;}
  remove(){
    this.isConnected=false;
    if(this.id) delete ids[this.id];
    this.parent.children=this.parent.children.filter(e=>e!==this);
  }
  focus(){document.activeElement=this;}
  closest(q){
    if(q==='#stage,#outline') return ids.stage;
    if(q==='button'||(q==='[data-node]'&&this.dataset.node)||(q==='[data-edge]'&&this.dataset.edge)) return this;
  }
  setAttribute(name,value){this[name]=value;}
  removeAttribute(name){delete this[name];}
  addEventListener(){}
  getBoundingClientRect(){return {left:20,top:80,right:512,bottom:530};}
  querySelector(q){
    if(q.startsWith('[data-node=')) return card;
    if(q.startsWith('[data-edge=')) return line;
    if(q==='text'||q==='title') return {textContent:'Wire',getAttribute:()=>123};
    return this.parts?.[q];
  }
  querySelectorAll(q){return q==='button'?this.buttons:q==='[data-edge]'?[line]:[];}
}
const document={body:new Element(),createElement:()=>new Element()};
for(const id of ['stage','wires','outline','modal']) ids[id]=new Element();
const card=new Element({node:'b'}),line=new Element({edge:'0'});
const edge={from:'a',to:'b',port:'item',type:'text',when:'always',outlet:'first'};
const graph={nodes:[{id:'a',label:'Source'},{id:'b',label:'<Target>',kind:'script'}],edges:[edge]};
const store={pin:'graph',version:'v0',threads:[]};
let serial=0,fail=false;
const env=vm.createContext({
  document,window:new Element(),innerWidth:920,innerHeight:630,AbortController,
  graph,paths:{},outline:false,selection:null,locked:false,snapshot:null,revision:0,epoch:1,
  saving:false,parents:[],repair:null,drag:null,view:{x:0,y:0,z:1},
  setTimeout:()=>0,clearTimeout(){},copy:clone,same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),
  $:id=>ids[id],node:id=>graph.nodes.find(n=>n.id===id),guard:f=>f,finishInspectorEdit:()=>true,
  esc:text=>String(text).replaceAll('<','&lt;'),icon:()=>'',notify:m=>notices.push(m),
  draftCommentChange:async d=>{handoffs.push(d);return true;},
  api:async(op,payload)=>{
    calls.push([op,clone(payload)]);
    if(op==='comments-load') return clone(store);
    assert.equal(op,'comments-change');
    if(fail) throw Error('Reload comments before saving.');
    const {thread,action,anchor,text,version}=payload;
    assert.equal(version,store.version);
    const target=store.threads.find(t=>t.id===thread);
    const msg={text,at:1000};
    if(action==='add') store.threads.push({id:'t'+serial,anchor,resolved:false,messages:[msg]});
    else if(action==='reply') target.messages.push(msg);
    else if(action==='delete') store.threads.splice(store.threads.indexOf(target),1);
    else target.resolved=action==='resolve';
    store.version='v'+(++serial);
    return clone(store);
  }
});
for(const file of ['comments','cycles'])
  vm.runInContext(fs.readFileSync(__dirname+'/web/'+file+'.js','utf8'),env);
const ui=env.CanvasComments;
vm.runInContext('CycleEditor.init();CanvasComments.sync()',env);
const panel=()=>ids.canvasComment;
const event=target=>({target,preventDefault(){},stopPropagation(){}});
const field=()=>panel().parts.textarea;
const press=op=>panel().onclick(event((op==='reload'?panel().parts['.commentError']:panel()).parts['[data-op='+op+']']));
async function post(text){
  field().value=text;
  field().oninput();
  await press('post');
}
(async()=>{
  ids.stage.oncontextmenu(event(card));
  const menu=ids.nodeActions;
  assert.match(menu.html,/Run to here.*Try this step safely.*Package a branch.*Add comment/);
  await menu.buttons[3].onclick();
  assert.equal(document.activeElement,field());
  assert.doesNotMatch(panel().html,/<Target>/);
  await post('<textarea>Do not send this');
  assert.doesNotMatch(panel().html,/<textarea>Do not send/);
  assert.deepEqual(clone(store.threads[0].anchor),{kind:'node',id:'b'});
  assert.equal(ids.stage.children[0].children.length,1);
  assert.equal(handoffs.length,0);
  fail=true;
  await post('Draft');
  assert.equal(field().value,'Draft');
  assert.match(panel().parts['.commentError'].html,/Reload comments/);
  fail=false;
  await press('reload');
  assert.equal(field().value,'Draft');
  await press('post');
  assert.equal(store.threads[0].messages.length,2);
  await press('question');
  const draft=handoffs[0];
  assert.equal(draft.text,'<textarea>Do not send this');
  assert.equal(draft.mode,'question');
  assert.equal(draft.current(),true);
  const response={...draft,text:'Suggested title'};
  for(const bad of [{pin:'elsewhere'},{version:'stale'},{thread:'other'},{text:'a'.repeat(3991)}])
    assert.equal(await ui.reply({...response,...bad}),false);
  assert.equal(await ui.reply(response),true);
  assert.equal(await ui.reply(response),false);
  assert.equal(store.threads[0].messages[2].text,'[Smith] Suggested title');
  await ids.stage.children[0].children[0].onclick();
  await press('resolve');
  assert.ok(!field());
  assert.equal(await ui.reply({...response,version:store.version}),false);
  await press('reopen');
  assert.ok(field());
  await press('delete');
  assert.equal(store.threads.length,1);
  await press('delete');
  assert.equal(store.threads.length,0);
  assert.ok(!panel());
  assert.equal(line['aria-keyshortcuts'],'Shift+F10');
  ids.stage.oncontextmenu(event(line));
  assert.doesNotMatch(ids.nodeActions.html,/Run to here/);
  await ids.nodeActions.buttons[0].onclick();
  await post('Wire change');
  assert.deepEqual(clone(store.threads[0].anchor),{kind:'edge',...edge});
  await press('change');
  assert.equal(handoffs[1].mode,'change');
  env.revision++;
  assert.equal(handoffs[1].current(),false);
  assert.equal(await ui.reply({...handoffs[1],text:'Late'}),false);
  env.locked=true;
  ui.sync();
  assert.equal(ids.stage.children.length,0);
  const before=calls.length;
  await ui.open({kind:'node',id:'b'},card);
  assert.equal(calls.length,before);
  assert.deepEqual(notices,[]);
  assert.ok(calls.every(([op])=>['comments-load','comments-change'].includes(op)));
  console.log('PASS private comments, explicit Builder handoff, thread lifecycle and stale replies');
})().catch(error=>{console.error(error);process.exitCode=1;});
