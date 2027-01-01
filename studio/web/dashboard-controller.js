'use strict';
// An automatic Inbox read never moves the controls under the user's pointer.
window.StudioDashboard=(()=>{
  const observed=data=>$('dashboardContent')?.observeInbox?.(data);
  const editable=()=>!locked&&!snapshot&&!repair&&!parents.length&&!CycleEditor.active()&&!acting&&!saving&&!preparingBuilder&&!$('send').disabled;
  const sameRun=(r,x)=>x?.id===r.id&&x.digest===r.pin&&x.status===r.status&&x.events?.at(-1)?.seq===r.seq&&
    !x.needsBaseline&&!x.needsRecovery&&!x.halt?.pending?.length&&!x.workerSettling&&!x.queuedWork&&!x.workerActive&&
    (!r.node||x.states?.[r.node]?.status===r.stepStatus);

  async function show({fromLibrary=false,focus,scroll=0,hidden=false}={}){
    if(openingSequence===readSequence||!editable()||!finishInspectorEdit()||!editable()||
       ($('modal').open&&!(fromLibrary&&$('libraryDashboard'))))return;
    const owner=graph,scope=epoch,rev=revision;
    modal('My dashboard',`<section id="dashboardHome">
      <div id="dashboardContent"><p role="status">Checking saved Cycles…</p></div>
      <footer class="row wrap dashboardFooter">
        ${button('dashboardLibrary','Library','quiet')}
        <span id="dashboardUpdate" class="grow" role="status"></span>
        ${button('dashboardRefresh','Refresh','quiet')}
      </footer></section>
      <section id="dashboardPicker" hidden aria-labelledby="dashboardPickTitle">
        <div class="row wrap"><h3 class="grow" id="dashboardPickTitle">Pin a saved Cycle</h3>
          ${button('dashboardCancel','Back','quiet')}</div>
        <label>Find a version<input id="dashboardQuery" type="search" autocomplete="off" placeholder="Name, version or ID"></label>
        <p class="stepHelp">Choose a version to pin. It stays here until you unpin it.</p>
        <div id="dashboardChoices"></div>
      </section>`);
    $('modal').classList.add('dashboardDialog');
    const host=$('dashboardContent'),home=$('dashboardHome'),picker=$('dashboardPicker'),
      refresh=$('dashboardRefresh'),update=$('dashboardUpdate'),query=$('dashboardQuery');
    const owns=()=>host===$('dashboardContent')&&$('modal').open;
    const current=()=>owns()&&editable()&&graph===owner&&scope===epoch&&rev===revision;
    const view=window.StudioDashboardView;
    const changed='This item changed. Refresh the dashboard to check it again.';
    let state=null,library=new Map(),rows=[],latest=null,warning='',snapshotIssue='',busy=false,ready=false;
    const keys=items=>JSON.stringify(items.map(x=>x.key));
    host.observeInbox=data=>{
      if(!current())return;
      latest=data&&!data.warnings?.length?StudioDashboardItems.rows(data):null;
      if(!ready||hidden)return;
      update.textContent=!latest?'Cannot refresh suggestions. Check Inbox.':
        keys(rows)!==keys(latest)?'Run updates available.':'';
    };
    const available=()=>[...library.values()].filter(row=>!state.pins.includes(row.pin));
    function paint(){
      if(!owns())return;
      refresh.disabled=busy;
      $('dashboardLibrary').disabled=busy;
      const pins=(state?.pins||[]).map(pin=>library.get(pin)||{pin,unavailable:'Version unavailable. Check Library or unpin it.'});
      view.render(host,{pins,canPin:!!state&&available().length>0,busy,suggestions:rows,showSuggestions:!hidden,
        empty:!state?'Your saved shortcuts could not be read.':undefined,
        warning:[warning,snapshotIssue].filter(Boolean).join(' ')},invoke);
    }
    async function reload(){
      latest=null;
      const [saved,catalog]=await Promise.allSettled([api('dashboard-read',{}),
        GraphLibrary.dashboardEntries(),Inbox.refreshInbox()]);
      if(!current())return;
      state=saved.value||null;
      library=new Map((catalog.value?.rows||[]).map(row=>[row.pin,row]));
      rows=latest||[];
      snapshotIssue=[saved.reason?.message,catalog.reason?.message,...(catalog.value?.warnings||[]),
        latest===null?'Run suggestions unavailable. Check Inbox.':''].filter(Boolean).join(' ');
      ready=true;
      update.textContent='';
    }
    function reopen(action,key){
      const y=$('content').scrollTop,collapsed=hidden;
      return ()=>show({focus:[action,key],scroll:y,hidden:collapsed});
    }
    async function inspect(key){
      await Inbox.refreshInbox();
      if(!current())return;
      const row=latest?.find(x=>x.key===key);
      if(!row||!rows.some(x=>x.key===key))throw Error(changed);
      const back=reopen('open',key);
      let opened=false;
      await openRun(row.id,data=>{
        if(!current()||!latest?.some(x=>x.key===key)||!sameRun(row,data))return false;
        closeModal();
        opened=true;
        return true;
      });
      if(!opened||run?.id!==row.id||!snapshot)throw Error(changed);
      snapshot.dashboardReturn={id:row.id,open:back};
      if(row.node)seekRun(row.node);
      const target=$('resultLead')||$('stepPath')||$('return');
      if(target){
        if(target.id!=='return')target.tabIndex=-1;
        target.focus({preventScroll:true});
      }
    }
    async function review(pin){
      if(!state.pins.includes(pin)||!library.has(pin))throw Error(changed);
      const binding={pin,revision:state.revision};
      const result=await api('dashboard-review',binding);
      if(!current())return;
      if(!result.graph||result.pin!==pin||result.revision!==binding.revision)throw Error(changed);
      await showRunSheet(result.graph,null,null,false,{pin,dashboard:binding.revision,current,back:reopen('review',pin)});
    }
    // The picker contains saved versions only. Never resolve a name to the newest version.
    function choices(){
      const results=$('dashboardChoices'),needle=query.value.trim().toLowerCase();
      const list=available().filter(row=>[row.name,'v'+row.version,row.pin].join(' ').toLowerCase().includes(needle));
      const seen=new Set(),collisions=new Set();
      for(const {pin} of list){
        const short=pin.slice(0,10);
        if(seen.has(short))collisions.add(short);
        seen.add(short);
      }
      results.replaceChildren();
      if(!list.length)results.textContent='No saved versions match this search.';
      for(const {pin,name,version} of list){
        const el=document.createElement('button'),title=document.createElement('bdi'),info=document.createElement('small');
        el.type='button';
        el.className='item';
        el.dataset.dashboardPin=pin;
        title.textContent=name;
        const label=pin.slice(0,10);
        info.textContent='v'+version+' · '+(collisions.has(label)?pin:label);
        el.append(title,info);
        el.onkeydown=e=>{if(e.key==='Enter'&&(e.isComposing||e.repeat))e.preventDefault();};
        el.onclick=()=>{
          if(el.parentElement!==results||!current()||busy||picker.hidden)return;
          picker.hidden=true;
          home.hidden=false;
          invoke('pin',pin);
        };
        results.append(el);
      }
    }
    function cancelPicker(){
      if(!owns()||picker.hidden)return;
      picker.hidden=true;
      home.hidden=false;
      view.restore(host,'add');
    }
    query.oninput=choices;
    picker.onkeydown=e=>{
      if(e.key!=='Escape'||e.isComposing)return;
      e.preventDefault();
      e.stopPropagation();
      cancelPicker();
    };
    click('dashboardCancel',cancelPicker);
    async function invoke(action,key){
      if(!current()||busy||!picker.hidden)return;
      if(action==='add'){
        if(!state||!available().length)return;
        query.value='';
        choices();
        home.hidden=true;
        picker.hidden=false;
        query.focus();
        return;
      }
      if(action==='hide'||action==='show'){
        hidden=action==='hide';
        update.textContent='';
        if(!hidden)rows=latest||[];
        paint();
        return;
      }
      busy=true;
      warning='';
      if(ready)paint();
      try{
        if(action==='refresh')await reload();
        else if(action==='review')await review(key);
        else if(action==='open')await inspect(key);
        else if(state&&['pin','up','down','remove'].includes(action)){
          const answer=await api('dashboard-change',{action,pin:key,revision:state.revision});
          if(current())state=answer;
        }
      }catch(error){
        warning=error.message||'Cannot confirm that change. Refresh to check your dashboard.';
      }finally{
        busy=false;
        if(owns()){
          if(!current())warning='The editor changed. Close the dashboard and open it again.';
          paint();
          if(action==='pin'&&!view.restore(host,'review',key))view.restore(host,'add');
        }
      }
    }
    refresh.onclick=()=>invoke('refresh');
    click('dashboardLibrary',()=>{if(current()&&!busy)return GraphLibrary.show();});
    await invoke('refresh');
    if(!current()||!focus)return;
    $('content').scrollTop=scroll;
    if(!view.restore(host,...focus))refresh.focus();
  }
  return {show,observed};
})();
