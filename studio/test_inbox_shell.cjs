// Exercise the real form and inbox renderers against local controls and a fake request queue.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const web=process.argv[2]||__dirname+'/web';
const source=name=>fs.readFileSync(name,'utf8');
const forms=source(process.argv[3]||web+'/forms.js');
const inboxCode=source(process.argv[4]||__dirname+'/web/inbox.js');
const esc=value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;');
const ticket={id:'run',node:'gate',token:'open',name:'Draft',label:'Choose',prompt:'Pick a version',mode:'manual'};
async function scenario(neither,lateFailure=false){
  const values=['First','Second'];
  if(neither) values.push('Neither');
  const options=values.map((label,i)=>({label,value:'id'+i,source:'',detail:''}));
  const field={kind:'choice',id:'choice',label:ticket.prompt,options,required:true};
  const view={...ticket,draft:{},draftVersion:'',digest:'example',isForm:true,canRevise:false,
    downstream:[],possibleCalls:[],bundles:[],originals:[],roadmaps:[],support:[],
    checks:[{evidence:'<quote>'}],candidate:{form:{mode:'manual',fields:[field]},inputs:{}}};
  const elements=new Map(),$=id=>elements.get(id),calls=[];
  let rendered='',closed=false,rejectFirst;
  const document={body:{},createElement:()=>({})};
  function element(id){
    const node={id,matches:()=>false,value:'',classList:{add(){},toggle(){}},setAttribute(k,v){this[k]=v;},removeAttribute(k){delete this[k];},focus(){document.activeElement=this;},
      scrollIntoView(){},append(){},prepend(){},replaceChildren(child){this.child=child;},
      querySelector(selector){return selector==='input:checked'?this.querySelectorAll(selector)[0]:null;},
      querySelectorAll(selector){return [...elements.values()].filter(e=>e.id.startsWith('answer0opt')&&(selector!=='input:checked'||e.checked));},
      set innerHTML(html){mount(html);}};
    elements.set(id,node);
    return node;
  }
  function mount(html){
    for(const [,id,attrs] of html.matchAll(/\bid="([^"]+)"([^>]*)>/g)){
      assert.ok(!$(id),'duplicate id '+id);
      const e=element(id);
      e.hidden=attrs.includes('hidden');
      e.value=attrs.match(/value="([^"]*)"/)?.[1]||'';
      e.checked=/\bchecked\b/.test(attrs);
    }
  }
  ['inbox','inboxCount','content','heading','modal','error'].forEach(element);
  const env={document,$,esc,json:JSON.stringify,run:null,notify(){},RunInspector:{receive(){}},
    api:async(op,body)=>{
      calls.push([op,body]);
      if(op==='decision') return view;
      if(op==='inbox') return {items:closed?[]:[ticket],warnings:[]};
      if(op==='preview-answers'&&lateFailure&&!rejectFirst){
        return new Promise((_,reject)=>{rejectFirst=reject;});
      }
      if(op==='preview-answers'&&!body.raw.choice) throw Error('Decision · Check the response for '+ticket.prompt+'.');
      if(op==='preview-answers') return {answers:body.raw,digest:'checked'};
      if(op==='action'){closed=true;return {};}
      throw Error(op);
    },
    same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),modal(title,html){rendered=html;mount(html);$('modal').open=true;},
    closeModal(){$('modal').open=false;},click(id,fn){$(id).onclick=fn;},
    button:(id,title)=>'<button id="'+id+'">'+esc(title)+'</button>',field:()=>'<textarea id="note"></textarea>',
    showData:()=>'',documentView:()=>'',assessments:checks=>esc(checks[0].evidence)};
  const app=vm.runInNewContext([forms,source(web+'/evidence.js'),inboxCode,'Inbox'].join('\n'),env);
  await app.open(ticket);
  assert.equal(rendered.split(ticket.prompt).length,2);
  assert.equal(rendered.includes('Neither'),neither);
  assert.equal($('revise'),undefined);
  assert.equal($('later').textContent,'Decide later');
  assert.equal($('field0').querySelectorAll('input:checked').length,0);
  await $('whyDecision').onclick();
  assert.equal($('decisionDetails').open,true);
  assert.equal($('reading').child.innerHTML,'&lt;quote>');
  assert.equal(document.activeElement,$('reading'));
  const selected=$('answer0opt'+(options.length-1));
  function change(checked){
    selected.checked=checked;
    $('field0').oninput();
    $('content').oninput({target:{closest:()=> $('field0')}});
  }
  $('error').textContent='Separate warning';
  $('error').hidden=false;
  if(!lateFailure){
    await $('reviewAnswers').onclick();
    assert.match($('answerError').textContent,/Check the response/);
    assert.equal($('answerError').hidden,false);
    assert.equal($('field0')['aria-invalid'],'true');
    $('note').value='Retain this note';
    $('content').oninput({target:$('note')});
    change(false);
    assert.equal($('answerError').hidden,false);
  }
  change(true);
  assert.equal($('answerError').hidden,true);
  assert.equal($('field0')['aria-invalid'],undefined);
  assert.equal($('error').textContent,'Separate warning');
  assert.equal($('error').hidden,false);
  assert.equal($('draftState').textContent,'Unsaved edits');
  assert.equal($('later').textContent,'Save for later');
  if(lateFailure==='edit'||lateFailure==='stale'){
    const pending=$('reviewAnswers').onclick();
    if(lateFailure==='edit'){change(false);change(true);}
    else $('stale').hidden=false;
    rejectFirst(Error('Decision · Check the response for '+ticket.prompt+'.'));
    await pending;
    assert.equal($('answerError').hidden,true);
    assert.equal($('confirmation').hidden,true);
    assert.equal(app.dirty(),true);
    assert.equal(calls.filter(([op])=>op==='action').length,0);
    return;
  }
  const first=lateFailure?$('reviewAnswers').onclick():null;
  await $('reviewAnswers').onclick();
  if(lateFailure){
    const previews=calls.filter(([op])=>op==='preview-answers');
    assert.equal(previews.length,2);
    assert.deepEqual(previews[0][1],previews[1][1]);
    rejectFirst(Error('Decision · Check the response for '+ticket.prompt+'.'));
    await first;
    assert.equal($('confirmation').hidden,false);
    assert.equal(document.activeElement,$('reviewTitle'));
  }
  assert.equal($('answerError').hidden,true);
  assert.equal($('error').hidden,false);
  assert.equal(app.dirty(),true);
  assert.equal($('editAnswers').textContent,'Edit answers');
  assert.equal(calls.filter(([op])=>op==='action').length,0);
  await Promise.all([$('confirmAction').onclick(),$('confirmAction').onclick()]);
  const writes=calls.filter(([op])=>op==='action');
  assert.equal(writes.length,1);
  const body=writes[0][1];
  assert.equal(body.raw.choice,options.at(-1).value);
  if(!lateFailure) assert.equal(body.note,'Retain this note');
  assert.equal(body.command,'respond');
  assert.equal(body.answerDigest,'checked');
  assert.equal(body.candidate,view.digest);
  assert.equal($('modal').open,false);
}
scenario(false).then(()=>scenario(true)).then(()=>scenario(false,true)).then(()=>scenario(false,'edit'))
  .then(()=>scenario(false,'stale')).then(()=>console.log('Inbox shell passed'));
