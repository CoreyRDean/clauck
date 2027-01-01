'use strict';
// This module owns layout. The original controls still own edits, validation, Save and Run.
window.CanvasRoom=(()=>{
  let expanded=false,ready=false,surface=null,aside,lastSize,prior,stale=false;
  const bookmarks=new WeakMap();
  const available=()=>!locked&&!snapshot&&!outline&&!repair&&!CycleEditor.active();
  const rect=id=>$(id).getBoundingClientRect();
  const card=id=>typeof id==='number'?$('stage').querySelector('[data-edge="'+id+'"]'):Array.from($(outline?'outline':'nodes').querySelectorAll('[data-node]')).find(n=>n.dataset.node===id);
  const dimensions=()=>{
    const {width,height}=rect('stage');
    return {width,height,windowWidth:innerWidth,windowHeight:innerHeight};
  };
  function visibleHeight(){
    if(!ready||outline||!$('stage').clientHeight) return;
    const stage=rect('stage'),dock=rect('compose');
    return Math.max(0,(dock.height?Math.min(dock.top-8,stage.bottom):stage.bottom-52)-stage.top);
  }
  function shift(before,after,layoutChange=false){
    // Recenter only for a deliberate layout switch or an actual window resize.
    // Inbox counts, draft notices and the return from a run can reflow the header.
    if(!layoutChange&&before.windowWidth===after.windowWidth&&before.windowHeight===after.windowHeight)
      return {x:0,y:0};
    return {x:(after.width-before.width)/2,y:(after.height-before.height)/2};
  }
  function adjust(before=lastSize,layoutChange=false){
    if(!ready||outline) return;
    const next=dimensions();
    if(!next.width||!next.height) return;
    lastSize=next;
    if(before?.width&&before.height){
      const delta=shift(before,next,layoutChange);
      if(delta.x||delta.y){
        view.x+=delta.x;
        view.y+=delta.y;
        transform();
      }
    }
    position();
  }
  function remember(){
    if(!ready) return;
    const field=$('intent');
    bookmarks.set(past,{expanded,size:dimensions(),active:document.activeElement.id,
      outline,tab,minimized:BuilderDock.minimized,thread:!$('thread').hidden,
      range:[field.selectionStart,field.selectionEnd,field.selectionDirection],
      scroll:$('panel').scrollTop,inspect:surface?.type==='inspect'});
  }
  function resume(){
    const mark=bookmarks.get(past);
    if(!ready||!mark) return;
    bookmarks.delete(past);
    if(outline!==mark.outline||tab!==mark.tab){
      outline=mark.outline;tab=mark.tab;render();
    }
    if(!locked){
      if(mark.minimized) BuilderDock.makeRoom();
      else BuilderDock.open();
      if(mark.thread){$('thread').hidden=false;thread();}
      $('intent').setSelectionRange(...mark.range);
    }
    if(mark.expanded&&available()) setLayout(true,false);
    adjust(mark.size);
    if(mark.inspect&&expanded&&(current()||edge())) inspect(selection,false);
    $('panel').scrollTop=mark.scroll;
    if($('modal').open) return;
    if(mark.active&&$(mark.active)?.getClientRects().length) $(mark.active).focus({preventScroll:true});
    else focusNode(selection);
  }
  function focusNode(id){
    (typeof id==='string'&&card(id)||$(outline?'outlineTab':'stage')).focus({preventScroll:true});
  }

  // Use the other side of the target near the window edge. Always keep the logo reachable.
  function locate(anchor,w,h,area,gap){
    const left=anchor.left-gap-w,right=anchor.right+gap;
    const useRight=right+w<=area.right||left<area.left&&area.right-anchor.right>=anchor.left-area.left;
    const clamp=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));
    return {left:clamp(useRight?right:left,area.left,area.right-w),top:clamp(anchor.top,area.top,area.bottom-h)};
  }
  function position(){
    if(!surface) return;
    const box=surface.box,canvas=rect('stage');
    const area={left:canvas.left+8,right:canvas.right-8,top:rect('canvasActions').bottom+8,bottom:canvas.bottom-10};
    for(const id of ['compose','builderDock']){
      const dock=rect(id);
      if(dock.height) area.bottom=Math.min(area.bottom,dock.top-6);
    }
    const anchor=surface.spot?{left:surface.spot.clientX,right:surface.spot.clientX,top:surface.spot.clientY}:
      card(surface.id)?.getBoundingClientRect()||{left:area.left,right:area.right,top:area.top};
    box.style.maxHeight=Math.max(64,area.bottom-area.top)+'px';
    const dims=box.getBoundingClientRect();
    const p=locate(anchor,dims.width,dims.height,area,surface.spot?4:12);
    box.style.left=p.left+'px';
    box.style.top=p.top+'px';
  }
  function close(focus=false){
    if(!surface) return;
    const {box,id,compact}=surface;
    surface=null;
    box.classList.remove('canvasFloat');
    for(const prop of ['top','left','max-height']) box.style.removeProperty(prop);
    if(box===$('nodeDrawer')) box.classList.toggle('compact',compact);
    $('floatingHead').hidden=true;
    $('dismissDrawer').hidden=true;
    if(focus) focusNode(id);
  }
  function inspect(id,focus=true){
    const wire=typeof id==='number';
    if(!expanded||!(wire?graph.edges[id]:node(id))||!finishInspectorEdit()) return;
    close();
    settle();
    surface={type:'inspect',id,box:aside};
    $('floatingHead').hidden=false;
    aside.classList.add('canvasFloat');
    // Mount native controls under a visible parent, including unfocused WebKit selects.
    if(selection!==id||tab!=='inspect') select(id);
    position();
    if(focus) ($(wire?'from':'label')||$('dismissInspector')).focus({preventScroll:true});
  }
  function location(e){
    const area=rect('stage');
    // Anchor keyboard menus at the center. Only a pointer asks for exact node coordinates.
    if(!e||e.key||!e.clientX&&!e.clientY) return {clientX:area.left+area.width/2,clientY:area.top+visibleHeight()/2};
    const at=e;
    const v=point(at),x=Math.round(v.x-104),y=Math.round(v.y-59);
    if(Math.abs(x)>100000||Math.abs(y)>100000) return;
    return {clientX:at.clientX,clientY:at.clientY,position:{x,y}};
  }
  function drawer(spot=location()){
    if(!spot||!expanded||!available()||saving||!finishInspectorEdit()) return;
    close();
    settle();
    const box=$('nodeDrawer');
    surface={type:'add',spot,box,compact:box.classList.contains('compact')};
    box.classList.remove('compact');
    box.classList.add('canvasFloat');
    $('dismissDrawer').hidden=false;
    position();
    box.querySelector('[data-insert]:enabled')?.focus({preventScroll:true});
  }
  function beforeInsert(){
    if(surface?.type==='add') close(true);
  }

  const animations=new Set();
  function settle(){
    for(const a of animations) a.cancel();
    animations.clear();
  }
  function moving(){
    return !document.hidden&&matchMedia('(prefers-reduced-motion: no-preference)').matches&&
      !document.documentElement.hasAttribute('data-reduce-motion')&&!matchMedia('(forced-colors: active)').matches;
  }
  function panels(){
    return [['body > header','Y(-105%)'],['#work > nav','Y(-105%)'],['#nodeDrawer','X(-105%)'],['main > aside','X(105%)']]
      .map(([s,d])=>[document.querySelector(s),'translate'+d]).filter(([el])=>el?.offsetWidth)
      .map(([el,away])=>[el,away,el.getBoundingClientRect()]);
  }
  function animateLayout(hide,parts){
    if(!parts||!moving()) return;
    for(const [el,away,box] of parts){
      if(!el.animate||el===surface?.box) continue;
      const frame=hide?{left:box.left+'px',top:box.top+'px',width:box.width+'px',height:box.height+'px',
        right:'auto',bottom:'auto',visibility:'visible',overflow:'hidden'}:{};
      const steps=[{...frame,transform:'none'},{...frame,transform:away}];
      const anim=el.animate(hide?steps:steps.reverse(),{duration:160,easing:'ease-out'});
      animations.add(anim);
      anim.onfinish=anim.oncancel=()=>animations.delete(anim);
    }
  }
  function setLayout(on,keep=true){
    if(!ready||expanded===on) return;
    settle();
    const parts=keep&&on&&moving()?panels():null;
    const before=dimensions(),active=document.activeElement;
    close();
    expanded=on;
    document.body.classList.toggle('canvasFull',on);
    $('maximizeCanvas').hidden=on;
    $('restoreCanvas').hidden=!on;
    if(on){
      prior={active,scroll:$('panel').scrollTop,selection,tab};
      $('restoreCanvas').before($('save'),$('start'));
      $('work').append($('builderDock'));
      // Keep an unfinished field mounted. There may be no selected node for graph settings.
      if(keep&&(inspectorDraft||aside.contains(active)&&active.matches('input,textarea,select'))){
        surface={type:'inspect',id:selection,box:aside};
        $('floatingHead').hidden=false;
        aside.classList.add('canvasFloat');
      }
    }else{
      $('trySafely').before($('save'));
      $('trySafely').after($('start'));
      aside.append($('builderDock'));
      if(keep&&prior.selection===selection&&prior.tab===tab) $('panel').scrollTop=prior.scroll;
    }
    if(keep){
      adjust(before,true);
      if(inspectorDraft) inspectorDraft.input.focus({preventScroll:true});
      else if(!on&&prior.active?.isConnected&&prior.active.getClientRects().length) prior.active.focus({preventScroll:true});
      else if(active===document.body||!active.getClientRects().length||!$('compose').contains(active)&&!aside.contains(active))
        $(on?'restoreCanvas':'maximizeCanvas').focus({preventScroll:true});
    }else lastSize=dimensions();
    if(!on) prior=null;
    if(keep) animateLayout(on,on?parts:moving()?panels():null);
  }
  function leaveScope(){
    setLayout(false,false);
    if(!run||!snapshot) stale=false;
    lastSize=null;
  }
  function toggle(){
    if(!ready||drag||NodeDrawer.placing||document.querySelector('dialog[open]')||document.body.inert) return;
    if(expanded||available()) setLayout(!expanded);
  }
  function key(e,k,input){
    if(!ready||document.querySelector('dialog[open]')||drag||NodeDrawer.placing||e.target.closest?.('#nodeActions')) return false;
    const use=fn=>{e.preventDefault();if(!e.repeat) fn();return true;};
    if(expanded&&k==='escape'&&surface) return use(()=>{if(finishInspectorEdit()) close(true);});
    if(input||e.target.isContentEditable) return false;
    if(k==='m'&&(expanded||available())) return use(toggle);
    if(!expanded) return false;
    if(k==='escape'&&!pending) return use(toggle);
    if(k==='n') return use(()=>drawer());
    if(e.target===$('stage')&&(k==='contextmenu'||(k==='f10'&&e.shiftKey)))
      return use(()=>CycleEditor.actions(e,null));
    return false;
  }

  // A shortcut opens the live panel, recorded output or Inbox. It cannot resolve a hold or make a decision.
  function next(data,missed){
    const meter=RunInspector.reading(data);
    const panel=(label,urgent=true,target='')=>({label,urgent,target});
    if(missed) return panel('Update failed · Refresh',true,'refresh');
    if(data.needsRecovery||data.needsBaseline) return panel(meter.status+' · Inspect');
    if(data.recoveryReview?.separateHold||data.status==='uncertain') return panel('Check result',true,'callRecovery');
    if(data.status==='limited') return commands(data.status).includes('extend')
      ?panel('Review attempt limit',true,'cmd-extend'):panel('Attempt limit · Inspect');
    if(data.status==='paused'&&data.providerHold&&data.events?.at(-1)?.reason==='provider_hold') return panel('Review model hold');
    if(data.workerWarning) return panel('Check worker');
    if(data.queuedWork?.state==='attention') return panel('Check Inbox',true,'inbox');
    if(['halted','rejected','cancelled','completed'].includes(data.status)){
      if(meter.skippedEnd) return panel('No final output · Inspect');
      if(data.status==='completed') return panel('View result',false,'runResults');
      return panel(meter.status+' · Inspect',false);
    }
    const states=Object.values(data.states);
    if(states.some(s=>s.status==='uncertain')) return panel('Check result',true,'callRecovery');
    if(data.status==='failed'||states.some(s=>s.status==='failed')) return panel('Inspect failure',true,'failure');
    if(data.status==='waiting'&&states.some(s=>s.status==='waiting'&&s.token)) return panel('Review decision',true,'showDecision');
    return panel(meter.status+' · View run',false);
  }
  function reading(lost=stale){
    stale=lost;
    if(!ready) return;
    const control=$('runContext');
    const viewing=!!(run&&snapshot);
    document.body.classList.toggle('viewingRun',viewing);
    control.hidden=!viewing;
    control.disabled=openingSequence===readSequence;
    if(!viewing) return;
    const {label,urgent}=next(run,stale);
    if(control.textContent!==label) control.textContent=label;
    control.title=label+' · '+run.id;
    control.dataset.urgent=String(urgent);
    const back=$('return');
    if(!back) return;
    const working=!!(run.queuedWork||run.workerActive||['running','ready'].includes(run.status));
    const title=working?'Work in background':'Return to editor';
    if(back.textContent!==title) back.textContent=title;
    back.classList.toggle('primary',working);
    back.classList.toggle('raised',!working);
    $('backgroundHint').hidden=!working;
  }
  function showContext(){
    if(!snapshot||!run||openingSequence===readSequence) return;
    const {target}=next(run,stale);
    if(target==='refresh') return refreshRun();
    if(target==='inbox') return Inbox.show();
    if(tab!=='runs'){tab='runs';renderPanel();}
    if(target==='runResults'&&$('runResults')) return $('runResults').click();
    if(target==='showDecision'&&$('showDecision')) return $('showDecision').click();
    if(target==='callRecovery'){
      const id=Object.keys(run.states).find(k=>run.states[k].status==='uncertain');
      if(id&&id!==runNode) seekRun(id);
      if($('jumpProblem')) return $('jumpProblem').click();
    }
    if(target==='failure'){
      const id=Object.keys(run.states).find(k=>run.states[k].status==='failed');
      if(id&&id!==runNode) return seekRun(id);
    }
    $('panel').scrollTop=0;
    $('runsTab').focus({preventScroll:true});
    if(target==='callRecovery'||target==='cmd-extend') $(target)?.scrollIntoView({block:'nearest'});
    if(target==='showDecision') RunInspector.showStep();
  }
  function update(){
    if(!ready) return;
    if(expanded&&!available()) setLayout(false);
    if(surface?.type==='inspect'&&surface.id!==selection&&!inspectorDraft) close();
    $('canvasCorner').hidden=!expanded&&!available();
    $('title').title=graph.name+' · v'+graph.version;
    $('versionTag').textContent='v'+graph.version;
    $('versionTag').title='Version '+graph.version;
    reading();
  }
  function init(){
    aside=document.querySelector('main > aside');
    if(!aside||!$('canvasCorner')) return;
    $('restoreCanvas').append(document.querySelector('body > header .brand svg').cloneNode(true));
    $('drawerSize').insertAdjacentHTML('afterend','<button id="dismissDrawer" type="button" title="Close drawer" aria-label="Close drawer" hidden>'+icon('close')+'</button>');
    click('blankAdd',()=>drawer());
    click('maximizeCanvas',toggle);
    click('restoreCanvas',toggle);
    for(const name of ['maximizeCanvas','restoreCanvas']){
      $(name).onpointerdown=e=>e.preventDefault();
      $(name).onkeydown=e=>{if(e.repeat&&['Enter',' '].includes(e.key)) e.preventDefault();};
    }
    click('dismissInspector',()=>close(true));
    click('dismissDrawer',()=>close(true));
    click('runContext',showContext);
    // Let click, wheel and keyboard input reach the real panel, not the graph underneath it.
    window.addEventListener('pointerdown',e=>{
      if(!surface||surface.box.contains(e.target)||e.target.closest('dialog,#nodeActions,#canvasActions')) return;
      if(e.target.closest('#stage,#compose,#builderDock,#zoom')) close();
    },true);
    document.addEventListener('visibilitychange',settle);
    matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change',settle);
    const observer=new ResizeObserver(()=>adjust());
    for(const id of ['stage','builderDock','compose']) observer.observe($(id));
    ready=true;
    lastSize=dimensions();
  }
  return {init,update,reading,available,toggle,key,location,drawer,inspect,focusNode,position,beforeInsert,
    remember,resume,leaveScope,visibleHeight,get expanded(){return expanded;},insertion:()=>surface?.spot?.position};
})();
