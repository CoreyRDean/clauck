// node studio/test_layout_tour.cjs [path to layout-tour.js]
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const elements = new Map();
const effects = [];
const $ = id => elements.get(id);
const document = {getElementById:$};
const esc = value => String(value ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;')
  .replaceAll('>','&gt;').replaceAll('"','&quot;');
const button = (id,label) => `<button id="${id}">${esc(label)}</button>`;
function mount(html) {
  for (const [tag,id] of html.matchAll(/<\w+\b[^>]*?\bid="([^"]+)"[^>]*>/g)) {
    elements.set(id, {
      id, value:'', textContent:'', hidden:/\bhidden\b/.test(tag),
      scrollIntoView(){}, addEventListener(type,fn){this["on"+type]=fn;},
      focus(){document.activeElement=this;},
      setAttribute(key,value){this[key]=value;},
      removeAttribute(key){delete this[key];},
      set innerHTML(markup){this.markup=markup;mount(markup);},
      get innerHTML(){return this.markup||'';}
    });
  }
}
function modal(title,html) {
  elements.clear();
  mount('<dialog id="modal"><div id="content">'+html+'</div></dialog>');
  $('modal').open=true;
}
mount('<dialog id="modal"></dialog>');
let candidate, answers;
const Forms = {
  render(model){
    candidate=model;
    answers={pick:null,feedback:''};
    return '<input id="answer0opt0"><input id="answer0opt1"><input id="answer0opt2"><textarea id="answer1"></textarea>';
  },
  bindAnswers(model){assert.equal(model,candidate);},
  raw(model){assert.equal(model,candidate);return {...answers};}
};
const forbid = op => () => { effects.push(op); throw Error('Unexpected '+op); };
const context=vm.createContext({
  $,document,Forms,modal,esc,button,closeModal:()=>{$('modal').open=false;},click:(id,fn)=>{$(id).onclick=fn;},
  api:forbid('api'),fetch:forbid('fetch'),edit:forbid('edit'),save:forbid('save'),
  json:value=>JSON.stringify(value,null,2)
});
const source=fs.readFileSync(process.argv[2]||__dirname+'/web/layout-tour.js','utf8');
const tour=vm.runInContext(source+'\nLayoutTour',context);
async function press(id){
  const control=$(id);
  assert.ok(control && !control.disabled, id+' must be available');
  await control.onclick({target:control});
}
async function exercise(){
  tour.show();
  assert.ok($('tourReview').hidden && $('tourRevision').hidden);
  const pick=candidate.form.fields.find(f=>f.id==='pick');
  assert.ok(pick.required && pick.options.some(o=>o.value==='neither'));
  const check=$('tourCheck');
  tour.show();
  assert.equal($('tourCheck'),check,'An open dialog must stay intact');
  answers.feedback='Feedback <draft>';
  await press('tourCheck');
  assert.ok($('tourProblem').textContent.trim());
  assert.ok($('tourReview').hidden);
  assert.equal(document.activeElement,$('answer0opt0'));
  $('tourForm').oninput({target:$('answer1')});
  assert.ok($('tourProblem').textContent.trim(),'Editing the comment must not dismiss a missing choice');
  for(const i of [0,1,2]){
    assert.equal($('answer0opt'+i)['aria-invalid'],'true');
    assert.equal($('answer0opt'+i)['aria-describedby'],'tourProblem');
  }
  answers.pick='Neither';
  $('tourForm').oninput({target:$('answer0opt2')});
  assert.ok($('tourProblem').textContent.trim(),'An invalid value keeps the choice error');
  await press('tourCheck');
  assert.ok($('tourReview').hidden,'A label cannot replace its returned value');
  answers.pick='neither';
  answers.feedback='   ';
  $('tourForm').oninput({target:$('answer0opt2')});
  await press('tourCheck');
  assert.equal(document.activeElement,$('answer1'));
  assert.ok($('tourReview').hidden);
  $('tourForm').oninput({target:$('answer1')});
  assert.ok($('tourProblem').textContent.trim(),'Whitespace does not resolve a comment error');
  answers.feedback='Feedback <draft>';
  assert.equal($('answer0opt0')['aria-invalid'],undefined);
  assert.equal($('answer1')['aria-invalid'],'true');
  assert.equal($('answer1')['aria-describedby'],'tourProblem');
  $('tourForm').oninput({target:$('answer1')});
  assert.equal($('answer1')['aria-invalid'],undefined);
  assert.equal($('answer1')['aria-describedby'],undefined);
  assert.equal($('tourProblem').textContent,'');
  await press('tourCheck');
  assert.ok(!$('tourReview').hidden && $('tourRevision').hidden);
  assert.match($('tourSummary').innerHTML,/neither/i);
  assert.match($('tourSummary').innerHTML,/Feedback &lt;draft&gt;/);
  await press('tourBack');
  assert.equal(document.activeElement,$('answer0opt2'));
  await press('tourRevise');
  assert.ok($('tourReview').hidden && !$('tourRevision').hidden);
  $('tourNote').value='   ';
  $('tourNote').oninput();
  await press('tourPreviewNote');
  assert.ok($('tourNoteProblem').textContent.trim());
  assert.equal($('tourNote')['aria-invalid'],'true');
  assert.ok($('tourExample').hidden);
  $('tourNote').value='Please revise <both>';
  $('tourNote').oninput();
  await press('tourPreviewNote');
  assert.equal($('tourNote')['aria-invalid'],undefined);
  assert.ok(!$('tourExample').hidden);
  assert.equal($('tourNotePreview').textContent,'Please revise <both>');
  $('tourNote').value='Updated request';
  $('tourNote').oninput();
  assert.ok($('tourExample').hidden);
  assert.equal($('tourNotePreview').textContent,'');
  await press('tourPreviewNote');
  await press('tourReturn');
  await press('tourCheck');
  assert.doesNotMatch($('tourSummary').innerHTML,/Please revise|Updated request/);
  assert.match($('tourSummary').innerHTML,/Feedback &lt;draft&gt;/);
  await press('tourDone');
  assert.ok(!$('modal').open);
  tour.show();
  assert.equal($('tourNote').value,'');
  assert.equal($('tourSummary').innerHTML,'');
  answers.pick='second';
  await press('tourCheck');
  assert.match($('tourSummary').innerHTML,/&quot;feedback&quot;:\s*null/);
  assert.deepEqual(effects,[]);
  console.log('Layout tour checks passed');
}
exercise().catch(error=>{console.error(error);process.exitCode=1;});
