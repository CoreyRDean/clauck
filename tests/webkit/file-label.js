// WKWebView function body, after common.js. Prevent native file selection.
press('start');
await until(()=>find('dialog[open] #value0'), 'Run inputs did not open');
const picker=find('#file0'), label=find('#fileName0'), field=find('#value0');
check(picker?.type==='file' && !picker.getClientRects().length, 'Expected a hidden file input');
check(label?.getAttribute('role')==='status', 'Missing import status');
let clicks=0;
picker.addEventListener('click',event=>{event.preventDefault();clicks++;});
press('loadFile0');
check(clicks===1,'Load button did not activate its file input once');
function edit(value){
  field.value=value;
  field.dispatchEvent(new Event('input',{bubbles:true}));
}
function choose(name,bytes){
  const files=new DataTransfer();
  files.items.add(new File([bytes], name, {type:'text/plain'}));
  picker.files=files.files;
  picker.dispatchEvent(new Event('change',{bubbles:true}));
}
edit('');
const name='Café & <b>notes.txt';
choose(name,'Pond\r\nLake');
await until(()=>field.value==='Pond\nLake' && label.textContent.includes(name),'Import lost text or basename');
check(label.getClientRects().length && !label.querySelector('b'), 'Filename must be visible plain text');
check(!picker.value,'Picker must allow another selection of the same file');
edit('Pond amended');
check(/edit/i.test(label.textContent),'Manual edit still looks like the original import');
edit('');
choose('broken.txt',new Uint8Array([255]));
await until(()=>!find('#fileError0').hidden && /UTF-8/.test(find('#fileError0').textContent),'Invalid UTF-8 was not rejected');
check(!field.value && find('#begin').disabled && find('#step').disabled,'Invalid file allowed a run');
press('keepValue0');
check(find('#fileError0').hidden && !field.value,'Keeping the current value did not dismiss the error');
choose(name,'Grove Library');
await until(()=>field.value==='Grove Library' && label.textContent.includes(name) &&
  !/edit/i.test(label.textContent) && find('#fileError0').hidden,'Reselection failed to restore the label');
label.scrollIntoView({block:'center'});
return {imported:true,edited:true,recovered:true};
