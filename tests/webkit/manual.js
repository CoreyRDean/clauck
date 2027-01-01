// The isolated app's real parser previews the form. This test never submits a decision.
press('inbox');
await until(()=>find('#ticket0'),'Pending form not listed');
press('ticket0');
await until(()=>find('#answer0opt1'),'Manual form did not open');
check(find('#answer1').value==='Welcome to River Library!', 'Missing prefill');
const setField=(key,value)=>{
  const field=find('#'+key);
  field.value=value;
  field.dispatchEvent(new Event('input',{bubbles:true}));
};
setField('answer1','Welcome, readers!');
async function missing(index){
  press('reviewAnswers');
  await until(()=>find('#field'+index+' #answerError:not([hidden])'),'Missing inline message for field '+index);
  check(find('#confirmation').hidden,'Missing value reached review');
  check(find('#answer1').value==='Welcome, readers!','Lost an edited prefill');
}
await missing(0);
const sizeOf = card => {
  const {height,width,top} = card.getBoundingClientRect();
  const {boxShadow,borderWidth} = getComputedStyle(card);
  return {height,width,top,boxShadow,borderWidth};
};
const geometry=()=>Array.from(find('#field0').querySelectorAll('label.answerCard'),sizeOf);
const before=geometry();
find('#answer0opt0').click();
check(find('#answerError').hidden,'Stale multi-select error');
const after=geometry();
check(after.length===2 && after.every((card,index)=>card.width===before[index].width&&card.height===before[index].height),'Selection moved a card');
check(after[0].boxShadow==='none'||after[0].boxShadow.includes('inset'),'The selected card draws outside its bounds');
find('#answer0opt1').click();
await missing(2);
setField('answer2','0');
check(find('#answerError').hidden,'Stale number error');
press('reviewAnswers');
await until(()=>!find('#confirmation').hidden,'No confirmation');
const details=find('#reviewDetails');
const labels=[...details.querySelectorAll('section strong')].map(q=>q.textContent.trim());
check(labels.join('|')==='Which activities?|Sign text|How many?','Wrong question order '+labels);
check(Array.from(details.querySelectorAll('bdi.questionText'),el=>el.textContent).join(', ')==='Reading, Workshop'&&!details.innerText.includes('reading_1'),'Review should lead with the chosen labels '+JSON.stringify(details.innerText.slice(0,600)));
check(details.querySelector('.answerLabels').innerText==='Reading, Workshop','The choices should read as a single list');
const exact=details.querySelector('details');
check(!exact.open&&exact.querySelector('summary').textContent==='Exact answers','Exact data must be discoverable');
exact.open=true;
const answers=JSON.parse(exact.querySelector('pre').textContent);
check(find('#answerError').hidden && !find('#confirmAction').disabled,'Review still blocked');
exact.open=false;
await new Promise(resolve=>setTimeout(resolve,280));
return {answers,labels,before,after};
