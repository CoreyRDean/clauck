// All commands, schemas, registration pins and pending calls are in-memory fixtures.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const nodes=new Map(),observers=[],calls=[];
class Element{
  constructor(id){this.id=id;this.value='';this.children=[];this.isConnected=true;}
  set id(v){this.key=v;if(v) nodes.set(v,this);}
  get id(){return this.key;}
  append(e){this.children.push(e);e.parentNode=this;}
  prepend(e){this.append(e);}
  remove(){this.isConnected=false;if(nodes.get(this.id)===this) nodes.delete(this.id);this.clear();}
  clear(){this.children.splice(0).forEach(e=>e.remove());}
  set innerHTML(html){
    this.html=html;this.clear();
    for(const tag of html.matchAll(/<\w+\b[^>]*?\bid="([^"]+)"[^>]*>/g)){
      const el=new Element(tag[1]);el.checked=false;this.append(el);
    }
  }
  set textContent(v){this.clear();this.html=v;}
  get textContent(){return this.html;}
  setAttribute(){}
  focus(){}
  showModal(){this.open=true;}
  close(){this.open=false;this.onclose?.();}
}
const $=id=>nodes.get(id),windowModal=new Element('modal');
const n={id:'writer',kind:'agent',label:'Writer',config:{prompt:'Write'}};
const tools=['zeta','alpha'].map((name,i)=>({name,digest:String(i+1).repeat(64),description:'</pre><img>',inputSchema:{type:'object'}}));
const base={ticket:'local',node:'writer',server:'notes',registration:'b'.repeat(64)};
const pins=tools.map(({name,digest})=>({name,digest})).reverse();
const selected={server:base.server,registration:base.registration,tools:pins};
let sets=[],readOverride,denyKeep=false;
let pending=[],connected=false,drift=false;
const env=vm.createContext({
  $,document:{createElement:()=>new Element(),body:new Element('body')},
  MutationObserver:class{constructor(fn){observers.push(fn);}observe(){}disconnect(){}},
  clearTimeout(){},setTimeout(){},notify(message){throw Error(message);},
  current:()=>n,locked:false,revision:1,acting:false,qualified:id=>id,confirm:()=>true,edit:fn=>fn(),
  esc:s=>String(s??'').replaceAll('<','&lt;'),click:(id,fn)=>$(id).onclick=fn,
  button:(id,title)=>'<button id="'+id+'">'+title+'</button>',
  modal:(_,html)=>{windowModal.open=true;windowModal.innerHTML=html;},
  closeModal:()=>{windowModal.close();windowModal.clear();observers.forEach(f=>f());},
  refreshRun:async()=>{},
  api:async(op,args)=>{
    calls.push([op,structuredClone(args)]);
    if(op==='agent-catalog') return {instructions:[],warnings:[],servers:[{name:'notes',tools:['registeredOnly']}]};
    if(op==='mcp-sets'){
      if(args.action==='list') return {items:structuredClone(sets)};
      if(args.action==='keep'){
        if(denyKeep)throw Error('Review tools again');
        sets.push({selection:structuredClone(args.selection),label:args.label,key:'f'.repeat(64)});
        return sets.at(-1);
      }
      if(args.action==='read')return readOverride||sets.find(s=>s.key===args.key);
      if(args.action==='forget'){sets=sets.filter(s=>s.key!==args.key);return {forgot:args.key};}
      throw Error('unexpected profile operation');
    }
    if(op==='mcp-preview') return connected?{...base,connected:true}:
      {...base,files:{'/fixture':'123'},command:'/fixture',args:['--mock'],warning:'Synthetic'};
    if(op==='mcp-launch') return {...base,tools:drift?[{...tools[0],digest:'e'.repeat(64)},tools[1]]:tools};
    if(op==='mcp-select') return {node:base.node,selection:{...selected,tools:pins.filter(t=>args.tools.includes(t.name))}};
    if(op==='agent-review') return {ticket:'review',digest:'g',agents:[{node:'writer',instructions:[],tools:[],mcp:[selected]}]};
    if(op==='mcp-pending') return {items:pending,active:['run']};
    if(op==='agent-reconnect') return {id:args.id,connected:true};
    if(op==='mcp-answer'){pending=[];return {ok:true};}
    if(op==='mcp-close') return {ok:true};
    throw Error(op);
  }
});
vm.runInContext(fs.readFileSync(__dirname+'/web/agent-resources.js','utf8'),env);
const ui=env.AgentResources,press=id=>$(id).onclick(),tick=()=>new Promise(resolve=>setImmediate(resolve));
const requests=op=>calls.filter(c=>c[0]===op).map(c=>c[1]);
async function main(){
  await ui.configure(n);
  assert.equal(requests('mcp-preview').length,0);
  await press('mcpCheck0');
  assert.ok($('mcpSetup').html.includes('/fixture'));
  assert.equal(requests('mcp-launch').length,0);
  await press('mcpLaunch');
  assert.deepEqual(requests('mcp-launch'),[{ticket:'local',confirmed:true}]);
  assert.equal($('mcpUse').disabled,true);
  assert.ok(!$('mcpSetup').html.includes('<img>'));
  assert.ok(!$('mcpSetup').html.includes('registeredOnly'));
  $('mcpTool0').checked=true;$('mcpTool0').onchange();
  await press('mcpUse');
  assert.deepEqual(requests('mcp-select')[0].tools,['zeta']);
  assert.equal($('agentRunTools').disabled,true);
  assert.match($('agentRunHint').textContent,/either MCP tools or run tools/);
  await press('mcpRemove0');
  assert.deepEqual(requests('mcp-close'),[{ticket:'local'}]);
  await press('mcpCheck0');await press('mcpLaunch');await press('mcpAll');await press('mcpUse');
  assert.deepEqual(requests('mcp-select')[1].tools,['alpha','zeta']);
  await press('agentApply');
  assert.deepEqual(structuredClone(n.config.access),{instructions:[],tools:[],mcp:[selected]});
  assert.equal(requests('mcp-close').length,1);
  await ui.configure(n);await press('mcpCheck0');await press('mcpLaunch');
  env.closeModal();
  assert.equal(requests('mcp-close').length,2);
  env.modal('Start',ui.sheet());
  const sheet=ui.bindSheet({nodes:[n]},'g',()=>{});
  await press('agentReview');await tick();
  assert.deepEqual(requests('mcp-preview').at(-1).selection,selected);
  assert.ok($('agentConsent').disabled);
  $('agentConsent').checked=true;
  assert.throws(()=>sheet.consent());
  drift=true;
  await press('mcpLaunch');
  assert.ok($('agentConsent').disabled);
  assert.equal(requests('mcp-select').length,2);
  drift=false;connected=true;
  await press('agentReview');await tick();
  assert.equal($('agentConsent').disabled,false);
  assert.throws(()=>sheet.consent());
  $('agentConsent').checked=true;
  assert.equal(sheet.consent().ticket,'review');
  assert.equal(requests('mcp-pending').length,0);
  env.closeModal();
  env.run={id:'run',graph:{nodes:[n]},digest:'g',status:'paused',accessConnected:false};
  connected=false;
  await ui.reconnect(env.run);await tick();
  assert.ok($('agentConfirm').disabled);
  await press('mcpLaunch');
  assert.equal($('mcpAll'),undefined);
  await press('mcpUse');
  assert.equal(requests('agent-reconnect').length,0);
  await press('agentConfirm');
  assert.deepEqual(requests('agent-reconnect'),[{id:'run',accessConsent:{ticket:'review',confirmed:true}}]);
  env.run.accessConnected=true;
  const ask={ticket:'q',id:'run',node:'writer',server:'notes',tool:'alpha',arguments:{text:'<request>'},stage:'call',previousUnknown:1};
  async function check(item){
    pending=[item];ui.observe(env.run);await tick();
    await press('mcpOpen');
    return $('mcpDecision').html;
  }
  const text=await check(ask);
  assert.match(text,/unknown outcome/);assert.match(text,/&lt;request/);
  await press('mcpLater');
  assert.equal(requests('mcp-answer').length,0);
  await press('mcpOpen');await press('mcpDeny');await tick();
  await check({...ask,ticket:'q2'});await press('mcpAllow');await tick();
  const result={...ask,stage:'result',ticket:'q3',result:{content:[{type:'text',text:'<private>'}]}};
  const reply=await check(result);
  assert.match(reply,/&lt;private/);assert.match(reply,/cannot undo/);
  await press('mcpDeny');await tick();
  await check({...result,ticket:'q4'});await press('mcpAllow');await tick();
  assert.deepEqual(requests('mcp-answer'),[{ticket:'q',allow:false},{ticket:'q2',allow:true},
    {ticket:'q3',allow:false},{ticket:'q4',allow:true}]);
  // A request that expires while displayed cannot authorize a later ticket.
  await check({...ask,ticket:'obsolete'});
  const stale=$('mcpAllow');
  pending=[{...ask,ticket:'different'}];
  ui.observe(env.run);await tick();
  await stale.onclick();
  assert.equal(requests('mcp-answer').length,4);
  assert.ok(!$('mcpDecision'));
  pending=[];
  await ui.disconnect(env.run);
  assert.deepEqual(requests('mcp-close').at(-1),{id:'run'});
  const prior=requests('mcp-close').length;
  await ui.configure(n);await press('mcpRemove0');await press('agentApply');
  assert.equal(requests('mcp-close').length,prior+1);
  assert.ok(!n.config.access.mcp);
  connected=false;
  await ui.configure(n);
  const toggle=async()=>{$('mcpSets').open=true;await $('mcpSets').ontoggle();};
  await toggle();
  assert.match($('mcpBookmarks').html,/Choose a registered server/);
  await press('mcpCheck0');await press('mcpLaunch');
  $('mcpTool1').checked=true;$('mcpTool1').onchange();
  await press('mcpUse');await press('mcpKeep0');
  await press('mcpKeepCancel');
  assert.equal(sets.length,0);
  await press('mcpKeep0');
  $('mcpSetName').value='Club notes';
  denyKeep=true;await press('mcpKeepSave');
  assert.match($('mcpSetError').textContent,/Review tools again/);
  assert.equal(sets.length,0);
  denyKeep=false;
  await press('mcpKeepSave');
  assert.equal(sets[0].label,'Club notes');
  assert.deepEqual(sets[0].selection.tools,[pins[0]]);
  assert.match($('mcpBookmarks').html,/Club notes/);
  await press('mcpRemove0');
  const before=requests('mcp-preview').length;
  readOverride={...sets[0],label:'Wrong'};
  await press('mcpUseSet0');
  assert.equal(requests('mcp-preview').length,before);
  readOverride=undefined;
  await press('mcpUseSet0');
  assert.deepEqual(requests('mcp-preview').at(-1).selection,sets[0].selection);
  await press('mcpLaunch');
  assert.ok(!$('mcpAll')&&!$('mcpSetup').html.includes('zeta'));
  await press('mcpUse');
  assert.deepEqual(requests('mcp-select').at(-1).tools,['alpha']);
  env.confirm=()=>false;await press('mcpForget0');
  assert.equal(sets.length,1);
  env.confirm=()=>true;await press('mcpForget0');
  assert.equal(sets.length,0);
  await press('agentApply');
  assert.deepEqual(structuredClone(n.config.access.mcp),[{...selected,tools:[pins[0]]}]);
  assert.doesNotMatch(JSON.stringify(n.config),/Club notes|ticket/);
  assert.equal(calls.filter(([op])=>op==='mcp-sets').some(([,row])=>row.action==='grant'),false);
  console.log('Saved tool sets, cancellation, stale reads, exact reuse and forgetting passed.');
  console.log('Synthetic MCP setup, selection, drift, reconnect, independent decisions and disconnect passed.');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
