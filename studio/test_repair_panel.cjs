// In-memory repair dialog. No provider, files from the run, or Studio service.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const script=fs.readFileSync(__dirname+'/web/repair.js','utf8');
function fixture(overrides={},receipt={},held=false){
  const controls=new Map(),sent=[],calls=[];
  const get=id=>controls.get(id);
  function mount(html){
    for(const [,id] of html.matchAll(/ id="([^"]+)"/g)){
      controls.set(id,{id,hidden:id==='fixAccess',checked:false,value:'',isConnected:true,focus(){},
        before(home){home.after=row=>row.ordinary=true;},append(row){row.ordinary=false;},addEventListener(){},setAttribute(){},
        querySelectorAll(){return [];},scrollIntoView(){},replaceChildren(){if(id==='fixProof')controls.delete('includeEvidence');},
        set innerHTML(markup){this.markup=markup;mount(markup);}});
    }
  }
  const preview={id:'trial',node:'review',expected:3,label:'Inspect',author:'Draft',target:'author',
    snapshot:'snapshot',version:'current',out:'text',raw:'"A draft"',reference:true,denied:true,extra:true,
    reviews:Array.from({length:5},(_,i)=>({criterion:'Rule '+i,pass:![0,3].includes(i),
      evidence:'<unsafe>',feedback:'Correct the number'})),revisions:3,previousReceipt:false,currentReads:0,
    previousFailed:3,reads:17,grants:['inference'],kept:1,budget:{maximum:12,used:4},
    affected:[{id:'author',turns:1},{id:'review',kind:'review',turns:5}],...overrides};
  mount('<dialog id="modal">');
  const env=vm.createContext({
    document:{createComment:()=>({})},$:get,click:(id,fn)=>get(id).onclick=fn,
    button:id=>'<button id="'+id+'"></button>',field:id=>'<textarea id="'+id+'"></textarea>',
    esc:value=>String(value).replaceAll('<','&lt;'),assessments:()=>'',showData:()=>'',replayProblem:()=>true,
    modal(title,html){get('modal').open=true;get('modal').markup=html;mount(html);},
    run:{id:'trial',events:[{seq:3}],providerHold:held},acting:false,readSequence:1,polling:null,
    StudioWait:{start(){return {stop(){}};}},RunInspector:{start(){}},Inbox:{follow(){calls.push('follow');}},
    closeModal(){get('modal').open=false;},providerSettings(){calls.push('settings');},
    confirm:()=>true,refreshRun:async()=>{},notify(){},clearTimeout(){},
    api:async(op,data)=>{
      calls.push(op);
      if(op==='repair-preview') return preview;
      if(op==='repair-sources') return {proof:'receipt',count:3,bytes:107,controlPassed:true,
        matches:1,complete:false,sameReceipt:false,text:'<local>',receiptHashes:'prefix',receiptRows:3,...receipt};
      assert.equal(op,'repair-apply');sent.push(data);
      return {paused:preview.paused||data.pauseBeforeReview};
    }
  });
  const panel=vm.runInContext(script+'\nRunRepair',env);
  return {get,sent,calls,preview,env,open:()=>panel.open('review'),apply:()=>get('fixApply').onclick(),
    toggle(id,checked=true){get(id).checked=checked;get(id).onchange();},
    type(id,value){get(id).value=value;get(id).oninput();}};
}
(async()=>{
  // A direct review group uses the same shared limit whichever repair the person chooses.
  for(const left of [0,1,2,3,8,null]){
    const item=fixture({reference:false,budget:left===null?null:{used:5,maximum:5+left},
      localReview:{checks:2,canAsk:left===0,reviews:[{id:'review'}]}});
    await item.open(); item.get('fixEdit').onclick();
    const cost=item.get('fixEditImpact').textContent;
    assert.match(cost,/Local edit · 2 review attempts/);
    assert.match(cost,/Full revision · 3 attempts including the author/);
    assert.deepEqual(cost.match(/Need \d+ more/g)||[],left===null?[]:
      [2,3].filter(n=>n>left).map(n=>'Need '+(n-left)+' more'));
    assert.equal(item.sent.length,0);
  }
  const late='🪴'.repeat(510);
  const textDiff={op:'equals_input',offset:510,field:'',actual:{start:508,length:512,text:'🪴🪴<Z'},
    expected:{start:508,length:512,text:'🪴🪴\nZ'},approval:{node:'ok',label:'<img>',seq:8,version:'a'.repeat(64)}};
  function mismatch(d=textDiff,raw=late+'<Z'){
    return fixture({raw:JSON.stringify(raw),reference:false,reviews:[],previousFailed:0,textDifference:d});
  }
  const edit=mismatch();await edit.open();
  const detail=edit.get('modal').markup;
  assert.match(detail,/Character 511/);assert.match(detail,/Approval #8/);
  assert.match(detail,/U\+003C/);assert.match(detail,/U\+000A/);
  assert.doesNotMatch(detail,/<img>|<Z/);assert(!detail.includes('🪴'.repeat(30)+'<'));
  let range;
  edit.get('fixTo').setSelectionRange=(a,b)=>{range=[a,b];};
  edit.get('fixLocate').onclick();
  assert.deepEqual(range,[4,5]);
  assert.equal(edit.get('fixFrom').value,'🪴🪴<Z');
  assert.equal(edit.get('fixTo').value,edit.get('fixFrom').value);
  assert.equal(edit.get('fixValue').value,late+'<Z');
  assert.equal(edit.get('fixNote').value,'');
  edit.get('fixTo').value='edited';edit.get('fixLocate').onclick();
  assert.equal(edit.get('fixTo').value,'edited');assert.equal(edit.sent.length,0);
  const stale=mismatch();await stale.open();stale.env.run.events.push({seq:4});
  stale.get('fixLocate').onclick();assert.equal(stale.get('fixTo').value,'');
  const duplicate=mismatch({...textDiff,offset:0,actual:{start:0,length:4,text:'aa'}},'aaaa');
  await duplicate.open();assert(!duplicate.get('fixLocate'));
  const ended=mismatch({...textDiff,op:'equals',approval:null,offset:2,actual:{start:0,length:2,text:'ab'},
    expected:{start:0,length:3,text:'ab '}},'ab');
  await ended.open();assert.match(ended.get('modal').markup,/End of text/);
  assert.doesNotMatch(ended.get('modal').markup,/Approval #/);
  assert.match(ended.get('modal').markup,/U\+0020/);
  const manual=fixture({raw:JSON.stringify({caption:'sameX',title:'sameX'}),out:'object',
    reference:false,reviews:[],previousFailed:0,textDifference:{...textDiff,offset:4,field:'title',
      actual:{text:'sameX',length:5,start:0},expected:{text:'sameY',length:5,start:0}}});
  manual.env.ValueEditor={mount:()=>({problem:()=>'',sync(){}})};
  await manual.open();
  manual.get('fixTo').setSelectionRange=()=>{};
  manual.get('fixLocate').onclick();
  assert.equal(manual.get('fixField').value,'1');
  manual.get('fixTo').value='sameY';
  manual.get('fixPatchPreview').onclick();
  assert.deepEqual(JSON.parse(manual.get('fixValue').value),{caption:'sameX',title:'sameY'});
  assert.equal(manual.sent.length,0);
  const long=mismatch({...textDiff,approval:null,op:'equals'});
  long.preview.checkDetail={count:1,actual:late.slice(0,500),expected:late.slice(0,500),
    version:'current',rule:'Equals text',origin:'Author',rows:[],exceptions:[]};
  await long.open();long.get('fixPrepare').onclick();
  assert.match(long.get('fixNote').value,/511.*U\+003C.*U\+000A/);
  assert(!long.get('fixNote').value.includes('🪴'));
  assert.equal(long.sent.length,0);
  const pair=mismatch();await pair.open();pair.get('fixPrepare').onclick();
  assert.match(pair.get('fixNote').value,/511.*U\+003C.*U\+000A/);
  assert.doesNotMatch(pair.get('fixNote').value,/🪴|<img>/);
  assert.equal(pair.sent.length,0);
  const helpers=vm.runInNewContext(script.replace('return {banner,bind,','return {patchValue,patchFields,previewText,savedPassage,lineEndings,banner,bind,')+
    '\nRunRepair',{esc:x=>String(x).replaceAll('<','&lt;')});
  const source={raw:'{"card":"Mint\\nLeft\\nRight","step":1}',out:'object'};
  assert.deepEqual([...helpers.patchFields(source)],['card']);
  const next=helpers.patchValue(source,'card','Left','<up>');
  assert.equal(next,'{"card":"Mint\\n<up>\\nRight","step":1}');
  assert.match(helpers.previewText(source,source.raw,next),/line 2.*&lt;up>/);
  assert.throws(()=>helpers.patchValue({...source,raw:'{"card":"aaa"}'},'card','aa','b'),/More than one/);
  assert.throws(()=>helpers.patchValue(source,'step','1','2'),/text field/);
  assert.throws(()=>helpers.patchValue(source,'card','mint','b'),/No exact match/);
  assert.deepEqual([...helpers.patchFields({...source,raw:'{"card":"a","n":9007199254740993}'})],[]);
  const text={out:'text',raw:JSON.stringify('🙂ab')};
  assert.equal(helpers.patchValue(text,'','a',''),'🙂b');
  const asCard=s=>JSON.stringify({card:s});
  for(const separator of ['\r\n','\r','\n']){
    assert.match(helpers.previewText(source,asCard('one'+separator+'Left'),asCard('one'+separator+'Right')),/line 2.*Right/);
  }
  assert.match(helpers.previewText(source,asCard('one\rtwo'),asCard('one\ntwo')),/one\\rtwo.*one\\ntwo/);
  const original={id:'run',target:'write',version:'old',expected:8,out:'text'};
  const request={passage:{},pauseBeforeReview:true};
  const saved={id:'run',status:'paused',events:[{event:'amend',node:'write',version:'new',seq:9}],
    states:{write:{status:'completed',editedByOperator:'old',version:'new',output:'saved'}}};
  assert(helpers.savedPassage(original,request,'saved',saved));
  for(const [p,data,result,r] of [[{...original,expected:9},request,'saved',saved],
    [{...original,version:'other'},request,'saved',saved],[original,request,'different',saved],
    [original,{...request,proof:'also'},'saved',saved],[original,request,'saved',{...saved,id:'other'}],
    [original,request,'saved',{...saved,status:'running'}],[original,request,'saved',{...saved,events:[]}]]){
    assert(!helpers.savedPassage(p,data,result,r));
  }
  assert.equal(helpers.lineEndings({...text,raw:JSON.stringify('a\r\nb\nc')}),null);
  for(const ending of ['\n','\r\n','\r']){
    const original='a'+ending+'b';
    const demo=fixture({reference:false,raw:JSON.stringify(original)});
    await demo.open();
    demo.get('fixEdit').onclick();
    demo.get('fixValue').value='edit\nb';
    await demo.get('fixPause').onclick();
    assert.equal(JSON.parse(demo.sent[0].raw),'edit'+ending+'b');
  }
  for(const fullEdit of [false,true]){
    const change=fixture({reference:false,raw:'"A draft"'});
    await change.open();
    change.get('fixEdit').onclick();
    change.get('fixFrom').value='draft';
    change.get('fixTo').value='change';
    change.get('fixPatchPreview').onclick();
    assert.equal(change.get('fixValue').value,'A change');
    if(fullEdit) change.get('fixValue').value='Another change';
    await change.get('fixPause').onclick();
    assert.equal(change.sent.length,1);
    const body=change.sent[0];
    if(fullEdit){
      assert(!('passage' in body));assert.equal(body.raw,'"Another change"');
    }else{
      assert.deepEqual({...body.passage},{field:'',before:'draft',after:'change'});
      assert.equal(body.raw,'');
    }
  }
  const a=fixture({authorInstructions:'<unsafe>Use only supplied text'});await a.open();
  const html=a.get('modal').markup;
  assert.match(html,/Checks 1 and 4 failed 3 reviews in a row/);
  assert.match(html,/0 successful document reads recorded for this draft · No local receipt/);
  assert(html.indexOf('checkOriginals')<html.indexOf('Rule 0'));
  assert.doesNotMatch(html,/<unsafe>/);
  assert.match(html,/What the author could see/);
  assert.match(html,/12 tool calls and 32 KiB of results per attempt/);
  assert.match(html,/&lt;unsafe>Use only supplied text/);
  assert.match(html,/Searches can also return excerpts/);
  assert.match(a.get('fixGuidance').textContent,/6 model calls.*8 attempts left/);
  assert(a.get('fixApply').disabled);
  a.type('fixNote','  ');await a.apply();assert.equal(a.sent.length,0);
  a.toggle('fixRepeatConfirm');
  a.type('fixNote','Use the primary source');
  assert(!a.get('fixRepeatConfirm').checked);
  assert(a.get('fixApply').disabled);
  assert.match(a.get('fixRepeatReason').textContent,/without a receipt/);
  a.type('fixNote','');
  assert(a.get('fixApply').disabled);
  a.toggle('fixRepeatConfirm');
  await a.get('checkOriginals').onclick();
  assert.match(a.get('fixEvidenceState').textContent,/Preview only/);
  assert.match(a.get('fixProof').markup,/3 file rows with SHA-256 prefixes only/);
  assert.doesNotMatch(a.get('fixProof').markup,/<local>/);
  assert(a.get('fixApply').disabled);
  a.toggle('includeEvidence');
  assert.match(a.get('fixEvidenceState').textContent,/Partial receipt selected/);
  assert(a.get('fixApply').disabled);
  a.toggle('fixRepeatConfirm');
  a.type('fixQuery','support');
  assert(a.get('fixApply').disabled);
  await a.get('checkOriginals').onclick();
  a.toggle('includeEvidence');await a.apply();assert.equal(a.sent.length,0);
  assert.match(a.get('fixRepeatReason').textContent,/partial receipt/);
  a.toggle('fixRepeatConfirm');await a.apply();
  assert.equal(a.sent[0].proof,'receipt');assert.equal(a.sent[0].query,'support');
  assert.equal(a.sent[0].repeatConfirmed,true);
  const b=fixture({previousReceipt:true,currentReads:null},{receiptHashes:'none',receiptRows:0});
  await b.open();assert.match(b.get('modal').markup,/draft are unknown · Receipt attached to this draft only/);
  assert.match(b.get('fixEvidenceState').textContent,/will not carry over/);
  await b.get('checkOriginals').onclick();
  assert.match(b.get('fixProof').markup,/omits individual file rows/);
  b.toggle('fixRepeatConfirm');await b.apply();
  assert.equal(b.sent[0].repeatConfirmed,true);assert.equal(b.sent[0].proof,'');
  const c=fixture({reference:false});await c.open();
  assert.doesNotMatch(c.get('modal').markup,/What the author could see/);
  assert(!c.get('checkOriginals'));c.type('fixNote','Correct the date');await c.apply();
  assert.equal(c.sent[0].note,'Correct the date');assert(!('repeatConfirmed' in c.sent[0]));
  const d=fixture();await d.open();
  await d.get('fixPause').onclick();assert.equal(d.sent.length,0);
  d.get('fixEdit').onclick();assert(!d.get('fixPause').hidden);
  assert.match(d.get('fixGuidance').textContent,/no model calls until you resume/);
  d.get('fixValue').value='Corrected';
  await d.get('fixPause').onclick();
  assert.equal(d.sent[0].pauseBeforeReview,true);
  assert.equal(d.sent[0].raw,'"Corrected"');assert(!d.calls.includes('follow'));
  const e=fixture({previousFailed:1});await e.open();
  assert(!e.get('fixRepeatConfirm'));await e.apply();assert.equal(e.sent.length,1);
  assert(!('pauseBeforeReview' in e.sent[0]));
  const complete={complete:true,receiptHashes:'full',receiptRows:3};
  const f=fixture({access:'busy'}, complete, true);await f.open();
  f.type('fixNote','My correction');
  await f.get('checkAttach').onclick();
  assert.equal(f.get('fixApply').textContent,'Check this run');
  await f.apply();assert(!f.calls.includes('settings'));assert.equal(f.sent.length,0);
  assert(f.get('includeEvidence').checked);
  f.preview.access='ready';
  await f.apply();assert.equal(f.sent.length,0);assert(!f.get('fixReady').hidden);
  assert.equal(f.get('fixNote').value,'My correction');
  assert.equal(f.get('fixApply').textContent,'Allow 1 more revision');
  await f.apply();assert.equal(f.sent[0].note,'My correction');assert.equal(f.sent[0].proof,'receipt');
  const g=fixture({access:'ready'}, {}, true);await g.open();
  assert.equal(g.get('fixApply').textContent,'Allow 1 more revision');
  assert(g.get('fixApply').disabled);
  const h=fixture({access:'unverified'});await h.open();
  h.preview.access='unverified';
  await h.apply();assert.equal(h.sent.length,0);assert(!h.get('fixKeep').hidden);
  const i=fixture({access:'interruption'});await i.open();
  assert(!i.get('fixResolve').hidden);assert.equal(i.sent.length,0);
  const j=fixture({currentCoverage:{bytes:4,documents:1,searches:1,passages:1}},complete);
  await j.open();
  assert.match(j.get('modal').markup,/4 distinct bytes from 1 document · 1 search returned 1 passage/);
  j.type('fixNote','Keep this note');
  await j.get('fixEvidenceNote').onclick();
  const note=j.get('fixNote').value;
  assert.match(note,/^Keep this note\n\nAddress each failed finding/);
  await j.get('fixEvidenceNote').onclick();
  assert.equal(j.get('fixNote').value,note);
  await j.get('checkAttach').onclick();
  assert(j.get('includeEvidence').checked);
  assert.match(j.get('fixProof').markup,/1 of 3 selected documents/);
  assert(!j.get('fixApply').disabled);
  assert.deepEqual(j.calls,['repair-preview','repair-sources']);
  assert.equal(j.sent.length,0);
  await j.apply();
  assert.equal(j.sent[0].proof,'receipt');
  assert.equal(j.sent[0].note,note);
  assert(!('repeatConfirmed' in j.sent[0]));
  const k=fixture({currentCoverage:{bytes:0,documents:0,searches:0,passages:0}});
  await k.open();
  assert.match(k.get('modal').markup,/No document text returned/);
  await k.get('checkAttach').onclick();
  assert(!k.get('includeEvidence').checked);
  assert(k.get('fixApply').disabled);
  assert.match(k.get('fixError').textContent,/Partial receipt left unchecked/);
  const l=fixture({previousReceipt:true},{...complete,sameReceipt:true});
  await l.open();await l.get('checkAttach').onclick();
  assert(l.get('fixApply').disabled);
  assert.match(l.get('fixRepeatReason').textContent,/same receipt/);
  l.type('fixNote','x'.repeat(4000));assert(!l.get('fixApply').disabled);
  await l.get('fixEvidenceNote').onclick();
  assert.equal(l.get('fixNote').value,'x'.repeat(4000));
  assert.match(l.get('fixError').textContent,/unchanged/);
  const decision={seq:4,failed:[1,4],binding:'bound to this attempt'};
  const m=fixture({exception:decision,access:'busy'},complete,true);
  await m.open();m.type('fixNote','User context');
  m.get('fixKeepDraft').onclick();
  assert.equal(m.get('fixApply').textContent,'Check this run');
  assert(!m.get('fixFindings').ordinary);
  m.preview.access='ready';
  await m.apply();
  assert.equal(m.sent.length,0);
  assert.equal(m.get('fixApply').textContent,'Continue with failed checks');
  m.get('fixKeepDraft').onclick();
  assert(m.get('fixFindings').ordinary);
  assert.equal(m.get('fixNote').value,'User context');
  await m.get('checkAttach').onclick();
  m.get('fixKeepDraft').onclick();
  assert.match(m.get('fixGuidance').textContent,/discarded/);
  assert.equal(m.get('fixApply').disabled,false);
  await m.apply();
  assert.equal(m.sent.length,1);
  const kept=m.sent[0];
  assert.equal(kept.mode,'exception');
  assert.equal(kept.exception,decision);
  assert.equal(kept.confirmed,true);
  assert.equal(kept.extra,false);
  assert(!('repeatConfirmed' in kept));
  assert.deepEqual([kept.raw,kept.proof,kept.query,kept.note],['','','','']);
  const link={artifactVersion:'a'.repeat(64),supportingInputVersion:'a'.repeat(64),
    supportingVersion:'b'.repeat(64),artifactSHA256:'c'.repeat(64),supportingSHA256:'d'.repeat(64),
    supportingRequestSHA256:'e'.repeat(64),draftOnly:false};
  const choice={reader:'isolated',review:'assess'};
  const returned={reviews:[],previousFailed:0,checkDetail:{count:2,link,actual:'BLOCKED',expected:'READY',
    rule:'Equals text',version:'ff',field:'status',origin:'Read verdict',rows:[{field:'reason',value:'<probe> missing unit'}],
    exceptions:[{number:2,criterion:'Quote',feedback:'Show the total',evidence:'<probe>'}]},
    draftReader:{receipt:link,choice,label:'Check alone'}};
  const check=fixture(returned);
  await check.open();
  assert(check.get('fixApply').disabled);
  assert(!check.get('modal').markup.includes('<probe>'));
  assert(check.get('modal').markup.includes('missing unit'));
  check.type('fixNote','Keep original');
  check.get('fixPrepare').onclick();
  assert(check.get('fixDraftOnly').checked);
  const prepared=check.get('fixNote').value;
  assert(prepared.startsWith('Keep original')&&prepared.includes('missing unit')&&prepared.includes('Show the total'));
  check.get('fixPrepare').onclick();
  assert.equal(check.get('fixNote').value,prepared);
  assert.equal(check.sent.length,0);
  await check.apply();
  assert.equal(check.sent.length,1);
  assert.equal(check.sent[0].note,prepared);
  assert.equal(check.sent[0].draftReader,choice);
  assert(!check.sent[0].repeatConfirmed);
  const decline=fixture(returned);
  await decline.open();
  decline.type('fixNote','x'.repeat(3900));
  decline.get('fixPrepare').onclick();
  assert.equal(decline.get('fixNote').value.length,3900);
  assert(!decline.get('fixDraftOnly').checked);
  decline.type('fixNote','');
  decline.get('fixPrepare').onclick();
  decline.toggle('fixDraftOnly',false);
  await decline.apply();
  assert(!('draftReader' in decline.sent[0]));
  const correction={label:'Compare',criteria:3,kept:8,ticket:'for-this-check',
    record:{suppliedToAuthor:{excerpts:[{field:'Reason',text:'<untrusted>',partial:true}]},
      previousReview:{failedCriteriaForwarded:[1,2]}}};
  // The last valid JSON stays in the textarea while a number is incomplete.
  for(const destination of ['fixRevise','fixReconcile','fixKeepDraft','fixRecheck']){
    const demo=fixture({raw:'{"n":5}',out:'object',reference:false,previousFailed:0,
      revisions:0,extra:false,correction,exception:decision,recheck:true});
    let prompts=0;
    demo.env.ValueEditor={mount:()=>({problem:()=> 'Incomplete number'})};
    demo.env.confirm=msg=>{assert.match(msg,/discard/i);prompts++;return false;};
    await demo.open();
    demo.get('fixEdit').onclick();
    demo.get(destination).onclick();
    await demo.apply();
    assert.equal(prompts,1,destination);
    assert.equal(demo.sent.length,0);
    assert(demo.get('modal').open);
  }
  const comparison=fixture({...returned,correction,restoreReceipt:true});
  await comparison.open();
  assert.deepEqual(comparison.calls,['repair-preview']);
  assert(!comparison.get('modal').markup.includes('<untrusted>'));
  assert.equal(comparison.get('fixApply').textContent,'Send history & recheck');
  assert.match(comparison.get('fixGuidance').textContent,/1 model call · Same draft/);
  assert(comparison.get('fixReviseBody').hidden);
  comparison.get('fixRevise').onclick();
  comparison.type('fixNote','Private edit');
  comparison.get('fixReconcile').onclick();
  assert.equal(comparison.sent.length,0);
  await comparison.apply();
  assert.equal(comparison.sent.length,1);
  const submitted=comparison.sent[0];
  assert.equal(submitted.correction,correction.ticket);
  assert.equal(submitted.mode,'reconcile');
  assert(!submitted.extra&&!submitted.note&&!submitted.proof&&!submitted.draftReader);
  assert(!comparison.calls.includes('repair-sources'));
  const extraReader=fixture({readerCalls:1,budget:{maximum:10,used:4}});
  await extraReader.open();
  assert.match(extraReader.get('fixGuidance').textContent,/7 model calls.*1 reader.*5 checks.*pause/);
  console.log('Repair diagnosis, confirmation, proof, editing, pause and hold checks passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
