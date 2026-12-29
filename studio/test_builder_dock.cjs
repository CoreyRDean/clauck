'use strict';
// Minimal DOM, no app, account or browser. Preserve the actual editor object.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const read=name=>fs.readFileSync(__dirname+'/web/'+name,'utf8');
const controls={},$=id=>controls[id];
let focused, reviews=0, submissions=0;
for(const id of 'builderToggle builderDock builderHold builderDrafts compose intent send ask thread mode tools'.split(' ')){
  controls[id]={id,style:{},hidden:false,scrollHeight:72,focus(){focused=id;},
    prepend(el){el.parentElement=this;},append(el){el.parentElement=this;},
    setAttribute(k,v){this[k]=v;},removeAttribute(k){delete this[k];},getAttribute(k){return this[k];},
    addEventListener(k,fn){this[k]=fn;},classList:{add(){},remove(){}}};
}
$('tools').append($('builderDrafts'));
const input=$('intent'),draft='  Café 👋\nKeep my spacing.  ',toggle=$('builderToggle');
input.value=draft;input.selectionStart=3;input.selectionEnd=6;
$('ask').requestSubmit=()=>submissions++;
const env=vm.createContext({$,click:(id,fn)=>$(id).click=fn,providerSettings(){reviews++;},
  providerChoice:{credits:false},snapshot:null,locked:false,messages:[],proposal:null,
  thread(){},api(){throw Error('Unexpected API call');}});
vm.runInContext(read('recovery.js')+'\nBuilderDock.init()',env);
const dock=env.BuilderDock;
const html=read('index.html');
assert.match(html,/<button id="builderToggle" type="button" aria-expanded="true" aria-controls="compose"/);
assert.match(read('recovery.css'),/#compose\.minimized\s*\{display:none!important/);
assert.equal(toggle.parentElement,$('tools'));
input.compositionstart();toggle.click();assert.equal(dock.minimized,false);input.compositionend();
toggle.click();
assert.equal(focused,'builderToggle');
assert.equal(toggle.parentElement,$('builderDock'));
assert.equal(toggle['aria-expanded'],'false');
assert.equal(toggle.textContent,'Builder');
assert.equal($('builderHold').hidden,true);
env.providerChoice.hold='prior_attempt';dock.sync();
assert.equal($('builderHold').textContent,'Review hold · Credits off');
assert.equal(reviews,0);
$('builderHold').click();assert.equal(reviews,1);
env.providerChoice.credits=true;dock.sync();
assert.match($('builderHold').textContent,/Credits allowed/);
env.providerChoice.hold='';dock.sync();assert.equal($('builderHold').hidden,true);
env.locked=true;dock.sync();toggle.click();
assert.ok($('builderDock').hidden&&dock.minimized);
env.locked=false;dock.sync();toggle.click();
assert.equal(input,$('intent'));assert.equal(input.value,draft);
assert.deepEqual([input.selectionStart,input.selectionEnd],[3,6]);
assert.equal(focused,'intent');assert.equal(input.style.height,'72px');
assert.equal(toggle['aria-expanded'],'true');
for(const [kind,label] of [['Question','Question'],['Error','Check request'],['Studio','Reply']]){
  $('send').disabled=true;toggle.click();
  assert.match(toggle.textContent,/Working/);
  focused='canvas';
  env.messages.push([kind,'secret']);$('send').disabled=false;dock.sync();
  assert.equal(focused,'canvas');assert.equal(toggle.textContent,'Builder · '+label);
  toggle.click();assert.equal(focused,'thread');
}
const proposal=env.proposal={nodes:[]};
toggle.click();assert.match(toggle.textContent,/Review proposal/);
dock.open();assert.equal(env.proposal,proposal);
assert.equal(input.value,draft);assert.equal(env.messages.length,3);
const app=read('studio.js');
vm.runInContext(app.slice(app.indexOf('function focusAfterProviderEdit('),app.indexOf('function providerSettings(')),env);
env.focusAfterProviderEdit();assert.equal(focused,'intent');
toggle.click();
env.providerChoice.hold='prior_attempt';dock.sync();
env.focusAfterProviderEdit();assert.equal(focused,'builderHold');
env.providerChoice.hold='';dock.sync();
env.focusAfterProviderEdit();assert.equal(focused,'builderToggle');
assert.ok(dock.minimized);assert.equal(reviews,1);
env.locked=true;focused='runsTab';env.focusAfterProviderEdit();
assert.equal(focused,'runsTab');
env.locked=false;dock.open();
vm.runInContext(app.slice(app.indexOf("  $('intent').onkeydown="),app.indexOf("  $('panel').onclick=",app.indexOf("  $('intent').onkeydown="))),env);
for(const extra of [{isComposing:true},{keyCode:229},{shiftKey:true},{repeat:true}])
  input.onkeydown({key:'Enter',preventDefault(){},...extra});
assert.equal(submissions,0);
input.onkeydown({key:'Enter',preventDefault(){}});
assert.equal(submissions,1);
console.log('Builder dock draft, hold, reply, focus and IME checks passed');
