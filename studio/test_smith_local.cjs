'use strict';
// Synthetic, read-only fixtures. No DOM, storage, provider or network in the VM.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const context=vm.createContext({});
vm.runInContext(fs.readFileSync(__dirname+'/web/smith-local.js','utf8'),context);
const api=context.SmithLocal;
const hidden='SENTINEL_private_42',key='group:2/'+hidden;
function check(v){
  for(const k of ['what','why','next','label','summary']) assert.equal(typeof v[k],'string');
  assert.ok(v.summary&&v.what&&v.why&&v.next&&v.label);
  assert.ok(Array.isArray(v.evidence)&&v.evidence.every(x=>typeof x==='string'));
  assert.doesNotMatch(JSON.stringify(v),/SENTINEL|<img|\/Users\/|\bundefined\b/);
  return v;
}
function cog(kind,config={},wire={}){
  const selected=Object.freeze({id:key,kind,label:'<img>'+hidden,config:Object.freeze(config)});
  const other=Object.freeze({id:'another',kind:'agent',get config(){throw Error('Unrelated task read');}});
  const graph=Object.freeze({nodes:Object.freeze([other,selected]),edges:Object.freeze([
    {from:hidden,to:key,port:hidden,when:'always',...wire},
    {from:key,to:'another',port:hidden,when:'only-true'}])});
  return check(api.cog(graph,selected));
}
const base={prompt:hidden,fields:[hidden],secret:hidden};
assert.match(cog('agent',base).summary,/Run defaults/);
assert.match(cog('agent',{...base,access:{tools:[],instructions:[]}}).summary,/empty selection/);
assert.match(cog('agent',{...base,access:{tools:[],instructions:[{id:hidden}],runTools:true}}).summary,/Run tools/);
const access={tools:['list_sources'],instructions:[{id:'/Users/'+hidden}],mcp:[{server:hidden,registration:hidden}]};
assert.match(cog('agent',{...base,access}).summary,/Explicit selection/);
assert.match(cog('agent',{...base,access,needs:{read_source:'required'}}).summary,/missing/);
assert.match(cog('script',{arg:hidden},{port:'only-true'}).why,/port name/);
assert.match(cog('script',{arg:hidden},{when:'only-false'}).why,/skips/);
assert.doesNotMatch(cog('script').summary,/required condition/);
assert.match(cog('review',{target:hidden,criteria:[hidden,hidden]}).summary,/2 criteria/);
for(const kind of ['dynamic','input','check','api','program','cycle','repeat','human','halt','loop',hidden,'__proto__'])
  assert.match(cog(kind,{...base,url:hidden}).what,/No earlier/);
assert.match(check(api.cog({nodes:[]},{id:key,kind:'agent'})).summary,/unavailable/);
check(api.cog(null,null));

function run(status,trace={},state={},rest={}){
  const selected=Object.freeze({status,attempts:2,retries:1,label:hidden,error:hidden,output:hidden,feedback:[hidden],
    token:hidden,versions:{[hidden]:hidden},...state});
  const data=Object.freeze({id:hidden,status:'failed',inputs:{[hidden]:hidden},provider:hidden,
    states:{[key]:selected,guard:{status:'skipped'},get other(){throw Error('Unrelated state read');}},
    trace:{[key]:Object.freeze({kind:'agent',label:hidden,ports:[{source:hidden,port:hidden,use:'used'}],...trace})},
    get events(){throw Error('Unrequested history read');},...rest});
  return check(api.run(data,key));
}
assert.match(run('failed').why,/does not establish/);
assert.match(run('failed',{kind:'check',missingResult:'skipped'}).summary,/skipped/);
assert.match(run('failed',{kind:'check',missingResult:'empty'}).summary,/empty/);
assert.match(run('failed',{kind:'check'}).summary,/check failed/);
assert.match(run('failed',{kind:'review'},{denied:true,reviews:[
  {pass:true,criterion:hidden},{pass:false,feedback:hidden},{pass:false,evidence:hidden}
]}).what,/2 criteria failed/);
assert.match(run('failed',{kind:'dynamic',planRepair:{connection:hidden}}).summary,/validation/);
assert.match(run('failed',{serviceMessage:hidden}).summary,/service/);
assert.match(run('failed',{kind:'program'},{inputIssue:true}).summary,/inputs/);
assert.match(run('failed',{missingResult:'skipped'},{},{replayBlocked:[key]}).why,/duplicate/);
assert.match(run('uncertain',{kind:'dynamic',planRepair:{}}).why,/duplicate/);
assert.match(run('failed',{},{},{needsBaseline:hidden}).summary,/verification/);
assert.match(run('failed',{},{},{needsRecovery:true}).summary,/recovery/);
assert.match(run('skipped',{guard:'guard'}).summary,/guard/);
assert.match(run('ready',{eligible:'inactive'}).summary,/inactive/);
assert.match(run('ready',{eligible:'blocked'}).summary,/Waiting/);
assert.match(run('ready',{eligible:'ready'},{},{status:'limited',callHold:{node:key}}).summary,/limit/);
assert.match(run('completed',{verified:false}).why,/unconfirmed/);
assert.match(run('completed',{verified:true}).why,/correctness/);
assert.match(run('waiting').summary,/decision/);
assert.match(run('running').why,/unknown/);
assert.match(run(hidden,{kind:hidden},{attempts:hidden,retries:hidden}).summary,/No failure diagnosis/);
check(api.run(null,null));
check(api.run({states:{}},'toString'));
console.log('Smith local explanations, scope and disclosure checks passed.');

// Detached DOM doubles only. No surrounding editor, requests, clocks or persistence.
{
  let focus='elsewhere',active=true,resumed=0,closed=0;
  const doc={createElement:tag=>new Element(tag)};
  class Element {
    constructor(tag){
      Object.assign(this,{tag,ownerDocument:doc,children:[],attrs:{},events:new Set(),textContent:'',hidden:false});
    }
    get firstChild(){return this.children[0];}
    append(...nodes){this.children.push(...nodes);}
    replaceChildren(...nodes){this.children=nodes;}
    setAttribute(name,value){this.attrs[name]=value;}
    focus(){focus=this.id;}
    click(){this.onclick();}
    addEventListener(name,fn){assert.equal(name,'keydown');this.events.add(fn);}
    removeEventListener(name,fn){assert.equal(name,'keydown');this.events.delete(fn);}
    key(key,options={}){
      let prevented=false,stopped=false;
      for(const fn of this.events)fn({key,...options,preventDefault(){prevented=true;},stopPropagation(){stopped=true;}});
      return [prevented,stopped];
    }
    all(){return [this,...this.children.flatMap(child=>child.all())];}
  }
  const root=new Element('div');
  const panel={id:'smithWritingPanel',hidden:false,
    get textContent(){throw Error('Draft read');},get value(){throw Error('Draft read');},
    replaceChildren(){throw Error('Draft replaced');}};
  const options={root,panel,valid:()=>active,returnTo(){assert.equal(panel.hidden,false);resumed++;},
    close(){closed++;}};
  const mount=()=>context.SmithSidecar.mount(options);
  const bar=mount();
  const el=id=>root.all().find(n=>n.id==='smithWriting'+id);
  const toggle=el('Toggle'),bubble=el('Bubble'),status=el('Status'),quiet=el('Quiet');
  const visibleState=()=>JSON.stringify(root.all().map(n=>[n.textContent,n.attrs,n.hidden]));
  for(const button of root.all().filter(n=>n.tag==='button'))assert.equal(button.type,'button');
  assert.equal(toggle.attrs['aria-controls'],panel.id);
  assert.equal(toggle.attrs['aria-expanded'],'true');
  assert.equal(status.attrs.role,'status');
  assert.equal(quiet.attrs['aria-pressed'],'false');
  assert.equal(focus,'elsewhere');
  assert.equal(bubble.hidden,true);
  assert.deepEqual(root.key('Enter'),[false,true]);
  assert.deepEqual(root.key(' ',{repeat:true}),[true,true]);
  assert.deepEqual(root.key('Enter',{isComposing:true}),[true,true]);
  assert.deepEqual(root.key('Tab'),[false,false]);
  assert.deepEqual(root.key('Escape',{isComposing:true}),[false,false]);
  assert.deepEqual(root.key('Escape'),[true,true]);
  assert.equal(panel.hidden,true);
  assert.equal(focus,toggle.id);
  assert.equal(toggle.textContent,'Resume draft');
  assert.equal(toggle.attrs['aria-expanded'],'false');
  focus='other field';
  const before=visibleState();
  for(const [id,kind] of [['','error'],[hidden,'update'],[{},'ready'],[1,'error']])bar.notify(id,kind);
  assert.equal(visibleState(),before);
  bar.notify(key,'waiting');
  assert.equal(bubble.hidden,true);
  assert.equal(toggle.attrs['data-unread'],'false');
  assert.match(status.textContent,/Close discards.*may still count/);
  bar.notify(key,'ready');
  assert.equal(bubble.hidden,false);
  assert.equal(toggle.attrs['data-unread'],'true');
  assert.match(el('Notice').textContent,/reply/);
  assert.doesNotMatch(visibleState(),/SENTINEL/);
  assert.equal(focus,'other field');
  el('Dismiss').click();
  const dismissed=visibleState();
  for(const kind of ['waiting','ready','error'])bar.notify(key,kind);
  assert.equal(visibleState(),dismissed);
  assert.equal(toggle.attrs['data-unread'],'true');
  assert.equal(bubble.hidden,true);
  assert.equal(focus,toggle.id);
  quiet.click();
  assert.equal(status.attrs['aria-live'],'off');
  bar.notify('second','waiting');
  bar.notify('second','error');
  assert.equal(bubble.hidden,true);
  assert.match(status.textContent,/Unread request error/);
  quiet.click();
  assert.equal(bubble.hidden,true);
  toggle.click();
  assert.equal(resumed,1);
  assert.equal(toggle.attrs['data-unread'],'false');
  assert.equal(panel.hidden,false);
  bar.notify('active','ready');
  assert.equal(bubble.hidden,true);
  toggle.click();
  bar.notify('prior','waiting');
  bar.notify('current','waiting');
  bar.notify('prior','ready');
  assert.equal(bubble.hidden,true);
  bar.notify('current','error');
  assert.equal(bubble.hidden,false);
  assert.match(el('Notice').textContent,/error/);
  el('Notice').click();
  assert.equal(resumed,2);
  assert.equal(panel.hidden,false);
  toggle.click();
  bar.notify('fresh','ready');
  assert.deepEqual(root.key('Escape'),[true,true]);
  assert.equal(bubble.hidden,true);
  assert.equal(panel.hidden,true);
  assert.deepEqual(root.key('Escape'),[false,false]);
  active=false;
  const stale=visibleState();
  bar.notify('invalid','error');
  el('Close').click();toggle.click();
  assert.equal(visibleState(),stale);
  assert.equal(resumed,2);assert.equal(closed,0);
  active=true;
  bar.notify('open','waiting');
  el('Close').click();
  assert.equal(closed,1);
  bar.destroy();bar.destroy();
  assert.equal(root.events.size,0);
  assert.equal(root.children.length,0);
  assert.equal(panel.hidden,false);
  const next=mount();
  toggle.click();bar.notify('late','error');
  assert.equal(el('Bubble').hidden,true);
  assert.equal(el('Quiet').attrs['aria-pressed'],'false');
  el('Toggle').click();
  next.notify(key,'ready');
  assert.equal(el('Bubble').hidden,false);
  next.destroy();
  assert.equal(root.events.size,0);
}
console.log('Smith writing sidecar isolation, event, focus and dismissal checks passed.');
