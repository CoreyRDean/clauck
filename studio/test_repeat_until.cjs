'use strict';
// Use the actual inspector handlers and plan descriptions without a provider or app.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const controls=new Map(),get=id=>controls.get(id);
let focused,warning;
function element(id){
  const label={};
  const e={id,isConnected:true,value:'',focus(){focused=id;},closest:()=>label};
  controls.set(id,e);
  return e;
}
const env=vm.createContext({location:{},sessionStorage:{getItem(){}},window:{},document:{getElementById:get},
  GraphLibrary:{usesModel:()=>true},CycleEditor:{returnValue:()=>null,track(){}},
  dialog:(title,html)=>{
    for(const id of ['loopMode','loopKey','loopValue','loopBool','loopKind','loopTest','loopError','saveLoop','cancelLoop']){
      controls.delete(id);
      if(html.includes('id="'+id+'"'))element(id);
    }
    get('loopMode').value='until';
    if(get('loopKind'))get('loopKind').value='text';
    if(get('loopBool'))get('loopBool').value='true';
  },warn:m=>warning=m});
const run=code=>vm.runInContext(code,env);
for(const name of ['steps','cards','studio']){
  run(fs.readFileSync(__dirname+'/web/'+name+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
}
element('loopCondition');element('cfg-limit');
run(`
  modal=dialog;closeModal=()=>{};notify=warn;queueDraftCheck=()=>{};render=()=>{};
  graph.nodes=[{id:'again',kind:'repeat',out:'text',label:'Example',config:{pin:'child',limit:4}}];
  graph.packages.child={...empty(),name:'Body',nodes:[{id:'item',kind:'input',label:'Item',out:'text'}]};
  selection='again';
  Steps.mount(current());
`);
const click=id=>get(id).onclick();
const rule=()=>JSON.parse(run('JSON.stringify(current().config.until||null)'));
(async()=>{
  assert.match(run('Steps.summary(current())'),/fixed number/);
  await click('loopCondition');
  assert.equal(focused,'loopMode');
  assert.equal(get('loopCount'),undefined);
  get('loopValue').value='  ';
  await click('saveLoop');
  assert.equal(rule(),null);
  assert.match(get('loopError').textContent,/nonblank/);
  get('loopValue').value='<goal>';
  await click('saveLoop');
  assert.deepEqual(rule(),{op:'contains',value:'<goal>'});
  assert.equal(focused,'loopCondition');
  assert.equal(run('current().config.limit'),4);
  assert.match(run('Steps.summary(current())'),/Repeat until.*&lt;goal&gt;/);
  assert.match(run('cardCopy(current(),graph.packages.child).detail'),/up to 4/);
  assert.match(run('planSummary({gates:[],calls:[],turns:0,expanded:5,retries:3,revisions:2})'),/Up to 4 rounds.*&lt;goal&gt;/);
  await click('loopCondition');
  get('loopMode').value='count';get('loopMode').onchange();
  assert.equal(get('loopTest').hidden,true);
  await click('saveLoop');
  assert.equal(rule(),null);
  run('current().config.limit=0');
  await click('loopCondition');
  assert.match(warning,/at least one/);
  assert.equal(focused,'cfg-limit');
  run("current().config.limit=3;current().out='object'");
  await click('loopCondition');
  get('loopKind').value='bool';get('loopKind').onchange();
  assert.equal(get('loopValue').closest().hidden,true);
  get('loopKey').value='a.b';
  await click('saveLoop');
  assert.match(get('loopError').textContent,/field ID/);
  get('loopKey').value='done';get('loopBool').value='false';
  await click('saveLoop');
  assert.deepEqual(rule(),{op:'field',field:'done',value:false});
  run("current().out='number';delete current().config.until");
  await click('loopCondition');
  get('loopValue').value='9007199254740992';
  await click('saveLoop');
  assert.equal(rule(),null);
  get('loopValue').value='10';await click('saveLoop');
  assert.deepEqual(rule(),{op:'atLeast',value:10});
  await click('loopCondition');
  run('revision++');get('loopValue').value='9';await click('saveLoop');
  assert.match(warning,/changed/);
  assert.equal(rule().value,10);
  console.log('Repeat-until editing, bounds, stale dialogs, card and plan passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
