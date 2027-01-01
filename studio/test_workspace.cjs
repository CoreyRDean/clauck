'use strict';
// Exercise the same geometry and run states used by the workspace. No service, account or real run.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const read=file=>fs.readFileSync((process.argv[2]||__dirname+'/web')+'/'+file,'utf8');
const script=read('studio.js');
const context=vm.createContext({
  window:{},RunOutputs:{skippedEnd:data=>data.skip},locked:false,snapshot:null,outline:false,repair:null,
  CycleEditor:{active:()=>false},run:null,
  $:id=>({getBoundingClientRect:()=>({left:10,top:15,width:900,height:550,bottom:565})}),
  point:e=>({x:(e.clientX-12)*2,y:(e.clientY+6)*2})
});
vm.runInContext(read('runs.js')+'\n'+
  script.slice(script.indexOf('function commands(status)'),script.indexOf('function decisions(state)'))+
  read('workspace.js').replace('return {init,update,reading,available','return {next,shift,locate,init,update,reading,available'),context);
const room=context.window.CanvasRoom;
assert(room.available());
for(const flag of ['locked','snapshot','outline','repair']){
  const before=context[flag];
  context[flag]=true;assert(!room.available(),flag);context[flag]=before;
}
context.CycleEditor.active=()=>true;assert(!room.available());
const area={left:8,right:981,top:65,bottom:700};
for(const x of [-20,40,600,900,1200]){
  for(const y of [-150,115,680,990]){
    const anchor={left:x,right:x+93,top:y};
    const {left,top}=room.locate(anchor,260,345,area,12);
    assert(left>=area.left&&left+260<=area.right);
    assert(top>=area.top&&top+345<=area.bottom);
    if(anchor.right+272<=area.right&&anchor.right>=0)assert(left>=anchor.right);
    if(anchor.left-272>=area.left&&anchor.right+272>area.right)assert(left+260<=anchor.left);
  }
}
const before={width:413.5,height:496.125},after={width:1358,height:794};
const grow=room.shift(before,after,true),shrink=room.shift(after,before,true);
for(const k of ['x','y'])assert.equal(grow[k]+shrink[k],0);
assert.equal(grow.x,472.25);assert.equal(grow.y,148.9375);
const small={width:482,height:404.46875,windowWidth:830,windowHeight:560};
const reflow={...small,height:396.3125};
assert.equal(room.shift(small,reflow).y,0,'A status change moved the graph');
assert.equal(room.shift(small,reflow,true).y,-4.078125,'An explicit mode change still centers the graph');
assert.equal(room.shift(small,{...reflow,windowHeight:552}).y,-4.078125,'Window resize lost its center');
const original={width:390,height:305.328125,windowWidth:390,windowHeight:830};
const returned={...original,height:293.375};
assert.equal(room.shift(original,returned).y,0,'Returning from a corrected run translated the draft');
assert.equal(room.shift(original,{...returned,windowWidth:398,width:398}).x,4,'A resize during a run should keep the center');
const pos=room.location({clientX:99,clientY:40}).position;
assert.equal(pos.x,70);assert.equal(pos.y,33);
assert.equal(room.location({key:'F10'}).position,undefined);
assert.equal(room.location({clientX:90000,clientY:40}),undefined);

function expect(status,props,label,target='',urgent=true,missed=false){
  const data={status,states:{},...props};
  context.run=data;
  const snapshot=JSON.stringify(data),action=room.next(data,missed);
  assert.equal(action.label,label);assert.equal(action.target,target);assert.equal(action.urgent,urgent);
  assert.equal(JSON.stringify(data),snapshot);
}
const hold={events:[{reason:'provider_hold'}]};
const active={states:{first:{status:'running'}}};
const pending={states:{ask:{status:'waiting',token:'t'}}};
const limit={callBudget:{maximum:4}};
expect('completed',{},'Update failed · Refresh','refresh',true,true);
expect('completed',{},'View result','runResults',false);
expect('completed',{skip:true},'No final output · Inspect');
expect('completed',{needsBaseline:true},'Check needed · Inspect');
expect('ready',{needsRecovery:true},'Interrupted · Inspect');
expect('paused',hold,'Paused · View run','',false);
expect('paused',{...hold,providerHold:'pending'},'Review model hold');
expect('paused',active,'Pausing · View run','',false);
expect('paused',{recoveryReview:{separateHold:true}},'Check result','callRecovery');
expect('running',active,'1 running · View run','',false);
expect('running',{workerWarning:true},'Check worker');
expect('ready',{queuedWork:{state:'attention'}},'Check Inbox','inbox');
expect('waiting',pending,'Review decision','showDecision');
expect('waiting',{states:{...pending.states,other:{status:'failed'}}},'Inspect failure','failure');
expect('failed',{states:{other:{status:'uncertain'}}},'Check result','callRecovery');
expect('limited',limit,'Review attempt limit','cmd-extend');
expect('limited',{...limit,blockedReady:true},'Attempt limit · Inspect');
expect('limited',{callBudget:{maximum:Number.MAX_SAFE_INTEGER}},'Attempt limit · Inspect');
expect('limited',{},'Attempt limit · Inspect');
expect('halted',{halt:{pending:['task']}},'Halted · finishing · Inspect','',false);
expect('cancelled',{},'Cancelled · Inspect','',false);
console.log('Workspace eligibility, placement, reversible viewport shifts and run actions passed.');
