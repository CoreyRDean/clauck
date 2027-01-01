'use strict';
// One unsent request and one recoverable comparison belong to this design, never the Cycle thread.
globalThis.CogBuilder=(()=>{
  function create({host,draft,target,present,here,resolve,catalog,owns,redraw,commit}){
    const s=draft.builder??={text:'',caret:[0,0],turn:0,tab:'request',note:'',last:''};
    let approval=null,checking=false,applying=false;
    const open=()=>!!s.open;
    const showing=()=>present()&&open()&&host.contains($('cbIntent'));
    const current=()=>showing()&&here()&&!applying;
    const revision=()=>draft.edits||0;
    const fit=p=>p&&p.when===revision()&&same(p.base,resolve().spec);
    const outdated=()=>!!(s.plan&&!fit(s.plan)||s.question&&(!fit(s.question)||!same(s.question.against,candidate().spec)));
    const candidate=()=>fit(s.plan)?s.plan.value:resolve();
    const sameDraft=p=>p&&ProposalEdits.equal(p.value,resolve())&&ProposalEdits.equal(p.hints,resolve().ideas||[]);
    const envelope=()=>({target,spec:copy(candidate().spec)});
    const named=()=>target==='instance'?'This step':target==='library'?'Saved Cog':'New Agent';
    const title=()=>named()+' · '+(resolve().spec.name||resolve().spec.step.label||'Untitled');
    const waiting=()=>applying||checking||!!s.running;
    function remember(){
      if(!showing())return;
      const field=$('cbIntent');
      s.caret=[field.selectionStart,field.selectionEnd,field.selectionDirection];
    }
    function tab(name,focus=false){
      s.tab=name;
      $('cbWork').dataset.tab=name;
      for(const el of host.querySelectorAll('[data-page]'))el.setAttribute('aria-pressed',String(el.dataset.page===name));
      if(!focus)return;
      if(name==='request'){
        $('cbIntent').focus();
        $('cbIntent').setSelectionRange(...s.caret);
      }else $(name==='compare'?'cbCompare':'cbMap').focus();
    }
    function openBuilder(){
      if(!here())return;
      s.open=true;redraw();tab(s.tab,true);
    }
    function back(){
      if(applying||!showing())return;
      remember();s.open=false;approval=null;s.turn++;
      redraw();$('cgBuild')?.focus();
    }
    function status(note,bad=false){
      s.note=note;s.bad=bad;
      if(showing()){
        $('cbStatus').textContent=note;
        $('cbStatus').classList.toggle('bad',bad);
        if(bad&&$('cbRequest').getClientRects().length===0)tab('request');
      }
    }
    function label(){
      return s.running?'Smith · Waiting':s.plan?'Review proposal':s.question?'Answer Smith':s.text?'Smith · Draft':'Smith';
    }
    function resetReview(){
      approval=null;s.turn++;
      if(showing())$('cbReview').replaceChildren();
    }
    function controls(){
      if(!showing())return;
      $('cbSettings').disabled=waiting();
      if(!s.running)$('cbClock').replaceChildren();
      const stale=outdated(),busy=waiting(),empty=!s.text.trim();
      $('cbLocal').disabled=$('cbPreview').disabled=busy||empty||stale;
      $('cbDiscard').hidden=!s.plan&&!s.question;
      $('cbRecover').hidden=!!s.plan||!!s.question||!s.rejected;
      $('cbDiscard').disabled=$('cbRecover').disabled=busy;
      $('cbRestore').hidden=!s.last||!!s.text;
      $('cbApply').hidden=!s.plan||!!s.question;
      $('cbApply').disabled=!fit(s.plan)||stale||!!s.question||busy||!here()||!!approval||
        (!!$('cbConsent')&&!$('cbConsent').checked)||sameDraft(s.plan);
      $('cbPreview').textContent=s.plan?'Review revision…':'Review Codex request…';
      $('cbQuestion').textContent=(stale?'Previous question · ':'')+(s.question?.ask||'');
      $('cbQuestion').hidden=!s.question;
      $('cbIntent').placeholder=s.question?'Answer the question…':s.plan?'Describe a correction…':
        'For example, compare public research on a topic and return citations and open questions.';
      $('cbHeading').textContent=stale?'Earlier design':s.plan?'Proposed design':'Current design';
      $('cbMode').textContent=stale?'The design changed. Discard this earlier reply to start from the current draft.':
        s.question?'Answer before editing connections, or discard this reply and revise the design.':
        s.plan?'Preview only · Applying changes this draft. Review saving and run access separately.':
        'You can also use your words directly as the instructions. No model call.';
      $('cbFull').disabled=busy;
    }
    function showPlan(){
      if(!showing())return;
      const plan=s.plan||{value:resolve(),hints:resolve().ideas||[]},before=resolve();
      const edit=fit(s.plan)&&!s.question&&!waiting()?adjust:null;
      const map=$('cbMap'),compare=$('cbCompare');
      const scroll=[map.scrollTop,compare.scrollTop];
      const expanded=[...compare.querySelectorAll('details[open]')].map(el=>el.querySelector('summary').textContent);
      CogProposal.board(plan,catalog(),edit);
      CogProposal.properties(plan,before,catalog(),edit,s.plan?(fit(s.plan)?'Proposed':'Earlier proposal'):'Current');
      for(const el of compare.querySelectorAll('details')){
        const text=el.querySelector('summary').textContent;
        if(expanded.includes(text)||text.startsWith('Task requirements')&&expanded.some(k=>k.startsWith('Task requirements')))el.open=true;
      }
      map.scrollTop=scroll[0];compare.scrollTop=scroll[1];
      const changed=!same(before.spec.step.config.access,plan.value.spec.step.config.access);
      const gaps=CogPlan.issues(plan,catalog());
      const needs=changed?'I reviewed the change to eligible tools and skills. ':'';
      const missing=gaps.length?'I understand that setup is still needed. ':'';
      $('cbConfirm').innerHTML=s.plan&&(needs||missing)?
        '<label class="cgCheck"><input type="checkbox" id="cbConsent"> '+esc(needs+missing)+'No permissions are granted.</label>':'';
      if($('cbConsent'))$('cbConsent').onchange=controls;
      controls();
    }
    function adjust(fn,element){
      if(!current()||waiting()||s.question||outdated()||!fit(s.plan)||!element?.isConnected)return;
      const backup=copy(s.plan);
      const id=element.id,slot=element.dataset.plan;
      resetReview();
      try{fn();status('Changed the proposal. Review the resulting access and requirements.');}
      catch(e){s.plan=backup;status(e.message,true);}
      showPlan();
      const next=id?$(id):[...$('cbMap').querySelectorAll('[data-plan]')].find(el=>el.dataset.plan===slot);
      if(next)next.focus({preventScroll:true});
    }
    function stage(result,original){
      const plan=CogPlan.proposal(resolve(),s.plan,result);
      const from=resolve().spec,to=plan.value.spec;
      if((target==='instance'&&(!ProposalEdits.equal(from.inputs,to.inputs)||from.step.id!==to.step.id))||
        ((target==='instance'||from.step.config.contract)&&!same(from.step.config.fields,to.step.config.fields)))
        throw Error('The reply changed a locked input or output. Review the original design.');
      s.plan={...plan,base:copy(resolve().spec),when:revision()};
      s.question=null;s.rejected=null;
      s.last=original;
      if(s.text===original){s.text='';s.caret=[0,0];if(showing())$('cbIntent').value='';}
      status('Ready to compare. Nothing was applied.');
    }
    function useLocal(){
      if(!current()||waiting()||!s.text.trim()||outdated())return;
      resetReview();
      const {inputs,step}=candidate().spec;
      stage({summary:'Use your words as the complete instructions. Other settings stay as shown.',
        design:{label:step.label,output:step.id,inputs,fields:step.config.fields,prompt:s.text}},s.text);
      showPlan();tab('compare',true);
    }
    function discard(){
      if(!current()||waiting())return;
      resetReview();s.rejected=s.plan;s.plan=null;s.question=null;
      if(!s.text&&s.last){$('cbIntent').value=s.text=s.last;s.caret=[s.text.length,s.text.length];}
      status('Kept the current draft. Your request stays in Smith.');showPlan();tab('request',true);
    }
    function recover(){
      if(!current()||waiting()||!s.rejected||s.question||s.plan)return;
      resetReview();s.plan=s.rejected;s.rejected=null;
      status('Recovered for comparison only.');showPlan();tab('compare',true);
    }
    function held(){
      return providerChoice.reason||(['prior_attempt','trial_storage','trial_stopped'].includes(providerChoice.hold)?
        providerChoice.hold:'');
    }
    function material(){
      const intent=s.question?'Request\n'+s.question.request+'\nQuestion\n'+s.question.ask+'\nAnswer\n'+s.text:s.text;
      return {mode:'codex',cogDraft:envelope(),intent,fullPrompt:$('cbFull').checked};
    }
    function matches(ticket){
      return current()&&ticket.turn===s.turn&&ticket.at===revision()&&ticket.plan===s.plan&&
        same(ticket.data,material())&&same(ticket.policy,providerChoice);
    }
    async function preview(){
      if(!current()||waiting()||!s.text.trim()||outdated())return;
      resetReview();
      if(held()||providerChoice.canSelect)
        return status(held()?explain(held()):'Choose Codex in Settings first. This draft stays in Designer.',true);
      const item={turn:s.turn,at:revision(),plan:s.plan,data:material(),policy:copy(providerChoice)};
      status('Preparing the exact request locally…');checking=true;controls();
      try{
        const view=await api('build-preview',item.data);
        if(!matches(item))return;
        if(!view.ticket||!view.material||!view.base||view.cogTarget!==target)
          throw Error('This preview does not match the Agent. Review the current draft.');
        const count=longRequestCount(item.data.intent);
        approval={...item,view};
        $('cbReview').innerHTML=`<strong>${esc(title())}</strong>
          <p>${esc(providerChoice.label||'Codex')} · One turn · No automatic retries</p>
          <p>${esc(CogProposal.policy())}. This can use your allowance.</p>
          <p>${s.plan?'Proposed':'Current'} job, ports, fields, requirements, resource counts and your request${s.question?', including the question and answer':''}. No parent workflow, input values, account list or skill contents.</p>
          <details><summary>Exact request · ${view.bytes.toLocaleString()} bytes</summary><pre>${esc(view.prompt)}</pre>
          <strong>Response format</strong><pre>${esc(json(view.schema))}</pre></details>
          ${count?`<p>${count.toLocaleString()} characters in the longer request. Studio will send the full text.</p>`:''}
          <div class="row wrap">${button('cbCancel','Keep editing','')+button('cbSend','Send one turn','primary')}</div>`;
        click('cbSend',send);
        click('cbCancel',()=>{resetReview();controls();status('Nothing sent.');tab('request',true);});
        status('Check the recipient and contents before sending.');
        $('cbReview').scrollIntoView({block:'nearest'});
      }catch(e){if(matches(item))status(e.message,true);}
      finally{checking=false;controls();}
    }
    async function send(){
      const a=approval;
      if(!a||waiting())return;
      if(!matches(a)||held()||providerChoice.canSelect){
        resetReview();controls();status('Something changed. Review this Agent again.',true);return;
      }
      const request=s.text,view=a.view;
      const data={...a.data,ticket:view.ticket,material:view.material,confirmed:true,longRequest:!!longRequestCount(a.data.intent)};
      resetReview();
      const job=s.running={};
      // The user may switch to manual design while waiting. Keep compatible replies for review,
      // but never draw them over another editor, a reset or an intervening edit.
      const unchanged=()=>s.running===job&&owns()&&here()&&revision()===a.at&&s.plan===a.plan&&
        same(a.data.cogDraft,envelope())&&same(a.policy,providerChoice);
      const timer=StudioWait.start($('cbClock'),'Waiting for Smith');
      status('You can keep typing. Changes to the design will make this reply stale.');showPlan();
      try{
        const reply=await BuilderFixes.submit(data,0,unchanged,api,timer,false);
        if(!unchanged()||reply.material!==view.material||reply.base!==view.base||reply.cogTarget!==target){
          status('A reply arrived for an earlier design. The current draft is unchanged. Review your request before sending again.',true);
          return;
        }
        if(reply.question){
          s.question={request:a.data.intent,ask:reply.question,against:copy(a.data.cogDraft.spec),base:copy(resolve().spec),when:revision()};
          s.last=request;
          if(s.text===request){s.text='';s.caret=[0,0];if(showing())$('cbIntent').value='';}
          status('Smith has a question. Nothing was applied.');
        }else stage(reply,request);
      }catch(e){
        const hold=e.providerHold||e.code;
        if(['prior_attempt','trial_storage','trial_stopped'].includes(hold)&&same(a.policy,providerChoice)){
          providerChoice.hold=hold;updateComposer(false);
        }
        status(e.message+' No changes applied. No automatic retry.',true);
      }finally{
        timer.stop();
        if(s.running===job){
          s.running=null;
          $('cogEditor')?.dispatchEvent(new CustomEvent('cog-return',{detail:s}));
        }
      }
    }
    async function apply(){
      const p=s.plan;
      if(!current()||!fit(p)||outdated()||waiting()||approval||$('cbApply').disabled)return;
      const copyOf=copy(p.value),base=copy(resolve()),consent=$('cbConsent');
      if(consent&&!consent.checked)return;
      applying=true;host.inert=true;
      status('Checking this draft and its pinned skills locally…');
      try{
        await api('cog-check',{cogDraft:{target,spec:copyOf.spec},layout:copyOf.layout,
          priorAccess:base.spec.step.config.access??null});
        if(!showing()||!here()||p!==s.plan||!fit(p)||!same(p.value,copyOf)||!same(resolve(),base)||
          consent!==$('cbConsent')||(consent&&!consent.checked)){
          status('The draft changed during review. Nothing was applied.',true);return;
        }
        s.rejected=null;s.plan=null;s.question=null;s.open=false;s.tab='request';
        s.note='Applied to the design only. Review the draft before saving or changing a workflow.';s.bad=false;
        commit(copyOf,p.hints);
      }catch(e){status(e.message,true);}
      finally{applying=false;host.inert=false;controls();}
    }
    host.addEventListener('cog-return',e=>{
      if(e.detail!==s||!present())return;
      if(showing()){
        status(s.note,s.bad);showPlan();
        if($('cbIntent').value!==s.text)$('cbIntent').value=s.text;
        if(s.question)tab('request');
        else if(!s.bad&&!s.text&&s.plan&&document.activeElement!==$('cbIntent'))tab('compare');
      }else if($('cgBuild'))$('cgBuild').textContent=label();
    });
    function render(){
      approval=null;s.turn++;
      $('heading').textContent='Design Cog';
      host.innerHTML=`<div class="cgBar">
        ${button('cbBack','‹ Manual design','')}<strong id="cbTarget">${esc(title())}</strong>
        <span class="grow"></span><span id="cbHeading"></span></div>
        <div class="cbPages">${[['request','Smith'],['map','Connections'],['compare','Compare']].map(([id,name])=>
          `<button data-page="${id}">${name}</button>`).join('')}</div>
        <div id="cbWork">
          <section id="cbRequest" aria-label="Smith for this Agent">
            <h3>Build one Agent</h3>
            <p id="cbQuestion"></p>
            <label for="cbIntent">Describe the job or a change</label>
            <textarea rows="6" id="cbIntent"></textarea>
            <p id="cbMode"></p>
            <div class="row wrap">${button('cbPreview','Review Codex request…','primary')+
              button('cbLocal','Use as instructions','')+button('cbRestore','Restore request','quiet')}</div>
            <div id="cbReview"></div>
            <details class="cbOptions"><summary>Provider and request size</summary>
              <p>${esc(providerChoice.label||'Codex')} · ${esc(CogProposal.policy())}</p>
              <label class="cgCheck"><input type="checkbox" id="cbFull"> Review a prompt over 64 KiB</label>
              <small>One turn at a time. No automatic retries. Settings apply to the workspace.</small>
              ${button('cbSettings','Codex settings…','')}</details>
            <div id="cbClock"></div>
            <div id="cbStatus" role="status"></div>
          </section>
          <section id="cbMap" aria-label="Proposed Agent connections" tabindex="0"></section>
          <section id="cbCompare" aria-label="Compare Agent properties" tabindex="0"></section></div>
        <div class="cgFoot">
          ${button('cbDiscard','Discard','')+button('cbRecover','Recover comparison','')}
          <span class="grow" id="cbConfirm"></span>
          ${button('cbApply','Apply to draft','primary')}</div>`;
      for(const el of host.querySelectorAll('[data-page]'))el.onclick=()=>tab(el.dataset.page,true);
      const field=$('cbIntent');
      field.value=s.text;
      field.oninput=()=>{
        s.text=field.value;remember();resetReview();controls();
        if(!waiting())status('');
      };
      field.onselect=field.onblur=field.onkeyup=remember;
      field.setSelectionRange(...s.caret);
      click('cbBack',back);click('cbDiscard',discard);click('cbRecover',recover);
      click('cbLocal',useLocal);click('cbPreview',preview);click('cbApply',apply);
      click('cbRestore',()=>{field.value=s.last;field.oninput();s.caret=[s.text.length,s.text.length];tab('request',true);});
      click('cbSettings',()=>{if(!waiting()){remember();resetReview();providerSettings();}});
      $('cbFull').onchange=()=>{resetReview();controls();};
      if(s.running)$('cbClock').textContent='Waiting for an earlier request. Check Inbox for long calls.';
      tab(s.tab);status(s.note,s.bad);showPlan();
    }
    function refresh(){
      if(showing()&&!applying&&!s.running)showPlan();
    }
    return {open,openBuilder,back,render,label,refresh};
  }
  return {create};
})();
