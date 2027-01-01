'use strict';
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
class Element extends EventTarget {
  children = [];
  dataset = {};
  classList = {add(){}};
  isConnected = true;
  append(...items){this.children.push(...items);}
  after(child){this.panel = child;}
  closest(){return null;}
  replaceChildren(){this.children = [];}
  setAttribute(){}
  removeAttribute(){}
  focus(){}
  querySelectorAll(){return [];}
  querySelector(selector){
    const [,path,action] = selector.match(/path="([^"]*)".*action="([^"]*)"/);
    return this.find(el => el.dataset.vePath===path && el.dataset.veAction===action);
  }
  find(test){
    if(test(this)) return this;
    for(const item of this.children){
      const match=item.find(test);
      if(match) return match;
    }
  }
}
const schema={version:1,schema:{type:'object',required:['label'],properties:{label:{type:'string'}},additionalProperties:false}};
const n={id:'sample',kind:'check',config:{arg:JSON.stringify(schema)}};
const calls=[], elements={setContract:new Element()}, get=id=>elements[id];
let failed=false;
const ctx=vm.createContext({
  slug:/^[a-z]+$/,icon:()=>'',Event,document:{createElement:()=>new Element()},locked:false,revision:2,graph:{edges:[]},
  current:()=>n,node:()=>null,$:get,button:()=>'',copy:structuredClone,json:JSON.stringify,
  modal(){for(const id of ['modal','content','applyContract','advancedSchema','editRows']) elements[id]=new Element(); get('modal').open=true;},
  field(id,label,value){elements[id]=Object.assign(new Element(),{value});return '';},
  click:(id,fn)=>{get(id).onclick=fn;},
  api:async(name,{raw})=>{assert.equal(name,'contract'); calls.push(raw); if(failed) throw Error('Check version'); return JSON.parse(raw);},
  propagate(){},edit:fn=>fn(),closeModal(){get('modal').open=false;},n
});
for(const filename of [(process.argv[2]||__dirname)+'/web/values.js',__dirname+'/web/contracts.js'])
  vm.runInContext(fs.readFileSync(filename,'utf8'),ctx);
vm.runInContext('Contracts.mount(n)',ctx);
(async()=>{
  get('setContract').onclick();
  const area=get('schemaJSON'), initial=area.value;
  const guided=vm.runInContext('ValueEditor',ctx);
  for (const ending of ['\n','\r','\r\n']) {
    const field=new Element();
    const key='a'+ending+'b';
    field.value=JSON.stringify({outer:{[key]:'first'+ending+'second'}});
    guided.mount(field,{type:'object',label:'Report'});
    for(const action of ['value','key']){
      const item=field.panel.find(el=>el.dataset.veAction===action&&el.dataset.vePath==='0.0');
      item.value='changed';item.oninput();
      item.value='changed\nline';item.oninput();
    }
    const expected='changed'+ending+'line';
    assert.deepEqual(JSON.parse(field.value),{outer:{[expected]:expected}});
  }
  const mixed=new Element();
  mixed.value=JSON.stringify({text:'one\rtwo\nthree',title:'before'});
  guided.mount(mixed,{type:'object',label:'Report'});
  assert.equal(mixed.panel.find(el=>el.dataset.veAction==='value'&&el.dataset.vePath==='0').readOnly,true);
  const title=mixed.panel.find(el=>el.dataset.veAction==='value'&&el.dataset.vePath==='1');
  title.value='after';title.oninput();
  assert.deepEqual(JSON.parse(mixed.value),{text:'one\rtwo\nthree',title:'after'});
  assert.equal(area.hidden,true);
  const version=area.panel.find(e=>e.dataset.veAction==='value'&&e.dataset.vePath==='0');
  version.value='-';version.oninput();
  assert.equal(area.value,initial);
  for(const id of ['applyContract','editRows']) await assert.rejects(get(id).onclick(),/number/);
  assert.equal(calls.length,0);
  version.value='2';version.oninput();
  failed=true;
  await assert.rejects(get('applyContract').onclick(),/version/);
  assert.equal(n.config.arg,initial);
  failed=false;
  version.value='1';version.oninput();
  const labelType=area.panel.find(e=>e.dataset.veAction==='value'&&e.value==='string');
  labelType.value='boolean';labelType.oninput();
  await get('applyContract').onclick();
  assert.equal(JSON.parse(n.config.arg).schema.properties.label.type,'boolean');
  assert.equal(get('modal').open,false);
  n.config.arg=' '.repeat(65537)+initial;
  get('setContract').onclick();
  assert.equal(get('schemaJSON').hidden,false);
  await get('applyContract').onclick();
  assert.equal(calls.at(-1),' '.repeat(65537)+initial);
  n.kind='agent';
  n.config={fields:['result']};
  for(const id of ['refDocument','refPlan','refPolicy','refEvidence','toStrings'])elements[id]=new Element();
  for(let i=0;i<6;i++)elements['deleteKey'+i]=new Element();
  Object.assign(ctx,{confirm:()=>true,showData:()=>''});
  elements.newKey=new Element();
  get('setContract').onclick();
  get('advancedSchema').onclick();
  assert.equal(get('schemaJSON').hidden,true);
  await get('editRows').onclick();
  assert.equal(n.config.contract,undefined);
  get('advancedSchema').onclick();
  await get('applyContract').onclick();
  assert.equal(n.config.contract.schema.properties.result.type,'string');
  for(const [id,fields] of [
    ['refPlan',['revision','requirements','tests','evidence','policy','conflicts']],
    ['refDocument',['revision','document','policy','conflicts']]]){
    const before = JSON.stringify(n.config);
    get('setContract').onclick();
    for(const input of ['refPolicy','refEvidence'])get(input).onchange({target:{checked:true}});
    ctx.confirm=()=>false;
    get(id).onclick();
    assert.equal(get('key0').value,n.config.fields[0]);
    ctx.confirm=()=>true;
    get(id).onclick();
    assert.equal(JSON.stringify(n.config),before);
    await get('applyContract').onclick();
    assert.deepEqual(Array.from(n.config.fields),fields);
    const props=n.config.contract.schema.properties;
    assert.equal(props.conflicts.items.type,'string');
    if(props.tests)assert.deepEqual(props.tests.items.properties.method.enum,['manual','automated']);
    else assert.equal(props.document.type,'string');
  }
  console.log('Contract draft, partial edit, validation failure, repair and raw fallback passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
