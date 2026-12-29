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
  elements.deleteKey0=new Element();
  elements.newKey=new Element();
  get('setContract').onclick();
  get('advancedSchema').onclick();
  assert.equal(get('schemaJSON').hidden,true);
  await get('editRows').onclick();
  assert.equal(n.config.contract,undefined);
  get('advancedSchema').onclick();
  await get('applyContract').onclick();
  assert.equal(n.config.contract.schema.properties.result.type,'string');
  console.log('Contract draft, partial edit, validation failure, repair and raw fallback passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
