'use strict';
// node studio/test_returns.cjs
// Run the editor with inert startup I/O and a small DOM for the controls used below.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const web = process.argv[2] || __dirname+'/web';
const read = name => fs.readFileSync((fs.existsSync(web+'/'+name)?web:process.argv[3])+'/'+name,'utf8');
const elements = new Map();
const get = id => elements.get(id);
function mount(html) {
  for (const [,id,value] of html.matchAll(/ id="([^"]+)"(?: value="([^"]*)")?/g)) {
    elements.set(id,{
      id, value:value||'', isConnected:true, style:{}, classList:{toggle(){}},
      addEventListener(){}, setAttribute(){}, removeAttribute(){}, focus(){},
      querySelector(){return null;}, querySelectorAll(){return [];},
      set innerHTML(markup) {
        this.markup = markup;
        if (id==='panel') mount(markup);
      },
      get innerHTML(){return this.markup||'';}
    });
  }
  for(const [,id,options] of html.matchAll(/<select id="([^"]+)">([\s\S]*?)<\/select>/g)){
    get(id).value=options.match(/<option selected value="([^"]*)"/)?.[1]||'';
  }
}
mount(read('index.html'));
get('thread').hidden = true;
const context = vm.createContext({
  document:{body:{dataset:{}},getElementById:get,querySelectorAll:()=>[]},
  location:{}, sessionStorage:{getItem(){}}, window:{addEventListener(){}},
  Recovery:{init(){},refresh(){}}, ActivityController:{start(){}}, Inbox:{init(){}}, Contracts:{summary:()=>'',mount(){}},
  CycleEditor:{active:()=>false,init(){},summary:()=>'',mount(){},panel(){},track(){},reset(){},refresh(){},
    selectOutlet:()=>'',inputField:()=>'<input id="port">',issuesFor:()=>false,chosen:()=>false,next:()=>null,inputLabel:e=>e.port},
});
const run = code => vm.runInContext(code,context);
for (const file of ['routing.js','steps.js','cards.js','returns.js','studio.js']) {
  run(read(file).replace(/\ninit\(\);\s*$/,''));
}
run(`
  bootstrap=()=>new Promise(()=>{});
  queueDraftCheck=()=>{};
  graph.nodes=[
    {id:'topic',kind:'input',out:'text',x:0,y:0,label:'Topic',config:{}},
    {id:'draft',kind:'agent',out:'object',x:300,y:0,label:'Draft <note>',config:{prompt:'Write.',fields:['text']}},
    {id:'check',kind:'check',out:'object',x:600,y:0,label:'Check',config:{op:'nonempty',arg:''}}
  ];
  graph.edges=[
    {from:'topic',to:'draft',type:'text',port:'topic',when:'always'},
    {from:'draft',to:'check',type:'object',port:'draft',when:'always'}
  ];
  selection='check';
  init();
`);
const edges = run('JSON.stringify(graph.edges)');
function choose(value) {
  const input=get('cfg-target');
  input.value=value;
  input.oninput();
  input.onchange();
}
function activate(container,eventName,source,id) {
  const tag=get(source).innerHTML.match(/<[^>]+data-return="[^"]+"[^>]*>/g)
    ?.find(item=>item.includes('data-return="'+id+'"'));
  assert.ok(tag,source+' must render a return to '+id);
  const control={dataset:{return:id}};
  const target={closest:selector=>selector==='[data-return]'||selector==='button'?control:null};
  get(container)[eventName]({button:0,target,preventDefault(){},stopPropagation(){}});
  assert.equal(run('selection'),id);
  assert.equal(run('edge()'),null);
}
function hasPath(expected) {
  const svg=get('returnPaths').innerHTML;
  assert.equal(svg.includes('data-return="check"'),expected);
  assert.doesNotMatch(svg,/data-edge=|NaN|Infinity|<note>/);
  if(expected) assert.match(svg,/<path\b[^>]* d="M/);
}
hasPath(false);
choose('draft');
assert.equal(run('current().config.target'),'draft');
assert.equal(run('JSON.stringify(graph.edges)'),edges);
hasPath(true);
const configured=run('JSON.stringify(graph)');
activate('panel','onclick','panel','draft');
activate('stage','onpointerdown','returnPaths','check');
run('outline=true;draw()');
activate('panel','onclick','panel','draft');
activate('outline','onclick','outline','check');
assert.equal(run('JSON.stringify(graph)'),configured);
assert.equal(run('past.length'),1);
run('travel(past,future)');
hasPath(false);
assert.doesNotMatch(get('outline').innerHTML,/data-return=/);
run('travel(future,past)');
hasPath(true);
choose('');
hasPath(false);
assert.equal(run('"target" in current().config'),false);
assert.equal(run('JSON.stringify(graph.edges)'),edges);
run("travel(past,future);select('draft');remove()");
hasPath(false);
assert.equal(run('"target" in node("check").config'),false);
run('travel(past,future)');
hasPath(true);
assert.equal(run('JSON.stringify(graph)'),configured);
// Arrow keys reach revisions after the final wire. Browsing alone cannot edit the graph.
run("outline=true;select('check')");
const list=get('outline');
let focused;
const controls=[{node:'topic'},{edge:'1'},{return:'check'}].map(dataset=>({
  dataset, matches(){return false;},focus(){focused=this;},scrollIntoView(){},
  closest(selector){
    if(selector==='button'||selector==='#stage,#outline') return this;
    return Object.keys(this.dataset).some(k=>selector==='[data-'+k+']')?this:null;
  }
}));
list.querySelector=selector=>selector==='[data-return]'?controls[2]:null;
list.querySelectorAll=()=>controls;
function press(target,key){
  let prevented=false;
  run('key')({target,key,preventDefault(){prevented=true;}});
  assert.ok(prevented);
}
press(controls[1],'ArrowDown');
assert.equal(focused,controls[2]);
for(const key of ['Delete','Backspace','p']) press(focused,key);
assert.equal(run('JSON.stringify(graph)'),configured);
press(focused,'ArrowUp');
assert.equal(run('selection'),1);
press(focused,'ArrowDown');
assert.equal(run('selection'),'topic');
const cap=fs.readFileSync((process.argv[3]||web)+'/../engine.py','utf8').match(/^MAX_REVISIONS = (\d+)$/m)[1];
run("select('draft')");
assert.ok(get('panel').innerHTML.includes(cap+' standard revisions per run'));
assert.match(get('panel').innerHTML,/allow one more for the current draft/);
assert.match(get('panel').innerHTML,/allowance/);
assert.match(get('nodes').innerHTML,/↩ Manual/);
assert.doesNotMatch(get('outline').innerHTML,/Needs attention|<note>/);
console.log('Manual check return regression passed');
