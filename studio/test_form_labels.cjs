// node studio/test_form_labels.cjs [web directory] [candidate forms.js]
// Check the actual renderer's markup. No browser or service is required.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const web = process.argv[2] || __dirname + '/web';
const env = vm.createContext({window:{}, location:{}, sessionStorage:{getItem(){}},
  document:{getElementById(){}}});
const run = code => vm.runInContext(code, env);
run(fs.readFileSync(web + '/studio.js','utf8').replace(/\ninit\(\);\s*$/, ''));
run(fs.readFileSync(process.argv[3] || web + '/forms.js','utf8'));
const render = run('Forms.render');
const options = ['Red','Blue'].map(label=>({label, value:label.toLowerCase(), source:'', detail:''}));
const fields = ['text','paragraph','number','object','array','toggle','choice','multiple'].map((kind,i)=>({
  id:'result'+i, kind, label:'Question '+i+'?', required:i%2===0, source:'', help:'Hint '+i,
  options:['choice','multiple'].includes(kind) ? options : []
}));
const candidate = {form:{version:1, mode:'manual', instructions:'', fields}};

function check(html, repeated = -1) {
  // These fixtures contain no decorative icons or inactive panels.
  assert.doesNotMatch(html, /<[\w-]+\b[^>]*\s(?:hidden\b|inert\b|disabled\b|aria-hidden="true"|type="hidden"|tabindex="-1")/i);
  assert.equal((html.match(/\brepeatedQuestion\b/g)||[]).length, repeated<0 ? 0 : 1);
  const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);
  assert.equal(new Set(ids).size,ids.length,'Each ID must be unique');
  const groups = [...html.matchAll(/<fieldset\b[^>]*>[\s\S]*?<\/fieldset>/g)].map(m=>m[0]);
  assert.equal(groups.length,fields.length);
  for(const [i,field] of fields.entries()){
    const group = groups[i], key = 'answer'+i;
    assert.ok(group.includes('id="field'+i+'"'));
    const hint = group.match(/aria-describedby="([^"]+)"/);
    assert.ok(hint && group.includes('id="'+hint[1]+'">'+field.help));
    for(const [details] of group.matchAll(/<details\b[^>]*>[\s\S]*?<\/details>/g)){
      assert.match(details, /<summary\b[^>]*>[^<]+<\/summary>/);
      assert.doesNotMatch(details, /<(input|textarea|button|select)\b/);
    }
    const legends = [...group.matchAll(/<legend\b[^>]*>([\s\S]*?)<\/legend>/g)];
    assert.equal(legends.length,1);
    assert.equal(legends[0][1].split(field.label).length,2);
    if(i===repeated){
      const text = legends[0][1].match(/<span class="questionText repeatedQuestion">([^<]*)<\/span>/);
      assert.equal(text?.[1],field.label,'Only the repeated question text may be visually hidden');
    }
    const answers = [...group.matchAll(/<(?:input|textarea)\b[^>]*>/g)].map(m=>m[0]);
    const labels = [...group.matchAll(/<label\b[^>]*>[\s\S]*?<\/label>/g)].map(m=>m[0]);
    const names = field.kind==='toggle' ? ['Yes','No'] : field.options.map(o=>o.label);
    assert.equal(labels.length,names.length || 1);
    assert.equal(answers.length,labels.length);
    if(names.length){
      names.forEach((name,j)=>{
        assert.ok(labels[j].includes(answers[j]) && labels[j].includes(name));
        assert.ok(answers[j].includes('name="'+key+'"'));
        assert.ok(answers[j].includes(field.kind==='multiple' ? 'type="checkbox"' : 'type="radio"'));
      });
    }else{
      assert.ok(labels[0].includes('for="'+key+'"') && labels[0].includes(field.label));
      assert.ok(answers[0].includes('id="'+key+'"'));
      assert.ok(answers[0].startsWith(['text','number'].includes(field.kind)?'<input ':'<textarea '));
    }
  }
}

check(render(candidate));
check(render(candidate, {}, {prompt:'  QUESTION   1?  '}),1);
check(render(candidate, {}, {title:'Review the draft', prompt:'Choose a color.'}));
for(const [i,field] of fields.entries()) check(render(candidate, {}, {title:field.label}),i);
console.log('Checked native labels and repeated question text for all eight answer types.');
