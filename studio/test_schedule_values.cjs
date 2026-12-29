'use strict';
// Run the actual schedule dialog and editor against in-memory controls and an API recorder.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const values = fs.readFileSync(process.argv[2] || __dirname+'/web/values.js','utf8');
const schedules = fs.readFileSync(__dirname+'/web/schedules.js','utf8');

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

async function exercise(guided) {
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
  $('sc-kind').value='manual';
  $('sc-id').value='sample';
  await vm.runInContext(schedules+'\nshowSchedules()',context);
  await $('sc-new').onclick();
  const array=$('sc-in0'), object=$('sc-in1');
  assert.equal(array.hidden,guided);
  assert.equal(object.hidden,guided);
  for (const i of [2,3,4]) assert.equal($('sc-in'+i).panel,undefined);
  array.value='[9007199254740993]';
  object.value='{}';
  $('sc-in2').value='plain';
  $('sc-in3').value='false';
  $('sc-in4').value='1.00';
  await $('sc-review').onclick();
  assert.equal($('error').hidden,true);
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
  await $('sc-confirm').onclick();
  assert.equal(saved.length,1);
  assert.deepEqual({...saved[0].rawInputs},{array:guided?'[3.40e+1]':'[9007199254740993]',
    object:'{"edited":1}',text:'plain',boolean:'false',number:'1.00'});
}

(async()=>{
  await exercise(true);
  await exercise(false);
  console.log('Schedule input tests passed with and without the value editor.');
})();
