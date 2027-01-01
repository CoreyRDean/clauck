// Simulate the settings dialog against the real review panel. No account or server.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(__dirname+'/web/studio.js','utf8');
const review=fs.readFileSync(process.argv[2]||__dirname+'/web/provider-hold.js','utf8');
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.isConnected=true;this.validity={valid:true};}
  append(...items){this.children.push(...items);}
  replaceChildren(...items){this.children=items;}
  contains(el){return this===el||this.children.some(item=>item.contains(el));}
  find(tag){return this.tag===tag?this:this.children.map(item=>item.find(tag)).find(Boolean);}
  text(){return [this.textContent,...this.children.map(item=>item.text())].join(' ');}
  setAttribute(k,v){this[k]=v;}
  getAttribute(k){return this[k];}
  querySelector(){return this.busy||null;}
}
let fields,calls,answers,open;
const context=vm.createContext({
  window:{},document:{createElement:tag=>new Element(tag)},
  $:id=>fields[id],esc:String,click:(id,fn)=>{fields[id].onclick=fn;},
  modal(title,html){
    assert.ok(html.indexOf('id="providerReview"')>=0);
    assert.ok(html.indexOf('id="providerReview"')<html.indexOf('id="providerState"'));
    open=true;
    fields=Object.fromEntries(Array.from(html.matchAll(/id="(\w+)"/g),([,id])=>[id,new Element(id)]));
  },
  button:(id,label)=>'<button id="'+id+'">'+label+'</button>',
  closeModal(){open=false;},
  api:async(op,data)=>{calls.push([op,JSON.parse(JSON.stringify(data))]);return answers.shift();}
});
vm.runInContext(review+'\n'+source.slice(source.indexOf('function providerSettings('),source.indexOf('function thread(')),context);
const pending={status:'pending',at:1735732800,ticket:'SYNTHETIC'};
const clear={status:'clear'};
async function show(...states){
  calls=[];answers=states;
  context.providerChoice={configured:true,remembered:true,reserve:20};
  context.providerSettings();
  fields.reserveValue.value='37';
  await new Promise(setImmediate);
  assert.deepEqual(calls,[['provider-hold',{}]]);
  return fields.providerReview;
}
(async()=>{
  assert.ok((await show(clear)).hidden);
  assert.ok(!(await show({status:'unavailable'})).find('button'));
  const panel=await show(pending,clear);
  const check=panel.find('input'),button=panel.find('button');
  assert.ok(button.disabled);
  await button.onclick();
  assert.equal(calls.length,1);
  check.checked=true;check.onchange();
  await button.onclick();
  assert.deepEqual(calls,[['provider-hold',{}],['provider-ack',{ticket:'SYNTHETIC',confirmed:true}]]);
  assert.match(panel.text(),/Review recorded/);
  assert.ok(open);
  assert.equal(fields.reserveValue.value,'37');
  assert.ok(fields.chooseCodex.onclick&&fields.testCodex.onclick);
  let renders=0,focused=false;
  Object.assign(context,{snapshot:null,run:null,inspectorDraft:null,acting:false,CycleEditor:{active:()=>false},
    tab:'inspect',renderPanel(){renders++;}});
  const oldModal=context.modal;
  context.modal=(title,html)=>{
    oldModal(title,html);
    fields.modal={open:true};
    fields.runsTab={focus(){focused=true;}};
    fields.creditChoice.checked=false;
  };
  const held=await show({...pending,canAcknowledge:false});
  const help=held.find('details'),link=help.find('button');
  assert.equal(link.textContent,'View runs');
  help.open=true;
  link.onclick();
  assert.ok(open && held.text().includes('unsaved settings'));
  assert.equal(fields.reserveValue.value,'37');
  fields.reserveValue.value='20';
  held.find('section').busy=true;
  link.onclick();
  assert.ok(open && held.text().includes('Wait for the current check'));
  held.find('section').busy=false;
  context.inspectorDraft={};
  link.onclick();
  assert.equal(renders,0);
  context.inspectorDraft=null;
  link.onclick();
  assert.ok(!open&&focused);
  assert.equal(context.tab,'runs');
  assert.equal(renders,1);
  assert.deepEqual(calls,[['provider-hold',{}]]);
  context.snapshot={};
  assert.ok(!(await show({...pending,canAcknowledge:false})).find('button'));
  console.log('PASS: local-only review, unavailable, clear and pending, preserved settings edits');
})().catch(err=>{console.error(err);process.exitCode=1;});
