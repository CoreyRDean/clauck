'use strict';
// Synthetic DOM only. No shell, interpreter, network or graph runtime is used.
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
let focused;
class Control {
  constructor(tag){
    this.tag=tag;
    this.dataset={};
    this.children=[];
    this.textContent='';
  }
  get selectedOptions(){return this.children.filter(el=>el.value===this.value);}
  setAttribute(k,v){this[k]=v;}
  append(el){this.children.push(el);}
  replaceChildren(){this.children=[];}
  focus(){focused=this;}
  all(){return [this,...this.children.flatMap(c=>c.all())];}
  change(value){
    assert.ok(!this.disabled&&!this.readOnly);
    this.value=value;
    (this.oninput||this.onchange)();
  }
  click(){
    assert.equal(this.type,'button');
    assert.ok(!this.disabled&&!this.hidden);
    return this.onclick();
  }
}
const legacy={};
const env=vm.createContext({legacy,TextEncoder,document:{createElement:tag=>new Control(tag)}});
vm.runInContext('const ProgramEditor=legacy;',env);
vm.runInContext(fs.readFileSync(__dirname+'/web/program.js','utf8'),env);
assert.equal(vm.runInContext('ProgramEditor',env),legacy);
const editor=env.LocalScriptEditor,root=new Control('section');
const clone=x=>JSON.parse(JSON.stringify(x));
const find=f=>root.all().find(f);
const field=k=>find(el=>el.dataset.key===k);
const button=label=>find(el=>el.tag==='button'&&(el.textContent===label||el.title===label));
const apply=()=>button('Apply script');
const issue=()=>find(el=>el.role==='alert').textContent;
const ports={title:'text',details:'object',flag:'boolean'};
(async()=>{
  const base=editor.make(),python=editor.make('python');
  assert.equal(base.out,'text');
  assert.equal(base.config.stdin,'@all');
  assert.equal(base.config.timeout,60);
  assert.equal(base.config.maxBytes,1000000);
  assert.match(base.config.source,/\/bin\/cat/);
  assert.match(python.config.source,/sys\.stdin\.buffer/);
  assert.throws(()=>editor.make('fish'));
  assert.notEqual(base.config.argv,editor.make().config.argv);
  const node={id:'worker',kind:'program',...base},before=clone(node),changes=[];
  const view=editor.mount(root,node,ports,v=>changes.push(v));
  view.focus();
  assert.equal(focused,field('source'));
  assert.ok(apply().disabled&&!view.dirty());
  field('language').change('python');
  assert.equal(field('source').value,python.config.source);
  const source='  # </textarea><img>\nprint("☕ $1")\n\n';
  field('source').change(source);
  field('language').change('bash');
  assert.equal(field('source').value,source);
  field('language').change('python');
  field('stdin').change('details');
  for(const t of ['object','array','number','text','boolean']) field('out').change(t);
  for(let i=0;i<3;i++) button('+ Argument').click();
  field('argv-2').change('details');
  button('Move argument 1 down').click();
  assert.equal(focused,field('argv-1'));
  button('Remove argument 2').click();
  for(const [name,value] of [['timeout','0'],['timeout','2.4'],['timeout','9e3'],['timeout','9007199254740992'],
                             ['maxBytes','-1'],['maxBytes','2000001'],['source','   '],['source','bad\0text'],
                             ['source','é'.repeat(1000001)]]){
    const el=field(name),saved=el.value;
    el.change(value);
    assert.ok(apply().disabled&&issue()&&el['aria-invalid']==='true');
    el.change(saved);
  }
  field('timeout').change('12');
  field('maxBytes').change('2000000');
  assert.deepEqual(clone(node),before);
  assert.equal(changes.length,0);
  await apply().click();
  assert.deepEqual(clone(changes[0]),{out:'boolean',config:{language:'python',source,stdin:'details',
    argv:['details','details'],timeout:12,maxBytes:2000000}});
  assert.ok(!view.dirty());
  assert.deepEqual(clone(node),before);
  field('stdin').change('@none');
  button('Reset').click();
  assert.ok(!view.dirty());
  assert.equal(field('stdin').value,'details');
  field('stdin').change('@all');
  assert.ok(view.dirty());

  const detached=editor.make();
  detached.config.argv=['gone'];
  detached.config.stdin='gone';
  editor.mount(root,detached,{},()=>{throw Error('Unexpected commit');});
  assert.ok(button('+ Argument').disabled&&apply().disabled);
  assert.match(issue(),/stdin/);
  field('stdin').change('@none');
  assert.match(issue(),/argument 1/);
  button('Remove argument 1').click();
  assert.equal(issue(),'');
  assert.ok(!apply().disabled);
  editor.mount(root,node,ports,null);
  assert.ok(field('source').readOnly&&field('language').disabled&&apply().disabled);

  let count=0,release;
  const many=editor.make();
  many.config.argv=Array(12).fill('title');
  many.config.argv[10]='flag';
  editor.mount(root,many,ports,()=>new Promise((resolve,reject)=>{
    count++;
    release=()=>reject(new Error('Stale graph'));
  }));
  button('Move argument 10 down').click();
  assert.equal(focused,field('argv-10'));
  button('Previous').click();
  assert.equal(field('argv-9').value,'flag');
  const pending=apply().click();
  await apply().onclick();
  assert.equal(count,1);
  release();
  await pending;
  assert.equal(issue(),'Stale graph');
  assert.ok(!apply().disabled);
  assert.equal(field('argv-9').value,'flag');
  assert.equal(many.config.argv[9],'title');
  console.log('PASS Script drafts, both languages, exact source, bindings, limits, undo callback and stale edits');
})().then(integration).catch(error=>{console.error(error);process.exitCode=1;});

// Host integration. Keep the modal, graph history and port propagation real.
async function integration(){
  const ids={modal:{classList:{add(){}},addEventListener(){}},close:{addEventListener(){}},
    editScript:new Control('button'),scriptWorkspace:root};
  Object.assign(env,{window:{},location:{},sessionStorage:{getItem(){}},AbortController,
    CycleEditor:{track(){},refresh(){},reset(){},active(){return false;}},
    calls:[],ids});
  env.document.getElementById=id=>ids[id];
  const run=code=>vm.runInContext(code,env);
  for(const file of ['steps','studio'])
    run(fs.readFileSync(__dirname+'/web/'+file+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
  run(`
    queueDraftCheck=render=()=>{};
    modal=(title,body)=>{ids.modal.open=true;ids.modal.body=body};
    closeModal=()=>{ids.modal.open=false;};
    notify=message=>{throw Error(message)};
    api=async(op,data)=>{calls.push({op,data});return {ok:true}};
    graph.nodes=[{id:'a',kind:'input',config:{},out:'text'},{id:'b',kind:'input',config:{},out:'object'},
      {id:'code',kind:'program',label:'Script',...LocalScriptEditor.make()},
      {id:'after',kind:'script',config:{op:'identity',arg:''},out:'text'}];
    selection='code';
    connect(graph,'b','code');connect(graph,'a','code');connect(graph,'code','after');
    Steps.mount(current());
  `);
  assert.equal(run('current().out'),'text');
  assert.match(run('Steps.summary(current())'),/Runs as your Mac user/);
  await ids.editScript.onclick();
  field('stdin').change('b');
  field('language').change('python');
  field('out').change('array');
  button('+ Argument').click();
  assert.equal(run('past.length'),0);
  await apply().click();
  assert.deepEqual(clone(env.calls[0].data.ports),{a:'text',b:'object'});
  assert.equal(env.calls[0].op,'program-config');
  assert.equal(run('graph.nodes[3].out'),'array');
  assert.equal(run('graph.edges[2].type'),'array');
  assert.equal(run('current().config.language'),'python');
  assert.equal(run('past.length'),1);
  run('travel(past,future); Steps.mount(current())');
  assert.equal(run('current().config.language'),'bash');
  assert.equal(run('graph.nodes[3].out'),'text');
  await ids.editScript.onclick();
  field('stdin').change('@none');
  let finish;
  env.delayed=new Promise(resolve=>finish=resolve);
  run('api=()=>delayed');
  const pending=apply().click();
  run('revision++');
  finish({ok:true});
  await pending;
  assert.match(issue(),/graph changed/);
  assert.equal(run('current().config.stdin'),'@all');
  run('closeModal();locked=true;Steps.mount(current())');
  assert.match(run('Steps.summary(current())'),/View script/);
  await ids.editScript.onclick();
  assert.ok(field('source').readOnly&&field('language').disabled&&apply().disabled);
  console.log('PASS native Script inspector, typed ports, undo, stale validation, pinned read-only');
}
