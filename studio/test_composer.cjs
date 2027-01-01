'use strict';
// Verify the real composer against synthetic elements. No account or network.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const read=name=>fs.readFileSync(__dirname+'/web/'+name,'utf8');
const html=read('index.html'),studio=read('studio.js'),css=read('composer.css');
const form=html.match(/<form id="ask">([\s\S]*?)<\/form>/)[1];
assert.match(form,/textarea id="intent"[^>]*rows="2"/);
assert(form.indexOf('id="intent"')<form.indexOf('id="builderBar"'));
const dialog=html.match(/<dialog id="builderOptionsPanel"([\s\S]*?)<\/dialog>/)[1];
assert.match(form,/id="builderOptions"[^>]*title="Smith options, drafts and settings"/);
assert.match(html,/id="builderToggle"[^>]*aria-label="Minimize Smith"/);
assert.match(dialog,/id="builderOptionsPanelTitle"[^>]*>Smith options</);
assert.match(dialog,/id="mode" aria-label="Smith mode"/);
for(const id of ['mode','reviewSend','history','providerSettings']){
  assert(!form.includes('id="'+id+'"'));
  assert(dialog.includes('id="'+id+'"'));
}
assert.match(css,/#ask #intent\s*\{[^}]*width: 100%/);
assert(html.includes('href="composer.css"')&&html.includes('src="composer.js"'));
let focus,resize,changed,settings=0,frame;
const controls=new Map(),$=id=>controls.get(id);
function control(id){
  const events=new Map();
  const el={id,style:{},value:'',classList:{toggle(k,v){this[k]=v;}},
    setAttribute(k,v){this[k]=v;},addEventListener(k,v){events.set(k,v);},
    emit(k,e){events.get(k)(e);},append(...items){items.forEach(child=>child.parentElement=this);},
    before(child){child.parentElement=this.parentElement;},focus(){focus=this;},
    showModal(){this.open=true;},close(){this.open=false;},
    getBoundingClientRect(){return {left:280,top:220,bottom:252};}};
  controls.set(id,el);return el;
}
for(const [,id] of html.matchAll(/ id="([^"]+)"/g)) control(id);
const tools=control('tools'),input=$('intent'),menu=$('builderOptionsPanel'),trigger=$('builderOptions');
tools.append(control('builderDrafts'),control('requestNote'),$('builderToggle'));
$('builderBar').append($('builderAlert'));
Object.assign(input,{value:'An unsent request',clientWidth:520,scrollHeight:98});
Object.assign(menu,{offsetWidth:300,offsetHeight:325});
const env=vm.createContext({$,click:(id,fn)=>$(id).onclick=fn,providerSettings:()=>settings++,
  providerChoice:{},composerMode:'',preparingBuilder:false,builderUpdate:null,pendingQuestion:()=>null,pendingTask:()=>null,
  explain:x=>'Check '+x,queueDraftCheck(){},textRevision:0,
  window:{innerWidth:360,innerHeight:380,addEventListener(){}},
  requestAnimationFrame(fn){assert(!frame);frame=()=>{frame=null;fn();};},
  MutationObserver:class{constructor(fn){changed=fn;}observe(){}},
  ResizeObserver:class{constructor(fn){resize=fn;}observe(){}}
});
vm.runInContext(read('composer.js')+'\n'+
  studio.slice(studio.indexOf('function updateComposer('),studio.indexOf('async function chooseProvider('))+
  studio.slice(studio.indexOf('function builderInput('),studio.indexOf('function queueDraftCheck(')),env);
env.BuilderComposer.init();
assert.equal(tools.parentElement,$('builderBar'));
assert.equal($('builderDrafts').parentElement,$('builderDraftActions'));
assert.equal($('builderToggle').parentElement,tools);
env.updateComposer(false);assert.equal($('builderMode').textContent,'Local');
assert.equal($('sendScope').textContent,'');
let cleared=0;
env.pendingTask=()=>'reader';
env.endContinuation=()=>cleared++;
env.updateComposer(false);
assert.equal(cleared,1,'A local request cannot inherit a pending Agent reply');
env.pendingTask=()=>null;
$('mode').value='codex';env.providerChoice={reserve:25};env.updateComposer(false);
assert.equal($('builderMode').textContent,'Codex');
assert.equal(trigger['aria-label'],'Codex · Smith options, drafts and settings');
assert.equal(env.composerMode,'codex','Cancel switching modes restores the last rendered selection');
assert.match($('sendScope').textContent,/25% reserve.*Credits off/);
trigger.onclick();assert(menu.open);assert.equal(trigger['aria-expanded'],'true');
assert.equal(menu.style.left,'50px');assert.equal(menu.style.top,'45px');
assert(!$('reviewSend').disabled);
$('send').disabled=true;changed();assert($('mode').disabled&&$('reviewSend').disabled);
$('send').disabled=false;changed();assert(!$('mode').disabled&&!$('reviewSend').disabled);
menu.emit('cancel',{preventDefault(){}});assert(!menu.open);assert.equal(focus,trigger);
trigger.onclick();$('mode').emit('change');assert.equal(focus,input);assert(!menu.open);
trigger.onclick();menu.emit('click',{target:{closest:()=>$('builderDrafts')}});assert(!menu.open);
assert.equal(input.value,'An unsent request');
env.providerChoice={credits:true};env.updateComposer(false);
assert.match($('sendScope').textContent,/Credits allowed/);
assert($('providerLine').classList.builderWarning);
env.providerChoice={hold:'prior_attempt'};env.updateComposer(false);
assert($('send').hidden&&!$('builderAlert').hidden);
$('builderAlert').onclick();assert.equal(settings,1);
env.providerChoice={reason:'allowance'};env.updateComposer(false);
assert(!$('builderAlert').hidden);assert.match($('sendScope').textContent,/Check allowance/);
resize();resize();assert(frame);frame();assert.equal(input.style.height,'98px');
input.scrollHeight=142;resize();assert.equal(input.style.height,'98px');
env.builderInput({target:input});assert.equal(input.style.height,'142px');
input.clientWidth=310;input.scrollHeight=208;resize();assert.equal(input.style.height,'142px');frame();assert.equal(input.style.height,'208px');
console.log('Composer controls, options focus, sizing and visible usage warnings passed.');
