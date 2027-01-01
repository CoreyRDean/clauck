'use strict';
// Plans belong to an invocation. Opening them neither decides nor grants anything.
const DynamicReview=(()=>{
  const origins=new WeakMap();
  const digest=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
  const visible=value=>String(value??'').replace(/[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/g,
    c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'));
  const text=value=>esc(visible(value));
  const exact=value=>'<pre tabindex="0" dir="ltr">'+text(json(value))+'</pre>';
  const label=(title,value)=>'<dt>'+esc(title)+'</dt><dd>'+text(value)+'</dd>';
  function sourceNode(data,key){
    const path=key.split('/');
    let scope=data.graph;
    for(const part of path.slice(0,-1)){
      const parent=node(part.split(':')[0],scope);
      if(!pinned(parent)) return;
      scope=scope.packages[parent.config.pin];
    }
    return node(path.at(-1),scope);
  }
  function available(data){
    return Object.keys(data.states).filter(k=>data.dynamic?.[k]||
      (data.trace?.[k]?.kind==='dynamic'&&['failed','uncertain'].includes(data.states[k].status)));
  }
  function panel(data){
    const keys=available(data);
    if(!keys.length) return '';
    return '<section class="generatedList"><h3>Dynamic Cycles</h3>'+keys.map((key,i)=>{
      const state=data.states[key];
      const verb=data.trace[key]?.planRepair?'Fix plan…':state.status==='waiting'?'Review plan':data.dynamic?.[key]?'Inspect plan':'Inspect generation';
      return button('generatedPlan'+i,verb+' · '+key,'item');
    }).join('')+'</section>';
  }
  function bindPanel(data){
    available(data).forEach((key,i)=>click('generatedPlan'+i,()=>open({
      id:data.id,node:key,token:data.states[key].token
    })));
  }
  function folderRows(g){
    // The local compiler uses one record transform per folder. Never run a transform to preview it.
    const rows=[];
    for(const step of g.nodes.filter(n=>n.kind==='script'&&n.out==='object')){
      const body=JSON.parse(step.config.arg);
      const cell=key=>body.steps.find(v=>v.op==='literal'&&v.let===key&&v.type==='text')?.args?.[0];
      const path=cell('path'),description=cell('description');
      if(typeof path!=='string'||typeof description!=='string') throw Error('Unexpected folder data.');
      rows.push('<li><strong dir="auto">'+text(path)+'</strong><br>'+text(description)+'</li>');
    }
    return '<h3>Proposed folders · '+rows.length+'</h3><p>This plan returns data only. It creates no folders or files.</p><ul>'+rows.join('')+'</ul>';
  }
  function blocked(data,k,plan){
    const state=data.states[k];
    if(!plan||state.status!=='waiting'||plan.approved!==false) return 'No decision is pending for this plan.';
    if(data.needsBaseline||data.needsRecovery||data.recoveryReview?.separateHold||data.replayBlocked?.length||
       data.workerSettling||data.queuedWork||data.halt||!['waiting','failed','limited','paused'].includes(data.status)||
       Object.values(data.states).some(s=>['running','uncertain'].includes(s.status)))
      return 'Check the run and resolve any holds before deciding.';
    if(!digest(plan.pin)||!digest(plan.candidate)||!digest(plan.inputDigest)||!state.token||
       state.candidate!==plan.candidate||!same(state.versions,plan.versions)||!Number.isSafeInteger(data.events.at(-1)?.seq))
      return 'The plan or input version could not be verified. Refresh Runs.';
    return '';
  }
  function reviewInput(data,key,plan){
    const port=data.trace[key]?.ports?.find(p=>Object.hasOwn(plan.versions,p.port));
    const state=port&&data.states[port.source],value=state?.output;
    if(!port||!state?.version||state.version!==plan.versions[port.port]||
       typeof value?.questions!=='string'||typeof value.draft!=='string')return null;
    // Match Python str.strip, including its four extra control separators.
    const items=value.questions.split(/\r\n?|\n/).filter(line=>/[^\p{White_Space}\u001c-\u001f]/u.test(line));
    return items.length===plan.steps-3?{draft:value.draft,items}:null;
  }
  function checklist(value,plan){
    if(!value)return '<p class="bad">Cannot match this draft and its questions to the plan. Refresh Runs.</p>';
    const {items}=value;
    return '<section class="reuseFolders"><h3>Draft for review</h3><pre tabindex="0">'+text(value.draft)+'</pre>'+
      '<p><strong>'+text(items.length)+(items.length===1?' decision':' separate decisions')+'</strong> · One per question. '+
      (plan.approved?'':'Approving this plan starts the review. ')+'The text stays the same. Rejecting a question ends the entire run.</p>'+
      '<ol>'+items.map(item=>'<li>'+text(item)+'</li>').join('')+'</ol></section>';
  }
  function describe(data,key,step,plan){
    const state=data.states[key],c=step.config;
    const port=data.trace?.[key]?.ports?.find(p=>Object.hasOwn(plan?.versions||state.versions||{},p.port));
    const input=port&&data.states[port.source];
    const version=port&&(plan?.versions||state.versions)[port.port];
    const details='<dl>'+label('Run',data.id)+label('Step',key)+label('Parent SHA-256',data.digest)+
      label('Goal',c.goal)+label('Guidance',c.guidance||'None')+
      label('Generator',c.generator==='agent'?'Agent · one model request':c.generator==='checklist'?'Local review checklist':'Local folder plan')+
      label('Result type',step.out)+label('Allowed child effects',[c.allowInference&&'Model calls',c.allowScripts&&'Scripts',c.allowHalt&&'Halt'].filter(Boolean).join(', ')||'None')+
      label('Plan limits',c.maxSteps+' steps · '+c.maxIterations+' iterations')+
      (port?label('Input',port.source+' → '+port.port+' · version '+version):'')+
      (plan?label('Input SHA-256',plan.inputDigest)+label('Plan SHA-256',plan.pin)+label('Decision digest',plan.candidate):'')+'</dl>'+
      '<details><summary>Input and versions</summary>'+exact(plan?.versions||state.versions||{})+
      (input&&input.version===version&&input.output!==undefined?exact(input.output):'<p>Matching input unavailable. See the run journal.</p>')+'</details>';
    const edit=data.trace[key]?.planRepair;
    const past=state.error==='Invalid proposal. Check the generated Cycle format and start a new run.';
    const error=state.error?'<p class="bad">'+text(past&&edit?'Studio could not read the generated plan. This version saved only a fingerprint of the reply.':state.error)+'</p>':'';
    if(!plan) return error+(edit?replacementForm(step,state,edit):'<p>No generated steps have run.</p>')+details+
      (state.rejectedPlan?.graph?'<details><summary>Rejected proposal · read only</summary>'+exact(state.rejectedPlan.graph)+'</details>':'');
    const g=plan.graph,effects=plan.effects,b=data.callBudget;
    const model=effects.includes('inference'),halt=effects.includes('halt'),scripts=effects.includes('scripts');
    const needs=[(model||c.generator==='agent')&&'Codex access',halt&&'Permission to stop the parent run',scripts&&'Separate approval for every Script'].filter(Boolean);
    const status=plan.approved?'Approved':state.status==='waiting'?'Awaiting local approval':'Not approved';
    const outline=g.nodes.map(n=>'<li><strong>'+text(n.label)+'</strong> · '+text(n.kind)+' → '+text(n.out)+
      '<br><small>'+text(n.id)+(data.states[key+'/'+n.id]?' · '+text(data.states[key+'/'+n.id].status):'')+'</small></li>').join('');
    const origin=plan.replacement?'<p><strong>Replacement proposed by you</strong> · The generator’s result was rejected at event '+text(plan.replacement.failedAt)+'. No new generation call.</p>':'';
    return (c.generator==='checklist'?checklist(reviewInput(data,key,plan),plan):'')+origin+'<h3>'+text(g.name)+' · v'+text(g.version)+'</h3><p>'+status+' · '+text(plan.steps)+' expanded steps · '+text(plan.iterations)+' iterations</p>'+error+
      '<p><strong>Generated work</strong> · '+text(plan.turns)+' planned model turns, excluding generation and retries. '+
      (b?text(b.used)+' of '+text(b.maximum)+' run attempts used. ':'')+((model||c.generator==='agent')?'Calls use your allowance. '+(data.grants.includes('usageCredits')?'This run also allows credits.':''):'')+'</p>'+
      '<p>Required · '+esc(needs.join(' · ')||'No additional permissions')+'</p>'+
      '<p>Run permissions · '+text(data.grants.join(', ')||'None')+'</p>'+
      (plan.repairs?.length?'<p>'+plan.repairs.map(text).join('<br>')+'</p>':'')+
      (halt?'<p class="bad">A Halt can stop the entire parent run and its other branches.</p>':'')+
      (scripts?'<p class="bad">Scripts can change files and use the network as you. Plan approval cannot run a Script without its separate decision.</p>':'')+
      (c.generator==='folders'?folderRows(g):'')+
      '<h3>Request and evidence</h3>'+details+
      '<h3>Steps</h3><ol>'+outline+'</ol><details><summary>Full plan, connections and pinned Cycles</summary>'+exact(g)+'</details>'+
      (state.output!==undefined?'<details><summary>Recorded result</summary>'+exact(state.output)+'</details>':'')+
      '<details><summary>Parent starting inputs</summary>'+exact(data.inputs)+'</details>';
  }
  const trialBox='<section id="planTrial" class="planTrial" hidden tabindex="-1" aria-label="Local preview"></section>';
  const safety='The preview uses this run’s input locally. It makes no model calls or external requests, runs no Scripts and grants no approvals.';
  function trialContent(result,request,plan){
    const {trial:t,edit}=result;
    const title={completed:'Local preview complete',simulated:'Sample result',blocked:'Preview stopped before completion',
      failed:'Local preview failed',halted:'Preview reached a Halt'};
    if(!digest(result.stamp)||!digest(result.pin)||!Object.hasOwn(title,t?.status)||!Array.isArray(t.issues)||
       t.status!=='failed'&&t.issues.some(i=>i.status==='failed')||
       !Array.isArray(result.effects)||plan&&result.pin!==plan.pin||
       request.source&&(edit?.source!==request.source||!edit.graph))throw Error('Cannot verify this preview. Check the current plan.');
    const short=result.attemptsLeft!=null&&result.turns>result.attemptsLeft;
    return '<h3>'+title[t.status]+'</h3>'+
      (request.source?'<p>New source · <strong>'+text(request.source)+'</strong></p>':'')+
      (t.simulated?'<p>Uses sample data. Actual results can differ.</p>':'')+
      (t.issues.length?'<ul>'+t.issues.map(i=>'<li><strong>'+text(i.label)+'</strong> · '+text(i.id)+' · '+
        text(i.status)+'<br>'+text(i.reason)+(i.sources.length?'<br><small>Connected steps · '+i.sources.map(text).join(', ')+'</small>':'')+
        '</li>').join('')+'</ul>':'')+
      (Object.hasOwn(t,'output')?'<strong>Preview output</strong>'+exact(t.output):
        t.outputOmitted?'<p>The output is too large to show here.</p>':'')+
      '<p>'+text(result.input)+' ('+text(result.inputType)+') → '+text(result.result)+' ('+text(result.outputType)+')'+
      '<br>'+text(result.steps)+' steps · '+text(result.iterations)+' iterations · '+text(result.turns)+' planned model turns'+
      (result.attemptsLeft!=null?' · '+text(result.attemptsLeft)+' attempts left':'')+'</p>'+
      (short?'<p class="bad">Planned calls exceed the remaining attempts. The run may stop at its limit.</p>':'')+
      (result.effects.length?'<p>Live effects · '+result.effects.map(text).join(', ')+'</p>':'')+
      '<details><summary>'+(request.source?'Updated plan and version':'Plan version')+'</summary>'+
      '<small>Plan SHA-256</small>'+exact(result.pin)+(request.source?exact(edit.graph):'')+'</details>';
  }
  function replacementForm(step,state,edit){
    const original=state.rejectedPlan?.graph,wire=edit.connection;
    const instructions='Keep earlier results and the original reply fingerprint. Saving requests a new decision. '+safety;
    return '<section class="replacePlan"><strong>'+text(step.config.goal)+'</strong><p>'+instructions+'</p>'+
      (wire||edit.human?'<div class="row wrap" role="group" aria-label="Replacement method">'+
        (wire?button('repairWire','Fix connection'):'')+(edit.human?button('repairSimple','Human review'):'')+
        button('repairJson','Edit Cycle JSON')+'</div>':'')+
      (wire?'<div id="repairConnection"><p>Missing source · <strong>'+text(wire.missing)+'</strong></p>'+
        '<label for="repairSource">Choose a source for '+text(wire.label)+' ('+text(wire.target)+') · '+
        text(wire.port)+' · '+text(wire.type)+'</label><select id="repairSource" required>'+
        '<option value="">Choose a step…</option>'+wire.choices.map(c=>'<option value="'+esc(c.id)+'">'+
        text(c.label)+' · '+text(c.kind)+' · '+text(c.id)+'</option>').join('')+'</select></div>':'')+
      (edit.human?'<div id="repairHuman"'+(wire?' hidden':'')+'>'+
      '<label for="repairQuestions">Review questions · one per line</label>'+
      '<textarea id="repairQuestions" rows="4">Is the goal clear and feasible?&#10;Are any requirements or acceptance criteria missing?</textarea>'+
      '<small>Each line creates one approval. The last approval passes the same '+text(edit.inputType)+' to the next step. You can supply up to '+text(step.config.maxSteps-1)+' questions.</small></div>':'')+
      '<div id="repairRaw"'+(wire||edit.human?' hidden':'')+'><label for="repairCode">Cycle JSON · '+text(edit.inputType)+' → '+text(step.out)+'</label>'+
      '<textarea id="repairCode" rows="8" spellcheck="false" placeholder="Paste a complete Cycle definition">'+esc(original?json(original):'')+
      '</textarea><small>Use one connected input and one result. The original permissions and plan limits apply.</small></div></section>'+trialBox;
  }
  function draftProblem(){
    const base=snapshot||{...context(),parents};
    if(acting||saving||preparingBuilder||inspectorDraft||base.locked||base.edition||base.repair||
        base.parents.length||base.proposal||base.intent||hasJsonDraft()||JSON.stringify(base.graph)!==base.saved)
      return 'Your editor is protected. Return to the main editor, save any changes and finish pending drafts before opening a copy.';
    return '';
  }
  function loadCopy(original,source){
    const reason=draftProblem();
    if(reason) throw Error(reason);
    const chosen=copy(original),names=new Set(library.map(g=>g.name.toLowerCase()));
    names.add(original.name.toLowerCase());
    for(let i=1;;i++){
      const suffix=i===1?' copy':' copy '+i;
      chosen.name=Array.from(original.name).slice(0,120-suffix.length).join('').trimEnd()+suffix;
      if(!names.has(chosen.name.toLowerCase())) break;
    }
    closeModal();
    if(snapshot) exitRun();
    loadGraph(chosen,false,false);
    pendingCopyNames.set(past,original.name);
    if(source) origins.set(past,{id:source.id,frame:source.frame,digest:source.digest});
    notify(source?'Editable copy. Choose Run to review the original inputs and fresh permissions.':'Editable copy. Save it to keep this plan.');
  }
  async function startCopy(){
    const origin=origins.get(past);
    if(!origin||snapshot||parents.length) return false;
    const scope=epoch,rev=revision;
    const prior=await api('read',{id:origin.id,display:true,replayInputs:true});
    if(scope!==epoch||rev!==revision||$('modal').open) return true;
    if(!sameReplay(origin,prior)||!prior.replayInputs) throw Error('The original run changed. Reopen it before making a new copy.');
    const reason=replayProblem(prior);
    if(reason) throw Error(reason);
    await showRunSheet(graph,prior,null,true);
    return true;
  }
  async function open(ticket,fromInbox=false){
    if(acting||$('modal').open||!finishInspectorEdit()) return;
    const {id,node:key}=ticket;
    if(fromInbox){
      await openRun(id,data=>!$('modal').open&&data.states[key]?.token===ticket.token&&data.trace[key]?.kind==='dynamic');
    }else await refreshRun();
    if($('modal').open) return;
    const data=run;
    if(data?.id!==id||!data.states[key]||data.states[key].token!==ticket.token)
      throw Error('This plan changed. Refresh the run before reviewing it.');
    const step=sourceNode(data,key),state=data.states[key],plan=data.dynamic?.[key];
    if(step?.kind!=='dynamic') throw Error('Cannot find the original Dynamic Cycle.');
    const expected=data.events.at(-1).seq,reason=blocked(data,key,plan);
    const retry=state.status==='failed';
    const recovery=retry?replayProblem(data):'';
    const repair=data.trace[key]?.planRepair;
    const folder=plan&&step.config.generator==='folders';
    const list=plan&&step.config.generator==='checklist';
    const recipe=(folder||list)&&plan.approved&&state.status==='completed'&&data.status==='completed'&&
      data.trace[key]?.planner;
    const planner=recipe&&recipe.node===key&&recipe.sourcePin===plan.pin&&digest(recipe.pin)&&recipe.graph;
    modal(repair?'Fix plan':plan?.replacement?'Review your replacement':plan?'Generated plan':'Generation stopped',
      '<div id="dynamicReview"><div id="generatedBody">'+
      (planner&&list?'<section class="reuseFolders"><h3>Review another draft</h3>'+
        '<p>Keep the planner and its '+text(step.config.maxSteps)+'-step limit. Enter new text and as many questions as the plan allows. Each one needs a new decision.</p>'+
        button('freshFolders','Start with a clean planner','raised')+
        '<details><summary>What carries over</summary><p>The copy contains no drafts, questions, answers or access settings.</p><small>New template SHA-256</small><pre>'+text(recipe.pin)+'</pre></details></section>':
       planner?'<section class="reuseFolders"><h3>Plan another project</h3>'+
        '<p>Keep the folder planner and its '+text(step.config.maxSteps)+'-step limit. Start with a new brief and fresh instructions. Review the plan and the result separately.</p>'+
        button('freshFolders','Use with a new brief','raised')+
        '<details><summary>What carries over</summary><p>Only the method and step limit. The new copy leaves out project names, folder paths, notes, permission settings and decisions. Your original stays here.</p>'+
        '<small>New template SHA-256</small><pre>'+text(recipe.pin)+'</pre></details></section>':'')+
      (!reason?'<div class="planTry">'+button('generatedTry','Try plan safely')+'<p>'+safety+'</p></div>'+trialBox:'')+
      describe(data,key,step,plan)+
      (folder?'<p class="muted">An editable plan copy keeps these exact paths and descriptions, even if you change its input.</p>':'')+
      (list?'<p class="muted">The editable plan keeps exactly '+text(plan.steps-3)+' question slots. Supply a new draft and questions together as one object. A copy does not keep this run’s answers.</p>':'')+
      (plan?button('generatedCopy','Open editable plan copy','raised'):'')+
      (retry?'<h3>Correct the original Cycle</h3><p>A separate run can repeat earlier work and use more allowance. Opening a copy starts nothing.</p>'+
        (recovery?'<p class="bad">'+esc(recovery)+'</p>':button('generatedOriginal','Edit original as a copy','raised')):'')+
      '</div><div class="generatedFooter"><p id="generatedNotice" role="status"></p><div class="row wrap">'+
      button('generatedLater',reason?'Back to run':'Decide later','quiet')+
      (repair?button('repairPlan','Preview replacement','primary')+'<button id="repairSave" class="primary" hidden disabled>Save for review</button>':'')+
      (!reason?button('generatedDecline','Decline…','danger')+button('generatedAccept','Approve…','primary'):'')+
      '</div><div id="generatedConfirm" hidden><p id="generatedQuestion"></p><div class="row wrap">'+
      button('generatedBack','Back')+button('generatedSubmit','Confirm','primary')+'</div></div></div></div>');
    const root=$('dynamicReview'),notice=$('generatedNotice'),confirmBox=$('generatedConfirm');
    const current=()=>root===$('dynamicReview')&&$('modal').open;
    const before={digest:data.digest,status:data.status,token:state.token,candidate:plan?.candidate};
    const fresh=()=>run?.id===id&&run.digest===before.digest&&run.status===before.status&&run.events.at(-1).seq===expected&&
      run.states[key]?.token===before.token&&run.dynamic?.[key]?.candidate===before.candidate;
    let verified=false,sent=false,command='';
    const problem='This run changed. Reopen the plan before deciding.';
    const send=$('generatedSubmit');
    const accept=$('generatedAccept'),decline=$('generatedDecline');
    click('generatedLater',closeModal);
    if($('generatedOriginal')) click('generatedOriginal',()=>{
      if(!current()||sent||!fresh()) throw Error(problem);
      loadCopy(data.graph,data);
    });
    const trial=$('planTrial'),tryPlan=$('generatedTry');
    let generation=0,preview=null,checking=false;
    const checkFresh=()=>fresh()&&!run.needsRecovery&&!run.needsBaseline&&!run.queuedWork&&!run.workerSettling&&
      !run.halt&&!run.replayBlocked?.length&&!run.recoveryReview?.separateHold&&
      !Object.values(run.states).some(s=>['running','uncertain'].includes(s.status))&&
      (repair?run.states[key].status==='failed'&&same(run.trace[key]?.planRepair,repair):
        !blocked(run,key,run.dynamic?.[key]));
    function invalidate(){
      generation++;checking=false;preview=null;
      if(trial){trial.hidden=true;trial.innerHTML='';}
    }
    async function rehearse(request,read,update){
      if(!current()||checking||sent||acting||command)return;
      invalidate();
      const mark=generation;
      if(!checkFresh()){notice.textContent=problem;update();return;}
      checking=true;update();
      notice.textContent='Trying the plan locally…';
      try{
        const result=await api('dynamic-preview',request);
        if(!current()||mark!==generation)return;
        if(!checkFresh()||!same(read(),request))throw Error(problem);
        trial.innerHTML=trialContent(result,request,plan);
        trial.hidden=false;
        if(repair&&result.trial.status!=='failed')preview={request,stamp:result.stamp};
        notice.textContent=repair?(preview?'Save this proposal for a separate decision. Nothing starts now.':
          'Correct the failed step and preview the replacement again.'):'This preview leaves the plan and its decision unchanged.';
        trial.focus();
        trial.scrollIntoView?.({block:'start'});
      }catch(error){
        if(current()&&mark===generation)notice.textContent='Preview unavailable. '+error.message;
      }finally{
        if(current()&&mark===generation){checking=false;update();}
      }
    }
    const base={id,node:key,expected};
    if(repair){
      const modes=[
        ['repairWire','repairConnection','repairSource'],['repairSimple','repairHuman','repairQuestions'],
        ['repairJson','repairRaw','repairCode']
      ].filter(([,panel])=>$(panel));
      const save=$('repairSave'),test=$('repairPlan');
      let mode=modes[0];
      function read(){
        const field=$(mode[2]),value=field.value;
        if(mode[2]==='repairSource')return repair.connection.choices.some(c=>c.id===value)?{...base,source:value}:null;
        if(mode[2]==='repairQuestions'){
          const questions=value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
          if(!questions.length)return null;
          return {...base,reply:{graph:JSON.stringify({review:questions.map((prompt,i)=>({label:'Review '+(i+1),prompt}))})}};
        }
        return value.trim()?{...base,reply:{graph:value}}:null;
      }
      function update(){
        test.disabled=sent||checking||!read();
        test.hidden=!!preview;
        save.disabled=sent||!preview;
        save.hidden=!preview;
        for(const row of modes){
          const [tab,panel,input]=row;
          if($(tab)){
            $(tab).disabled=sent;
            $(tab).setAttribute('aria-pressed',String(mode===row));
          }
          $(panel).hidden=mode!==row;
          $(input).disabled=sent;
        }
      }
      function changed(){
        if(sent||!current())return;
        invalidate();update();
        notice.textContent=read()?'Preview the replacement before saving.':
          mode[2]==='repairSource'?'Choose a source to preview this connection.':'Enter a replacement to preview.';
      }
      for(const row of modes){
        if($(row[0]))click(row[0],()=>{if(!sent){mode=row;changed();$(row[2]).focus();}});
        const input=$(row[2]);
        input.oninput=changed;
        if(input.id==='repairSource')input.onchange=changed;
      }
      changed();
      click('repairPlan',()=>{
        const request=read();
        if(request&&!preview)return rehearse(request,read,update);
      });
      click('repairSave',async()=>{
        if(!current()||acting||sent||!preview)return;
        if(!checkFresh()||!same(preview.request,read())){
          changed();notice.textContent=problem;return;
        }
        const body={...preview.request,preview:preview.stamp};
        sent=acting=true;update();
        notice.textContent='Saving for review…';
        let next;
        try{
          next=await api('dynamic-repair',body);
          if(next?.id!==id||next.node!==key||!next.token)throw Error('Missing decision.');
        }catch(error){
          const message='Save not confirmed. Reopen the run before trying again. '+error.message;
          if(current()){invalidate();update();notice.textContent=message;$('generatedLater').focus();}
          else notify(message);
          return;
        }finally{acting=false;}
        if(current()&&run?.id===id){
          closeModal();
          await open(next);
        }else notify('Replacement saved. Review it in Inbox.');
      });
      return;
    }
    if(tryPlan){
      tryPlan.disabled=true;
      const read=()=>({...base,candidate:plan.candidate});
      const update=()=>{
        tryPlan.disabled=!verified||checking||!!command||sent;
        accept.disabled=tryPlan.disabled;
        decline.disabled=checking||!!command||sent;
      };
      click('generatedTry',()=>{if(verified)return rehearse(read(),read,update);});
    }
    if(!plan){notice.textContent='No generated steps have run.';return;}
    $('generatedCopy').disabled=true;
    if(planner) $('freshFolders').disabled=true;
    if(accept) accept.disabled=true;
    notice.textContent=reason||'Checking the frozen plan…';
    function choose(action){
      if(sent||checking||!current()) return;
      if(!fresh()) throw Error(problem);
      if(action==='dynamic-approve'&&!verified) return;
      command=action;
      const yes=command==='dynamic-approve';
      const held=['paused','limited'].includes(data.status);
      $('generatedQuestion').textContent=yes?
        (held?'Approve this plan and leave the run '+data.status+'? Nothing starts now.':
          list?'Start this checklist? Each question still needs your approval before the draft can continue.':
          'Run this exact plan and continue downstream with existing permissions? Model calls may use allowance. Scripts still require separate approval.'):
        'Decline this plan? This step will fail. A new plan requires a new run. Other pending decisions stay open.';
      send.textContent=yes?(held?'Approve plan':'Approve plan and continue'):'Decline plan';
      confirmBox.hidden=false;
      accept.disabled=decline.disabled=tryPlan.disabled=true;
      $('generatedBack').focus();
    }
    if(!reason){
      click('generatedAccept',()=>choose('dynamic-approve'));
      click('generatedDecline',()=>choose('dynamic-reject'));
      click('generatedBack',()=>{
        if(sent) return;
        command='';confirmBox.hidden=true;tryPlan.disabled=accept.disabled=!verified;decline.disabled=false;
        decline.focus();
      });
      click('generatedSubmit',async()=>{
        if(!current()||!command||sent||acting||confirmBox.hidden) return;
        if(!fresh()||blocked(run,key,run.dynamic[key])) throw Error(problem);
        if(command==='dynamic-approve'&&!verified) return;
        sent=acting=true;
        send.disabled=$('generatedBack').disabled=true;
        notice.textContent='Recording your decision…';
        clearTimeout(polling);readSequence++;
        try{
          await api('action',{id,node:key,token:state.token,candidate:plan.candidate,expected,command});
          if(current()) closeModal();
          if(run?.id===id) RunInspector.start();
        }catch(error){
          const message='Decision not confirmed. Check Runs before trying again. '+error.message;
          if(current()) notice.textContent=message;else notify(message);
        }finally{
          acting=false;
          if(run?.id===id){
            try{await refreshRun();}finally{if(run?.id===id) schedule(true);}
          }
        }
      });
    }
    // Check that the graph the browser can display and copy round-trips to
    // the journal pin. A failed read never enables approval or a copy.
    try{
      let result,issue;
      try{result=await api('validate',{graph:plan.graph});}
      catch(error){
        if(!current()||sent) return;
        if(!error.fieldProblem||!fresh()) throw error;
        // An older plan may be readable but fail today's field checks.
        // Verify the exact pin independently before offering a separate copy.
        result=await api('pin',{graph:plan.graph});
        issue=error;
      }
      if(!current()||sent) return;
      if(!digest(plan.pin)||result.digest!==plan.pin) throw Error('The displayed graph differs from its recorded digest.');
      if(!fresh()) throw Error(problem);
      $('generatedCopy').disabled=false;
      click('generatedCopy',()=>{
        if(!current()||sent||!fresh()) throw Error(problem);
        loadCopy(plan.graph);
        if(issue&&!offerField(issue)) notify(issue.message);
      });
      if(issue){
        notice.textContent=issue.message+' Open an editable copy to fix the field. This run stays unchanged.';
        return;
      }
      if(planner){
        const check=await api('validate',{graph:planner});
        if(!current()||sent) return;
        if(!fresh()||check.digest!==recipe.pin||check.effects?.length){
          notice.textContent='Cannot verify the new planner. Reopen this run before using it.';
          return;
        }
        $('freshFolders').disabled=false;
        click('freshFolders',()=>{
          if(!current()||!fresh()||sent) throw Error(problem);
          loadCopy(planner);
        });
      }
      if(accept){
        const c=step.config;
        if(list&&!reviewInput(data,key,plan))throw Error('The draft or its questions are missing.');
        const missing=(c.generator==='agent'||plan.effects.includes('inference'))&&!data.grants.includes('inference')||
          plan.effects.includes('halt')&&!data.grants.includes('haltParent')||
          plan.effects.includes('halt')&&!c.allowHalt||plan.effects.includes('scripts')&&!c.allowScripts||
          plan.effects.includes('inference')&&!c.allowInference;
        if(missing) throw Error('The plan needs permissions outside the approved scope.');
        verified=true;
        if(!command) tryPlan.disabled=accept.disabled=false;
      }
      notice.textContent=planner?'Opening a copy starts nothing. Save it to keep it.':
        reason||'The plan matches its recorded digest. Review the steps and permissions before deciding.';
    }catch(error){
      if(current()&&!sent) notice.textContent='Cannot verify the plan. '+error.message;
    }
  }
  return {open,panel,bindPanel,startCopy,visible};
})();
