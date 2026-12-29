'use strict';

window.ProviderHold=(()=>{
  function message(state){
    if(state?.reason==='busy') return 'The local turn record is busy. Wait a moment, then reopen settings.';
    if(state?.reason==='account') return 'Check your personal Codex account and usage before continuing.';
    if(state?.reason==='balance_changed') return 'Your account or credit balance changed. Check Codex usage before continuing.';
    if(state?.status==='stopped') return 'This session stopped. Check the run result and Codex usage before continuing.';
    return 'Studio could not verify the local turn record. Keep the record intact and reopen settings to check again.';
  }

  async function mount(el,afterChange){
    const section=document.createElement('section');
    section.className='providerHold';
    section.setAttribute('aria-live','polite');
    el.replaceChildren(section);
    el.hidden=false;
    const active=()=>el.contains(section)&&el.isConnected;
    function add(tag,text,parent=section){
      const item=document.createElement(tag);
      item.textContent=text;
      parent.append(item);
      return item;
    }

    function render(state,submitted=false){
      section.replaceChildren();
      if(state?.status==='clear'){
        if(!submitted){el.hidden=true;return;}
        add('p','Review recorded. No turn was sent or retried.');
        return;
      }
      add('h3','Review previous turn');
      if(state?.status!=='pending'){
        add('p',message(state));
        return;
      }
      const {at,ticket}=state;
      if(!Number.isSafeInteger(at)||at<=0||at>=1e11||typeof ticket!=='string'||!ticket.trim()){
        add('p',message());
        return;
      }
      const date=new Date(at*1000);
      const time=add('time',date.toLocaleString(undefined,{
        year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',second:'2-digit',timeZoneName:'short'
      }));
      time.dateTime=date.toISOString();
      add('p','Studio cannot confirm the outcome. This turn may have used your allowance or credits.');
      add('p','If the result is unclear or your credits changed, leave the hold in place.');
      const label=add('label','');
      const check=add('input','',label);
      check.type='checkbox';
      add('span','I verified the result and checked usage and credits in my Codex account.',label);
      add('small','Recording this review clears the local hold. It never retries the turn or resumes a run.');
      const button=add('button','Record review and clear hold');
      button.type='button';
      button.disabled=true;
      let submittedOnce=false;
      check.onchange=()=>{button.disabled=submittedOnce||!check.checked;};
      button.onclick=async()=>{
        if(submittedOnce||!check.checked||!active()||!section.contains(button)) return;
        submittedOnce=true;
        check.disabled=button.disabled=true;
        button.textContent='Recording review…';
        let result;
        try{result=await api('provider-ack',{ticket,confirmed:true});}
        catch{result={status:'unavailable'};}
        if(!active()) return;
        render(result,true);
        if(result?.status==='clear'){
          try{await afterChange?.();}
          catch{if(active()) add('p','Reopen settings to refresh the account status.');}
        }
      };
    }

    add('p','Checking the local turn record…');
    let state;
    try{state=await api('provider-hold',{});}
    catch{state={status:'unavailable'};}
    if(active()) render(state);
  }
  return {mount};
})();
