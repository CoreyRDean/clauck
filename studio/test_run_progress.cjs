'use strict';
// Render the actual badge and meter from the same journal snapshot.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const root=process.argv[2]||__dirname+'/web',panel={};
const env=vm.createContext({location:{},sessionStorage:{getItem(){}},window:{},
  document:{getElementById:id=>id==='panel'?panel:null}});
const execute=script=>vm.runInContext(script,env);
for(const file of ['runs','studio'])
  execute(fs.readFileSync(root+'/'+file+'.js','utf8').replace(/\ninit\(\);\s*$/,''));
execute(`click=RunInspector.bind=()=>{};
  exportControls=replayProblem=()=>'';visibleStatus=id=>run.states[id].status;`);
function check(status,steps,label,live=false,flags={},badge=status){
  const trace={},states={};
  steps.forEach((status,order)=>{
    const id='step'+order;
    trace[id]={order,label:id};
    states[id]={status};
  });
  env.sample={id:'A',status,states,trace,graph:{name:'Run',version:1},digest:'a'.repeat(64),callBudget:{used:2,maximum:2},callHold:{node:'step0'},events:[{seq:1}],...flags};
  execute("run=sample;runNode='';runPanel()");
  const html=panel.innerHTML;
  assert.ok(html.includes('class="badge '+badge+'">'+badge+'</span></div>'),html.slice(0,250));
  assert.ok(html.includes('class="'+(live?'inFlight':'')+'">'+label+'</span>'),html.slice(0,350));
  assert.ok(html.includes(steps.filter(s=>s==='completed').length+' of '+steps.length+' done'));
  if(live) assert.ok(!html.includes('On hold'));
}
check('running',['completed',...Array(10).fill('ready')],'Updating status',true);
check('running',Array(6).fill('completed'),'Updating status',true);
check('running',['completed','skipped'],'Updating status',true);
check('running',['failed'],'Updating status',true);
check('running',['running','running'],'2 running',true);
check('paused',['running'],'Pausing',true,{},'pausing');
check('paused',['completed'],'Paused');
check('running',['running'],'Interrupted',false,{needsRecovery:'token'},'interrupted');
check('running',['running'],'Check needed',false,{needsBaseline:'token'},'unverified');
for(const [status,label] of Object.entries({ready:'Ready',waiting:'Waiting for input',uncertain:'Check result',
  failed:'Failed',completed:'Finished',cancelled:'Cancelled',rejected:'Rejected',limited:'Attempt limit'}))
  check(status,[status],label);
check('running',['running','running'],'2 running',true,{forkPending:true});
assert.match(panel.innerHTML,/check the original run link on the next refresh/);
assert.doesNotMatch(panel.innerHTML,/Cannot verify|Open original run/);
check('completed',['completed'],'Finished',false,{forkParent:{id:'original',node:'card'}});
assert.match(panel.innerHTML,/Open original run/);
assert.doesNotMatch(panel.innerHTML,/next refresh/);
check('completed',['completed'],'Finished',false,{forkWarning:'Cannot verify the link to the original run.'});
assert.match(panel.innerHTML,/role="alert">Cannot verify/);
assert.doesNotMatch(panel.innerHTML,/Open original run/);
