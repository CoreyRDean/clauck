// node studio/test_human_form.cjs [studio/web] [candidate forms.js] [--emit-graph]
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const args = process.argv.slice(2).filter(arg=>arg!=='--emit-graph');
const web = args[0] || __dirname + '/web';
const source = name => fs.readFileSync(name==='forms' && args[1] || web + '/' + name + '.js', 'utf8');
const controls = new Map();
const get = id => controls.get(id);
const document = {body:{dataset:{}}, getElementById:get};
const calls = [];
const snapshot = value => JSON.parse(JSON.stringify(value));

// Only model controls emitted by the inspector and manual form editor.
function mount(html) {
  for (const [,tag,id,attrs] of html.matchAll(/<(\w+)\b[^>]*?\bid="([^"]+)"([^>]*)>/g)) {
    const el = element(id);
    if (tag === 'textarea' && /^answer\d+$/.test(id)) {
      el.parentElement = get('field'+id.slice(6));
      el.parentElement.textarea=el;
    }
    el.checked = /\bchecked\b/.test(attrs);
    el.value = attrs.match(/value="([^"]*)"/)?.[1] ?? '';
    if (tag === 'textarea') el.value = html.split('id="'+id+'"')[1].split('</textarea>')[0].replace(/^[^>]*>\n?/, '');
    if (tag === 'select') {
      const body = html.split('id="'+id+'"')[1].split('</select>')[0];
      el.options = [...body.matchAll(/<option([^>]*)>/g)].map(([,a]) =>
        ({value:a.match(/value="([^"]*)"/)[1], selected:a.includes('selected')}));
      el.value = (el.options.find(o=>o.selected) || el.options[0]).value;
    }
  }
}
function element(id) {
  const el = {
    id, isConnected:true, parentElement:{}, classList:{add(){},toggle(){}},
    addEventListener(){}, setAttribute(){}, focus(){document.activeElement=this;},
    insertAdjacentHTML(_,html){mount(html);},
    set innerHTML(html){mount(html);},
    scrollIntoView(){}, select(){},
    replaceWith(answer,panel){
      if (id.startsWith('field')) {
        controls.delete(id);
        controls.set(answer.id,answer);
        controls.set(answer.textarea.id,answer.textarea);
        return;
      }
      assert.ok(panel && panel === answer.nextElementSibling);
      answer.parentElement=this.parentElement;
      this.parentElement.textarea=answer;
      controls.set(id,answer);
    },
    querySelector(selector){
      if(selector==='input, textarea') return get('answer'+id.slice(5));
      if(selector==='[aria-invalid="true"]') return get('incomplete');
      return this;
    },
    querySelectorAll(selector) {
      if (!/^field\d+$/.test(id)) return [];
      const prefix = 'answer' + id.slice(5) + 'opt';
      return [...controls.values()].filter(c=>c.id.startsWith(prefix) &&
        (selector !== 'input:checked' || c.checked));
    }
  };
  controls.set(id,el);
  return el;
}
for (const id of ['panel','modal','content','save','toast']) element(id);
const env = vm.createContext({
  document,window:{addEventListener(){}},location:{},sessionStorage:{getItem(){}},
  TextEncoder, clearTimeout, setTimeout:()=>0, mount,
  Steps:{label:()=>'',summary:()=>'',mount(){}},
  CycleEditor:{summary:()=>'',mount(){},track(){},remember(){},inputLabel:e=>e.port,issuesFor:()=>false},
  send(op,body) {
    calls.push([op,snapshot(body)]);
    if (op==='form') return {form:snapshot(body.form)};
    if (op==='save') return {digest:'synthetic'};
    throw Error('Unexpected operation '+op);
  }
});
const run = code => vm.runInContext(code,env);
run(source('studio').replace(/\ninit\(\);\s*$/,''));
run(source('returns'));
run(source('forms'));
run(`
  requestStudio=send;
  modal=(_,html)=>{ $('modal').open=true; mount('<p id="error"></p>'+html); };
  closeModal=()=>{ $('modal').open=false; $('saveForm').isConnected=false; };
  render=()=>inspectNode(current());
  queueDraftCheck=renderChrome=confirmedSnapshot=()=>{};
  graph.nodes=[
    {id:'Source',x:0,y:0,kind:'input',label:'Topic',out:'text',config:{}},
    {id:'Writer',x:300,y:0,kind:'agent',label:'Draft',out:'object',config:{prompt:'Draft',fields:['text']}},
    {id:'Gate',x:600,y:0,kind:'human',label:'Decide',out:'object',config:{prompt:''}}
  ];
  graph.edges=[
    {from:'Source',to:'Writer',type:'text',port:'topic',when:'always'},
    {from:'Writer',to:'Gate',type:'object',port:'draft',when:'always'}];
  selection='Gate'; render();
`);
function type(id,value) {
  const el=get(id);
  el.value=value;
  el.oninput({target:el});
}
async function click(id) {
  assert.ok(get(id).isConnected && !get(id).disabled, id+' must be active');
  await get(id).onclick();
}
(async()=>{
  assert.deepEqual(get('cfg-target').options.map(o=>o.value),['','Writer']);
  type('cfg-target','Writer');
  get('cfg-target').onchange();
  assert.equal(run('current().config.target'),'Writer');
  assert.equal(run('Returns.rows(graph)[0].target.id'),'Writer');
  await click('designForm');
  await click('saveForm');
  assert.match(get('error').textContent,/Enter text in the Instructions field\./);
  assert.equal(calls.length,0);
  type('gatePrompt','Which spelling?');
  type('fieldId','spelling');
  type('fieldLabel','Select a style');
  type('optionLabel0','Title case');
  type('optionValue0','Keep');
  type('optionLabel1','Lower case');
  type('optionValue1','keep');
  for (const [i,expected] of ['Keep','keep'].entries()) {
    for (const c of get('field0').querySelectorAll('input')) c.checked=c.value===String(i);
    get('field0').oninput();
    get('formPreview').oninput();
    await click('checkSample');
    assert.deepEqual(JSON.parse(get('sampleOutput').textContent),{spelling:expected});
  }
  // Keep the selected option across changes to either returned value.
  for (const [id,value,expected] of [
    ['optionValue0','keep','keep'], ['optionValue0','Other','keep'], ['optionValue1','KEEP','KEEP'],
    ['optionValue0','Keep','KEEP'], ['optionValue1','keep','keep']
  ]) {
    type(id,value);
    assert.ok(get('answer0opt1').checked, id+' changed the selection');
    assert.ok(!get('answer0opt0').checked);
    await click('checkSample');
    assert.deepEqual(JSON.parse(get('sampleOutput').textContent),{spelling:expected});
  }
  get('fieldKind').onchange({target:{value:'multiple'}});
  for (const c of get('field0').querySelectorAll('input')) c.checked=true;
  get('field0').oninput();
  get('formPreview').oninput();
  type('optionValue1','NewValue');
  await click('checkSample');
  assert.deepEqual(JSON.parse(get('sampleOutput').textContent),{spelling:['Keep','NewValue']});
  get('fieldKind').onchange({target:{value:'choice'}});
  type('optionValue1','keep');
  // A guided editor retains the last valid JSON while a number is incomplete.
  // The preview must not use that stale JSON, even after a question edit.
  const invalid=element('incomplete');
  env.ValueEditor={mount(answer,{type,label}){
    assert.equal(type,'array');
    assert.equal(label,'Select a style');
    answer.hidden=true;
    answer.nextElementSibling={setAttribute(key,value){this[key]=value;}};
    return {problem:()=>answer.issue||''};
  }};
  get('fieldKind').onchange({target:{value:'array'}});
  const answer=get('answer0');
  assert.ok(answer.hidden);
  function change(value,issue=''){
    answer.value=value;
    answer.issue=issue;
    get('field0').oninput();
    get('formPreview').oninput();
  }
  change('[1]');
  await click('checkSample');
  assert.deepEqual(JSON.parse(get('sampleOutput').textContent),{spelling:[1]});
  change('[1]','Finish the number.');
  type('fieldHelp','Sample hint');
  assert.equal(get('answer0'),answer);
  await click('checkSample');
  assert.ok(get('sampleResult').hidden);
  assert.equal(get('sampleError0').textContent,'Finish the number.');
  assert.equal(document.activeElement,invalid);
  // Moving a question must retain its incomplete edit inside the new fieldset.
  const panel=answer.nextElementSibling;
  type('fieldLabel','Revised style');
  await click('addField');
  await click('up');
  assert.equal(get('answer1'),answer);
  assert.equal(answer.parentElement.id,'field1');
  assert.equal(answer.parentElement,get('field1'));
  assert.equal(panel['aria-label'],'Revised style');
  assert.equal(answer.nextElementSibling,panel);
  await click('checkSample');
  assert.equal(get('sampleError1').textContent,'Finish the number.');
  env.confirm=()=>true;
  await click('deleteField');
  assert.equal(get('answer0'),answer);
  assert.equal(answer.parentElement,get('field0'));
  type('fieldLabel','Select a style');
  change('[1.2]');
  await click('checkSample');
  assert.deepEqual(JSON.parse(get('sampleOutput').textContent),{spelling:[1.2]});
  answer.hidden=false;
  change('[2]','Outside guided mode.');
  await click('checkSample');
  assert.deepEqual(JSON.parse(get('sampleOutput').textContent),{spelling:[2]});
  answer.hidden=true;
  change('[2]','Finish the number.');
  await click('resetSample');
  assert.notEqual(get('answer0'),answer);
  await click('checkSample');
  assert.match(get('sampleError0').textContent,/Answer this question/);
  type('fieldHelp','');
  get('fieldKind').onchange({target:{value:'choice'}});
  // A late validation reply must leave newer edits in the designer.
  const pending=click('saveForm');
  type('gatePrompt','Choose the spelling.');
  await pending;
  assert.match(get('error').textContent,/Something changed/);
  assert.equal(run('current().config.form'),undefined);
  assert.equal(get('modal').open,true);
  await click('saveForm');
  assert.equal(get('modal').open,false);
  assert.equal(get('cfg-target').value,'Writer');
  await run('save()');
  assert.deepEqual(calls.map(([op])=>op),['form','form','save']);
  const {form,ports}=calls[1][1];
  assert.deepEqual(ports,['draft']);
  assert.equal(form.mode,'manual');
  assert.deepEqual(form.fields,[{
    id:'spelling',kind:'choice',label:'Select a style',help:'',source:'',required:true,
    options:[{label:'Title case',value:'Keep',source:'',detail:''},
             {label:'Lower case',value:'keep',source:'',detail:''}]
  }]);
  const gate=calls[2][1].graph.nodes.find(n=>n.id==='Gate');
  assert.equal(gate.out,'object');
  assert.deepEqual(gate.config,{target:'Writer',prompt:'Choose the spelling.',form});
  type('cfg-target','');
  get('cfg-target').onchange();
  assert.equal(run('Object.hasOwn(current().config,"target")'),false);
  assert.equal(run('Returns.rows(graph).length'),0);
  assert.deepEqual(snapshot(run('current().config.form')),form);
  if (process.argv.includes('--emit-graph')) return console.log(JSON.stringify(calls[2][1].graph));
  console.log('Manual form, exact choice values, save and revision target checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
