'use strict';
// Inbox owns the clock and polling. This strip never sends run actions or starts work.
globalThis.LongCalls=(()=>{
  const key=c=>JSON.stringify([c.id,c.node,c.attempt,c.nonce]);
  const builder=c=>c.kind==='builder';
  // Keep the original labels for routing and leave run step names untouched.
  const captions=new Map([['Workflow Builder','Smith · Cycle'],['Cog Builder','Smith · Cog'],['Builder repair','Smith · Repair']]);
  const caption=c=>builder(c)?captions.get(c.label)??c.label:c.label;
  const needsChoice=c=>!c.waiting&&!c.stopping&&!c.checking;
  const time=s=>(s>=3600?Math.floor(s/3600)+'h ':'')+Math.floor(s%3600/60)+'m '+String(Math.floor(s%60)).padStart(2,'0')+'s';
  let rows=[],selected='',expanded=false,choice='',ui,notice='';
  const busy=new Set();
  const current=()=>rows.find(c=>key(c)===selected);
  const state=c=>c.checking?'Checking result':c.stopping?'Stopping':c.waiting?'Still waiting':'Still running';
  const set=(el,text)=>{if(el.textContent!==text) el.textContent=text;};
  function mount(){
    const make=(tag,cls,text='')=>{
      const el=document.createElement(tag);
      el.className=cls;
      el.textContent=text;
      return el;
    };
    const bar=make('section','longCalls');
    bar.id='longCalls';
    bar.tabIndex=-1;
    bar.setAttribute('aria-label','Long-running requests');
    const live=make('span','callAnnouncement');
    live.setAttribute('role','status');
    live.setAttribute('aria-atomic','true');
    const summary=make('div','callSummary'),title=make('strong',''),stamp=make('span','callTime');
    const meta=make('small','callMeta'),copy=make('p','callCaution'),error=make('p','callIssue');
    copy.id='longCallWarning';
    error.setAttribute('role','alert');
    summary.append(title,stamp,meta,copy,error);
    const actions=make('div','callActions');
    function button(text,fn,cls='raised'){
      const b=make('button',cls,text);
      b.type='button';
      b.onclick=fn;
      actions.append(b);
      return b;
    }
    const next=button('',()=>{
      const index=rows.findIndex(c=>key(c)===selected);
      review(rows[(index+1)%rows.length],false);
    },'');
    const reopen=button('Review',()=>review(current()));
    const wait=button('Keep waiting',()=>send('wait'));
    const abort=button('Abort attempt…',()=>ask('abort'),'danger raised');
    const retry=button('Retry…',()=>ask('retry'));
    const back=button('Back',()=>cancel());
    const confirm=button('',()=>send(choice),'danger raised');
    back.setAttribute('aria-describedby',copy.id);
    confirm.setAttribute('aria-describedby',copy.id);
    const open=button('Open run',()=>navigate(current()));
    bar.append(live,summary,actions);
    bar.onkeydown=e=>{
      if(e.key==='Escape'&&choice&&!busy.has(selected)){
        e.preventDefault();
        e.stopPropagation();
        cancel();
      }
    };
    document.querySelector('body > header').after(bar);
    return {bar,live,title,stamp,meta,copy,error,next,reopen,wait,abort,retry,back,confirm,open};
  }
  // A modal makes the normal strip unreachable. Keep the same controls, clock and attempt.
  function place(){
    if(!ui)return;
    const bar=ui.bar,c=current();
    const dialog=c&&builder(c)&&(c.label==='Ask Smith'?
      document.querySelector('dialog[open] #smithPanel')?.closest('dialog'):
      c.label==='Cog Builder'&&document.querySelector('dialog[open] #cogEditor')?.closest('dialog'));
    if(dialog){
      if(bar.parentNode!==dialog)dialog.insertBefore(bar,document.getElementById('content'));
    }else if(bar.parentNode?.tagName==='DIALOG')document.querySelector('body > header').after(bar);
  }
  function render(){
    const c=current();
    place();
    if(!c){
      if(ui){ui.bar.hidden=true;set(ui.live,'');}
      return;
    }
    if(!ui){ui=mount();place();}
    const x=ui,pending=busy.has(selected),compact=c.waiting&&!expanded&&!choice&&!c.stopping&&!c.checking;
    x.bar.hidden=false;
    x.bar.classList.toggle('compact',compact);
    const isBuilder=builder(c),title=state(c)+' · '+caption(c);
    set(x.live,isBuilder?title:title+' · attempt '+c.attempt+' · run '+c.id.slice(0,8));
    set(x.title,title);
    x.title.title=title;
    set(x.stamp,time(c.seconds));
    const status=c.checking?'The request ended. Checking the outcome.':
      c.stopping?(isBuilder?'Check Smith before sending again.':
        c.stopping==='retry'?'Review the result in Runs before retrying.':'Waiting for the result.'):
      'Last activity '+time(c.quietSeconds)+' ago. '+(c.quietSeconds>=120?
        'This request may be stuck. You can wait or stop it.':'Studio will keep waiting unless you stop this attempt.');
    set(x.meta,isBuilder?status:c.node+' · Run '+c.id.slice(0,8)+' · Attempt '+c.attempt+' · '+status);
    x.meta.hidden=compact;
    set(x.error,notice);
    x.error.hidden=!notice;
    x.copy.hidden=!choice;
    if(choice){
      const retry=choice==='retry';
      const next=isBuilder?
        (c.node==='question'?'Your question stays with this selection. Check any hold before asking again.':
          retry?'Review the request and any hold in Smith before sending again. Studio will not resend it.':
          'Studio keeps your request in this window and stops automatic fixes.') :
        (retry?'Runs will open. After the attempt stops, review the result and confirm again to send a new request.':
          'Completed work stays saved. No new request will be sent.');
      set(x.copy,'Stop only this attempt? It may already have used your allowance. The final cost may be unknown. '+next);
      set(x.confirm,retry?(isBuilder?'Stop and review in Smith':'Stop and review in Runs'):'Stop this attempt');
    }
    x.reopen.hidden=!compact;
    x.next.hidden=!!choice||rows.length<2;
    set(x.next,'Next · '+(rows.indexOf(c)+1)+' of '+rows.length);
    x.open.hidden=isBuilder||!c.stopping||c.checking;
    x.wait.hidden=!!choice||!!c.stopping||c.checking||compact;
    set(x.wait,c.waiting?'Minimize':'Keep waiting');
    x.abort.hidden=x.retry.hidden=x.wait.hidden;
    x.back.hidden=x.confirm.hidden=!choice;
    for(const b of [x.next,x.reopen,x.wait,x.abort,x.retry,x.back,x.confirm]) b.disabled=pending;
  }
  // A poll may have left before the stop/wait reply. The same attempt can
  // only advance to these states. A changed nonce starts a new history.
  function merge(c,prior){
    return prior?{...c,waiting:c.waiting||prior.waiting,checking:c.checking||prior.checking,
      stopping:c.stopping||prior.stopping,seconds:Math.max(c.seconds,prior.seconds)}:c;
  }
  // Runs and Inbox refresh independently. A terminal state for the same
  // attempt wins over a slower Inbox response. A later attempt stays live.
  function ended(c,snapshot){
    if(builder(c)||c.id!==snapshot?.id) return false;
    const s=snapshot.states?.[c.node];
    return s?.attempts>c.attempt||
      (s?.attempts===c.attempt&&!!s.status&&s.status!=='running');
  }
  function observeRun(snapshot){
    if(!rows.some(c=>ended(c,snapshot))) return false;
    receive({waitingCalls:rows},snapshot);
    return true;
  }
  function receive(data,snapshot){
    const previous=current();
    const old=new Map(rows.map(c=>[key(c),c]));
    rows=(data.waitingCalls||[]).filter(c=>c.seconds>=120&&!ended(c,snapshot)).map(c=>merge(c,old.get(key(c))));
    if(!current()){
      const first=rows.find(needsChoice)||rows[0];
      selected=first?key(first):'';
      choice=notice=''; expanded=false;
    }else if(current().stopping||current().checking){
      choice=notice=''; expanded=false;
    }else if(previous.waiting&&!expanded&&!choice&&!busy.has(selected)){
      const fresh=rows.find(needsChoice);
      if(fresh){selected=key(fresh);notice='';}
    }
    render();
  }
  function review(c,focus=true){
    if(!c||!rows.some(x=>key(x)===key(c))) return;
    selected=key(c);
    expanded=true;
    choice=notice='';
    render();
    if(focus) (current().checking||current().stopping&&builder(current())?ui.bar:current().stopping?ui.open:ui.wait).focus();
  }
  function ask(action){
    if(!current()||busy.has(selected)||current().stopping||current().checking) return;
    choice=action;
    notice='';
    render();
    ui.back.focus();
  }
  function cancel(){
    const original=ui[choice];
    choice='';
    render();
    original.focus();
  }
  async function send(action){
    const c=current(),target=selected;
    if(!c||busy.has(target)||c.stopping||c.checking||!action||(action!=='wait'&&action!==choice)) return;
    if(action==='wait'&&c.waiting){
      expanded=false; render(); ui.reopen.focus();
      return;
    }
    const {id,node,attempt,nonce}=c,origin=run?.id;
    if(builder(c)&&action!=='wait'){
      // A reply may arrive during this POST. Prevent a late validation
      // failure from automatically starting another turn in this submission.
      const matched=globalThis.BuilderFixes?.stopFor?.(id);
      if(matched&&action==='retry'&&!document.querySelector('dialog[open]')){
        if(c.node==='question')globalThis.Smith?.returnToQuestion(id);
        else globalThis.BuilderDock?.open();
      }
    }
    busy.add(target);
    notice='';
    render();
    let accepted=false;
    try{
      const {call}=await api('long-call',{id,node,attempt,nonce,choice:action});
      if(!call||key(call)!==target) throw Error('The attempt changed.');
      // A newer poll may already have removed or replaced this attempt.
      rows=rows.map(x=>key(x)===target?merge(call,x):x);
      accepted=true;
    }catch(error){
      if(selected===target) notice='Request unconfirmed. Check '+(builder(c)?'Smith':'Runs')+'. '+error.message;
    }finally{
      busy.delete(target);
      if(selected===target){expanded=false;choice='';}
      render();
    }
    if(!accepted) return;
    if(action==='retry'&&!builder(c)){if(run?.id===origin) await navigate(c);}
    else if(selected===target&&!current().checking&&!document.querySelector('dialog[open]')&&document.activeElement===document.body)
      (action==='wait'?ui.reopen:builder(c)?ui.bar:ui.open).focus();
  }
  async function navigate(c){
    // A modal, drag or newly focused field wins over a late response.
    const safe=()=>!document.hidden&&!document.querySelector('dialog[open]')&&
      !document.activeElement?.matches('input,select,textarea,[contenteditable]')&&!acting&&!drag;
    if(!c||builder(c)||!safe()||!finishInspectorEdit()) return;
    let opened=false;
    try{
      await openRun(c.id,data=>{
        if(!safe()||!data.states[c.node]||data.states[c.node].attempts!==c.attempt) return false;
        return opened=true;
      });
      if(!opened||run?.id!==c.id||!safe()) return;
      Inbox.unfollow();
      RunInspector.manual();
      RunInspector.move(c.node);
      RunInspector.showStep();
    }catch(error){
      if(safe()) notify('Open Runs to check this attempt. '+error.message);
    }
  }
  const engaged=()=>!!ui&&!ui.bar.hidden&&(!!choice||ui.bar.contains(document.activeElement));
  return {receive,observeRun,review,place,engaged,rows:()=>rows,count:()=>rows.filter(needsChoice).length,key,state,caption};
})();
