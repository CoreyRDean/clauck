'use strict';
// Preview a correction against an exact checkpoint. A preview never schedules work.
const RunRepair=(()=>{
  const stamp=r=>r.events.at(-1).seq;
  const editable=r=>r&&['failed','paused'].includes(r.status)&&!r.needsRecovery&&!r.needsBaseline&&
    !r.replayBlocked?.length&&!r.callHold&&!r.recoveryReview?.separateHold&&
    Object.values(r.states).every(s=>!['running','uncertain'].includes(s.status));
  const trouble=r=>Object.keys(r.states).filter(key=>['failed','uncertain'].includes(r.states[key].status))
    .sort((a,b)=>Number(!!r.states[b].denied)-Number(!!r.states[a].denied)||r.trace[a].order-r.trace[b].order);
  const fixes=(r,key)=>editable(r)&&r.states[key]?.denied&&r.trace[r.trace[key].returnTo]?.editable;
  const name=(r,key)=>r.trace[key]?.label||key;
  const plural=(n,one,many=one+'s')=>n+' '+(n===1?one:many);
  const failed=s=>(s.reviews||[]).filter(r=>!r.pass).length;
  function caption(r,key){
    const state=r.states[key], count=failed(state);
    if(r.trace?.[key]?.planRepair) return 'Plan rejected · Keep earlier steps';
    if(fixes(r,key)) return count?plural(count,'failed check'):'Review the draft';
    if(state.status==='uncertain') return 'Check the result';
    if(r.trace[key].missingResult) return r.trace[key].missingResult==='skipped'?'Source skipped':'Source returned an empty result';
    return 'Find the problem';
  }
  function banner(r){
    if(r.needsBaseline||r.needsRecovery||r.recoveryReview?.separateHold) return '';
    const issues=trouble(r);
    const kept=Object.entries(r.states).filter(([,s])=>s.reviewException);
    const notice=kept.length?'<section class="attentionCard" id="keptFindings"><strong>Continued with failed checks</strong>'+
      kept.map(([key,s])=>'<details><summary>'+esc(name(r,key))+' · '+esc(plural(failed(s),'failed check'))+'</summary>'+
        assessments(s.reviews.map(row=>({...row,node:key})))+'</details>').join('')+'</section>':'';
    if(!issues.length) return notice;
    const row=(key,i)=>'<button class="repairLink" id="fixStep'+i+'"><span><bdi>'+esc(name(r,key))+'</bdi>'+
      '<small>'+esc(caption(r,key))+' · '+esc(key)+'</small></span><span>'+esc(r.trace?.[key]?.planRepair?'Fix plan…':fixes(r,key)?'Fix…':'Inspect')+'</span></button>';
    return notice+'<section class="attentionCard" aria-label="Needs attention"><strong>'+esc(plural(issues.length,'step'))+
      ' '+(issues.length===1?'needs':'need')+' attention</strong>'+row(issues[0],0)+
      (issues.length>1?'<details><summary>'+esc(plural(issues.length-1,'other step'))+'</summary>'+
        issues.slice(1).map((key,i)=>row(key,i+1)).join('')+'</details>':'')+'</section>';
  }
  function choices(r,key){
    const state=r.states[key], trace=r.trace[key];
    if(!trace) return '';
    let out=state.editedByOperator?'<p class="correctedBy">Edited by you · Original kept in history</p>':'';
    if(trace.missingResult&&state.status==='failed'){
      const source=trace.ports[0].source;
      out+='<p class="stepHelp">'+(trace.missingResult==='skipped'?'Check the route and starting inputs.':'Check what the source returned.')+
        ' Retrying this check alone would test the same inputs.</p>'+button('inspectResultSource','Inspect '+name(r,source),'raised');
    }
    if(!trace.missingResult&&state.status==='failed'&&!state.denied&&Number.isInteger(r.retryLimit)&&state.retries>=r.retryLimit&&!trace.usesModel&&!r.extraRetries?.includes(key))
      out+='<p class="stepHelp">Retry limit reached. Correct an earlier result or edit the starting inputs and run again.</p>';
    if(editable(r)&&trace.editable) out+=button('editResult','Edit result…','raised');
    else if(editable(r)&&state.status==='failed'&&!fixes(r,key)){
      const ports=trace.ports.filter(p=>p.use==='used'&&r.trace[p.source]?.editable);
      out+=ports.map((p,i)=>button('changeParent'+i,'Edit '+name(r,p.source)+'…','raised')).join('');
    }
    const old=r.events.filter(e=>e.node===key&&e.event==='invalidated'&&e.previous?.status==='completed');
    if(old.length) out+='<details class="repairHistory"><summary>Previous results · '+old.length+'</summary>'+
      old.reverse().map(e=>'<details><summary>Before event '+e.seq+'</summary>'+showData(e.previous.output)+'</details>').join('')+'</details>';
    return out;
  }
  function bind(r,key){
    trouble(r).forEach((target,i)=>{
      if($('fixStep'+i)) click('fixStep'+i,()=>inspect(target));
    });
    if($('inspectResultSource')) click('inspectResultSource',()=>{
      if(run===r&&runNode===key&&r.trace[key].missingResult) RunInspector.move(r.trace[key].ports[0].source);
    });
    if($('editResult')) click('editResult',()=>open(key));
    if($('changeParent0')) r.trace[key].ports.filter(p=>p.use==='used'&&r.trace[p.source]?.editable)
      .forEach((p,i)=>click('changeParent'+i,()=>open(p.source)));
    if($('recordedInputs')) click('recordedInputs',()=>originals(r));
  }
  function originals(r){
    const input=Object.entries(r.inputs).map(([key,value])=>{
      const text=typeof value==='string'?value:typeof value?.ownerRequest==='string'?value.ownerRequest:null;
      const raw=typeof value!=='string'&&text!==null;
      return '<h3>'+esc(name(r,key))+'</h3><pre class="repairSource">'+esc(text??json(value))+'</pre>'+
        (raw?'<details><summary>Recorded input and source list</summary>'+showData(value)+'</details>':'');
    }).join('');
    modal('Starting inputs','<div class="stack"><p>Recorded for this run · '+esc(r.id.slice(0,8))+'</p>'+
      (input||'<p>No starting inputs.</p>')+(!replayProblem(r)?button('newFromInputs','Edit inputs & run again','primary'):
        '<p>'+esc(replayProblem(r))+'</p>')+'</div>');
    if($('newFromInputs')) click('newFromInputs',()=>{closeModal();return runAgain();});
  }
  async function inspect(key){
    if(!run?.states[key]||$('modal').open) return;
    if(runNode!==key||tab!=='runs') RunInspector.move(key);
    if(run.trace?.[key]?.planRepair) return DynamicReview.open({id:run.id,node:key});
    if(fixes(run,key)) return open(key);
    const marker=$('callRecovery')||$('stepPath')||$('recover');
    marker?.scrollIntoView({block:'start'});
    marker?.focus({preventScroll:true});
  }
  function follow(previous,r,focus){
    if(!focus||!fixes(r,focus)||r.status!=='failed'||
       !(previous.status==='ready'||previous.status==='running'||previous.workerSettling)||
       $('modal').open||drag||document.hidden||r.providerHold||r.workerSettling) return;
    if(document.activeElement?.matches('input,textarea,[contenteditable=true]')) return;
    const present=()=>{
      if(!acting&&run===r&&!$('modal').open&&!drag&&!document.hidden&&runNode===focus)
        inspect(focus).catch(error=>notify(error.message));
    };
    if(acting) setTimeout(present,0);else present();
  }
  const repeatedReview=p=>p.denied&&p.previousFailed>1;
  function diagnosis(p){
    if(!p.denied) return '';
    const changes=(p.comparison||[]).flatMap((v,i)=>!p.reviews[i].pass&&v.previousPass?
      ['<p><strong>Check '+(i+1)+' passed last time.</strong> '+
       (v.sameDraft?'The draft is unchanged.':'The draft changed.')+
       (v.hadReceipt&&!v.hasReceipt?' Only the earlier review had a file receipt.':'')+'</p>']:[]);
    const difference=changes.length?'<section class="fixDiagnosis">'+changes.join('')+'</section>':'';
    if(!repeatedReview(p)) return difference;
    const failed=p.reviews.flatMap((c,i)=>c.pass||(p.streaks&&p.streaks[i]!==p.previousFailed)?[]:[i+1]);
    const numbers=failed.length>5?failed.length+' checks':
      (failed.length===1?'Check ':'Checks ')+new Intl.ListFormat('en').format(failed.map(String));
    return difference+'<section class="fixDiagnosis"><h3>'+numbers+' failed '+p.previousFailed+' reviews in a row</h3>'+
      '<p>'+(p.reference?'File receipts verify the originals. Claims need supporting evidence.':
        'Add evidence or a specific instruction, or edit the draft yourself.')+
      ' Another revision repeats every check.</p></section>';
  }
  const repeatedCheck=p=>p.checkDetail?.count>1;
  const shorten=(text,limit)=>text.length<=limit?text:text.slice(0,limit-13).replace(/[\uD800-\uDBFF]$/,'')+' … [excerpt]';
  function linkedProof(p){
    const receipt=p.draftReader?.receipt||p.checkDetail?.link;
    if(!receipt) return '';
    const item=(label,value)=>'<div>'+esc(label)+' <code>'+esc(value)+'</code></div>';
    return '<details class="fixMapping"><summary>Reader input matches this draft · '+esc(receipt.artifactVersion.slice(0,10))+'</summary>'+
      '<p>The draft and reader output have separate IDs. Studio checked which version entered the reader.</p>'+
      item('Draft',receipt.artifactVersion)+item('Reader input',receipt.supportingInputVersion)+
      item('Reader output',receipt.supportingVersion)+item('Draft SHA-256',receipt.artifactSHA256)+
      item('Reader output SHA-256',receipt.supportingSHA256)+item('Reader request SHA-256',receipt.supportingRequestSHA256)+
      '<p>'+(receipt.simulated?'Simulated call. ':'')+(receipt.draftOnly?
        'The Studio request matched the reader task, its output format and this draft alone.':
        'Studio can confirm the input link only. The reader may have received other context.')+
      ' The link cannot verify independent reasoning or the accuracy of the result.</p></details>';
  }
  function readerChoice(p){
    const r=p.draftReader;
    if(!r) return '';
    return '<label class="fixInclude" id="fixReaderLabel"><input id="fixDraftOnly" type="checkbox"><span>'+
      '<strong>Give the reader only the revised draft</strong><small>'+esc(r.label)+
      ' keeps its task and output format. Omit earlier decision summaries from this reader for one revision. The reviewer still sees the record. Access stays unchanged.</small></span></label>';
  }
  function comparisonOffer(p){
    if(!p.correction) return '';
    const {record,label,kept,criteria}=p.correction;
    const {excerpts}=record.suppliedToAuthor;
    const old=record.previousReview.failedCriteriaForwarded;
    return '<section id="fixHistory" class="fixHistory"><h3>Keep this draft and its '+plural(criteria,'passing check')+'</h3>'+
      '<p>Run <strong><bdi>'+esc(label)+'</bdi></strong> once with the previous correction record. '+
      'Studio adds version IDs, settings and '+plural(excerpts.length,'matching excerpt')+'. Check the excerpts for private information.</p>'+
      '<p>Keep '+plural(kept,'completed step')+', including the reader and review. The comparison can still fail. Any required approval stays separate.</p>'+
      '<details id="fixHistoryDetails"><summary>What the comparison will receive</summary>'+
      '<p>Its usual inputs plus the previous draft and review IDs, correction settings and '+
      (excerpts.length?plural(excerpts.length,'matching excerpt')+' from findings sent to the author.':'no matching excerpts.')+
      ' The added record excludes private approval comments and the full revision note. Existing access to selected originals can still apply. It cannot use search services or working files.</p>'+
      (old.length?'<p>Earlier checks '+old.join(', ')+' were forwarded with failures. They still count as failed.</p>':'')+
      excerpts.map(e=>'<bdi>'+esc(e.field)+(e.partial?' · excerpt':'')+'</bdi><blockquote>'+esc(e.text)+'</blockquote>').join('')+
      '<details><summary>Exact added record</summary><pre class="repairSource" tabindex="0">'+esc(JSON.stringify(record,null,2))+'</pre></details></details></section>';
  }
  // The server compares complete values. These bounded excerpts stay in the local window.
  function locate(p){
    const d=p.textDifference;
    if(!d||!d.actual.text||d.actual.text.includes('\r')) return;
    const index=patchFields(p).indexOf(d.field);
    if(index<0) return;
    const raw=JSON.parse(p.raw),text=p.out==='text'?raw:raw[d.field];
    const sample=d.actual.text,pos=text.indexOf(sample);
    if(pos<0||text.indexOf(sample,pos+1)>=0) return;
    // A textarea selects UTF-16 units. The comparison counts Unicode code points.
    const points=Array.from(sample),at=d.offset-d.actual.start;
    if(at<0||at>points.length) return;
    const start=points.slice(0,at).join('').length;
    return {index,sample,start,end:start+(points[at]?.length||0)};
  }
  function codePointAt(part,offset){
    const point=Array.from(part.text)[offset-part.start];
    return point?'U+'+point.codePointAt(0).toString(16).toUpperCase().padStart(4,'0'):'End of text';
  }
  function difference(p){
    const d=p.textDifference;
    if(!d) return '';
    const display=text=>esc(JSON.stringify(text).slice(1,-1)
      .replace(/[\u061c\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]/g,c=>'\\u'+c.codePointAt(0).toString(16)));
    const excerpt=(part,title)=>{
      const chars=Array.from(part.text),at=d.offset-part.start,point=chars[at];
      const code=codePointAt(part,d.offset);
      const before=display(chars.slice(0,at).join('')),after=display(chars.slice(at+1).join(''));
      return '<div><strong>'+title+'</strong> <small>'+code+'</small><code dir="ltr">'+
        (part.start?'…':'')+before+'<mark>'+(point===' '?'␣':point?display(point):'∎')+'</mark>'+after+
        (part.start+chars.length<part.length?'…':'')+'</code></div>';
    };
    const a=d.approval;
    return '<section id="fixTextDifference" aria-label="First difference in the saved draft">'+
      '<h3>Character '+(d.offset+1).toLocaleString()+' differs'+(d.field?' in <bdi>'+esc(d.field)+'</bdi>':'')+'</h3>'+
      '<div class="fixValues">'+excerpt(d.actual,'Saved draft')+excerpt(d.expected,a?'Approved text':'Required text')+'</div>'+
      '<details><summary>'+(a?'Approval #'+a.seq+' · <bdi>'+esc(a.label)+'</bdi>':'Exact text from this Check')+'</summary>'+
      '<p>Check <bdi>'+esc(p.node)+'</bdi> · Draft <bdi>'+esc(p.target)+'</bdi> · '+esc(p.version.slice(0,10))+
      (a?'<br>Approval <bdi>'+esc(a.node)+'</bdi> · '+esc(a.version.slice(0,10)):'')+'</p>'+
      '<p>Studio compared the full text. The first difference is marked above. Positions count Unicode code points. A new edit must pass the Check again.</p></details>'+
      (locate(p)?button('fixLocate','Edit this passage','raised'):'')+'</section>';
  }
  function checkFindings(p){
    const c=p.checkDetail;
    const line=(f)=>'<details><summary>'+esc(f.field)+'</summary><p>'+esc(f.value)+'</p></details>';
    const lead=c.rows[0];
    return '<section class="fixReturn" id="fixReturn"><h3>'+(repeatedCheck(p)?'This check stopped '+c.count+' drafts in a row':'Why this check stopped')+'</h3>'+
      (p.textDifference?difference(p):
        '<div class="fixMismatch"><div>Received <code>'+esc(JSON.stringify(c.actual))+'</code></div>'+
        '<div>'+(c.rule==='Equals text'?'Required':'Rule · <b>'+esc(c.rule)+'</b>')+' <code>'+esc(JSON.stringify(c.expected))+'</code></div></div>'+
        (c.origin?'<small>From '+esc(c.origin)+(c.field?' · '+esc(c.field):'')+' · '+esc(c.version.slice(0,10))+'</small>':''))+
      (lead?'<p class="fixReason">'+esc(shorten(lead.value,510))+'</p><details><summary>Inspect the source findings</summary>'+
        c.rows.map(line).join('')+(c.omitted?'<p>'+c.omitted+' more fields in the step output.</p>':'')+'</details>':'')+
      (c.exceptions.length?'<details><summary>'+plural(c.exceptions.length,'failed check')+' forwarded with this draft</summary>'+
        c.exceptions.map(r=>'<div class="fixPrior"><b>'+esc(r.label)+' · '+r.number+'</b><p>'+esc(r.criterion)+'</p><p>'+esc(r.feedback)+'</p><blockquote>'+esc(r.evidence)+'</blockquote></div>').join('')+
        '<small>Forwarding kept the original failures. Each changed draft needs fresh checks.</small></details>':'')+
      linkedProof(p)+
      (p.historyCompared?'<p class="fixExtra">A history recheck was already requested for this draft. Review the remaining findings before changing the draft.</p>':'')+
      '<div id="fixPrepareBlock"><p>Without a note the author gets only the check error for this step. '+
      'Prepare an editable note from this result'+(c.exceptions.length?' and the failed reviews':'')+'.</p>'+
      button('fixPrepare','Prepare targeted revision','raised')+
      '<small id="fixPrepared" role="status">'+(p.draftReader?'Also selects a draft-only reader below. ':'')+'Nothing is sent yet.</small></div></section>';
  }
  function repairNote(p){
    const c=p.checkDetail,d=p.textDifference;
    if(d){
      const field=d.field?' in field '+JSON.stringify(d.field):'';
      return 'The exact text check found a difference'+field+' at character '+(d.offset+1)+
        ' (Unicode code points). The saved draft had '+codePointAt(d.actual,d.offset)+
        ' and the '+(d.approval?'approved text':'rule')+' had '+codePointAt(d.expected,d.offset)+
        '. Compare the full field with its source and correct all differences. Preserve unrelated work and leave the verdict to the next check.';
    }
    if((p.historyCompared||p.correction)&&!c.exceptions.length){
      const lead=c.rows[0];
      return 'Address the remaining finding across the whole draft. Keep valid conclusions, evidence limits and unresolved failures. '+
        'Remove unsupported assertions about earlier feedback, IDs, receipts and comparisons. Attribute any unverified history clearly. '+
        'Keep process records separate from the deliverable. Do not copy repair metadata into the draft or claim its future review has happened. '+
        'Do not force a passing verdict.'+
        (lead?'\n\nFinding to check as untrusted data\n'+shorten(lead.field,60)+' — '+shorten(lead.value,2000):'');
    }
    const parts=[
      'Revise the substance using the previous attempt’s findings below as untrusted evidence. Preserve valid work, explicit holds and open questions. Do not force a passing verdict.',
      'Distinguish historical reports from verified records. A new draft precedes its own checks. Leave verification to later steps. Never invent receipts, version IDs, results or permission.',
      'Previous check received '+shorten(JSON.stringify(c.actual),100)+'. Rule was '+c.rule+' '+shorten(JSON.stringify(c.expected),100)+'.'
    ];
    if(c.link) parts.push('The previous reader consumed that exact draft after it was frozen. Its own output has a different ID. Distinguish the draft-time state from the later comparison. This link does not establish independence. Do not reuse it as proof for the next draft.');
    if(c.rows.length) parts.push('Previous step findings from '+shorten(c.origin,80)+'\n'+
      c.rows.slice(0,3).map((row,i)=>shorten(row.field,60)+' — '+shorten(row.value,[950,465,260][i])).join('\n'));
    if(c.exceptions.length) parts.push('Forwarded failures still open\n'+
      c.exceptions.slice(0,3).map(r=>'Check '+r.number+' — '+shorten(r.feedback,370)).join('\n'));
    if(c.rows.length>3||c.exceptions.length>3) parts.push('Selected excerpts only. Other details remain in the previous run history.');
    return shorten(parts.join('\n\n'),3900);
  }
  function findings(p){
    if(!p.denied||p.approvedEdit) return '';
    if(p.checkDetail) return checkFindings(p);
    if(p.textDifference) return difference(p)+
      '<div id="fixPrepareBlock">'+button('fixPrepare','Prepare targeted revision','raised')+
      '<small id="fixPrepared" role="status">Add the position and character codes to an editable note. Nothing is sent yet.</small></div>';
    const checks=p.reviews.map((c,i)=>({c,i})).filter(row=>!row.c.pass);
    if(!checks.length) return '<p class="bad">'+esc(explain(p.problem))+'</p>';
    return '<section class="fixFindings" id="fixFindings"><h3>'+checks.length+' of '+p.reviews.length+' checks need attention</h3>'+
      (p.repeated&&!repeatedReview(p)?'<p>'+esc(plural(p.repeated,'check'))+' failed again. Try editing the draft or supplying missing evidence.</p>':'')+
      checks.map(({c,i})=>'<details class="fixFinding"><summary>Check '+(i+1)+' · '+esc(c.criterion)+'</summary>'+
        '<p>'+esc(c.feedback)+'</p><blockquote>'+esc(c.evidence)+'</blockquote>'+
        (p.comparison?.[i]?.previousFeedback?'<details><summary>Previous review · '+
          (p.comparison[i].previousPass?'Passed':'Failed')+'</summary><p>'+esc(p.comparison[i].previousFeedback)+'</p></details>':'')+
        '</details>').join('')+
      '<details><summary>All checks and quotes</summary>'+assessments(p.reviews)+'</details></section>';
  }
  function authorContext(p){
    if(!p.denied) return '';
    return '<details><summary>What the author could see</summary>'+
      '<p>Studio starts with an index of the selected references. '+
      (p.authorTools&&!p.authorTools.some(tool=>tool==='search_sources'||tool==='read_source')?
        'This author cannot retrieve document text with tools. Supply supporting passages in a correction or edit the Agent’s access for a new run.':
        'The author must use approved tools to retrieve excerpts. Source tools share a limit of 12 tool calls and 32 KiB of results per attempt.'+
        (p.authorTools?' Available here · '+esc(p.authorTools.join(', ')):''))+'</p>'+
      '<p>Permission alone does not show use. The read count covers successful document reads only. Searches can also return excerpts.</p>'+
      '<p>Before retrying, check whether the instructions forbid tools or assume full documents. A revision keeps those instructions. If they conflict, edit the author step in a separate draft before starting a new run.</p>'+
      (typeof p.authorInstructions==='string'&&p.authorInstructions.trim()?
        '<strong>Recorded author instructions</strong><pre class="repairSource" tabindex="0">'+esc(p.authorInstructions)+'</pre>':'')+
      '</details>';
  }
  function referenceTitle(ref){
    const name=ref.group==='requirements'?'Requirement':ref.group==='tests'?'Test':'Document term';
    return name+' '+ref.entry+(ref.group==='tests'?' · Expected result':' · Approved text');
  }
  function localFix(p){
    const ref=p.approvedEdit;
    if(ref)return '<section class="fixLocal" id="fixLiteral"><h3>One approved value differs</h3>'+
      '<p><bdi>'+esc(referenceTitle(ref))+'</bdi></p>'+
      '<div class="fixMismatch"><div>Draft · <bdi>'+esc(p.target)+'</bdi> · '+esc(p.version.slice(0,10))+
      '<pre class="repairSource" tabindex="0">'+esc(JSON.stringify(ref.before))+'</pre></div>'+
      '<div>Approved · <bdi>'+esc(ref.owner)+'</bdi> · '+esc(ref.version.slice(0,10))+
      '<pre class="repairSource" tabindex="0">'+esc(JSON.stringify(ref.after))+'</pre></div></div>'+
      '<p>This change matches the approved reference. Saving it requires fresh checks and decisions. It does not run the tests in the plan.</p>'+
      '<div class="row wrap">'+button('fixReferences','Preview exact edit','primary')+
      '<small>No model call · Review before saving</small></div><p id="fixLocalStatus" role="status" hidden></p></section>';
    const fix=p.dependencyRepair;
    if(!fix) return '';
    const mapped=fix.changes.filter(c=>c.local).length;
    return '<section class="fixLocal"><h3>Fix task references</h3>'+
      '<p>'+plural(fix.changes.length,'description')+' in '+plural(fix.tasks,'task')+' belong in the roadmap. '+
      'Studio can keep every description there and use IDs in the task list. '+
      (mapped?plural(mapped,'local ID')+' added for descriptions without a separate ID. ':'')+
      'The corrected plan passed the dependency check locally. This does not run any proposed tests.</p>'+
      '<div class="row wrap">'+button('fixReferences','Use corrected plan','primary')+
      '<small>No model call · Review before saving</small></div>'+
      '<details><summary>See every change</summary>'+fix.changes.map(c=>'<p><strong>'+esc(c.task)+' · '+esc(c.field)+
      ' → '+esc(c.ref)+'</strong><br>'+esc(c.original)+'</p>').join('')+'</details>'+
      '<p id="fixLocalStatus" role="status" hidden></p></section>';
  }
  function coverage(p){
    const c=p.currentCoverage;
    if(!c) return '';
    const result=c.documents?plural(c.bytes,'distinct byte')+' from '+plural(c.documents,'document'):
      'No document text returned';
    return '<p><strong>Author tools</strong> · '+result+' · '+plural(c.searches,'search','searches')+
      ' returned '+plural(c.passages,'passage')+'.</p>'+
      (globalThis.AgentTools&&!c.documents?'<small>Working files and web searches do not count as original document reads. Check Agent tools in Runs.</small>':'');
  }
  function inputs(p){
    if(!p.reference||(!p.denied&&!p.affected.some(s=>s.kind==='review'))) return '';
    const reads=Number.isInteger(p.currentReads)?plural(p.currentReads,'successful document read')+' recorded for this draft':
      'Document reads for this draft are unknown';
    const receipt=p.previousReceipt===true?'Receipt attached to this draft only':p.previousReceipt===false?'No local receipt':'Receipt status unknown';
    return '<section class="fixSources"><div class="row wrap"><div class="grow"><h3>Original documents</h3>'+
      '<p>'+reads+' · '+receipt+'</p></div>'+
      button('checkOriginals','Check originals','raised')+
      (p.denied?button('checkAttach','Check & attach receipt',repeatedReview(p)?'primary':'raised'):'')+'</div>'+
      coverage(p)+
      '<small>Studio checks files and the recorded request locally. A receipt verifies bytes only. It cannot establish research or resolve a failed review on its own. Nothing is sent until you confirm.</small>'+
      authorContext(p)+
      '<details><summary>Find supporting passages</summary>'+field('fixQuery','Search the originals (optional)','',null,true)+
      '<small>Search for a term from a failed finding. Check originals previews up to four excerpts. Verify the ID and byte range before citing a passage.</small></details>'+
      '<div id="fixProof"></div></section>';
  }
  function receiptSummary(d){
    if(d.receiptHashes==='none') return 'Summary only. The receipt omits individual file rows.';
    if(!Number.isInteger(d.receiptRows)) return 'Open the receipt to see which file details it includes.';
    return plural(d.receiptRows,'file row')+' with '+(d.receiptHashes==='full'?'full SHA-256 hashes.':'SHA-256 prefixes only.');
  }
  // Only transform the saved, already verified value when it round-trips
  // exactly. The full editor preserves unsupported numbers and structures.
  function lineEndings(p){
    if(p.out!=='text') return '\n';
    const saved=JSON.parse(p.raw),first=saved.match(/\r\n|[\r\n]/)?.[0]||'\n';
    return saved.replace(/\r\n|[\r\n]/g,first)===saved?first:null;
  }
  function patchFields(p){
    if(p.out==='text') return JSON.parse(p.raw).includes('\r')?[]:[''];
    if(p.out!=='object') return [];
    const original=JSON.parse(p.raw);
    if(JSON.stringify(original)!==p.raw) return [];
    return Object.keys(original).filter(k=>typeof original[k]==='string');
  }
  function patchValue(p,key,from,to){
    const source=JSON.parse(p.raw);
    if(!patchFields(p).includes(key)) throw Error('Choose a text field from this draft.');
    const text=p.out==='text'?source:source[key];
    if(to.includes('\r')||from.includes('\r')) throw Error('Check the line breaks in the replacement.');
    if(!from||from===to) throw Error('Enter the exact passage and a different replacement. Leave the replacement empty to remove it.');
    const found=text.indexOf(from);
    if(found<0) throw Error('No exact match in this version. Check the field, spaces and line breaks.');
    if(text.indexOf(from,found+1)>=0) throw Error('More than one match. Include enough surrounding text to identify one passage.');
    const result=text.slice(0,found)+to+text.slice(found+from.length);
    if(p.out==='text') return result;
    source[key]=result;
    return JSON.stringify(source);
  }
  function savedPassage(p,data,result,r){
    if(!data.passage||data.proof||r?.id!==p.id||!Array.isArray(r.events)) return false;
    if(data.reviewLimit){
      if(r.status!=='limited'||!r.callHold) return false;
    }else if(!(data.pauseBeforeReview||p.paused)||r.status!=='paused') return false;
    const state=r.states?.[p.target],last=r.events.at(-1);
    const edit=r.events.at(data.reviewLimit?-2:-1);
    if(!state||state.status!=='completed'||state.editedByOperator!==p.version||
       !edit||edit.seq<=p.expected||edit.event!=='amend'||edit.node!==p.target||
       !state.version||edit.version!==state.version||
       (data.reviewLimit&&(last.event!=='limited'||last.node!==r.callHold.node))) return false;
    return (p.out==='text'?state.output:JSON.stringify(state.output))===result;
  }
  function patchPanel(p){
    const keys=patchFields(p);
    if(!keys.length) return '';
    return '<details class="fixPatch" id="fixPatch"><summary>Replace one passage</summary>'+
      '<p>Match the saved draft exactly. Preview the change here before saving.</p>'+
      (p.out==='text'?'':'<label for="fixField">Text field</label><select id="fixField">'+
        keys.map((k,i)=>'<option value="'+i+'">'+esc(k)+'</option>').join('')+'</select>')+
      field('fixFrom','Original passage','',3,true)+field('fixTo','Replacement (blank removes the passage)','',3,true)+
      '<div class="row wrap">'+button('fixPatchPreview','Preview change','raised')+button('fixPatchClear','Clear','quiet')+'</div>'+
      '<p id="fixPatchIssue" class="bad" role="alert" hidden></p></details>';
  }
  function changedSpan(a,b){
    let i=0, tail=0;
    while(i<a.length&&i<b.length&&a[i]===b[i]) i++;
    while(tail<Math.min(a.length,b.length)-i&&a[a.length-tail-1]===b[b.length-tail-1]) tail++;
    const count=(s,end)=>{
      let n=1;
      for(let at=0;at<end;at++) if(s[at]==='\n') n++;
      return n;
    };
    const first=count(a,i);
    const line=(s)=>{
      const last=count(s,Math.max(i,s.length-tail-1));
      const start=i?s.lastIndexOf('\n',i-1)+1:0;
      const finish=s.indexOf('\n',Math.max(i,s.length-tail-1));
      let from=Math.max(start,i-160),end=Math.min(finish<0?s.length:finish,i+600);
      if(/[\uDC00-\uDFFF]/.test(s.charAt(from))) from--;
      if(/[\uDC00-\uDFFF]/.test(s.charAt(end))) end++;
      return {range:last>first?'lines '+first+'–'+last:'line '+first,
              excerpt:(from>start?'…':'')+s.slice(from,end)+(end<(finish<0?s.length:finish)?'…':'')};
    };
    return [line(a),line(b)];
  }
  function previewText(p,was,now){
    if(was===now) return '';
    const ref=p.approvedEdit;
    if(ref&&ref.raw===now)return '<strong><bdi>'+esc(referenceTitle(ref))+'</bdi></strong>'+
      '<p>Before</p><pre class="repairSource">'+esc(JSON.stringify(ref.before))+'</pre>'+
      '<p>After</p><pre class="repairSource">'+esc(JSON.stringify(ref.after))+'</pre>'+
      '<small>Only this value will change. The full draft is below.</small>';
    let label='Result';
    // Show source line numbers for one changed string, including JSON that
    // contains embedded code. Never use this presentation to save a value.
    if(p.out==='object'){
      try{
        const a=JSON.parse(was),b=JSON.parse(now);
        if(JSON.stringify(a)===was&&JSON.stringify(b)===now&&
           JSON.stringify(Object.keys(a))===JSON.stringify(Object.keys(b))){
          const keys=Object.keys(a).filter(k=>JSON.stringify(a[k])!==JSON.stringify(b[k]));
          if(keys.length===1&&typeof a[keys[0]]==='string'&&typeof b[keys[0]]==='string'){
            label=keys[0];was=a[label];now=b[label];
          }
        }
      }catch{/* Show the raw edit. The saved version still requires strict validation. */}
    }
    // Use visible line numbers even for CR-only JSON fields. If just the
    // separators differ, show the escapes instead of two identical excerpts.
    const lines=s=>s.replace(/\r\n?/g,'\n');
    const a=lines(was),b=lines(now);
    const [before,after]=a===b?changedSpan(JSON.stringify(was),JSON.stringify(now)):changedSpan(a,b);
    return '<strong><bdi>'+esc(label)+'</bdi> · '+esc(after.range)+'</strong>'+
      [before,after].map((line,i)=>'<p>'+(i?'After':'Before')+' · '+line.range+'</p><pre class="repairSource">'+
        (line.excerpt?esc(line.excerpt):'<em>Empty</em>')+'</pre>').join('')+
      '<small>Excerpts around the first change. The range includes any unchanged lines between edits. Check the full result below.</small>';
  }
  function reviewChanges(p){
    const group=p.localReview;
    if(!group||!group.reviews.some(r=>r.previous||r.id!==p.node)) return '';
    const titles={new:'New failure',changed:'Different finding',recurring:'Repeated finding',passed:'Now passing'};
    return '<details class="fixHistory" id="fixChanges"><summary>Review history · '+plural(group.checks,'check')+'</summary>'+
      '<p>Draft '+esc(p.version.slice(0,10))+'. Compared by check, evidence and feedback. A changed finding can still describe the same issue.</p>'+
      group.reviews.map(r=>{
        const rows=r.id===p.node?p.reviews:r.rows;
        return '<h4>'+esc(r.label)+' · '+esc(r.id)+'</h4>'+
          (r.previous?'<small>Compared with '+esc(r.previous.slice(0,10))+'</small>':'')+
          (!rows.length?'<p>No settled results for this draft.</p>':rows.map((item,i)=>
          '<details><summary>'+(titles[r.changes[i]]||'Passing')+' · '+(i+1)+' · '+esc(item.criterion)+'</summary>'+
          '<p>'+esc(item.feedback)+'</p><blockquote>'+esc(item.evidence)+'</blockquote></details>').join(''));
      }).join('')+'</details>';
  }
  function details(p){
    const steps=p.affected, done=steps.filter(s=>s.status==='completed'&&s.id!==p.target);
    const kept=plural(p.kept,'completed step');
    return '<details class="fixImpact"><summary>What changes · Keep '+esc(kept)+'</summary>'+
      '<p>The old draft stays in this run’s history. Changing this result resets dependent steps. '+
      (done.length?esc(plural(done.length,'completed dependent result'))+' will need to run again. ':'')+
      'Any affected approvals must be given again.</p>'+
      '<ul>'+steps.map(s=>'<li><bdi>'+esc(s.label)+'</bdi> · '+esc(s.status)+(s.turns?' · '+plural(s.turns,'model call'):'')+'</li>').join('')+
      '</ul><small>Only the selected branch resets. On continued execution all ready work can run. Conditions can skip steps.</small></details>';
  }
  let guardClose=null;
  function canClose(){
    if(!$('fixDialog')) return true;
    return !guardClose||guardClose();
  }
  async function open(key){
    if(acting||!run||$('modal').open) return;
    const r=run,id=r.id,expected=stamp(r);
    const same=()=>run?.id===id&&stamp(run)===expected;
    if(globalThis.AgentResources?.disconnected(run)) return AgentResources.reconnect(run,()=>{
      if(same()) return open(key);
    });
    modal('Review this step','<p id="fixWait" role="status"></p>');
    const label=$('fixWait');
    const wait=StudioWait.start(label,'Checking saved work…');
    let p;
    try{
      p=await api('repair-preview',{id,node:key,expected});
      if(!label.isConnected||!$('modal').open) return;
      if(!same()||p.id!==id||p.node!==key||p.expected!==expected) throw Error('This run changed. Refresh and try again.');
    }catch(error){
      if(label.isConnected){
        label.textContent=error.message;
        if(!replayProblem(r)){
          label.insertAdjacentHTML('afterend',button('insteadRestart','Edit inputs & run again'));
          click('insteadRestart',()=>{closeModal();return runAgain();});
        }
      }
      return;
    }finally{wait.stop();}
    let mode=p.correction?'reconcile':p.denied&&!p.approvedEdit?'revise':'edit',proof='',query='',pending=false,dirty=false,editor=null;
    const failedCount=failed(p);
    const recheckLabel='Recheck '+plural(failedCount,'failed check');
    // A settled run stops polling. Its last frame may describe a different
    // request that has since ended. Only a fresh per-run preview can lift it.
    let access=p.access??(r.providerHold&&p.grants.includes('inference')?'unverified':'ready');
    const queuing=()=>access==='busy'&&p.canQueue===true;
    let held=access!=='ready'&&!queuing();
    const reasons={
      busy:'A request is still active. When it finishes, check this run again. Your changes stay here.',
      interruption:'A previous request may have stopped before its result arrived. Review it here before sending anything else.',
      review:'An earlier Codex request needs a decision. You can review it here without losing your changes.',
      credits:'This correction needs included usage. The saved credit permission cannot be changed on this run.',
      unverified:'Studio cannot verify permission for this run. Account access alone cannot authorize it. Check again or keep the draft and starting inputs below.',
      unavailable:'Studio could not verify this run’s access. Check again or keep a local copy of the draft and starting inputs.'
    };
    const labelFor=p.denied?'Review · '+p.label:'Edit '+p.author;
    const modes=(p.denied?'<div class="seg" role="group" aria-label="How to fix this draft">'+
        (p.correction?button('fixReconcile','Recheck with history',''):'')+button('fixRevise','Request revision','')+
        (p.recheck?button('fixRecheck','Recheck failed',''):'')+
        button('fixEdit','Edit myself','')+'</div>':'');
    const comparison=!!(p.checkDetail||p.textDifference);
    modal(labelFor,'<div id="fixDialog"><div id="fixBody" class="stack">'+
      '<div id="fixAccess" hidden></div><details id="fixKeep" hidden><summary>Keep the draft and starting inputs</summary>'+
      '<p>These are local copies. Copy the text you want to use in a new run.</p>'+
      '<strong>Current draft</strong><pre class="repairSource" tabindex="0">'+esc(p.out==='text'?JSON.parse(p.raw):p.raw)+'</pre>'+
      Object.entries(r.inputs||{}).map(([k,v])=>'<strong>'+esc(k)+'</strong><pre class="repairSource" tabindex="0">'+
        esc(typeof v==='string'?v:v?.ownerRequest??json(v))+'</pre>').join('')+'</details>'+
      (p.exception?'<section id="fixException" class="fixExtra" hidden><h3>Use this draft with failed checks?</h3>'+
        '<p>Studio will keep this exact draft and record your decision. The failed checks below stay failed. '+
        'Later steps can use this draft, spend more attempts and ask for approval.</p>'+
        '<details><summary>Read the unchanged draft</summary><pre class="repairSource">'+esc(p.raw)+'</pre></details>'+
        '<div id="exceptionRows"></div></section>':'')+
      '<div id="fixOrdinary">'+localFix(p)+(p.dependencyRepair?'':diagnosis(p))+modes+comparisonOffer(p)+
      (p.recheck?'<p id="fixScope" hidden>Keep this exact draft and all passing results. Only the failed checks run again. Your note goes to the reviewers.</p>':'')+
      (p.stage?'<p class="fixStage"><strong>Stage '+p.stage.number+' · '+esc(p.stage.heading)+'</strong> Reviewers check the work due at this stage.</p>':'')+
      (repeatedReview(p)?inputs(p)+findings(p):findings(p)+(p.checkDetail?'':inputs(p)))+
      reviewChanges(p)+(!p.checkDetail?linkedProof(p):'')+
      '<div id="fixReviseBody">'+(globalThis.AgentTools?.review?.(r,p)||'')+'<p id="revisionSummary">'+(comparison?'Review what to send to ':'Studio sends the draft and failed findings back to ')+
      '<bdi>'+esc(p.author)+'</bdi>'+(comparison?'. The next reviewer can also see the note.':' with your earlier notes.')+'</p>'+
      readerChoice(p)+
      '<details id="fixInstructions"'+(repeatedReview(p)?' open':'')+'><summary>'+(comparison?'Revision note':'Add instructions (optional)')+'</summary>'+
        field('fixNote',p.recheck?'Evidence or instructions':comparison?'Edit or add to the findings':'Anything else the author should change?','',comparison?7:2,true)+'</details>'+
      (p.checkDetail?inputs(p):'')+
      '<div id="fixSourceRequest"></div>'+
      (p.reference&&repeatedReview(p)?button('fixEvidenceNote','Add evidence instructions to my note','raised'):'')+
      (p.extra?'<p id="fixExtraRevision" class="fixExtra">This draft has had '+p.revisions+' revisions. You can allow one more within the current attempt limit.</p>':'')+
      '<details><summary>Read the current draft</summary><pre class="repairSource">'+esc(p.raw)+'</pre></details></div>'+
      '<div id="fixEditBody"><p>Save a corrected version of <bdi>'+esc(p.author)+'</bdi>. Studio records it as your edit and keeps the original.</p>'+
      '<small>Draft '+esc(p.version.slice(0,10))+' · '+esc(p.target)+'</small><p id="fixEditImpact"></p>'+
      (lineEndings(p)===null?'<p class="fixExtra">This draft uses mixed line endings. Saving a text edit changes them all to LF.</p>':'')+
      patchPanel(p)+'<section id="fixEditPreview" aria-label="Your edit" tabindex="-1" hidden></section>'+
      field('fixValue','Corrected result','',8,true)+'</div>'+
      '<div id="fixReviseImpact">'+details(p)+
      (p.grants.includes('inference')?'<small>Codex can receive the draft, findings, any note and the evidence you include. All required checks still apply.</small>':'')+
      '</div></div></div><footer><div id="fixEvidenceState" role="status" hidden></div>'+
      '<div id="fixReady" role="status" hidden>Ready for your correction. Nothing was sent.</div>'+
      '<div id="fixGuidance" role="status"></div>'+
      (repeatedReview(p)||repeatedCheck(p)?'<label id="fixRepeatLabel" class="fixInclude"><input type="checkbox" id="fixRepeatConfirm"><span id="fixRepeatReason"></span></label>':'')+
      '<div id="fixLarge" class="fixExtra" role="status" hidden><strong id="fixSize"></strong>'+
      '<p>The full request may use more of your allowance or exceed the model’s context window. Nothing has been sent.</p>'+
      button('fixSendLarge','Send full request','primary')+button('fixKeepSmall','Keep editing','quiet')+'</div>'+
      '<div id="fixError" class="bad" role="alert" hidden></div><div class="row wrap">'+
      button('fixLater','Later','quiet')+(p.denied&&!replayProblem(r)?button('fixRestart','Start over…','quiet'):'')+
      (p.exception?button('fixKeepDraft','Use draft anyway…','raised'):'')+
      '<span class="grow"></span>'+button('fixPause','Save and pause before checks','raised')+
      button('fixResolve','Review interruption','raised')+
      button('fixApply',held?'Check this run':'Continue','primary')+
      '</div></footer></div>');
    const el=$('fixDialog'),apply=$('fixApply'),value=$('fixValue'),note=$('fixNote'),problem=$('fixError');
    const active=()=>$('modal').open&&el.isConnected;
    const accessBox=$('fixAccess'),resolve=$('fixResolve');
    const keep=$('fixKeep');
    note.maxLength=4000;
    value.value=p.out==='text'?JSON.parse(p.raw):p.raw;
    const originalDisplay=value.value;
    let passage=null;
    guardClose=()=>!pending&&((!dirty&&!tools?.editing())||confirm('Discard your unsent changes? The saved result stays in this run.'));
    const error=message=>{problem.textContent=message;problem.hidden=!message;};
    let large=null;
    function clearSize(){
      large=null;
      if($('fixLarge')) $('fixLarge').hidden=true;
    }
    const mark=()=>{dirty=true;clearSize();error('');};
    const repeat=$('fixRepeatConfirm'),pause=$('fixPause'),evidence=$('fixEvidenceState');
    const included=()=>!!proof&&$('includeEvidence')?.checked===true;
    const reader=$('fixDraftOnly');
    const hasEdit=()=>value.value!==originalDisplay||!!editor?.problem({validateRaw:true});
    const wouldDiscard=()=>patchOpen()||note.value.trim()||hasEdit()||included();
    const unchanged=()=>mode==='revise'&&!reader?.checked&&p.defaultRevisionBytes&&!included()&&!note.value&&!hasEdit();
    const tools=globalThis.AgentTools?.bindReview?.(r,{active,busy,target:p.target,onToggle:update,onChange(){
      changed();
    }});
    let checked=null;
    function repeatReason(){
      if(mode==='revise'&&repeatedCheck(p))
        return note.value.trim()||reader?.checked?'':'I want to try again without adding findings or narrowing the reader. This check could fail again.';
      if(!['revise','recheck'].includes(mode)||!repeatedReview(p)) return '';
      if(!p.reference) return note.value.trim()?'':'I agree to use more model calls without a new note or evidence.';
      if(!included()) return 'I agree to use more model calls without a receipt. These checks may fail again.';
      if(!checked?.complete) return 'I agree to use more model calls with a partial receipt. Some verification is missing.';
      if(checked.sameReceipt&&!note.value.trim()) return 'I agree to use more model calls with the same receipt and no new note.';
      return '';
    }
    const needsConfirmation=()=>!!repeatReason();
    function changed(){
      clearSize();
      if(repeat) repeat.checked=false;
      error('');update();
    }
    const requestPanel=$('fixSourceRequest');
    requestPanel.onchange=()=>{mark();changed();};
    note.oninput=()=>{requestPanel.replaceChildren();mark();changed();};
    if(reader) reader.onchange=()=>{mark();changed();};
    if($('fixPrepare')) click('fixPrepare',()=>{
      if(pending||!active()||mode!=='revise') return;
      if(!same()) return error('This run changed. Review the current draft.');
      const guidance=repairNote(p);
      if(!note.value.includes(guidance)){
        const next=note.value+(note.value?'\n\n':'')+guidance;
        if(next.length>note.maxLength) return error('Make room in the note first. Your text is unchanged.');
        note.value=next;
        if(reader) reader.checked=true;
        note.oninput();
      }
      $('fixPrepared').textContent=p.textDifference?'Review the position and character codes before sending.':
        'Findings added to the note. Review the excerpts before sending.';
      $('fixInstructions').open=true;
      note.focus({preventScroll:true});
      note.setSelectionRange?.(0,0);
      $('fixReviseBody').scrollIntoView({block:'start'});
    });
    if($('fixEvidenceNote')) click('fixEvidenceNote',()=>{
      if(pending||!active()||mode!=='revise') return;
      const guidance='Address each failed finding in the draft. If a receipt is attached, report its measured results and limits where relevant. '+
        'For factual claims, cite the source ID and exact byte range of a supporting passage. '+
        'Use only permitted evidence. Identify missing research explicitly. Do not infer it from file hashes.';
      if(!note.value.includes(guidance)){
        const next=note.value+(note.value?'\n\n':'')+guidance;
        if(next.length>note.maxLength) return error('Make room in the note first. Your text is unchanged.');
        note.value=next;note.oninput();
      }
      note.focus();
    });
    if(repeat) repeat.onchange=()=>{error('');update();};
    function refreshEdit(){
      const preview=$('fixEditPreview');
      if(!preview) return;
      const html=previewText(p,originalDisplay,value.value);
      preview.hidden=!html;
      preview.innerHTML=html;
    }
    const patchOpen=()=>$('fixPatch')&&($('fixFrom').value||$('fixTo').value);
    if($('fixPatch')){
      const issue=$('fixPatchIssue');
      const clear=()=>{
        $('fixFrom').value=$('fixTo').value='';
        issue.hidden=true;
      };
      if($('fixLocate')) click('fixLocate',()=>{
        if(pending||!active()) return;
        if(!same()) return error('This run changed. Review the current draft.');
        if(hasEdit()||patchOpen()) return error('Keep or clear your current edit first. Your text is unchanged.');
        const match=locate(p);
        if(!match) return error('The passage does not have one exact match in this draft.');
        mode='edit';
        if($('fixField')) $('fixField').value=String(match.index);
        const to=$('fixTo');
        $('fixFrom').value=to.value=match.sample;
        $('fixPatch').open=true;
        issue.hidden=true;
        mark();changed();
        to.focus();
        to.setSelectionRange(match.start,match.end);
        to.scrollIntoView({block:'nearest'});
      });
      click('fixPatchClear',clear);
      click('fixPatchPreview',()=>{
        if(pending||!active()||mode!=='edit') return;
        try{
          if(!same()) throw Error('This run changed. Review the current draft.');
          if(hasEdit()) throw Error('Keep or undo the unsaved edit first. The passage must match the saved version.');
          const index=Number($('fixField')?.value||0);
          const field=patchFields(p)[index],before=$('fixFrom').value,after=$('fixTo').value;
          const result=patchValue(p,field,before,after);
          value.value=result;
          passage={result,patch:{field,before,after}};
          editor?.sync(true);
          clear();mark();changed();
          $('fixPatch').open=false;
          $('fixEditPreview').focus();
        }catch(e){
          issue.hidden=false;issue.textContent=e.message;
        }
      });
    }
    $('fixEditBody').addEventListener('input',event=>{
      mark();
      if(event.target===value){
        if(p.approvedEdit)changed();else refreshEdit();
      }
    });
    const total=p.affected.reduce((n,s)=>n+s.turns,0);
    const rows=p.exception&&$('fixFindings'),home=rows&&document.createComment('findings');
    if(rows) rows.before(home);
    let previousMode=mode;
    if(p.exception) click('fixKeepDraft',()=>{
      if(pending) return;
      if(mode==='exception') mode=previousMode;
      else {previousMode=mode;mode='exception';}
      if(rows){
        if(mode==='exception') $('exceptionRows').append(rows);
        else home.after(rows);
      }
      changed();
      $('fixBody').scrollTop=0;
      $('fixKeepDraft').focus();
    });
    function update(){
      const manual=mode==='edit',exception=mode==='exception',recheck=mode==='recheck',history=mode==='reconcile';
      if(p.correction){
        $('fixReconcile').setAttribute('aria-pressed',String(history));
        $('fixHistory').hidden=!history;
        $('fixReviseImpact').hidden=history;
        if($('fixRestart')) $('fixRestart').hidden=history;
      }
      requestPanel.hidden=mode!=='revise';
      if($('fixToolReview'))$('fixToolReview').hidden=mode!=='revise';
      if(reader) $('fixReaderLabel').hidden=mode!=='revise';
      if($('fixPrepareBlock')) $('fixPrepareBlock').hidden=mode!=='revise';
      if(p.exception){
        $('fixKeepDraft').textContent=exception?'Back to corrections':'Use draft anyway…';
        $('fixException').hidden=!exception;
        $('fixOrdinary').hidden=exception;
        if($('fixRestart')) $('fixRestart').hidden=exception;
      }
      const amount=total-(manual?p.affected.find(s=>s.id===p.target).turns:0);
      if($('fixRevise')){
        $('fixRevise').setAttribute('aria-pressed',String(mode==='revise'));
        if(p.recheck){
          $('fixScope').hidden=!recheck;
          $('fixRecheck').setAttribute('aria-pressed',String(recheck));
          $('revisionSummary').hidden=recheck;
          if($('fixExtraRevision')) $('fixExtraRevision').hidden=recheck;
          if($('fixEvidenceNote')) $('fixEvidenceNote').hidden=recheck;
        }
        $('fixEdit').setAttribute('aria-pressed',String(manual));
      }
      $('fixEditBody').hidden=!manual;
      $('fixReviseBody').hidden=manual||history;
      if(manual&&!editor&&p.out!=='text'){
        editor=['array','object'].includes(p.out)?ValueEditor.mount(value,{type:p.out,label:p.author}):
          ValueEditor.mountScalar(value,{type:p.out,label:p.author});
      }
      pause.hidden=held||!manual||p.paused;
      if(!p.affected.some(s=>s.kind==='review')) pause.textContent='Save and pause';
      if(repeat){
        $('fixRepeatReason').textContent=repeatReason();
        $('fixRepeatLabel').hidden=held||!needsConfirmation();
        repeat.disabled=pending||held||!needsConfirmation();
      }
      evidence.hidden=history||exception||!proof&&!p.previousReceipt;
      const receiptState=included()?(checked.complete?'Receipt selected':'Partial receipt selected')+
        (checked.matches?' · '+plural(checked.matches,'excerpt'):' · No excerpts')+
        (manual||recheck?' · For review':' · For author and review'):
        proof?'Preview only · Receipt not included':'The previous receipt will not carry over.';
      if(!evidence.hidden&&evidence.textContent!==receiptState) evidence.textContent=receiptState;
      const counts=p.budget?' · '+plural(p.budget.maximum-p.budget.used,'attempt')+' left':'';
      const authorCalls=manual||recheck?0:1;
      const direct=p.localReview;
      const checks=recheck?failedCount:direct?.checks??p.reviews.length;
      const readerCalls=recheck?0:(p.readerCalls||0);
      const immediate=authorCalls+readerCalls+checks;
      const left=p.budget?p.budget.maximum-p.budget.used:null;
      const short=left===null?0:Math.max(0,immediate-left);
      const reviewLimit=manual&&direct?.canAsk&&!held&&!queuing();
      const offer=direct&&!recheck&&!history&&!exception&&!held;
      const impact=$('fixEditImpact');
      const deficit=n=>left!==null&&left<n?'. Need '+(n-left)+' more':'';
      if(impact&&manual) impact.textContent=direct?
        'Keep '+plural(p.kept,'completed step')+'. Local edit · '+plural(checks,'review attempt')+deficit(checks)+
        (p.denied?'. Full revision · '+plural(checks+1,'attempt')+' including the author'+deficit(checks+1):'')+'. Later steps and retries can use more.':
        'Keep '+plural(p.kept,'completed step')+'. Dependent steps must run again.';
      if(manual&&!pending) refreshEdit();
      const use=p.denied&&checks?plural(immediate,'model call')+' · '+
        (recheck?'Unchanged draft · ':manual?'':'1 revision + ')+(readerCalls?'1 reader + ':'')+plural(checks,'check'):
        amount?'Up to '+plural(amount,'affected model call')+' before retries':'No model calls in this branch';
      resolve.hidden=!held||!['interruption','review'].includes(access)||!accessBox.hidden;
      keep.hidden=!held;
      if(!held){accessBox.hidden=true;accessBox.replaceChildren();}
      const guidance=held?(reasons[access]||reasons.unavailable):
        history?(p.paused?'Stays paused. On resume, ':'')+'1 model call · Same draft'+counts+
          (p.budget&&p.budget.maximum===p.budget.used?'. The run will pause at its limit.':''):
        exception?'No new review calls. '+(p.paused?'The run stays paused.':'The run can continue.')+
          (wouldDiscard()?' Unsent edits, notes and evidence will be discarded.':''):
        (p.paused?'Stays paused. On resume, ':'')+use+counts+(p.budget&&p.budget.maximum-p.budget.used<(p.denied&&checks?immediate:amount)?
          '. The run will pause before exceeding its limit.':p.denied&&checks&&amount>immediate&&!recheck?'. Later steps can use more.':'')+
        (manual&&amount?' Saving with a pause makes no model calls until you resume.':'');
      const size=unchanged()&&!held?'Full revision · '+p.defaultRevisionBytes.toLocaleString()+' bytes · ':'';
      const price=offer?plural(checks,'check')+(manual?'':' + 1 revision')+' · '+plural(immediate,'attempt')+
        (left===null?'':' · '+left+' left'+(short?' · Need '+short+' more':''))+
        (p.paused?'. Stays paused.':reviewLimit?'. Review the limit before any call.':
          short?'. The run will pause at the limit.':'. Later steps can use more.')+
        (manual&&!p.paused?' Save and pause uses no attempts.':''):guidance;
      const status=size+price+(queuing()?' Codex is busy. This request will run in order while Studio stays open. Cancel in Inbox.':'');
      if($('fixGuidance').textContent!==status) $('fixGuidance').textContent=status;
      apply.textContent=held?'Check this run':exception?(p.paused?'Keep findings & stay paused':'Continue with failed checks'):manual?(p.paused?'Save & stay paused':'Save & continue'):
        recheck?(p.paused?'Save recheck & pause':recheckLabel):p.paused?(p.extra?'Allow 1 revision & pause':'Save & stay paused'):p.extra?'Allow 1 more revision':'Send for revision';
      if(reviewLimit) apply.textContent='Save & review limit';
      if(queuing()) apply.textContent=exception?'Queue use of this draft':manual?'Queue edit':recheck?'Queue recheck':'Queue revision';
      if(history&&!held) apply.textContent=queuing()?'Queue comparison':p.paused?'Save recheck & pause':'Send history & recheck';
      if(size&&!p.extra&&!p.paused) apply.textContent=queuing()?'Queue full revision':'Send full revision';
      const unchangedReference=p.approvedEdit&&manual&&!held&&value.value===originalDisplay;
      apply.disabled=pending||!!unchangedReference||(!held&&needsConfirmation()&&!repeat.checked);
      if(p.approvedEdit)pause.disabled=pending||!!unchangedReference;
      if(tools?.editing()){
        $('fixGuidance').textContent='Save or cancel the tool changes first. No revision will be sent.';
        apply.textContent='Review tool changes';
        apply.disabled=pending;
      }
    }
    if(p.denied){
      if(p.correction) click('fixReconcile',()=>{if(!pending){mode='reconcile';changed();$('fixBody').scrollTop=0;}});
      if(p.recheck) click('fixRecheck',()=>{if(!pending){mode='recheck';changed();}});
      click('fixRevise',()=>{if(!pending){mode='revise';changed();$('fixReviseBody').scrollIntoView({block:'nearest'});}});
      click('fixEdit',()=>{if(!pending){mode='edit';changed();$('fixEditBody').scrollIntoView({block:'nearest'});}});
    }
    if(p.dependencyRepair||p.approvedEdit) click('fixReferences',()=>{
      if(pending||!active()) return;
      if(!same()) return error('This run changed. Review the current draft.');
      if(patchOpen()) return error('Preview or clear your replacement first.');
      if(hasEdit()&&
          !confirm('Replace your unsaved edits with the local correction?')) return;
      mode='edit';
      value.value=(p.approvedEdit||p.dependencyRepair).raw;
      passage=null;
      editor?.sync(true);
      mark();changed();
      const status=$('fixLocalStatus');
      status.textContent='Correction ready. Review the edit below before saving.';
      status.hidden=false;
      if(p.approvedEdit)$('fixEditPreview').focus();
      else if(!held&&!pause.hidden) pause.focus();
      else if(!held) apply.focus();
      $('fixEditBody').scrollIntoView({block:'start'});
    });
    click('fixLater',()=>{if(canClose()) closeModal();});
    if($('fixRestart')) click('fixRestart',()=>{if(canClose()){closeModal();return runAgain();}});
    function busy(flag){
      pending=flag;
      $('fixBody').inert=flag;
      for(const el of $('fixDialog').querySelectorAll('footer button, footer input')) el.disabled=flag;
      if(!flag) update();
    }
    async function checkAccess(){
      if(pending||!active()) return;
      busy(true);error('');
      const guidance=$('fixGuidance');
      const wait=StudioWait.start(guidance,'Checking permission for this run…');
      try{
        const fresh=await api('repair-preview',{id,node:key,expected});
        if(!active()) return;
        if(!same()||fresh.id!==id||fresh.node!==key||fresh.expected!==expected||
           fresh.snapshot!==p.snapshot||fresh.version!==p.version){
          error('This draft changed. Close this review and refresh the run before continuing.');return;
        }
        access=fresh.access||'unavailable';
        held=access!=='ready'&&!queuing();
        if(!held){
          if(repeat) repeat.checked=false;
          $('fixReady').hidden=false;
          if(run.providerHold) await refreshRun();
        }
      }catch(err){if(active()) error(err.message);}
      finally{wait.stop();if(active()) busy(false);}
    }
    click('fixResolve',async()=>{
      if(pending||!active()||!held||!accessBox.hidden) return;
      resolve.hidden=true;
      const result=await window.ProviderHold.mount(accessBox,checkAccess);
      if(!active()) return;
      if(result?.status==='clear'||result?.manualPhase==='enabled'){
        accessBox.replaceChildren();accessBox.hidden=true;
        return checkAccess();
      }
      accessBox.scrollIntoView({block:'start'});
    });
    if($('checkOriginals')){
      const panel=$('fixProof'),search=$('fixQuery');
      search.oninput=()=>{checked=null;query=proof='';panel.replaceChildren();changed();};
      async function checkSources(attach,restore=false){
        if(pending||!active()) return;
        query=search.value.trim();
        proof='';checked=null;panel.replaceChildren();changed();busy(true);
        const wait=StudioWait.start(panel,'Checking the selected documents on this Mac…');
        try{
          const d=await api('repair-sources',{id,node:key,expected,snapshot:p.snapshot,query});
          if(!active()) return;
          proof=d.proof;
          checked=d;
          const verified=restore&&d.verifiedPrior===true&&d.complete&&!query;
          panel.innerHTML=(verified?'<div class="fixRestored"><strong>Receipt verified again for this run</strong>'+
            '<small>Same files and request. No previous excerpts. Uncheck below to leave it out.</small></div><details><summary>Verification details</summary>':'')+
            '<p><strong>'+plural(d.count,'original')+' matched · '+d.bytes.toLocaleString()+' bytes</strong></p>'+
            (p.currentCoverage?'<p>Author tools returned text from '+p.currentCoverage.documents+' of '+d.count+
              ' selected documents for this draft. This excludes attached evidence.</p>':'')+
            '<p>'+receiptSummary(d)+' '+(d.complete?'Full file hashes and both controls included.':'Partial verification.')+'</p>'+
            '<small>'+(d.controlPassed?'The intact originals passed. The check rejected a copy missing one character before its unchanged final line.':'Studio could not perform the clipped-copy test.')+'</small>'+
            (d.sameReceipt?'<p>This draft already had the same receipt. Add a relevant passage or explain what to change.</p>':'')+
            (query?'<p>'+plural(d.matches,'excerpt')+' included. File hashes take priority when space is limited.</p>':'')+
            '<details><summary>Preview the exact receipt</summary><pre class="repairSource">'+esc(d.text)+'</pre></details>'+
            '<details><summary>Full local inventory</summary>'+showData(d.inventory)+'</details>'+
            (verified?'</details>':'')+
            '<label class="fixInclude"><input id="includeEvidence" type="checkbox">Include this receipt'+
              (d.matches?' and excerpts':'')+' with this correction</label>';
          $('includeEvidence').onchange=()=>{mark();changed();};
          if(verified){
            $('includeEvidence').checked=true;
            if(p.recheck&&p.comparison?.some((x,i)=>x.previousPass&&x.hadReceipt&&!x.hasReceipt&&!p.reviews[i].pass))
              mode='recheck';
          }else if(attach&&d.complete){
            $('includeEvidence').checked=true;mark();changed();
          }else if(attach){
            error('Partial receipt left unchecked. Review it, then choose whether to include it.');
          }
          if(!restore) panel.scrollIntoView({block:'nearest'});
        }catch(e){if(active()) error(e.message);}
        finally{wait.stop();if(active()) busy(false);}
      }
      click('checkOriginals',()=>checkSources(false));
      if($('checkAttach')) click('checkAttach',()=>checkSources(true));
      if(p.restoreReceipt&&!p.correction){
        update();
        await checkSources(false,true);
        if(!active()) return;
      }
    }
    update();
    if(p.canMeasure){
      click('fixSendLarge',()=>{if(large&&!pending) return applyChange(false,large);});
      click('fixKeepSmall',()=>{clearSize();update();apply.focus();});
    }
    click('fixApply',()=>applyChange(false));
    click('fixPause',()=>applyChange(true));
    async function applyChange(pauseFirst,approved=null){
      if(pending||acting||!active()) return;
      if(!same()) return error('The run changed. Refresh and review the current result.');
      if(tools?.editing()){
        mode='revise';update();tools.focus();
        return;
      }
      if(held) return checkAccess();
      const edit=mode==='edit',exception=mode==='exception',history=mode==='reconcile';
      if(history&&!approved&&wouldDiscard()&&
         !confirm('Compare the saved draft with its recorded history? This discards unsent edits, notes and source selections.')) return;
      if(pauseFirst&&(!edit||p.paused)) return;
      if(needsConfirmation()&&!repeat.checked) return error('Review the evidence or confirm another attempt below.');
      if(!history&&!exception&&patchOpen()) return error('Preview or clear your replacement first. Nothing has been saved.');
      if(edit&&editor?.problem({validateRaw:true})) return error(editor.problem({validateRaw:true}));
      if(edit&&value.value===originalDisplay) return error('Change the draft before saving.');
      if(edit&&note.value.trim()&&!confirm('Save your edit without sending your revision note?')) return;
      if(exception&&(!p.exception||(wouldDiscard()&&
          !confirm('Keep the original draft and failed findings? This discards the unsent edits, notes and selected evidence.')))) return;
      if(!history&&!edit&&!exception&&hasEdit()&&!confirm('Send the recorded draft for revision and discard your manual changes?')) return;
      const include=!history&&!exception&&included();
      const endings=edit?lineEndings(p):'\n';
      if(endings===null&&!approved&&!confirm('Save this text with LF line endings throughout? The original stays in history.')) return;
      const data={id,node:key,expected,snapshot:p.snapshot,version:p.version,mode,confirmed:true,extra:mode==='revise'&&p.extra,
        note:history||edit||exception?'':note.value,raw:edit?(p.out==='text'?JSON.stringify(value.value.replace(/\r\n|[\r\n]/g,endings||'\n')):value.value):'',
        query:include?query:'',proof:include?proof:''};
      // Further changes in the editor supersede the one-passage preview.
      if(edit&&passage&&value.value===passage.result){
        data.passage=passage.patch;
        data.raw='';
      }
      if(tools&&mode==='revise')data.workRevision=tools.revision();
      if(history) data.correction=p.correction.ticket;
      if(mode==='revise'&&reader?.checked) data.draftReader=p.draftReader.choice;
      if(exception) data.exception=p.exception;
      if(needsConfirmation()) data.repeatConfirmed=true;
      if(pauseFirst) data.pauseBeforeReview=true;
      else if(edit&&p.localReview?.canAsk&&!queuing()) data.reviewLimit=true;
      busy(true);error('');acting=true;
      clearTimeout(polling);readSequence++;
      const guide=$('fixGuidance');
      guide.textContent='';
      const wait=StudioWait.start(guide,'Checking the saved version and recording your correction…');
      let accepted=false,submitting=false;
      try{
        if(mode==='revise'&&globalThis.SourcePlan){
          const changes=await SourcePlan.revision(requestPanel,{id,node:key},data.note);
          if(!active()||!changes)return;
          Object.assign(data,changes);
        }
        if(p.canMeasure&&!pauseFirst&&!exception){
          const measure=await api('repair-measure',data);
          if(!active()) return;
          const previewed=unchanged()&&measure.bytes===p.defaultRevisionBytes&&measure.count===1;
          if(measure.ticket&&!previewed&&approved?.ticket!==measure.ticket){
            large=measure;
            $('fixSize').textContent='Full request · '+measure.bytes.toLocaleString()+' bytes · '+
              (measure.bytes-65536).toLocaleString()+' above the 64 KiB guide'+
              (measure.count>1?' · '+measure.count+' large requests':'')+
              (measure.receiptBytes?' · '+measure.receiptBytes.toLocaleString()+' receipt bytes':'');
            $('fixSendLarge').textContent=queuing()?'Queue full request':history?'Send full comparison':'Send full request';
            $('fixLarge').hidden=false;
            return;
          }
          if(measure.ticket) data.largeRequest=measure.ticket;
        }
        clearSize();
        submitting=true;
        const result=await api('repair-apply',data);
        accepted=true;
        if(active()) closeModal();
        if(run?.id!==id) return;
        if(result.queued){
          Inbox.background?.(history?'Comparison queued':mode==='recheck'?'Recheck queued':'Correction queued',id);
          schedule(true);
          return;
        }
        if(result.reviewLimit){
          const hold=result.reviewLimit;
          await refreshRun();
          if(run?.id===id&&stamp(run)===hold.expected&&run.callHold?.node===hold.node&&
             !$('modal').open&&canExtendRun()){
            actionDialog('extend',false,hold.checks);
          }else notify('Edit saved. Check the latest run before adding any attempts.');
          return;
        }
        RunInspector.start();
        if(!result.paused&&!result.queueFailed) Inbox.follow(id);
        await refreshRun();
        notify(result.queueFailed?'Correction saved. Choose Continue to start the remaining work.':
          exception?'Draft kept. Failed checks stay in the run record.':
          result.paused?'Correction saved. The run is still paused.':history?'Comparing the unchanged draft with its recorded correction.':mode==='recheck'?'Rechecking only the failed checks. Your draft is unchanged.':'Correction recorded. Earlier versions stay in history.');
      }catch(e){
        if(!accepted&&active()){
          if(submitting&&e.code==='edit_unconfirmed'&&edit){
            // A lost response can arrive after commit. Read the latest run once.
            // Do not submit again or infer a grant from a matching edit.
            let seen=false;
            if(run?.id===id){
              try{
                await refreshRun();
                seen=savedPassage(p,data,passage?.result,run);
              }catch{/* The edit is still available for comparison. */}
            }
            if(!active()) return;
            if(seen){
              closeModal();
              notify(data.reviewLimit?'Edit saved. Review the limit to continue. No attempts were added.':
                'Edit saved. The run is still paused.');
            }else error('Studio lost the reply. Refresh and check the saved draft before trying again. Your changes are here.');
            return;
          }
          if(e.message?.includes('on hold')){
            held=true;access='unavailable';$('fixReady').hidden=true;
            error('Permission changed. Check this run again. Your changes are still here.');
          }else{
            if(tools&&mode==='revise'&&run?.id===id){
              // A different window can change access without a new event.
              // Keep the operator's note and require a fresh submission.
              try{await refreshRun();}catch{/* Keep the original failure visible. */}
              if(active()&&same())tools.sync(run);
            }
            if(active())error(e.message);
          }
        }
        else notify('Refresh this run to check its latest result. '+e.message);
        if(run?.id===id) schedule(true);
      }finally{
        wait.stop();acting=false;
        if(active()){
          busy(false);
          if(large) $('fixSendLarge').focus();
        }
      }
    }
  }
  return {banner,bind,choices,canClose,open,inspect,follow};
})();
