// Exercise the real catalog handlers in a minimal DOM with a scripted transport.
'use strict';
const assert = require('node:assert/strict');
const elements = new Map();
class Element {
  constructor(id){this.children=[];this.id=id;this.isConnected=true;this.value='';this.checked=false;elements.set(id,this);}
  focus(){document.activeElement=this;}
  blur(){}
  replaceChildren(){this.children=[];}
  append(child){this.children.push(child);}
  click(){return this.onclick();}
  setAttribute(key,value){this[key]=value;}
  removeAttribute(key){delete this[key];}
  set innerHTML(value){
    this.html=value;
    if(this.id==='catPage'){
      for(const [id,el] of elements){
        if(id.startsWith('cat')&&!['catPage','catNotice'].includes(id)){
          el.isConnected=false;
          elements.delete(id);
        }
      }
    }
    for(const match of value.matchAll(/id="([^"]+)"/g)) new Element(match[1]);
  }
}
const node=id=>elements.get(id);
const identity={repo:'demo/packages',repo_id:3,login:'demo',user_id:9};
const review='c'.repeat(64);
const key={namespace:'sample',login:'demo',review};
const calls=[];
let graphVisits=0;
const remembered=[];
const replies=[];
Object.assign(global,{
  exactText:' autocorrect="off" autocapitalize="off" spellcheck="false" autocomplete="off"',
  window:{},document:{createElement:()=>new Element("row")},icon:()=>"",$:node,esc:s=>String(s??'').replaceAll('<','&lt;'),
  showData:s=>esc(JSON.stringify(s)),copy:structuredClone,same:(a,b)=>JSON.stringify(a)===JSON.stringify(b),
  button:(id,label)=>'<button id="'+id+'">'+label+'</button>',
  field:id=>'<input id="'+id+'">',click:(id,fn)=>node(id).onclick=fn,
  modal:(_,body)=>{node('modal').open=true;node('modal').innerHTML=body;},
  Inbox:{dirty:()=>false},CycleEditor:{active:()=>false,remember:(child,pin)=>remembered.push(pin)},GraphLibrary:{show(){graphVisits++;}},builderUpdate:null,
  pinned:n=>['cycle','repeat'].includes(n.kind),parents:[],messages:[],edition:null,
  graph:{version:'1.0.0',name:'demo',nodes:[]},revision:1,epoch:1,
  dirty:()=>true,locked:false,saving:false,snapshot:false,repair:false,proposal:false,preparingBuilder:false,
  api:async(op,data)=>{
    calls.push([op,structuredClone(data)]);
    const response=replies.shift();
    if(response instanceof Error) throw response;
    return response;
  }
});
for(const id of ['heading','modal','send']) new Element(id);
require('./web/catalog.js');
const press=id=>node('cat'+id).onclick();
const page=()=>node('catPage').html;
const preview={
  namespace:'sample',source:identity,visibility:'private',review,confirm:'Submit to demo/packages',
  scope:'Review scope',rights:'Check rights',rollback:'Rollback advice',audience:'Readers',
  entry:{name:'sample',version:'1.0.0',license:'Example',sha256:'d'.repeat(64),revoked:false},
  text:JSON.stringify(graph),expires:Math.floor(Date.now()/1000)+1800,base:'main',head:'a'.repeat(40),
  branch:'clauck/sample/1.0.0',changes:['packages/sample/1.0.0.json','registry.json'],
  pull:{base:'main',head:'clauck/sample/1.0.0',draft:true},effects:[]
};
const submitted={...preview,state:'submitted',phase:'draft PR',verified:'draft PR',number:12,
  url:'https://github.com/demo/packages/pull/12',authorized_redistribution:true};
async function open(){
  replies.push({sources:[{source:'sample',identity,title:'Sample'}]});
  await window.Catalog.open();
}
async function start(changes={}){
  await open();
  await press('Publish');
  node('catPackage').value='sample';
  node('catLicense').value='Example';
  replies.push({...preview,...changes});
  await press('Preview');
}
function authorize(){
  assert.ok(page().includes('<input id="catPhrase"'+global.exactText+'>'));
  node('catPhrase').value=preview.confirm.toUpperCase();
  node('catPhrase').oninput();
  assert.ok(node('catSubmit').disabled);
  node('catRights').checked=true;
  node('catRights').onchange();
  assert.ok(node('catSubmit').disabled);
  node('catPhrase').value=preview.confirm;
  node('catPhrase').oninput();
  assert.equal(node('catSubmit').disabled,false);
}
async function library(){
  const item={source:'public',name:'copy',title:'Copy',summary:'Check text',version:'1.0.0',sha256:'a'.repeat(64),effects:[]};
  const bundled={source:'public',items:[
    {...item,installedPin:item.sha256,newerVersion:'2.0.0'},
    {...item,name:'other',title:'<other>',revoked:true,updateWarning:'<warning>'},
    {...item,installedPin:item.sha256,newerVersion:'<invalid>'}
  ]};
  const fallback={bundled,suggestions:{source:'public',items:[item]},
    inspection:{...item,graph:{name:item.title,version:item.version,nodes:[]},pin:item.sha256,
      destination:'Local workspace',preview:'f'.repeat(64),license:'Example terms',dependencies:[],inputs:{},outputs:{}}};
  const {bundled:list,suggestions,inspection}=process.argv.includes('--stdin')?
    JSON.parse(require('node:fs').readFileSync(0,'utf8')):fallback;
  const source={source:'sample',identity,title:'Sample'};
  const query=value=>{node('catQuery').value=value;node('catQuery').oninput();};
  const notice=()=>node('catNotice').textContent;
  const rows=()=>node('catList').children;
  replies.push(Error('Private detail'),{sources:[{source:'public',title:'Starters'},source]},list);
  await window.Catalog.open();
  assert.match(notice(),/Reload sources/);
  assert.doesNotMatch(notice(),/Private detail/);
  await press('Reload');
  assert.equal(rows().length,list.items.length);
  assert.deepEqual(calls.at(-1),['catalog-search',{source:'public',query:'',includeUpdates:true}]);
  if(list===bundled){
    assert.match(rows()[0].html,/Newer version available/);
    assert.match(node('catDetail').html,/v2\.0\.0/);
    assert.match(node('catDetail').html,/Compatibility has not been checked/);
    assert.doesNotMatch(rows()[2].html,/Newer version available|invalid/);
  }
  assert.match(page(),/Public starters · Offline/);
  assert.match(page(),/MCP tools/);
  await press('Local');
  assert.equal(graphVisits,1);
  assert.equal(node('catPage').inert,false);
  rows()[0].onkeydown({key:'ArrowDown',preventDefault(){}});
  assert.equal(rows()[1].tabIndex,0);
  assert.doesNotMatch(node('catDetail').html,/<other>/);
  if(list===bundled){
    assert.match(node('catDetail').html,/Update status unavailable/);
    assert.doesNotMatch(node('catDetail').html,/warning/);
  }
  query('not-a-real-match');
  assert.equal(rows().length,0);
  assert.equal(node('catRefresh').hidden,false);
  await press('Refresh');
  assert.equal(calls.length,3);
  query('copy');
  replies.push(suggestions);
  await press('Suggest');
  assert.deepEqual(calls.at(-1),['catalog-suggest',{source:'public',query:'copy'}]);
  assert.match(node('catDetail').html,/Review suggestion/);
  assert.equal(node('catInstall'),undefined);
  replies.push({...inspection,destination:'Elsewhere'},inspection);
  await press('Review');
  assert.match(notice(),/source changed/);
  assert.equal(node('catInstall'),undefined);
  await press('Review');
  assert.match(page(),/Library on this Mac/);
  assert.equal(node('catInstall').disabled,true);
  await press('Install');
  assert.equal(calls.at(-1)[0],'catalog-review');
  const agree=()=>{node('catAccept').checked=true;node('catAccept').onchange();};
  agree();
  const lost=Error('Private detail. Retry.');
  replies.push(lost);
  const pending=press('Install');
  await press('Install');
  await pending;
  assert.equal(node('catAccept').checked,false);
  assert.match(notice(),/Library/);
  assert.doesNotMatch(notice(),/Private detail|Retry/);
  const {pin,graph:child}=inspection;
  const old='1'.repeat(64);
  graph.nodes=[{kind:'cycle',id:'old',config:{pin:old}}];
  graph.packages={[old]:{...child,version:'0.1.0'}};
  agree();
  const {graph:ignored,...receipt}=inspection;
  replies.push({pin,graph:child,receipt:{...receipt,license:'Other terms'}});
  await press('Install');
  assert.match(notice(),/receipt differs/);
  assert.deepEqual(remembered,[]);
  agree();
  replies.push({pin,graph:child,receipt});
  await press('Install');
  assert.equal(calls.filter(([op])=>op==='catalog-install').length,3);
  assert.equal(calls.at(-1)[1].acceptLicense,inspection.license);
  assert.equal(calls.at(-1)[1].preview,inspection.preview);
  assert.equal(calls.at(-1)[1].online,undefined);
  assert.match(page(),/same name with a different pin/);
  assert.match(page(),/Source · Public starters/);
  assert.deepEqual(remembered,[pin]);
  revision++;
  assert.throws(()=>press('Insert'),/current graph/);
  assert.equal(graph.nodes[0].config.pin,old);
  graph.nodes=[];
  delete graph.packages;
  await press('Back');
  await press('Connect');
  const example=page().match(/<pre[^>]*><code>([^<]+)<\/code><\/pre>/)[1];
  assert.deepEqual(JSON.parse(example),{format:'registry-v1',packages:[]});
  const form={Namespace:'lab_1',Repo:identity.repo,Login:identity.login,RepoId:'3',UserId:'9'};
  for(const [id,value] of Object.entries(form)) node('cat'+id).value=value;
  const beforeCheck=calls.length;
  for(const [id,value,hint] of [
    ['Namespace','public',/reserved/i],['Namespace','-demo',/start/i],
    ['Namespace','A',/lowercase/i],['Namespace','a'.repeat(64),/63/],
    ['Repo','https://example.invalid/a',/owner/i],['Repo','demo/.hidden',/owner/i],
    ['Repo','a'.repeat(40)+'/demo',/owner/i],['Repo','a/'+'b'.repeat(101),/owner/i],
    ['RepoId','0',/repository ID/i],['RepoId','9007199254740992',/repository ID/i],
    ['Login','@demo',/login/i],['Login','a'.repeat(40),/39/],
    ['UserId','1.5',/user ID/i],['UserId','01',/user ID/i]
  ]){
    const input=node('cat'+id);
    input.value=value;
    await press('Check');
    assert.equal(calls.length,beforeCheck,id);
    assert.equal(document.activeElement,input);
    assert.equal(input['aria-invalid'],'true');
    assert.match(notice(),hint);
    input.value=form[id];
    input.oninput();
    assert.equal(input['aria-invalid'],'false');
    assert.equal(notice(),'');
  }
  replies.push(Error('Personal identity mismatch'));
  await press('Check');
  assert.match(notice(),/account/);
  for(const [id,value] of Object.entries(form)) assert.equal(node('cat'+id).value,value);
  const owner='A'.repeat(39),repo=owner+'/_'+'x'.repeat(99),name='1'+'-'.repeat(62);
  node('catNamespace').value=' '+name+' ';
  node('catRepo').value=repo;
  node('catLogin').value=owner;
  node('catUserId').value=String(Number.MAX_SAFE_INTEGER);
  const checked={source:name,identity:{...identity,repo:repo.toLowerCase(),login:owner.toLowerCase(),
    user_id:Number.MAX_SAFE_INTEGER},preview:'c'.repeat(64),count:0,head:'a'.repeat(40)};
  replies.push({...checked,identity:{...checked.identity,repo_id:55}},checked);
  await press('Check');
  assert.match(notice(),/account and repository/);
  assert.equal(node('catConfirmSource'),undefined);
  await press('Check');
  assert.match(page(),/no Cycles yet/);
  assert.deepEqual(calls.at(-1),['catalog-connect',{source:name,...checked.identity,repo,login:owner,online:true}]);
  const confirm=node('catConfirmSource');
  replies.push({...checked,connected:true,preview:'f'.repeat(64)});
  await confirm.click();
  assert.match(notice(),/Reopen the library/);
  assert.equal(calls.at(-1)[1].preview,checked.preview);
  const attempted=calls.length;
  await confirm.click();
  assert.equal(calls.length,attempted);
  await press('Back');
  node('catScope').onchange({target:{value:'1'}});
  assert.match(page(),/Private · Sample/);
  assert.match(page(),/demo\/packages/);
  assert.equal(calls.at(-1)[0],'catalog-connect');
  query('STRASSE');
  replies.push({source:'sample',items:[{...item,source:'sample',title:'Straße'}]});
  await press('Suggest');
  assert.deepEqual(calls.at(-1),['catalog-suggest',{source:'sample',online:true,query:'STRASSE'}]);
  assert.equal(rows().length,1);
  const reads=calls.length;
  query('other');
  assert.equal(rows().length,0);
  assert.equal(calls.length,reads);
  replies.push({source:'sample',items:[{...item,source:'sample',title:'Straße',installedPin:item.sha256},{...item,source:'sample',title:'Other'}]});
  query('');
  await press('Refresh');
  assert.deepEqual(calls.at(-1),['catalog-search',{source:'sample',online:true,query:'',includeUpdates:true}]);
  assert.match(rows()[0].html,/Installed/);
  assert.doesNotMatch(rows()[0].html,/Newer version/);
  const beforeFilter=calls.length;
  rows()[0].onkeydown({key:'End',preventDefault(){}});
  assert.equal(rows()[1].tabIndex,0);
  rows()[1].onkeydown({key:'Home',preventDefault(){}});
  rows()[0].onkeydown({key:'ArrowUp',preventDefault(){}});
  assert.equal(document.activeElement,node('catQuery'));
  query('STRASSE');
  assert.equal(rows().length,1);
  assert.equal(calls.length,beforeFilter);
  const removal={...source,preview:'e'.repeat(64)};
  replies.push(removal,{...removal,connected:false},{sources:[{source:'public',title:'Starters'}]},list);
  await press('Disconnect');
  assert.deepEqual(calls.at(-1),['catalog-disconnect',{source:'sample'}]);
  await press('ConfirmSource');
  assert.deepEqual(calls.at(-3),['catalog-disconnect',{source:'sample',preview:removal.preview,confirm:true}]);
  assert.match(page(),/Public starters · Offline/);
  assert.equal(replies.length,0);
}
async function run(){
  await library();
  await open();
  await press('Receipt');
  node('catReceiptId').value=review;
  for(const bad of [{review:'b'.repeat(64)},{state:'unknown'},{verified:'branch'},
                    {source:{...identity,repo_id:99}},{visibility:'public'},{url:'https://invalid.example'}]){
    replies.push({...submitted,...bad});
    await press('Lookup');
    assert.match(page(),/Submission receipts/);
    assert.match(node('catNotice').textContent,/receipt/i);
  }
  replies.push({...preview,state:'preview',verified:'preview'});
  await press('Lookup');
  assert.match(page(),/Local preview/);
  assert.ok(node('catRevise'));
  assert.equal(node('catSubmit'),undefined);
  for(const bad of [{review:'short'},{expires:1},{pull:{draft:false}},{source:{...identity,user_id:99}}]){
    await start(bad);
    assert.equal(node('catSubmit'),undefined);
  }
  await start();
  authorize();
  revision++;
  assert.throws(()=>press('Submit'),/Review/);
  assert.equal(calls.filter(([op])=>op==='publish-submit').length,0);
  await start();
  authorize();
  const repeat=node('catSubmit').onclick;
  replies.push(Error('Lost response'));
  await press('Submit');
  assert.match(page(),/Do not submit again/);
  assert.equal(node('catSubmit'),undefined);
  repeat();
  assert.equal(calls.filter(([op])=>op==='publish-submit').length,1);
  await open();
  await press('Receipt');
  replies.push({...preview,state:'uncertain',phase:'branch',verified:'catalog commit',recovery:'Do not resubmit.'});
  await press('Last');
  assert.deepEqual(calls.at(-1),['publish-status',key]);
  assert.match(page(),/Submission uncertain/);
  assert.match(page(),/Do not resubmit/);
  assert.equal(node('catRevise'),undefined);
  replies.push(submitted);
  await press('Status');
  assert.match(page(),/Draft pull request submitted/);
  assert.match(page(),/pull\/12/);
  assert.equal(calls.filter(([op])=>op==='publish-submit').length,1);
  await start();
  authorize();
  replies.push({...submitted,entry:{...preview.entry,sha256:'0'.repeat(64)}});
  await press('Submit');
  assert.match(node('catNotice').textContent,/Cannot verify this receipt/);
  assert.match(page(),/Do not submit again/);
  await start();
  authorize();
  replies.push(submitted);
  await press('Submit');
  assert.deepEqual(calls.at(-1),['publish-submit',{...key,graph,name:'sample',license:'Example',
    authorized_redistribution:true,confirm:preview.confirm}]);
  assert.match(page(),/Draft pull request submitted/);
  assert.equal(replies.length,0);
}
run().catch(error=>{console.error(error);process.exitCode=1;});
