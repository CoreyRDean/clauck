'use strict';
const assert=require('node:assert/strict');
const {test}=require('node:test');
const vm=require('node:vm');
const source=require('node:fs').readFileSync(process.argv[2]||__dirname+'/web/provider-hold.js','utf8');

class Element {
  constructor(tag){
    this.tag=tag;
    this.children=[];
    this.isConnected=true;
    this.open=false;
  }
  append(child){this.children.push(child);}
  replaceChildren(...children){this.children=children;}
  setAttribute(name,value){this[name]=name==='open'||value;}
  addEventListener(type,listener){this['on'+type]=listener;}
  tree(){return [this,...this.children.flatMap(child=>child.tree())];}
  contains(child){return this.tree().includes(child);}
}

for(const [canCompare,canAcknowledge] of [[false,false],[true,false],[true,true]]){
  test(`Unknown turn guidance stays passive (compare ${canCompare}, acknowledge ${canAcknowledge})`,async()=>{
    const calls=[],panel=new Element('div');
    const state=Object.freeze({status:'pending',ticket:'synthetic',at:1735732800,
      ...(canCompare?{savedAt:1735732700}:{}),canCompare,canAcknowledge});
    const ctx={window:{},document:{createElement:tag=>new Element(tag)},
      api:async op=>{calls.push(op);return state;}};
    vm.runInNewContext(source,ctx);
    await ctx.window.ProviderHold.mount(panel);
    assert.deepEqual(calls,['provider-hold']);
    assert.equal(panel.hidden,false);
    const help=panel.tree().find(el=>el.tag==='details');
    assert.ok(help,'Missing recovery guidance');
    assert.equal(help.open,false);
    const summary=help.children[0];
    assert.equal(summary.tag,'summary');
    assert.match(summary.textContent,/^What if I can[’']t verify it\?$/);
    function checkPassive(){
      const nodes=help.tree();
      assert.ok(!nodes.some(el=>['button','input','select','textarea','a','form'].includes(el.tag)||
        ['button','link','checkbox'].includes(el.role)));
      const text=nodes.map(el=>el.textContent).join(' ');
      for(const term of [/\bRuns\b/,/\bTry safely\b/,/\bhold\b/i]) assert.match(text,term);
      assert.doesNotMatch(text,/\bgrants?\b|synthetic/i);
      assert.deepEqual(calls,['provider-hold']);
    }
    checkPassive();
    await summary.onclick?.({target:summary});
    help.open=true;
    await help.ontoggle?.({target:help,newState:'open'});
    assert.ok(panel.contains(help));
    checkPassive();
    help.open=false;
    await help.ontoggle?.({target:help,newState:'closed'});
    checkPassive();
  });
}
