// Exercise the real comparison and evidence presenters with a minimal DOM.
'use strict';
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const web=__dirname+'/web/';
const controls=new Map();
class Element {
  constructor(tag){this.tag=tag;this.children=[];}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=nodes;}
  setAttribute(name,value){this[name]=value;}
  hasChildNodes(){return !!this.children.length;}
  querySelectorAll(selector){
    assert.equal(selector,'.optionBody .original');
    return [{remove:()=>{this.removed=true;}}];
  }
  all(){return [this,...this.children.flatMap(el=>el.all())];}
}
const get=id=>controls.get(id);
const env=vm.createContext({location:{},window:{},sessionStorage:{getItem(){}},
  document:{getElementById:get,createElement:tag=>new Element(tag)}});
for(const path of [process.argv[2]||web+'studio.js', web+'forms.js',process.argv[3]||web+'compare.js',
                   process.argv[4]||web+'evidence-presenter.js']){
  vm.runInContext(fs.readFileSync(path,'utf8').replace(/\ninit\(\);\s*$/,''),env);
}
const forms=vm.runInContext('Forms',env);
const label='Which version reads better?';
const options=['First','Second','Neither'].map((name,i)=>({label:name,value:'Choice'+i,detail:'',source:['/left','/right',''][i]}));
const fields=[{id:'pick',label,kind:'choice',options,required:true,help:'',source:''}];
const inputs={left:'Keep this word.',right:'Keep that word.',rows:[{amount:123},{amount:456}]};
for(const mode of ['manual','guided','adaptive']){
  const design=mode==='manual'?null:{fields:mode==='adaptive'?fields:[],headline:label,overview:'Review the wording.',
    blocks:[{kind:'pair',source:'/right',other:'/left'},{kind:'table',source:'/rows'},{kind:'field',field:'pick'}]};
  const candidate={inputs,form:{fields:mode==='adaptive'?[]:fields,mode},design};
  const draft={pick:'Choice2'};
  const html=forms.render(candidate,draft,{title:'Review the wording.'});
  assert.equal(html.split(label).length,2);
  assert(!html.includes('Review the wording.'));
  const visible=html.replace(/<details\b[^>]*>[\s\S]*?<\/details>/g,'');
  assert(!/Choice2|\/left|\/right|\/rows/.test(visible));
  assert(visible.includes('Neither') && html.includes('Choice2'));
  controls.clear();
  for(const [,tag,id] of html.matchAll(/<(\w+)\b[^>]*\bid="([^"]+)"/g)) controls.set(id,new Element(tag));
  forms.bindAnswers(candidate,draft);
  assert.deepEqual({...forms.raw(candidate)},draft);
  assert(get('field0').removed);
  const nodes=get(design?'formEvidence0':'formCompare0').all();
  assert(nodes.some(n=>n.tag==='ins'&&n.textContent===(design?'this':'that')));
  assert(nodes.some(n=>n.tag==='del'&&n.textContent===(design?'that':'this')));
  assert.equal(nodes.find(n=>n.tag==='strong').textContent,design?'Second':'First');
  if(design){
    assert(!get('formCompare0').hasChildNodes());
    assert(get('formEvidence1').all().some(n=>n.tag==='table'));
  }
}
console.log('Choice comparisons, exact values and table presentation passed.');
