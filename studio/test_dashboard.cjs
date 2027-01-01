'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const env=vm.createContext({window:{}});
vm.runInContext(fs.readFileSync(__dirname+'/web/dashboard.js','utf8'),env);
const {render,restore}=env.window.StudioDashboardView;

// Small detached DOM. No network, profile, page globals or storage.
const doc={createElement:tag=>new Node(tag),activeElement:null};
class Node {
  constructor(tag){
    this.tagName=tag.toUpperCase();
    this.ownerDocument=doc;
    this.children=[];
    this.attrs={};
    this.dataset={};
    this.parentElement=null;
    this.top=20;
    this.scrollTop=0;
    this.textContent='';
  }
  set innerHTML(_){throw Error('No HTML insertion');}
  get isConnected(){return this===frame||!!this.parentElement?.isConnected;}
  append(...nodes){for(const n of nodes){n.parentElement=this;this.children.push(n);}}
  replaceChildren(...nodes){
    for(const n of this.children)n.parentElement=null;
    this.children=[];
    this.append(...nodes);
  }
  setAttribute(name,text){this.attrs[name]=text;}
  all(){return [this,...this.children.flatMap(el=>el.all())];}
  querySelectorAll(selector){
    assert.equal(selector,'[data-dashboard-action]');
    return this.all().filter(el=>el.dataset.dashboardAction);
  }
  querySelector(tag){return this.all().find(el=>el.tagName===tag.toUpperCase());}
  closest(selector){assert.equal(selector,'#content');return frame;}
  getBoundingClientRect(){return this===frame?{top:0,bottom:220}:{top:this.top,bottom:this.top+32};}
  focus(options){assert.ok(options.preventScroll&&!this.disabled&&this.isConnected);doc.activeElement=this;}
}
const frame=new Node('div'),host=new Node('div');
frame.append(host);
const calls=[],request=(...args)=>calls.push(args);
const control=(action,key='')=>host.all().find(el=>el.dataset.dashboardAction===action&&
  (action==='open'||el.dataset.dashboardKey===key));
const a='a'.repeat(64),b='b'.repeat(64),c='a'.repeat(63)+'c';
const unsafe='A "title" <img onerror=BAD> 🌱',opaque='["ticket:DO_NOT_EXPOSE"]';
const first={pin:a,name:unsafe,version:'1.2.0'};
const last={pin:b,name:unsafe,version:'1.2.0',unavailable:'This saved version is missing.'};
const suggestion={key:opaque,title:'Friday notice',detail:'Waiting for your decision',actionLabel:'View step'};
const model={pins:[first,last],canPin:true,suggestions:[suggestion]};
const draw=(changes={})=>render(host,{...model,...changes},request);
const markup=()=>JSON.stringify(host.all().map(n=>[n.tagName,n.textContent,n.id,n.attrs,n.dataset,n.title]));
draw({warning:unsafe});
assert.equal(doc.activeElement,null);
assert.equal(calls.length,0);
assert.ok(host.all().some(n=>n.textContent===unsafe));
assert.doesNotMatch(markup(),/DO_NOT_EXPOSE/);
assert.ok(!host.all().some(n=>n.tagName==='IMG'));
for(const el of host.all().filter(n=>n.tagName==='BUTTON')){
  assert.equal(el.type,'button');
  assert.ok(el.attrs['aria-label']||el.textContent);
}
const old=control('review',a);
assert.match(old.attrs['aria-label'],/Review run.*1\.2\.0.*aaaa/);
for(const btn of [control('review',b),control('up',a),control('down',b)]){
  assert.ok(btn.disabled);
  btn.onclick();
}
assert.equal(calls.length,0);
for(const [action,pin] of [['add',''],['review',a],['remove',b],['up',b],['down',a],['hide',''],['open',opaque]]){
  control(action,pin).onclick();
  assert.deepEqual(calls.pop(),[action,pin]);
}
for(const [key,repeat,isComposing,expected] of [['Enter',false,false,false],['Enter',true,false,true],
  [' ',false,true,true],['Tab',false,false,false],['Escape',false,false,false]]){
  let prevented=false;
  old.onkeydown({key,repeat,isComposing,preventDefault(){prevented=true;}});
  assert.equal(prevented,expected);
}
control('down',a).onclick({isTrusted:true});
assert.equal(doc.activeElement,control('down',a));
assert.match(doc.activeElement.attrs['aria-label'],/Position 1 of 2/);
assert.deepEqual(calls.pop(),['down',a]);
assert.ok(restore(host,'down',a));
control('identity',a).parentElement.open=true;
frame.scrollTop=128;
draw({busy:true});
assert.equal(doc.activeElement,control('down',a));
assert.equal(doc.activeElement.attrs['aria-disabled'],'true');
assert.equal(frame.scrollTop,128);
for(const n of host.all())if(n.onclick)n.onclick();
old.onclick();
assert.equal(calls.length,0);
draw({pins:[last,first]});
assert.match(doc.activeElement.attrs['aria-label'],/Position 2 of 2/);
assert.equal(doc.activeElement,control('down',a));
assert.equal(control('identity',a).parentElement.open,true);
doc.activeElement.onclick();
assert.equal(calls.length,0);
assert.ok(restore(host,'remove',b));
draw({pins:[first]});
assert.equal(doc.activeElement,control('identity',a));
assert.ok(restore(host,'remove',a));
draw({pins:[]});
assert.equal(doc.activeElement,control('add'));
assert.ok(restore(host,'open',opaque));
assert.equal(restore(host,'open','stale'),false);
draw();
assert.equal(doc.activeElement,control('open'));
assert.ok(restore(host,'hide'));
draw({showSuggestions:false});
assert.equal(doc.activeElement,control('show'));
assert.doesNotMatch(markup(),/DO_NOT_EXPOSE|Friday notice/);
control('show').onclick();
assert.deepEqual(calls.pop(),['show','']);
draw();
assert.equal(doc.activeElement,control('hide'));
draw({suggestions:[],pins:[],canPin:false,empty:'No saved versions'});
assert.equal(doc.activeElement,host.querySelector('h3'));
assert.ok(control('add').disabled);
assert.match(markup(),/No saved versions/);
assert.ok(!control('hide'));
doc.activeElement=frame;
draw({pins:[first,{...first,pin:c}]});
assert.equal(doc.activeElement,frame);
assert.ok(control('review',c).attrs['aria-label'].includes(c));
control('review',c).top=300;
const start=frame.scrollTop;
assert.ok(restore(host,'review',c));
assert.equal(frame.scrollTop,start+118);
frame.replaceChildren();
control('review',a).onclick();
assert.equal(restore(host,'review',a),false);
assert.deepEqual(calls,[]);
console.log('Dashboard controls, privacy, disabled states, focus and scroll checks passed.');
