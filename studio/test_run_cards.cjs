'use strict';
// No browser or Studio services. Exercise the actual navigation and run pane state.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const root=process.argv[2]||__dirname+'/web';
const elements=new Map(),scrolls=[];
function get(id){
  if(id==='callRecovery') return null;
  if(!elements.has(id)) elements.set(id,{id,addEventListener(){},scrollIntoView(){scrolls.push(id);}});
  return elements.get(id);
}
const env=vm.createContext({
  location:{},sessionStorage:{getItem(){}},document:{getElementById:get,body:{},querySelectorAll:()=>[]},
  window:{addEventListener(){},getSelection:()=>null},Inbox:{init(){}},Recovery:{init(){}},ActivityController:{start(){}},
  CycleEditor:{reset(){},refresh(){},init(){},toggle:()=>false},Returns:{activate:()=>false},
  target:id=>({dataset:{node:id},matches:()=>false,closest(sel){
    return ['[data-node]','#stage,#outline','button'].includes(sel)?this:null;
  }})
});
const execute=script=>vm.runInContext(script,env);
for(const file of ['runs','studio'])
  execute(fs.readFileSync(root+'/'+file+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
execute(`
  render=fit=updateComposer=queueDraftCheck=()=>{};
  let focused='';
  focusSelection=()=>{focused=selection};
  bootstrap=()=>new Promise(()=>{});
  notify=message=>{throw Error(message)};
  init();
  const child={nodes:[{id:'source'},{id:'append'}]};
  const inner={nodes:[{id:'loop',kind:'repeat',config:{pin:'p',limit:2}}],packages:{p:child}};
  snapshot={};
  run={graph:{nodes:[{id:'outer',kind:'cycle',config:{pin:'q'}}],packages:{q:inner}},
    status:'completed',events:[],states:{'outer/loop:2/source':{status:'completed',version:'s',output:'Lake!'},
      'outer/loop:2/append':{status:'completed',version:'a',output:'Lake!!'}}};
  const original=json(run);
  RunInspector.start();
  RunInspector.move('outer/loop:2/source');
`);
assert.equal(execute('RunInspector.next(run)'),'outer/loop:2/source');
assert.equal(scrolls.length,0);
assert.equal(typeof get('stage').onclick,'function');
execute("$('stage').onclick({target:target('append')})");
assert.equal(execute('runNode'),'outer/loop:2/append');
assert.equal(execute('focused'),'append');
assert.equal(scrolls.at(-1),'stepPath');
assert.equal(execute('RunInspector.next(run)'),null);
assert.match(execute('RunInspector.view(run.states[runNode],{verified:true,ports:[]})'),/Lake!!/);
execute("startPointer({button:0,target:target('source'),preventDefault(){}})");
assert.equal(execute('runNode'),'outer/loop:2/source');
for(const [key,id,expected] of [['ArrowRight','source','append'],['ArrowDown','append','source'],
                                ['Enter','append','append'],[' ','source','source']]){
  env.eventKey=key;
  execute("key({key:eventKey,target:target('"+id+"'),preventDefault(){}})");
  assert.equal(execute('runNode'),'outer/loop:2/'+expected);
  assert.equal(execute('focused'),expected);
}
execute("outline=true;$('outline').onclick({target:target('append')});outline=false;leaveChild()");
assert.equal(execute('runNode'),'outer/loop');
execute('enterChild(1)');
assert.equal(execute('runNode'),'outer/loop:1/source');
execute('leaveChild();leaveChild()');
assert.equal(execute('runNode'),'outer');
assert.equal(execute('original===json(run)'),true);
console.log('Nested round selection checks passed');
(async()=>{
  await execute(`
    RunInspector.start();
    RunInspector.move('outer/loop:2/source');
    document.activeElement=target('append');
    $('nodes').contains=()=>true;
    $('panel').contains=()=>false;
    $('panel').querySelectorAll=()=>[];
    $('nodes').querySelectorAll=()=>['source','append'].map(id=>({dataset:{node:id},focus(){focused=id}}));
    draw=()=>{focused=''};
    runPanel=schedule=()=>{};
    api=async()=>({...run,frame:'changed',events:[{node:'outer/loop:2/append',event:'completed'}]});
    refreshRun()
  `);
  assert.equal(execute('runNode'),'outer/loop:2/source');
  assert.equal(execute('focused'),'append');
  execute("key({key:'Enter',target:target('append'),preventDefault(){}})");
  assert.equal(execute('runNode'),'outer/loop:2/append');
  assert.equal(execute('RunInspector.next(run)'),null);
  console.log('Keyboard focus survived a changed frame');
})().catch(e=>{console.error(e);process.exitCode=1;});
