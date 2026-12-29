'use strict';
// node studio/test_form_picker.cjs [Studio web directory] [candidate web directory]
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const web=process.argv[2]||__dirname+'/web',candidate=process.argv[3]||web;
const controls=new Map(),calls=[];
const get=id=>controls.get(id);
const document={getElementById:get,createElement:tag=>new Control(tag)};
const decode=text=>text.replace(/&(amp|lt|gt|quot|#39);/g,(_,key)=>
  ({amp:'&',lt:'<',gt:'>',quot:'"','#39':"'"})[key]);

// Model just the designer's generated controls and text sample inputs.
class Control extends EventTarget {
  value='';children=[];dataset={};hidden=false;isConnected=true;classList={add(){},toggle(){}};
  constructor(tag,id){
    super();
    this.tagName=tag.toUpperCase();
    if(id){
      this.id=id;
      this.parentElement=new Control('label');
      controls.set(id,this);
    }
  }
  dispatchEvent(event){
    super.dispatchEvent(event);
    this['on'+event.type]?.(event);
    return true;
  }
  find(cls){
    if(this.className?.split(' ').includes(cls)) return this;
    for(const child of this.children){
      const match=child.find(cls);
      if(match) return match;
    }
  }
  setAttribute(key,value){this[key]=value;}
  removeAttribute(key){delete this[key];}
  focus(){document.activeElement=this;}
  scrollIntoView(){}
  append(...items){this.children.push(...items);for(const el of items) el.parentElement=this;}
  closest(selector){
    if(this.className===selector.slice(1)) return this;
    return this.parentElement?.closest(selector);
  }
  before(item){this.previousElementSibling=item;}
  replaceChildren(...items){this.children=items;}
  after(item){this.nextElementSibling=item;}
  querySelectorAll(){return [];}
  querySelector(){return new Control('div');}
  insertAdjacentHTML(_,html){mount(html);}
  set innerHTML(html){mount(html);}
}
function mount(html){
  for(const [,tag,id,attrs] of html.matchAll(/<(\w+)\b[^>]*?\bid="([^"]+)"([^>]*)>/g)){
    const el=new Control(tag,id);
    el.hidden=/\bhidden\b/.test(attrs);
    el.value=decode(attrs.match(/value="([^"]*)"/)?.[1]??'');
    const rest=html.slice(html.indexOf('id="'+id+'"'));
    if(tag==='textarea') el.value=decode(rest.split('</textarea>')[0].replace(/^[^>]*>\n?/,''));
    if(tag==='select'){
      el.options=[...rest.split('</select>')[0].matchAll(/<option value="([^"]*)"([^>]*)>/g)]
        .map(([,value,flags])=>({value,selected:flags.includes('selected')}));
      el.value=(el.options.find(o=>o.selected)||el.options[0]).value;
    }
  }
}
for(const id of ['modal','content','designForm']) new Control('div',id);
const env=vm.createContext({document,window:{},location:{},sessionStorage:{getItem(){}},
  TextEncoder,Event,mount,CycleEditor:{track(){}},send(op,body){
    calls.push([op,JSON.parse(JSON.stringify(body))]);
    assert.equal(op,'form');
    return {form:body.form};
  }});
const run=code=>vm.runInContext(code,env);
run(fs.readFileSync(web+'/studio.js','utf8').replace(/\ninit\(\);\s*$/,''));
for(const file of ['prefill-inventory','form-issues','prefill-picker','forms'])
  run(fs.readFileSync(candidate+'/'+file+'.js','utf8'));
run(`
  requestStudio=send;
  render=queueDraftCheck=()=>{};
  modal=(_,html)=>{ $('modal').open=true; mount('<p id="error"></p>'+html); };
  closeModal=()=>{ $('modal').open=false; };
  notify=message=>{ throw Error(message); };
  const questions=['title','notes'].map(id=>({
    id,label:id,kind:'text',help:'',source:'',required:true,options:[]
  }));
  graph.nodes=[
    {id:'Topic',kind:'input',label:'Topic',out:'text',config:{}},
    {id:'Gate',kind:'human',label:'Review',out:'object',
     config:{prompt:'Review text',form:{version:1,mode:'manual',instructions:'',fields:questions}}}
  ];
  graph.edges=[{from:'Topic',to:'Gate',type:'text',port:'topic',when:'always'}];
  selection='Gate';
  Forms.mount(current());
`);
function type(id,value){
  const el=get(id);
  el.value=value;
  el.dispatchEvent(new Event('input',{bubbles:true}));
}
async function click(id){
  const el=get(id);
  assert.ok(el&&!el.disabled&&!el.hidden,id+' must be active');
  await el.onclick({target:el});
}
const original=run('json(graph)');
async function blocked(target){
  await click('editSample0');
  await click('saveForm');
  assert.equal(calls.length,0,'Invalid form reached the server');
  assert.equal(run('json(graph)'),original);
  assert.equal(get('modal').open,true);
  assert.equal(get('pickField').value,'1');
  assert.equal(document.activeElement,get(target));
  assert.equal(get(target)['aria-invalid'],'true');
  assert.equal(get(target)['aria-describedby'],'fieldIssueText');
  assert.equal(get('fieldIssue').hidden,false);
  assert.ok(get('fieldIssueText').textContent.trim());
  assert.equal(get('gatePrompt').value,'Review the final text');
  assert.equal(get('fieldHelp').value,'Preserve this hint');
}
async function useSuggestion(){
  const label=get('useFieldName').textContent;
  await click('useFieldName');
  const fixed=get('fieldId').value;
  assert.equal(label,'Use '+fixed);
  assert.match(fixed,/^[A-Za-z][A-Za-z0-9_-]{0,47}$/);
  assert.notEqual(fixed,'title');
  assert.equal(get('fieldIssue').hidden,true);
  assert.equal(document.activeElement,get('fieldId'));
  return fixed;
}
(async()=>{
  await click('designForm');
  type('gatePrompt','Review the final text');
  for(const [i,value] of ['First sample','Second sample'].entries()){
    get('answer'+i).value=value;
    get('field'+i).oninput();
    get('formPreview').oninput();
  }
  await click('editSample1');
  type('fieldHelp','Preserve this hint');
  type('fieldLabel','Editorial notes');
  type('fieldId','title');
  await blocked('fieldId');
  assert.equal(get('fieldId').value,'title','Apply must not rename a duplicate');
  await useSuggestion();
  type('fieldId','9 invalid');
  await blocked('fieldId');
  assert.equal(get('fieldId').value,'9 invalid');
  const fixed=await useSuggestion();
  type('fieldSource','/missing');
  await blocked('fieldSource');
  assert.equal(get('fieldSource').value,'/missing');
  assert.ok(get('useFieldName').hidden);
  const input=get('fieldSource'),picker=input.parentElement.nextElementSibling;
  assert.equal(picker.tagName,'DETAILS');
  assert.equal(picker.open,true);
  assert.equal(input.closest('.prefillManual').open,true);
  assert.equal(picker.previousElementSibling,get('fieldIssue'));
  picker.open=true;
  picker.ontoggle();
  picker.find('prefillChoice').onclick();
  assert.equal(input.value,'/missing','Selecting a source is only a preview');
  picker.find('prefillApply').onclick();
  assert.equal(input.value,'/topic');
  assert.equal(get('fieldIssue').hidden,true);
  assert.equal(input['aria-invalid'],'false');
  assert.equal(document.activeElement,picker.children[0]);
  assert.equal(run('json(graph)'),original);
  await click('checkSample');
  assert.deepEqual(JSON.parse(get('sampleOutput').textContent),{title:'First sample',[fixed]:'Second sample'});
  await click('saveForm');
  assert.equal(calls.length,1);
  const {form,ports}=calls[0][1];
  assert.deepEqual(ports,['topic']);
  assert.equal(form.fields[1].id,fixed);
  assert.equal(form.fields[1].source,'/topic');
  assert.equal(form.fields[1].help,'Preserve this hint');
  assert.doesNotMatch(JSON.stringify(form),/First sample|Second sample/);
  assert.equal(get('modal').open,false);
  assert.equal(run('revision'),1);
  assert.equal(run('current().config.prompt'),'Review the final text');
  console.log('Form issue navigation, explicit repairs and sample isolation passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
