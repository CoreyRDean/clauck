'use strict';
// Run with node studio/test_form_answers.cjs [path/to/forms.js].
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const elements = new Map();
const $ = id => elements.get(id);
const json = value => JSON.stringify(value, null, 2);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[c]);
const Forms = vm.runInNewContext(
  fs.readFileSync(process.argv[2] || __dirname + '/web/forms.js', 'utf8') + '\nForms',
  {$, esc, json, Event, exactText:'', click:(id,fn) => $(id).onclick = fn,
   button:(id,text) => '<button id="' + id + '">' + esc(text) + '</button>'}
);
const options = [
  {label:'First title', value:'007', detail:'', source:'/drafts/first'},
  {label:'Second title', value:'alpha & beta', detail:'', source:''}
];
const inputs = {
  drafts:{first:'<edition>'}, pick:'007', keep:['alpha & beta','007'], show:false,
  note:'First\r\nSecond', count:0, data:{key:false}, tags:[null,0], title:' A & B '
};
const fields = Object.entries({
  pick:'choice', keep:'multiple', show:'toggle', note:'paragraph', count:'number',
  data:'object', tags:'array', title:'text'
}).map(([id,kind]) => ({
  id, kind, label:id, required:false, help:'', source:'/' + id,
  options:['choice','multiple'].includes(kind) ? options : []
}));
const candidate = {inputs, form:{version:1, mode:'manual', instructions:'', fields}};
const read = () => structuredClone(Forms.raw(candidate));
let focused;

const decode = text => text.replace(/&(amp|lt|gt|quot|#39);/g, (_,entity) =>
  ({amp:'&',lt:'<',gt:'>',quot:'"', '#39':"'"})[entity]);

// Model the controls emitted by the renderer. Only input events bubble here.
function mount(values) {
  elements.clear();
  const html = Forms.render(candidate, values);
  for (const [,id,body] of html.matchAll(/<fieldset\b[^>]*\bid="(field\d+)"[^>]*>([\s\S]*?)<\/fieldset>/g)) {
    const controls = [];
    const field = {querySelectorAll(selector) {
      assert.ok(['input','input:checked'].includes(selector));
      return controls.filter(c => selector === 'input' || c.checked);
    }};
    elements.set(id, field);
    for (const match of body.matchAll(/<(?:input|textarea|button)\b[^>]*\bid="([^"]+)"[^>]*>/g)) {
      const [tag,name] = match;
      let value = tag.match(/\bvalue="([^"]*)"/)?.[1] ?? '';
      if (tag.startsWith('<textarea')) {
        value = body.slice(match.index + tag.length).split('</textarea>')[0]
          .replace(/\r\n?/g,'\n').replace(/^\n/,'');
      }
      assert.ok(!elements.has(name), 'Duplicate control ' + name);
      const control = {
        value:decode(value),
        checked:/\schecked\b/.test(tag),
        focus(){ focused = name; },
        dispatchEvent(e) {
          assert.equal(e.type,'input');
          assert.ok(e.bubbles);
          field.oninput(e);
        }
      };
      elements.set(name, control);
      if (tag.startsWith('<input')) controls.push(control);
    }
  }
  Forms.bindAnswers(candidate, values);
  return html;
}
function edit(id, props) {
  Object.assign($(id), props);
  $(id).dispatchEvent(new Event('input', {bubbles:true}));
}

const html = mount();
assert.ok(html.includes('&lt;edition&gt;'));
assert.equal($('answer0opt0').checked,true);
assert.equal($('answer2opt1').checked,true);
const initial = {
  pick:'007', keep:['alpha & beta','007'], show:false, note:'First\r\nSecond',
  count:'0', data:json({key:false}), tags:json([null,0]), title:' A & B '
};
// The browser normalizes line endings and enumerates controls in document order.
assert.equal($('answer3').value,'First\nSecond');
assert.equal($('answer7').value,' A & B ');
assert.deepEqual(read(),initial);
edit('answer7',{value:'  New title  '});
assert.deepEqual(read(),{...initial,title:'  New title  '});

const draft = {
  pick:null, keep:[], show:true, note:'\r\nSaved', count:'0.00',
  data:'{"incomplete":', tags:'[ null, 2 ]', title:''
};
mount(draft);
assert.deepEqual(read(),draft);
assert.equal($('answer3').value,'\nSaved');
assert.equal($('answer5').value,draft.data);
assert.equal($('answer6').value,draft.tags);
assert.equal($('answer7').value,'');
assert.equal($('answer0opt0').checked,false);
assert.equal($('answer1opt1').checked,false);
assert.equal($('answer2opt0').checked,true);
edit('answer0opt1',{checked:true});
edit('answer1opt1',{checked:true});
edit('answer1opt0',{checked:true});
$('answer2opt0').checked = false;
edit('answer2opt1',{checked:true});
edit('answer3',{value:'Edited\ntext'});
edit('answer4',{value:'-2.50'});
edit('answer5',{value:'{ "ready": false }'});
edit('answer6',{value:'[0, true]'});
const edited = {
  pick:'alpha & beta', keep:['007','alpha & beta'], show:false, note:'Edited\ntext',
  count:'-2.50', data:'{ "ready": false }', tags:'[0, true]', title:''
};
assert.deepEqual(read(),edited);
for (const i of [0,1,2]) {
  $('clear'+i).onclick();
  assert.equal(focused,'answer'+i+'opt0');
}
assert.deepEqual(read(),{...edited,pick:null,keep:[],show:null});
mount(read());
assert.deepEqual(read(),{...edited,pick:null,keep:[],show:null});
mount();
assert.deepEqual(read(),initial);
console.log('Manual gate answer bindings passed.');
