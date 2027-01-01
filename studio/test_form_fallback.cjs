// node studio/test_form_fallback.cjs [studio/web] [candidate forms.js]
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const web = process.argv[2] || __dirname + '/web';
const controls = new Map();
const context = vm.createContext({
  location:{}, sessionStorage:{getItem(){}}, window:{},
  document:{getElementById:id=>controls.get(id),createElement:()=>({hasChildNodes:()=>false})}
});
// Leave optional evidence renderers unloaded.
for(const path of [process.argv[3] || web+'/forms.js', web+'/studio.js']){
  vm.runInContext(fs.readFileSync(path,'utf8').replace(/\ninit\(\);\s*$/,''), context, {filename:path});
}
const {render, bindAnswers, raw} = vm.runInContext('Forms', context);
const esc = vm.runInContext('esc', context);
const draft = {
  text:'<typed & "quoted">', paragraph:'one\r\ntwo', number:'0', toggle:false,
  choice:'b', multiple:['b','a'], object:'{"unfinished":', array:'[0,false,null]'
};
const fields = Object.keys(draft).map(kind=>({
  id:kind, kind, label:'Question '+kind, help:'Help '+kind, required:kind!=='toggle', source:'',
  options:['choice','multiple'].includes(kind) ? ['a','b'].map(value=>({
    value, label:'Select '+value, detail:'Detail '+value, source:'/option'+value
  })) : []
}));
const inputs = {
  optiona:'First option source', optionb:'Second option source',
  data:{'a/b':'left <unsafe>', '~right':'right & original'}, metric:104729, source:'other evidence',
  rows:Array.from({length:21},(_,i)=>Object.fromEntries(
    Array.from({length:9},(_,j)=>['Column'+j,'cell['+i+','+j+']'])))
};
const block = (kind, props)=>({kind, title:'', text:'', field:'', source:'', other:'', ...props});
const blocks = [
  block('note',{title:'Title <unsafe>',text:'Only a note'}),
  block('pair',{source:'/data/a~1b',other:'/data/~0right'}),
  block('source',{source:'/source'}), block('metric',{source:'/metric'}),
  block('table',{source:'/rows'}),
  ...fields.map(f=>block('field',{field:f.id})).reverse()
];
function fixture(mode){
  const adaptive = mode==='adaptive';
  return {
    form:{version:1,mode,fields:adaptive?[]:fields,instructions:''}, inputs,
    design:mode==='manual'?null:{
      headline:'Compare <unsafe>',overview:'Check all sources',blocks,fields:adaptive?fields:[]
    }
  };
}
for(const mode of ['manual','guided','adaptive']){
  const candidate = fixture(mode);
  const before = JSON.stringify({candidate,draft});
  const html = render(candidate,draft);
  assert.doesNotMatch(html,/<unsafe>|<typed/);
  controls.clear();
  for(const [,id] of html.matchAll(/\bid="([^"]+)"/g)){
    assert.ok(!controls.has(id),'Duplicate control '+id);
    controls.set(id,{});
  }
  fields.forEach((f,i)=>{
    const section = html.split('id="field'+i+'"')[1]?.split('</fieldset>')[0];
    assert.ok(section?.includes(f.label) && section.includes(f.help),mode+' '+f.kind);
    const value = draft[f.id];
    if(['choice','multiple','toggle'].includes(f.kind)){
      const options = [...section.matchAll(/<input\b[^>]*>/g)].map(m=>m[0]);
      assert.equal(options.length,2);
      const type = f.kind==='multiple'?'checkbox':'radio';
      for(const tag of options) assert.ok(tag.includes('type="'+type+'"'));
      assert.deepEqual(options.map(tag=>/\bchecked\b/.test(tag)),[f.kind==='multiple',true]);
      for(const option of f.options){
        for(const detail of [option.label,option.detail,inputs[option.source.slice(1)]])
          assert.ok(section.includes(detail), detail);
      }
    }else{
      const control = ['text','number'].includes(f.kind)?'input':'textarea';
      assert.ok(section.includes('<'+control) && section.includes('id="answer'+i+'"'),f.kind);
      assert.ok(section.includes(esc(value)),f.kind);
    }
  });
  if(candidate.design){
    for(const detail of [candidate.design.headline,candidate.design.overview,blocks[0].title,blocks[0].text,
                         ...Object.values(inputs.data),inputs.source,String(inputs.metric),'/metric','/rows']){
      assert.ok(html.includes(esc(detail)),mode+' omitted '+detail);
    }
    for(const column of Object.keys(inputs.rows[0])) assert.ok(html.includes(column),column);
    for(const row of inputs.rows)
      for(const cell of Object.values(row)) assert.ok(html.includes(cell),'Missing '+cell);
    assert.ok(html.indexOf('Question array') < html.indexOf('Question text'));
  }
  bindAnswers(candidate,draft);
  assert.deepEqual({...raw(candidate)},draft);
  // A failed or empty enhancement must preserve both original sources.
  for(const mount of [()=>{throw Error('Unavailable');},()=>{}]){
    context.Compare = context.EvidencePresenter = {mount};
    bindAnswers(candidate,draft);
    assert.deepEqual({...raw(candidate)},draft);
    delete context.Compare;
    delete context.EvidencePresenter;
  }
  assert.equal(JSON.stringify({candidate,draft}),before);
  const repaired = {...draft,object:'{"complete":true}',choice:null,multiple:[],toggle:null};
  const updated = render(candidate,repaired);
  assert.ok(updated.includes(esc(repaired.object)));
  assert.doesNotMatch(updated,/unfinished|<input\b[^>]*\bchecked\b/);
  assert.equal(render(candidate,draft),html);
}
console.log('Form fallback passed for 3 modes, 8 field types and all 6 block types.');
