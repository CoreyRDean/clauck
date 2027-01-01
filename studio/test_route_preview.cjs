'use strict';
// Synthetic local API responses and minimal native dialog model. No app, network or providers.
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const source=fs.readFileSync(__dirname+'/web/route-preview.js','utf8');
const ids=new Map(), $=id=>ids.get(id), calls=[];
let focused=null, delayed=null, compare=false;
class Element {
  constructor(id){Object.assign(this,{id,open:false,value:'',isConnected:true,classList:{toggle(){}}});ids.set(id,this);}
  setAttribute(){}
  set innerHTML(html){
    this.html=html;
    for(const [,id] of html.matchAll(/\bid="(rp\w+)"/g)) new Element(id);
  }
  focus(){focused=this.id;}
  scrollIntoView(){}
  replaceChildren(){this.html='';}
  showModal(){this.open=true;}
  close(){this.open=false;this.onclose?.();}
}
const dialog=new Element('routePreview'), opener=new Element('return');
const graph={name:'local'}, raw={build:'false', brief:'<private>'};
const esc=value=>String(value).replace(/[<>"&]/g,c=>'&#'+c.charCodeAt(0)+';');
const api=async(op,req)=>{
  assert.equal(op,'route-preview');
  calls.push(JSON.parse(JSON.stringify(req)));
  if(delayed) await delayed;
  if(req.limit===9) throw Error('Sample inputs need attention.');
  const yes=req.rawInputs?.build==='true';
  return {
    controls:[
      {kind:'input',id:'build',label:'Build?',out:'boolean'},
      {kind:'input',id:'brief',label:'Brief',out:'text'},
      {kind:'approval',id:'gate',label:'Confirm'},
      {kind:'review',id:'review',label:'Review'},
      {kind:'answer',id:'choice',label:'Options',fields:[
        {id:'public',label:'Public?',kind:'toggle',required:true},
        {id:'effort',label:'Effort',kind:'choice',options:[{label:'Deep',value:'deep'}],required:true}]},
      {kind:'answer',id:'adaptive',label:'Generated',fields:[]}
    ],
    steps:compare?[{kind:'agent',id:'write',label:'Draft answer',status:'run',attempts:1,
      reason:'Based on inputs.',ports:['basis'],simulated:true,join:false,
      resources:{originals:'none',guidance:1,connected:2,web:false,issues:yes?[]:['originals'],
        passage:yes?{source:'<inspect>',port:'<basis>',mode:'read',relay:false}:null,lead:null,limited:false}}]
    :[{kind:'agent',id:'draft',label:'<draft>',status:yes?'run':'skip',attempts:yes?1:0,
      reason:'<unsafe>',ports:yes?['choice']:[],simulated:true,join:false}],
    notes:['Test'],warnings:[{id:'draft',message:'<unsafe>'}],
    attempts:{base:yes?1:0,criteria:0,revision:0,headroom:yes?0:1,limit:1,retryLimit:2,revisionLimit:2}
  };
};
const context={$,esc,api,document:{activeElement:opener}};
vm.runInNewContext(source,context);
(async()=>{
  const open=context.RoutePreview.open;
  await open(graph,raw,1);
  assert.ok(dialog.open);
  assert.equal(calls.length,2);
  assert.deepEqual(calls[1].rawInputs,raw);
  assert.equal(calls[1].limit,1);
  assert.match($('rpRoute').html,/Skip/);
  assert.doesNotMatch($('rpRoute').html,/<unsafe>|<draft>|<private>/);
  $('rpPin').onclick();
  $('rpControl0').value='true';
  $('rpControl2').value='true';
  $('rpControl3').value='false';
  $('rpControl4').value='sample';$('rpControl4').onchange();
  assert.equal($('rpControl4Fields').hidden,false);
  $('rpChoices').onchange();
  assert.equal($('rpPin').disabled,true);
  await $('rpUpdate').onclick();
  assert.equal(calls.length,2);
  assert.match($('rpMessage').textContent,/Public/);
  $('rpControl4f0').value='false';$('rpControl4f1').value='deep';
  $('rpControl5').value='sample';$('rpControl5adaptive').value='{"vote":"yes"}';
  $('rpAgent0').value='{"title":"New"}';
  await $('rpUpdate').onclick();
  assert.deepEqual(calls.at(-1).answers,{gate:true,choice:{public:false,effort:'deep'},adaptive:{vote:'yes'}});
  assert.deepEqual(calls.at(-1).samples,{draft:{title:'New'}});
  assert.deepEqual(calls.at(-1).reviews,{review:false});
  assert.match($('rpSummary').html,/1 of 1 steps changed/);
  assert.match($('rpRoute').html,/Skip → Run/);
  $('rpFilter').value='changed';$('rpFilter').onchange();
  assert.match($('rpRoute').html,/Skip → Run/);
  $('rpLimit').value='9';
  $('rpChoices').oninput();
  await $('rpUpdate').onclick();
  assert.equal($('rpMessage').textContent,'Sample inputs need attention.');
  assert.equal($('rpChoices').disabled,false);
  assert.equal($('rpResults').hidden,true);
  assert.equal($('rpControl4f1').value,'deep');
  $('rpLimit').value='1';
  await $('rpUpdate').onclick();
  assert.equal($('rpResults').hidden,false);
  assert.match($('rpRoute').html,/Skip → Run/);
  $('rpClose').onclick();
  assert.equal(focused,'return');
  assert.equal(dialog.html,'');
  let release;
  delayed=new Promise(r=>release=r);
  const pending=open(graph);
  dialog.close();
  delayed=null;
  await open({name:'second'});
  $('rpControl0').value='true';
  release();await pending;
  assert.equal($('rpControl0').value,'true');
  assert.equal($('rpPin').textContent,'Pin for comparison');
  assert.deepEqual(raw,{build:'false',brief:'<private>'});
  assert.deepEqual(graph,{name:'local'});
  dialog.close();
  compare=true;
  await open(graph,{build:'true'},1);
  assert.match($('rpRoute').html,/Possible passage/);
  assert.doesNotMatch($('rpRoute').html,/<inspect>|<basis>/);
  assert.match($('rpRoute').html,/1 guidance file/);
  assert.match($('rpRoute').html,/2 configured server tools/);
  $('rpPin').onclick();
  $('rpControl0').value='false';
  $('rpChoices').oninput();
  await $('rpUpdate').onclick();
  assert.match($('rpSummary').html,/1 of 1 steps changed/);
  assert.match($('rpSummary').html,/1 Agent needs attention/);
  $('rpFocusEvidence').onclick();
  assert.equal($('rpFilter').value,'attention');
  assert.equal(focused,'rpFilter');
  for (const filter of ['changed','attention']) {
    $('rpFilter').value=filter;
    $('rpFilter').onchange();
    assert.match($('rpRoute').html,/Draft answer/);
    assert.match($('rpRoute').html,/No reader found for the original files/);
    assert.match($('rpRoute').html,/Previous route/);
    assert.match($('rpRoute').html,/&#60;inspect&#62;/);
    assert.doesNotMatch($('rpRoute').html,/<inspect>|<basis>/);
  }
  $('rpControl0').value='true';
  $('rpChoices').oninput();
  await $('rpUpdate').onclick();
  assert.doesNotMatch($('rpRoute').html,/Draft answer/);
  assert.match($('rpSummary').html,/0 of 1 steps changed/);
  dialog.close();
  console.log('Route preview dialog synthetic checks passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
