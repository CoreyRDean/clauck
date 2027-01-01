'use strict';
// The server verifies the selected journal and owns the macOS confirmation.
// Neither rendering this panel nor closing it can submit a decision.
window.UnknownHold=(()=>{
  const hash=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v);
  const exact=v=>esc(typeof v==='string'?v:JSON.stringify(v,null,2));
  function mount(box,source,target){
    const review=source.recoveryReview;
    const {id,digest}=source,seq=review?.revision;
    if(!review||!Number.isSafeInteger(seq)||seq<1||!hash(digest)||
       !(review.retired===true||(review.candidate===true&&review.holdBinding==='unbound'&&
         hash(review.evidence?.snapshotHash)&&hash(review.evidence?.markerHash)))) return;
    const selected=()=>run?.id===id&&run.digest===digest&&runNode===target&&
      run.events?.at(-1)?.seq===seq&&run.recoveryReview?.revision===seq&&
      run.replayBlocked?.includes(target)&&!run.needsBaseline&&!run.needsRecovery;
    if(!selected())return;
    box.insertAdjacentHTML('beforeend',button('unknownReview','Review permanent hold'));
    const opener=$('unknownReview');
    opener.onclick=()=>{
      if(!opener.isConnected||!selected()||$('modal').open)return;
      modal('Review permanent hold','<section id="unknownPanel" aria-labelledby="heading"></section>');
      const root=$('unknownPanel');
      const active=()=>$('modal').open&&$('unknownPanel')===root;
      const base={id,seq,digest};
      let snapshot=review.evidence?.snapshotHash,marker=review.evidence?.markerHash;
      let retired=review.retired===true,busy=false;
      function draw(body,focus='unknownStatus'){
        root.innerHTML=body;
        const el=$(focus);
        el.focus();
        el.scrollIntoView({block:'nearest'});
      }
      const status=message=>'<p id="unknownStatus" tabindex="-1" role="status">'+esc(message)+'</p>';
      function stop(message,refresh=true){
        if(!active())return;
        draw(status(message)+(refresh?button('unknownRefresh','Review again'):''));
        if(refresh)$('unknownRefresh').onclick=()=>submit('unknown-preview');
      }
      function display(data){
        if(!['pending','retired'].includes(data?.status)||!hash(data.ticket)||
           !hash(data.snapshotHash)||!hash(data.markerHash)||
           (snapshot&&snapshot!==data.snapshotHash)||(marker&&marker!==data.markerHash)||
           (retired&&data.status!=='retired'))
          return stop('The records changed. Close this review and refresh the run.',false);
        snapshot=data.snapshotHash;
        marker=data.markerHash;
        retired=data.status==='retired';
        const records='<details><summary>Local record fingerprints</summary><p>Run snapshot</p><code>'+
          snapshot+'</code><p>Separate hold</p><code>'+marker+'</code></details>';
        const fresh=()=>Number.isFinite(data.expiresAt)&&Date.now()/1000<data.expiresAt;
        if(!fresh())return stop('This review expired. Review the current records again.');
        const effect='<p>The earlier request may have used allowance or credits. The separate hold has no run ID. Its time cannot link it to this run.</p>'+
          '<p>This decision cannot be undone. It never retries the request, unlocks Codex, authorizes spending or resumes schedules.</p>';
        if(!retired){
          const c=data.clients,counts=['apps','workers','schedulers'];
          const readable=c&&counts.every(k=>Number.isSafeInteger(c[k])&&c[k]>=0);
          const complete=readable&&c.complete===true;
          const seen=readable&&counts.some(k=>c[k]>0);
          const allowed=data.canConfirm===true&&complete&&!seen;
          const findings=seen?'<ul class="unknownBlockers">'+
            (c.apps?'<li>Other Studio apps open · '+c.apps+'</li>':'')+
            (c.workers?'<li>Other Clauck workers or helpers · '+c.workers+'</li>':'')+
            (c.schedulers?'<li>Loaded Clauck scheduling or background jobs · '+c.schedulers+'</li>':'')+'</ul>':'';
          const guide=(seen?findings+
            (c.apps||c.workers?'<p>Save work in the other copies. Quit them normally and let any remaining workers finish. Keep this copy open.</p>':'')+
            (c.schedulers?'<p>A loaded scheduler can start again while idle. The older scheduler runs outside Studio. Leave the hold in place while it is loaded.</p>':''):'')+
            (!complete?'<p>Studio could not complete the local check. Keep the hold in place.</p>':'')+
            (complete&&!seen?'<p>No other known Clauck client was found in this snapshot. A custom launcher or a later start may be missed. If unsure, keep the hold.</p>':'')+
            '<details><summary>What Studio checked</summary><p>Studio looks for other copies, common Clauck workers and loaded jobs for this Mac user. It checks again before and after Mac confirmation. It stops nothing and saves no process list.</p></details>';
          draw(status(allowed?'Keep this result permanently unknown?':seen?'Other Clauck activity detected':'Keep the current hold')+
            guide+(allowed?'':button('unknownRefresh','Check again'))+effect+
            '<p><strong>Live testing will still be unavailable.</strong> A separate offline example uses a sample reply. You can close this window and keep the current hold.</p>'+records+
            (allowed?'<label class="unknownCheck"><input id="unknownClosed" type="checkbox" autocomplete="off">'+
              '<span>I closed all other Clauck apps and stopped all Clauck workers and older schedulers.</span></label>'+
              '<p>macOS will ask you to confirm.</p><button id="unknownRecord" type="button" disabled>Keep permanently unknown</button>':
              '<p>Confirmation is unavailable. Keep the hold in place.</p>'));
          if(!allowed){
            $('unknownRefresh').onclick=()=>submit('unknown-preview');
            return;
          }
          const check=$('unknownClosed'),record=$('unknownRecord');
          check.checked=false;
          check.onchange=()=>{record.disabled=!check.checked;};
          record.onclick=()=>{
            if(record.disabled||!check.checked||!record.isConnected)return;
            if(!fresh())return stop('This review expired. Review the current records again.');
            return submit('unknown-record',{ticket:data.ticket,clientsClosed:true,permanent:true});
          };
          return;
        }
        const plan=data.plan;
        if(plan?.liveAvailable!==false||plan.attemptLimit!==1||typeof plan.reason!=='string'||
           !plan.reason.trim()||!hash(plan.graphHash)||!['available','reserved','completed'].includes(data.rehearsal))
          return stop('The original result stays permanently unknown. The example could not be verified.',false);
        const ready=data.rehearsal==='available';
        draw(status('Original result permanently unknown. Replay stays blocked.')+
          '<p>No new spending or schedule access was granted.</p>'+records+
          '<h3>Three herbs</h3><p>A separate example with sample data. It cannot verify the earlier result or test live access. Changing this run can prevent reopening the example.</p>'+
          '<div class="unknownChoices"><div id="unknownLive" aria-disabled="true" aria-describedby="unknownReason">'+
          '<strong>Live · 1 attempt unavailable</strong><p id="unknownReason">'+esc(plan.reason)+'</p></div>'+
          (ready?button('unknownOffline','Try offline once','primary'):'<p>'+(data.rehearsal==='reserved'?
            'The offline attempt was reserved. Its result is unconfirmed.':'The offline attempt already completed.')+'</p>')+
          '</div><details><summary>Offline example details</summary><p>Sample input</p><pre>'+exact(plan.input)+
          '</pre><p>Expected output</p><pre>'+exact(plan.expected)+'</pre><code>'+plan.graphHash+'</code></details>');
        if(ready){
          const offline=$('unknownOffline');
          offline.onclick=()=>{
            if(!offline.isConnected)return;
            if(!fresh())return stop('This review expired. Review the current records again.');
            return submit('unknown-rehearse',{ticket:data.ticket});
          };
        }
      }
      async function submit(op,extra={}){
        if(!active()||busy)return;
        if(!selected())return stop('The run changed. Close this review and refresh the run.',false);
        busy=true;
        draw(status(op==='unknown-preview'?'Reading the selected records…':
          op==='unknown-record'?'Waiting for confirmation…':'Trying the offline example…'));
        try{
          const data=await api(op,{...base,...extra});
          if(!active())return;
          if(!selected())return stop('The run changed. Close this review and refresh the run.',false);
          if(op!=='unknown-rehearse')return display(data);
          if(data?.mode!=='offline'||data.attempts!==1||data.providerCalls!==0||data.output===undefined)
            return stop('Studio could not verify the offline result. Review its status before continuing.');
          draw(status('Offline example completed. No provider calls.')+
            '<pre id="unknownOutput" tabindex="0">'+exact(data.output)+'</pre>'+
            '<p>The original result remains permanently unknown. Live use stays blocked.</p>');
        }catch(error){
          stop('Studio could not confirm this action. '+error.message);
        }finally{busy=false;}
      }
      return submit('unknown-preview');
    };
  }
  return {mount};
})();
