// Test the actual editor and validator. Intercept all account and execution
// requests in the page. The fixture also denies them at the server boundary.
const definition = {
  format:1, version:'1.0.0', name:'Newsletter preview',
  nodes:[
    {id:'title',kind:'input',label:'Title',x:60,y:160,out:'text',config:{required:true}},
    {id:'draft',kind:'agent',label:'Suggest a headline',x:330,y:160,out:'object',
     config:{prompt:'Suggest a short headline.',fields:['headline']}}
  ],
  edges:[{from:'title',to:'draft',port:'title',type:'text',when:'always'}], packages:{}
};
const originalTransport=requestStudio, originalProvider=providerChoice, originalAdapter=adapter;
const synthetic={configured:true,canSelect:false,credits:true,reserve:0,revision:12};
const attempts=[], forbidden=[];
let release, policyReads=0;
const response=new Promise(resolve=>{release=resolve;});
function enter(id,value){
  const el=find('#'+id);
  check(el&&!el.disabled,'Cannot type in '+id);
  el.value=value;
  el.dispatchEvent(new Event('input',{bubbles:true}));
}
function blocked(id,reason){
  const help=find('#runFix'), status=find('#runStatus');
  check(status.getAttribute('role')==='status' && status.dataset.state==='attention' &&
        status.textContent.includes(reason),'Wrong explanation for '+id+' · '+status.textContent);
  check(find('#begin').disabled && find('#step').disabled && !help.hidden,'Blocker bypass for '+id);
  press('runFix');
  const target=find('#'+id);
  check(document.activeElement===target,'Show me did not focus '+id);
  const box=target.getBoundingClientRect(), area=find('#runBody').getBoundingClientRect();
  check(box.bottom>area.top && box.top<area.bottom,'Help target outside the form · '+id);
}
try{
  requestStudio=async (op,body)=>{
    if(['validate','updates','inbox','pin','draft-list'].includes(op))return originalTransport(op,body);
    if(op==='provider'){policyReads++;return {...synthetic};}
    if(op==='start'){
      attempts.push(JSON.parse(JSON.stringify(body)));
      await response;
      throw Error('Fixture stopped before execution.');
    }
    forbidden.push(op);
    throw Error('Unexpected request '+op);
  };
  providerChoice={...synthetic};
  adapter='Synthetic Codex · Credits allowed';
  loadGraph(definition,false,false);
  press('start');
  await until(()=>find('dialog[open] #runSheet'),'Run setup did not open');
  const sheet=find('#runSheet'), info=sheet.querySelector('details.runDetails');
  check(info&&!info.open && info.querySelector('summary').textContent==='Run details',
        'Technical details should start closed');
  check(!info.querySelector('details,input,button'),'Nested controls inside Run details');
  info.querySelector('summary').click();
  check(info.open && /Current graph · [0-9a-f]{12}/.test(info.innerText) &&
        info.innerText.includes('Studio does not retry'),'Missing graph or retry information');
  info.querySelector('summary').click();
  for(const id of ['callLimit','grant0','grantCredits','preflight','runStatus','runFix']){
    const el=find('#'+id);
    check(el && !el.closest('details') && el.getClientRects().length,'Hidden run control '+id);
  }
  check(sheet.innerText.includes('Codex may receive inputs') &&
        sheet.innerText.includes('Retries, revisions and failed attempts count') &&
        sheet.innerText.includes('Allow Codex credit use after included usage runs out') &&
        sheet.innerText.includes('Step once starts a real run'),'Missing scope, cost or execution warning');
  check(find('#callLimit').value==='1' && !find('#grant0').checked &&
        !find('#grantCredits').checked,'Wrong initial cap or grants');
  enter('value0','   ');
  blocked('value0','Spaces alone do not count');
  const field=find('#value0');
  for (const [attr,value] of Object.entries({autocorrect:'off',autocapitalize:'off',spellcheck:'false',autocomplete:'off'}))
    check(field.getAttribute(attr)===value,'Run input permits unwanted corrections: '+attr);
  const title='  apple  ';
  enter('value0',title);
  enter('callLimit','1.5');
  blocked('callLimit','whole number');
  enter('callLimit','3');
  blocked('grant0','Allow Codex requests for this run');
  press('grant0');
  blocked('grantCredits','Allow Codex credit use');
  press('grantCredits');
  check(!find('#begin').disabled && !find('#step').disabled && find('#runFix').hidden,
        'Valid permissions did not clear the blocker');
  check(!attempts.length&&!policyReads,'The review itself submitted work');
  press('begin');
  await until(()=>attempts.length,'No simulated request');
  check(find('#begin').disabled && find('#step').disabled,'Second action is available during submission');
  // Even queued events that bypass disabled-button click suppression must be ignored.
  for(const id of ['begin','step'])find('#'+id).dispatchEvent(new MouseEvent('click',{bubbles:true}));
  release();
  await until(()=>find('#runStatus').textContent.includes('Fixture stopped'),'Failure did not settle');
  check(attempts.length===1 && policyReads===1 && !forbidden.length,'Extra requests '+forbidden.join(','));
  const payload=attempts[0];
  check(JSON.stringify(payload.grants)==='["inference","usageCredits"]' && payload.callLimit===3 &&
        payload.step===false && payload.rawInputs.title===title && /^[0-9a-f]{32}$/.test(payload.occurrence),
        'Start payload changed');
  check(find('#value0').value===title && !find('#begin').disabled && !find('#step').disabled,
        'The failed request lost the input or left the editor locked');
  return {submissions:attempts.length,policyReads,grants:payload.grants,limit:payload.callLimit,
          scope:'Synthetic request intercepted before execution'};
}finally{
  release();
  requestStudio=originalTransport;
  providerChoice=originalProvider;
  adapter=originalAdapter;
}
