'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const web=process.argv[2]||__dirname+'/web';
class Control extends EventTarget {
  children=[];dataset={};value='';hidden=false;disabled=false;readOnly=false;
  append(...nodes){this.children.push(...nodes);}
  after(panel){this.panel=panel;}
  before(){}
  replaceChildren(...nodes){this.children=nodes;}
  closest(){return null;}
  querySelector(){return null;}
  setAttribute(){}
  focus(){}
  find(action){
    if(this.dataset.veAction===action) return this;
    for(const e of this.children){
      const found=e.find(action);
      if(found) return found;
    }
  }
}
const elements=new Map();
function $(id){
  if(!elements.has(id)) elements.set(id,new Control());
  return elements.get(id);
}
const context=vm.createContext({document:{createElement:()=>new Control()},Event,$});
const source=name=>fs.readFileSync(name+'.js','utf8');
const studio=source(__dirname+'/web/studio');
vm.runInContext(source(web+'/values')+'\n'+source(__dirname+'/web/sources')+'\n'+
  studio.slice(studio.indexOf('function inputFields('),studio.indexOf('function explain(')),context);
const field=$('value0'),mode=$('modeInput0');
mode.value='Prepared JSON';
field.value='{"count":1}';
$('docs0').files=[];
const mark=context.attachInputs([{id:'files',label:'Files',out:'object'}],()=>{});
const edit=field.panel.find('value');
assert.equal(edit.value,'1');
edit.value='-';
edit.oninput();
assert.equal(mark.raw().files,'{"count":1}');
assert.throws(()=>mark(true),/finite number/);
mode.value='Select documents';
mode.onchange();
assert.match(mark.problem().message,/Enter what/);
mode.value='Prepared JSON';
mode.onchange();
assert.throws(()=>mark(true),/finite number/);
edit.value='2.50e+1';
edit.oninput();
assert.equal(mark.problem(),null);
assert.equal(mark.raw().files,'{"count":2.50e+1}');
mark(true);
assert.equal(field.disabled,true);
assert.equal(field.panel.hidden,true);
mark(false);
assert.equal(field.disabled,false);
assert.equal(field.panel.hidden,false);
field.value='{"k":1,"k":2}';
field.dispatchEvent(new Event('input'));
assert.equal(field.hidden,false);
assert.equal(mark.raw().files,'{"k":1,"k":2}');
console.log('Guided JSON pending edits, mode switches, busy state and raw text passed');
