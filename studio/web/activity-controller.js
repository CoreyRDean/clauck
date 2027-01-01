'use strict';
const ActivityController=(()=>{
  function canLeave(){
    if(snapshot||parents.length||locked){
      notify('Return to the main graph before opening activity.');
      return false;
    }
    if(saving||pendingWrites||acting||preparingBuilder||$('send').disabled||drag||
       $('modal').open||Inbox.dirty()||CycleEditor.active()){
      notify('Finish the current action before opening activity.');
      return false;
    }
    if(window.studioSaveFailed){
      notify('Retry the failed save before opening activity.');
      return false;
    }
    if(dirty()||inspectorDraft||proposal||globalThis.BuilderSteering?.has(messages)||$('intent').value.trim()||edition||repair||builderUpdate){
      notify('Save your graph and finish any draft before opening activity.');
      return false;
    }
    return true;
  }

  function start(host){
    let timer,reading=false,stopped=false,failures=0,opening=0,last;
    async function open(event){
      if(stopped||!canLeave()) return false;
      const serial=++opening,scope=epoch,rev=revision,text=textRevision;
      function currentRequest(){
        if(stopped||serial!==opening) return false;
        if(epoch!==scope||revision!==rev||textRevision!==text){
          notify('The editor changed. Open the activity again.');
          return false;
        }
        return canLeave();
      }
      const {run_id:id,pin}=event;
      try{
        if(id!==undefined){
          if(typeof id!=='string'||!/^[a-f0-9]{32}$/.test(id)) throw Error();
          await openRun(id,data=>{
            if(!currentRequest()) return false;
            if(data.id!==id) throw Error();
            return true;
          });
          return !stopped&&serial===opening&&run?.id===id;
        }
        if(typeof pin!=='string'||!/^[a-f0-9]{64}$/.test(pin)) throw Error();
        // Read a fresh library. A bridge client can save a graph after startup.
        const data=await api('bootstrap');
        if(!currentRequest()) return false;
        const index=data.savedPins.indexOf(pin);
        const source=data.graphSources[index];
        if(source?.origin!=='saved'||source.pin!==pin||!data.graphs[index]) throw Error();
        library=data.graphs;
        savedPins=data.savedPins;
        GraphLibrary.receive(data.graphSources);
        loadGraph(library[index]);
        return true;
      }catch{
        if(!stopped&&serial===opening)
          notify(id===undefined?'This saved graph version is unavailable.':'This run is unavailable.');
        return false;
      }
    }

    async function refresh(){
      if(stopped||reading||document.hidden) return;
      clearTimeout(timer);
      reading=true;
      let next;
      try{
        const data=await api('activity');
        if(data.error||!Array.isArray(data.events)||data.events.some(e=>!e||typeof e!=='object'||Array.isArray(e))) throw Error();
        next=data;
        failures=0;
      }catch{
        failures=Math.min(4,failures+1);
        next={events:last?.events||[],error:'Activity is unavailable. Entries may be out of date.'};
      }finally{
        reading=false;
      }
      if(stopped) return;
      timer=setTimeout(refresh,3000*2**failures);
      if(!same(last,next)){
        window.Activity.render(host,next,{open,refresh});
        last=next;
      }
    }
    function visibility(){
      if(document.hidden) clearTimeout(timer);
      else refresh();
    }
    document.addEventListener('visibilitychange',visibility);
    refresh();
    return ()=>{
      stopped=true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange',visibility);
    };
  }
  return {start};
})();
