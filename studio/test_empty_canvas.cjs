'use strict';
// Run the blank-canvas controller against minimal synthetic controls.
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const controls={},added=[];
let focus,draws=0,inputs=0;
function control(id){
  return controls[id]={id,dataset:{},isConnected:true,setAttribute(){},focus(){focus=this;}};
}
const $=id=>controls[id];
for(const id of ['stage','mode','intent','modal','send','thread','collapse','sendStatus']) control(id);
$('mode').value='local';
$('intent').value='Keep this draft';
$('intent').placeholder='Try “Add a human gate”';
$('stage').before=box=>controls[box.id]=box;
$('intent').dispatchEvent=e=>{assert.equal(e.type,'input');assert.ok(e.bubbles);inputs++;};
const summary=control('changes');
$('thread').querySelector=selector=>selector==='summary'?summary:null;
function section(){
  function clear(){
    for(const id of ['firstExample','firstHeading','firstDescribe','firstInput','firstReview']){
      if($(id)) $(id).isConnected=false;
      delete controls[id];
    }
  }
  return {dataset:{},setAttribute(){},remove(){clear();delete controls.firstStep;},
    set innerHTML(html){
      clear();
      this.markup=html;
      for(const [,id] of html.matchAll(/id="([^"]+)"/g)) control(id);
    }};
}
const env=vm.createContext({$,Event,notify(){},locked:false,repair:null,preparingBuilder:false,proposal:null,
  graph:{nodes:[],edges:[]},document:{createElement:section},esc:s=>s.replaceAll('<','&lt;'),
  icon:()=>'',click:(id,fn)=>$(id).onclick=fn,newNode:kind=>added.push(kind),thread:()=>draws++});
const canvas=vm.runInContext(fs.readFileSync(process.argv[2]||__dirname+'/web/empty.js','utf8')+'\nEmptyCanvas',env);
const content=()=>$('firstStep').markup;
canvas.render();
assert.match(content(),/Local/);
assert.match($('intent').placeholder,/Trim text, then count characters/);
const describe=$('firstDescribe'),manual=$('firstInput');
describe.onclick();
assert.equal(focus,$('intent'));
assert.equal(focus.value,'Keep this draft');
const sample=$('firstExample');
sample.onclick();
assert.equal(focus.value,'Keep this draft');
focus.value='  ';
sample.onclick();
assert.equal(focus.value,'  ');
assert.equal(inputs,0);
focus.value='';
sample.onclick();
sample.onclick();
assert.equal(focus.value,'Trim text, then count characters');
assert.equal(inputs,1);
assert.equal($('mode').value,'local');
focus.value='';
$('intent').placeholder='Try “Add a human gate”';
canvas.render();
assert.match($('intent').placeholder,/Trim text/);
assert.equal(describe,$('firstDescribe'));
$('modal').open=true;
manual.onclick();
$('modal').open=false;
env.preparingBuilder=true;
manual.onclick();
env.preparingBuilder=false;
env.proposal={nodes:[{}]};
$('send').disabled=true;
canvas.render();
assert.equal($('firstInput'),undefined);
manual.onclick();
assert.equal(canvas.guide('run'),true);
assert.doesNotMatch(content(),/Add a step/);
$('firstReview').onclick();
assert.equal(focus,$('sendStatus'));
assert.equal($('thread').hidden,false);
$('send').disabled=false;
canvas.render();
assert.match(content(),/Apply revision/);
$('firstReview').onclick();
assert.equal(focus,summary);
assert.equal(draws,2);
assert.deepEqual(added,[]);
env.proposal=null;
canvas.render();
assert.equal(canvas.guide('run'),true);
assert.match(content(),/before you run/);
assert.equal(focus,$('firstHeading'));
$('mode').value='codex';
$('intent').placeholder='Describe a workflow or change…';
canvas.render();
assert.match(content(),/Codex/);
assert.equal($('firstExample'),undefined);
sample.onclick();
assert.equal(inputs,1);
assert.equal($('intent').value,'');
assert.doesNotMatch(content(),/Trim text/);
assert.equal($('intent').placeholder,'Describe a workflow or change…');
$('firstInput').onclick();
assert.deepEqual(added,['input']);
env.graph.nodes.push({});
canvas.render();
assert.equal($('firstStep'),undefined);
assert.equal(canvas.guide('run'),false);
env.graph.nodes=[];
$('mode').value='local';
$('intent').placeholder='Prior text';
canvas.render();
env.graph.nodes.push({});
canvas.render();
assert.equal($('intent').placeholder,'Prior text');
env.graph.nodes=[];
canvas.render();
$('intent').placeholder='New owner';
env.locked=true;
canvas.render();
assert.equal($('intent').placeholder,'New owner');
env.locked=false;
env.repair={};
canvas.render();
assert.equal($('firstStep'),undefined);
console.log('Blank canvas modes, draft preservation, pending, review and manual input passed.');
