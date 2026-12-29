'use strict';
// Run the actual schedule dialog and editor against in-memory controls and an API recorder.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const values = fs.readFileSync(process.argv[2] || __dirname+'/web/values.js','utf8');
const schedules = fs.readFileSync(process.argv[3] || __dirname+'/web/schedules.js','utf8');

class Control extends EventTarget {
  children = [];
  dataset = {};
  isConnected = true;
  value = '';
  hidden = false;
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  after(panel) { this.panel = panel; }
  closest() { return null; }
  querySelectorAll() { return []; }
  querySelector() { return null; }
  focus() {}
  setAttribute() {}
  removeAttribute() {}
  find(action) {
    if (this.dataset.veAction === action) return this;
    for (const child of this.children) {
      const found = child.find(action);
      if (found) return found;
    }
  }
}

async function exercise(guided, scalars = guided) {
  const elements = new Map(), saved = [];
  function $(id) {
    if (!elements.has(id)) elements.set(id,new Control());
    return elements.get(id);
  }
  const graph = {name:'Sample',version:1,nodes:['array','object','text','boolean','number']
    .map(out=>({id:out,label:out,kind:'input',out}))};
  const context = vm.createContext({
    document:{createElement:()=>new Control()}, Event, $, graph,
    clearTimeout, setTimeout, modal(){}, field:()=>'', button:()=>'', unique:x=>x, esc:String,
    copy:structuredClone, same:(a,b)=>JSON.stringify(a)===JSON.stringify(b), showData:JSON.stringify,
    async api(key, data) {
      if (key==='validate') return {effects:[],digest:'sample',plan:{expanded:5,gates:[]}};
      if (key==='schedule-enroll') saved.push(data);
      else assert.equal(key,'schedule-list');
      return {schedules:[],admitted:[]};
    }
  });
  context.window=context;
  if (guided) vm.runInContext(values,context);
  if (guided && !scalars) context.ValueEditor = {mount:context.ValueEditor.mount};
  $('sc-kind').value='manual';
  $('sc-id').value='sample';
  await vm.runInContext(schedules+'\nshowSchedules()',context);
  await $('sc-new').onclick();
  const array=$('sc-in0'), object=$('sc-in1');
  assert.equal(array.hidden,guided);
  assert.equal(object.hidden,guided);
  const flag=$('sc-in3'), amount=$('sc-in4');
  assert.equal($('sc-in2').panel,undefined);
  for (const field of [flag,amount]) {
    assert.equal(field.hidden,scalars);
    if (!scalars) assert.equal(field.panel,undefined);
  }
  array.value='[9007199254740993]';
  object.value='{}';
  $('sc-in2').value='plain';
  if (scalars) {
    const select=flag.panel.find('scalar'), number=amount.panel.find('scalar');
    assert.equal(select.value,'');
    await $('sc-review').onclick();
    assert.equal($('error').hidden,false);
    assert.match($('error').textContent,/boolean/);
    select.value='true';
    select.onchange();
    assert.equal(flag.value,'true');
    number.value='-0.00';
    number.oninput();
    assert.equal(amount.value,'-0.00');
    await $('sc-review').onclick();
    assert.equal($('error').hidden,true);
    number.value='1e';
    number.oninput();
    await $('sc-confirm').onclick();
    assert.equal(saved.length,0);
    assert.match($('error').textContent,/number/);
    await $('sc-back').onclick();
    number.value='1.20e+2';
    number.oninput();
    assert.equal(amount.value,'1.20e+2');
    await $('sc-review').onclick();
    assert.equal($('error').hidden,true);
    select.value='false';
    select.onchange();
    assert.equal(flag.value,'false');
    await $('sc-confirm').onclick();
    assert.equal(saved.length,0);
    assert.match($('error').textContent,/Settings changed/);
    await $('sc-back').onclick();
  } else {
    flag.value='"false"';
    amount.value='1.00';
    await $('sc-review').onclick();
    assert.equal($('error').hidden,false);
    assert.match($('error').textContent,/boolean/);
    assert.equal(saved.length,0);
  }
  flag.value='false';
  amount.value='1.00';
  await $('sc-review').onclick();
  assert.equal($('error').hidden,true);
  if (scalars) {
    assert.equal(amount.panel.find('scalar').value,'1.00');
    assert.equal(flag.panel.find('scalar').value,'false');
  }
  if (guided) {
    const input=array.panel.find('value');
    assert.equal(input.value,'9007199254740993');
    input.value='-';
    input.oninput();
    await $('sc-confirm').onclick();
    assert.equal(saved.length,0);
    assert.match($('error').textContent,/array/);
    await $('sc-back').onclick();
    await $('sc-review').onclick();
    assert.equal($('error').hidden,false);
    input.value='3.40e+1';
    input.oninput();
    assert.equal(array.value,'[3.40e+1]');
    await $('sc-review').onclick();
  }
  object.value='{"edited":1}';
  await $('sc-confirm').onclick();
  assert.equal(saved.length,0);
  assert.match($('error').textContent,/Settings changed/);
  await $('sc-back').onclick();
  object.value='[';
  await $('sc-review').onclick();
  assert.equal(object.hidden,false);
  assert.match($('error').textContent,/valid JSON/);
  object.value='{"edited":1}';
  await $('sc-review').onclick();
  const review=$('sc-reviewView').innerHTML;
  assert.match(review,/<strong>boolean<\/strong> · boolean<\/p><pre dir="auto">No<\/pre>/);
  assert.ok(review.includes('Exact input text'));
  await $('sc-confirm').onclick();
  assert.equal(saved.length,1);
  assert.deepEqual({...saved[0].rawInputs},{array:guided?'[3.40e+1]':'[9007199254740993]',
    object:'{"edited":1}',text:'plain',boolean:'false',number:'1.00'});
}

(async()=>{
  await exercise(false);
  await exercise(true,false);
  await exercise(true);
  console.log('Schedule input tests passed with and without the value editor.');
})();
