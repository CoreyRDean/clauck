'use strict';
// Pure editor and preflight checks. No service or workspace.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const ctx=vm.createContext({
  window:{},location:{},sessionStorage:{getItem(){}},
  CycleEditor:{},Contracts:{runtime:()=>'<p>Test runtime</p>'}
});
const run=code=>vm.runInContext(code,ctx);
for(const file of ['steps','library','halt','cards','studio'])
  run(fs.readFileSync(__dirname+'/web/'+file+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  const dynamic={id:'gen',kind:'dynamic',label:'Create <img>',config:copy(kinds.dynamic[1]),out:'array'};
  const template={nodes:[{id:'src',kind:'input',out:'array',config:{}},dynamic],packages:{},edges:[{from:'src',to:'gen',type:'array',port:'src',when:'always'}]};
  const parent={nodes:[{id:'start',kind:'input',out:'array',config:{}},
    {id:'passes',kind:'repeat',label:'Repeat',out:'array',config:{limit:2,pin:'abc'}}],edges:[{from:'start',to:'passes',port:'src',when:'always',type:'array'}],packages:{abc:template}};
  const summary=(turns=0)=>planSummary({gates:[],calls:turns?[1,2].map(i=>({
    node:'passes:'+i+'/gen',kind:'dynamic',turns:1})):[],turns,expanded:6,retries:2},parent);
`);
const local=run("summary()");
assert.match(local,/2 human decisions/);
assert.match(local,/68 steps and 0 iterations/);
assert.match(local,/74 \/ 256 steps · 2 \/ 256 iterations/);
assert.match(local,/no folder writes/);
assert.match(local,/Create &lt;img&gt;/);
assert.doesNotMatch(local,/<img>|Test runtime|generated Halt/);
assert.match(run('renderNodeCard(dynamic)'),/Plan → Review → Run → Inspect/);
assert.equal(run('GraphLibrary.usesModel(parent)'),false);
assert.equal(run('HaltUI.notice(parent)'),'');
run("dynamic.config.allowInference=true");
assert.equal(run('GraphLibrary.usesModel(parent)'),true);
run("Object.assign(dynamic.config,{generator:'agent',allowInference:false,maxSteps:125,maxIterations:127})");
assert.equal(run('GraphLibrary.usesModel(parent)'),true);
assert.equal(run('loopCosts(parent).turns'),2);
assert.match(run('summary(2)'),/256 \/ 256 steps · 256 \/ 256 iterations/);
assert.doesNotMatch(run('summary(2)'),/Reduce the generated limits/);
assert.match(run('summary(2)'),/Plan generation · 1 turn/);
assert.match(run('summary(2)'),/Test runtime/);
run('Object.assign(dynamic.config,{allowInference:true,allowScripts:true,allowHalt:true,maxSteps:126,maxIterations:128})');
const agent=run('summary(2)');
assert.match(agent,/258 \/ 256 steps · 258 \/ 256 iterations/);
assert.match(agent,/Reduce the generated limits/);
assert.match(agent,/Generated model calls are additional/);
assert.match(agent,/Review each generated Script separately/);
assert.match(agent,/entire parent run/);
assert.match(run('HaltUI.notice(parent)'),/Whole run/);
run('parent.nodes[1].config.limit=0');
assert.equal(run('GraphLibrary.usesModel(parent)'),false);
assert.equal(run('HaltUI.notice(parent)'),'');
assert.doesNotMatch(run('summary()'),/Dynamic Cycles/);
console.log('Dynamic Cycle preflight, nested limits, permissions, cards and local folder defaults passed.');
