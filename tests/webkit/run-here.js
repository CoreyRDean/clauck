// Only synthetic local scripts. The fixture denies provider and save operations.
const cycle={format:1,version:'1.0.0',name:'Exact match',packages:{},nodes:[
  {id:'word',label:'Word',kind:'input',out:'text',config:{required:true},x:40,y:40},
  {id:'equal',label:'Equals apple',kind:'script',out:'boolean',config:{op:'equals',arg:'apple'},x:295,y:40},
  {id:'match',label:'Match',kind:'script',out:'text',config:{op:'template',arg:'Matched'},x:550,y:40},
  {id:'later',label:'Later',kind:'script',out:'text',config:{op:'upper',arg:''},x:550,y:220},
  {id:'other',label:'Other input',kind:'input',out:'text',config:{required:true},x:40,y:220}
],edges:[
  {from:'word',to:'equal',type:'text',port:'word',when:'always'},
  {from:'equal',to:'match',type:'boolean',port:'equal',when:'true'},
  {from:'match',to:'later',type:'text',port:'match',when:'always'}
]};
const transport=requestStudio, starts=[], plans=[], trials=[];
function enter(id,value){
  const field=find('#'+id);
  field.value=value;
  field.dispatchEvent(new Event('input',{bubbles:true}));
}
function choose(id,label){
  const card=find('#nodes [data-node="'+id+'"]'), rect=card.getBoundingClientRect();
  const before=[starts.length,plans.length,trials.length].join();
  card.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,button:2,
    clientX:rect.left+10,clientY:rect.top+10}));
  const action=find('#nodeActions [role=menuitem][aria-label="'+label+'"]');
  check(action&&action.getClientRects().length&&action.getAttribute('aria-disabled')==='false','Missing '+label);
  check(!find('dialog[open]')&&before===[starts.length,plans.length,trials.length].join(),'Right-click dispatched work');
  action.click();
}
try{
  requestStudio=async(op,body)=>{
    if(op==='start') starts.push(body);
    if(op==='run-to-plan') plans.push(body.target);
    if(op==='rehearse') trials.push(body.target);
    return transport(op,body);
  };
  const incomplete=JSON.parse(JSON.stringify(cycle));
  incomplete.nodes.push({id:'check',label:'Check',kind:'check',out:'text',config:{op:'nonempty',arg:''},x:295,y:220});
  loadGraph(incomplete,false,false);
  choose('equal','Try this step safely');
  await until(()=>find('dialog[open] #tryValue0'),'Rehearsal missing');
  enter('tryValue0','apple');
  press('trySubmit');
  await until(()=>!find('#trySubmit').disabled,'Rehearsal pending');
  check(trials.join()==='equal'&&!plans.length&&!starts.length&&
    [...document.querySelectorAll('#tryResults .tryStep.completed pre')].map(el=>el.textContent).join()==='apple,true',
    'Rehearsal must ignore the unwired Check and stay local');
  press('close');
  loadGraph(cycle,false,false);
  const results=[];
  for(const word of ['apple','Apple']){
    choose('match','Run to here');
    await until(()=>find('dialog[open] #runSheet'),'Missing scoped setup');
    check(plans.length===results.length+1&&plans.at(-1)==='match'&&starts.length===results.length&&
      find('#runSheet .replayNotice').textContent.includes('New run through match')&&
      !find('#value1')&&!find('#value0').value,'Wrong setup or unexpected start');
    enter('value0',word);
    press('begin');
    await until(()=>run?.status==='completed'&&find('#return'),'Scoped run failed');
    const sent=starts.at(-1), positive=word==='apple';
    check(starts.length===results.length+1&&sent.rawInputs.word===word&&!sent.grants.length&&
      sent.graph.nodes.map(n=>n.id).join()==='word,equal,match'&&sent.graph.edges.length===2&&
      Object.keys(run.states).sort().join()==='equal,match,word','Wrong run scope or input');
    check(run.states.equal.output===positive&&run.states.match.status===(positive?'completed':'skipped')&&
      (!positive||run.states.match.output==='Matched'),'Wrong branch for '+word);
    results.push({word,status:run.states.match.status,id:run.id});
    press('return');
    check(find('#nodes [data-node=later]')&&find('#nodes [data-node=other]'),'Editor lost the full graph');
  }
  check(results[0].id!==results[1].id&&trials.length===1,'Expected separate fresh runs');
  return {results};
}finally{requestStudio=transport;}
