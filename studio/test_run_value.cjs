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
  attrs={};
  setAttribute(key,value){this.attrs[key]=value;}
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
vm.runInContext(source(web+'/values')+'\n'+source((process.argv[3]||__dirname+'/web')+'/sources')+'\n'+
  studio.slice(studio.indexOf('function inputFields('),studio.indexOf('function explain(')),context);
const field=$('value0'),mode=$('modeInput0');
mode.value='Prepared JSON';
field.value='{"count":1}';
$('docs0').files=[];
const mark=context.attachInputs([{id:'files',label:'Files',out:'object'}],()=>{});
function checkLiteral(control){
  for(const [key,value] of Object.entries({autocorrect:'off',autocapitalize:'off',spellcheck:'false',autocomplete:'off'}))
    assert.equal(control.attrs[key],value,key);
}
const edit=field.panel.find('value');
checkLiteral(edit);
checkLiteral(field.panel.find('key'));
assert.equal(field.panel.find('type').attrs.autocorrect,undefined);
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
const literal=new Control();
literal.value='{"userID":"aBc"}';
context.ValueEditor.mount(literal,{type:'object',label:'Result'});
const text=literal.panel.find('value');
checkLiteral(text);
text.value='Keep_ID-42';
text.oninput();
assert.equal(literal.value,'{"userID":"Keep_ID-42"}');
console.log('Guided JSON pending edits, mode switches, busy state and raw text passed');

// Scalar inputs have no document capture picker. Use the actual run bindings and editors.
elements.clear();
context.$=id=>id.startsWith('capture')?null:$(id);
const flag=$('value0'),amount=$('value1');
flag.value='false';
amount.value='0';
const run=context.attachInputs([
  {id:'include',label:'Include draft',out:'boolean'},
  {id:'amount',label:'Amount',out:'number'}
],()=>{});
const scalar=field=>field.panel.find('scalar');
assert.ok(flag.hidden&&amount.hidden);
assert.equal(scalar(flag).value,'false');
assert.equal(scalar(amount).value,'0');
assert.equal(run.problem(),null);
assert.deepEqual({...run.raw()},{include:'false',amount:'0'});

function choose(value){
  const select=scalar(flag);
  select.value=value;
  select.onchange();
}
function enter(value){
  const input=scalar(amount);
  input.value=value;
  input.oninput();
}
choose('');
assert.match(run.problem().message,/Include draft/);
assert.throws(()=>run(true),/Include draft/);
choose('true');
assert.equal(run.raw().include,'true');
for(const incomplete of ['','-','1e','1e309']){
  enter(incomplete);
  assert.match(run.problem().message,/Amount/);
  assert.throws(()=>run(true),/Amount/);
  assert.equal(flag.disabled,false);
}
const rawToggle=amount.panel.find('raw');
rawToggle.onclick();
assert.equal(amount.hidden,false);
assert.match(run.problem().message,/finite number/);
amount.value='  -2.50e+1  ';
amount.dispatchEvent(new Event('input'));
rawToggle.onclick();
assert.equal(amount.hidden,true);
assert.equal(run.raw().amount,'  -2.50e+1  ');
assert.equal(scalar(amount).value,'-2.50e+1');
checkLiteral(scalar(amount));
enter('-2.50e+1');
assert.equal(run.problem(),null);
assert.equal(run.raw().amount,'-2.50e+1');
run(true);
assert.ok(flag.disabled&&amount.disabled);
assert.ok(flag.panel.hidden&&amount.panel.hidden);
run(false);
assert.ok(flag.hidden&&amount.hidden);
assert.ok(!flag.panel.hidden&&!amount.panel.hidden);
assert.equal(scalar(flag).value,'true');
assert.equal(scalar(amount).value,'-2.50e+1');
choose('false');
assert.equal(run.raw().include,'false');

async function replaceScalar(){
  context.TextDecoder=TextDecoder;
  context.confirm=()=>true;
  $('modal').open=true;
  amount.isConnected=true;
  const picker=$('file1');
  const bytes=new TextEncoder().encode('12.50\r\n');
  picker.files=[{size:bytes.length,arrayBuffer:async()=>bytes.buffer}];
  await picker.onchange();
  assert.equal(run.problem(),null);
  assert.equal(run.raw().amount,'12.50\r\n');
  assert.equal(scalar(amount).value,'12.50');
  assert.equal(amount.hidden,true);
}
replaceScalar()
  .then(()=>console.log('Run booleans, zero, incomplete numbers, busy state and file replacement passed'))
  .catch(error=>{console.error(error);process.exitCode=1;});
