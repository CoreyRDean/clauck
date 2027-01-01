// Exercise real offline bridge requests, durable snapshots, and Studio controls without sockets.
'use strict';
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs'),vm=require('node:vm');
const fixture=JSON.parse(execFileSync('/usr/bin/python3',['-B','-c',String.raw`
import json, tempfile
from pathlib import Path
from unittest.mock import patch
import activity, bridge, examples, graph

with tempfile.TemporaryDirectory() as folder:
    home = Path(folder)
    cycle = examples.cycle('PrivateMarkerTitle', [
        examples.node('source', 'Source', 'input', 0),
        examples.node('review', 'Review', 'human', 1, prompt='PrivateMarkerQuestion')
    ], [('source', 'review')])
    agent = bridge.Session(home, actor='mcp')
    original = bridge.app.Studio.request
    pending = []
    def observe(studio, op, data):
        pending.append(activity.snapshot(home))
        return original(studio, op, data)
    try:
        with patch.object(bridge.app.Studio, 'request', observe):
            pin = agent.call('save', dict(graph=cycle))['digest']
        agent.call('save', dict(graph=cycle))
        rid = agent.call('start', dict(graph=cycle, occurrence='d'*32, grants=[], inputs={'source':'PrivateMarkerInput'}))['id']
        agent.studio.wait_for_work()
        item, = agent.call('inbox', {})['items']
        advice = {key:item[key] for key in ('id', 'node', 'token')}
        receipt = agent.call('handoff-submit',dict(advice, command='approve', note='PrivateMarkerNote'))['receipt']
        for op, args in [('graph-read', dict(pin='e'*64)),
                         ('action', dict(id=rid, command='continue', expected=99999))]:
            try:
                agent.call(op, args)
            except ValueError:
                continue
            raise AssertionError('Expected a failed or denied request.')
    finally:
        agent.close()
    reader = bridge.app.Studio(home)
    try:
        current = activity.snapshot(home)
        for secret in ('PrivateMarker', receipt, advice['token']):
            assert secret not in str(current)
        before = reader.engine.peek(rid)
        bootstrap = reader.bootstrap()
        run = reader.request('read',dict(id=rid, display=True))
        assert reader.engine.peek(rid) == before
        assert before['status'] == 'waiting'
        print(json.dumps(dict(pending=pending[0], current=current, pin=pin, rid=rid,
                              catalog={k:bootstrap[k] for k in ('graphs','savedPins','graphSources')},
                              run=run)))
    finally:
        reader.stop()
`],{cwd:__dirname,encoding:'utf8'}));
class Element {
  constructor(tag){
    this.tag=tag;
    this.children=[];
    this.dataset={};
    this.open=false;
    this.textContent='';
  }
  append(...items){this.children.push(...items);}
  replaceChildren(...items){this.children=items;}
  setAttribute(name,value){this[name]=value;}
  focus(){document.activeElement=this;}
  all(){return [this,...this.children.flatMap(item=>item.all())];}
  find(tag,text){return this.all().find(item=>item.tag===tag&&(!text||item.textContent===text));}
  text(){return this.all().map(item=>item.textContent).join(' ');}
  querySelector(tag){return this.find(tag);}
  contains(item){return this.all().includes(item);}
  get firstElementChild(){return this.children[0];}
}
const elements={},requests=[],alerts=[];
const document={
  body:{dataset:{}},activeElement:null,createElement:tag=>new Element(tag),
  getElementById:id=>elements[id]??=Object.assign(new Element('div'),{value:''}),
  addEventListener(){},removeEventListener(){}
};
let feed=fixture.pending;
const env=vm.createContext({
  window:{},document,alerts,location:{},sessionStorage:{getItem(){}},
  setTimeout(){},clearTimeout(){},
  fetch:async(path,opts)=>{
    requests.push(path);
    let body;
    if(path==='/api/activity') body=feed;
    else if(path==='/api/bootstrap') body=fixture.catalog;
    else if(path==='/api/read'){
      assert.deepEqual(JSON.parse(opts.body),{id:fixture.rid,display:true});
      body=fixture.run;
    }else throw Error('Unexpected request '+path);
    return {ok:true,json:async()=>body};
  },
  CycleEditor:{active:()=>false,reset(){},refresh(){}},
  Inbox:{dirty:()=>false},GraphLibrary:{receive(){}},
  RunInspector:{start(){},focus(){return '';}}
});
const evaluate=code=>vm.runInContext(code,env);
for(const file of ['activity.js','activity-controller.js','studio.js']){
  evaluate(fs.readFileSync(__dirname+'/web/'+file,'utf8').replace(/\ninit\(\);\s*$/,''));
}
evaluate(`
  notify=message=>alerts.push(message);
  updateComposer=queueDraftCheck=fit=render=()=>{};
  loadGraph(empty());
  const stop=ActivityController.start($('activity'));
`);
const tick=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
  await tick();
  const host=elements.activity;
  assert.match(host.text(),/started/i);
  assert.equal(host.find('button','Open graph'),undefined);
  host.find('details').open=true;
  feed=fixture.current;
  host.find('button','Refresh').onclick();
  await tick();
  assert.equal(host.find('details').open,true);
  assert.doesNotMatch(host.text(),/PrivateMarker/);
  for(const term of [/succeeded/i,/failed/i,/denied/i,/handoff/i]) assert.match(host.text(),term);
  assert.equal(host.all().filter(x=>x.tag==='li').length,feed.events.length);
  const saves=host.all().filter(x=>x.textContent==='Open graph');
  assert.equal(saves.length,2);
  assert.notEqual(saves[0]['aria-label'],saves[1]['aria-label']);
  evaluate('graph.name="Editor draft"');
  await saves[0].onclick();
  assert.equal(evaluate('graph.name'),'Editor draft');
  assert.deepEqual(requests,['/api/activity','/api/activity']);
  evaluate('loadGraph(empty())');
  await saves[1].onclick();
  assert.equal(document.body.dataset.savedDigest,fixture.pin);
  assert.equal(evaluate('graph.name'),'PrivateMarkerTitle');
  host.find('details').open=true;
  const row=host.all().find(x=>x.tag==='li'&&/Submit handoff/i.test(x.text()));
  await row.find('button','Open run').onclick();
  assert.equal(evaluate('run.id'),fixture.rid);
  assert.equal(evaluate('run.status'),'waiting');
  assert.deepEqual(requests,['/api/activity','/api/activity','/api/bootstrap','/api/read']);
  evaluate('stop()');
  console.log('Bridge activity reached the timeline and opened the exact saved graph and pending run.');
})().catch(error=>{console.error(error);process.exitCode=1;});
