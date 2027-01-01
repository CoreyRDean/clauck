'use strict';
// The drawer owns the gesture. The editor owns configuration, selection and undo.
window.NodeDrawer=(()=>{
  const choices=[
    ['input','Input','Collect a value when the run starts.'],
    ['script','Transform','Change or combine values once, locally.'],
    ['halt','Halt','Stop the entire run, even from a nested Cycle.'],
    ['program','Script','Run Bash or Python as your Mac user.'],
    ['api','API call','Map an HTTPS request and try a sample response.'],
    ['check','Check','Require a match, a value or a format.'],
    ['loop','Loop','Repeat a whole Cycle. Each result feeds the next pass.'],
    ['agent','Agent','Ask a model for a result.'],
    ['review','Review','Have a model review an agent’s work.'],
    ['human','Human','Ask a person for a decision or answers.'],
    ['dynamic','Dynamic Cycle','Review a generated folder plan or custom Cycle before it runs.'],
    ['cycle','Cycle','Choose a saved version of another Cycle.']
  ];
  let root,gesture,swallow=false;
  const available=()=>!locked&&!snapshot&&!outline&&!saving&&!drag&&!CycleEditor.active();
  const enabled=()=>available()&&!$('modal').open&&!document.body.inert;
  function update(){
    if(!root) return;
    root.hidden=locked||!!snapshot||outline;
    if(gesture&&(!enabled()||!gesture.current())) cancel();
    for(const button of root.querySelectorAll('[data-insert]')) button.disabled=!available();
  }

  function start(button,event){
    if(event.button!==0||event.ctrlKey||!event.isPrimary||gesture||!enabled()||!finishInspectorEdit()) return;
    const owner=graph,scope=epoch,rev=revision;
    const current=()=>owner===graph&&scope===epoch&&rev===revision;
    button.setPointerCapture(event.pointerId);
    gesture={button,id:event.pointerId,x:event.clientX,y:event.clientY,current};
  }
  function destination(event){
    const hit=document.elementFromPoint(event.clientX,event.clientY);
    if(!hit||!$('stage').contains(hit)) return;
    const p=point(event);
    const x=Math.round(p.x-104),y=Math.round(p.y-59);
    if(Math.abs(x)<=100000&&Math.abs(y)<=100000) return {x,y};
  }
  function move(event){
    const g=gesture;
    if(!g||event.pointerId!==g.id) return;
    if(!enabled()||!g.current()) return cancel();
    if(!g.preview){
      if(Math.hypot(event.clientX-g.x,event.clientY-g.y)<5) return;
      $('work').classList.add('placingNode');
      g.preview=document.createElement('div');
      g.preview.id='nodePreview';
      g.preview.setAttribute('aria-hidden','true');
      g.preview.textContent=g.button.querySelector('.insertName').textContent;
      document.body.append(g.preview);
    }
    const position=destination(event);
    g.preview.classList.toggle('overCanvas',!!position);
    const style=g.preview.style;
    style.left=event.clientX+'px';
    style.top=event.clientY+'px';
    style.setProperty('--drop-scale',view.z);
  }
  function clear(){
    const g=gesture;
    gesture=null;
    g.preview?.remove();
    $('work').classList.remove('placingNode');
    if(g.button.hasPointerCapture(g.id)) g.button.releasePointerCapture(g.id);
  }
  function cancel(){
    if(!gesture) return;
    swallow=true;
    clear();
  }
  function end(event){
    const g=gesture;
    if(!g||event.pointerId!==g.id) return;
    if(!enabled()||!g.current()) return cancel();
    move(event);
    if(!g.preview){
      clear();
      return;
    }
    event.preventDefault();
    const position=destination(event);
    cancel();
    if(position) return insert(g.button,position);
  }
  function insert(button,position){
    if(!enabled()||!button.isConnected||!finishInspectorEdit()) return;
    const kind=button.dataset.insert;
    const placement={position:position||globalThis.CanvasRoom?.insertion(),button};
    globalThis.CanvasRoom?.beforeInsert();
    if(kind==='cog')return CogShelf.insert(button.dataset.cog,placement);
    if(kind==='cycle'||kind==='loop') return chooseChild(kind==='loop'?'repeat':kind,placement);
    newNode(kind,'',null,placement);
  }
  function placed(n,{position,button}){
    if(!position){
      // Keep the current scale when adding repeatedly. Pan only to reveal the new node.
      const {w,h}=bounds(),stage=$('stage').getBoundingClientRect();
      const composer=$('compose').getBoundingClientRect();
      const visible=composer.height?Math.min(h,composer.top-stage.top):h;
      function shift(start,size,extent){
        if(extent<size+24) return (extent-size)/2-start;
        return Math.max(12-start,Math.min(0,extent-12-start-size));
      }
      view.x+=shift(view.x+n.x*view.z,208*view.z,w);
      view.y+=shift(view.y+n.y*view.z,118*view.z,Math.max(64,visible));
      transform();
    }
    $('insertStatus').textContent='Added '+n.label+' · '+n.id+'. Edit it in the Inspector.';
    if(globalThis.CanvasRoom?.expanded) return CanvasRoom.focusNode(n.id);
    if(button?.isConnected) button.focus({preventScroll:true});
  }
  function init(){
    root=$('nodeDrawer');
    if(!root) return;
    root.innerHTML=`<div class="insertHead"><strong>Cogs</strong>
      <button id="drawerSize" type="button" aria-pressed="false" aria-label="Compact Cog drawer" title="Compact Cog drawer">
        <svg aria-hidden="true" width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
          <rect x="2" y="3" width="16" height="14" rx="2"/><path d="M8 3v14M5 6v8"/>
        </svg>
      </button></div>
      <p class="insertHelp">Drag or click to add</p>
      <div class="insertList">${choices.map(([kind,name,help])=>
        `<button type="button" data-insert="${kind}" aria-label="Add ${name}" title="${name} · ${help} Drag to the canvas or click to add."${['cycle','loop'].includes(kind)?' aria-haspopup="dialog"':''}>
          ${icon(kind,19)}<span class="insertName">${name}</span><span class="insertGrip" aria-hidden="true"></span></button>`
      ).join('')}</div>
      <span role="status" id="insertStatus"></span>`;
    $('drawerSize').onclick=()=>{
      const compact=root.classList.toggle('compact');
      $('drawerSize').setAttribute('aria-pressed',String(compact));
      $('drawerSize').title=compact?'Show Cog names':'Compact Cog drawer';
    };
    const buttons=Array.from(root.querySelectorAll('[data-insert]'));
    function bind(button,buttons,index){
      button.onpointerdown=guard(e=>start(button,e));
      button.onlostpointercapture=e=>{if(gesture?.id===e.pointerId) cancel();};
      button.onclick=guard(()=>insert(button));
      button.onkeydown=e=>{
        if(e.repeat&&(e.key==='Enter'||e.key===' ')) e.preventDefault();
        if(e.metaKey||e.ctrlKey||e.altKey||e.shiftKey) return;
        const next={ArrowDown:index+1,ArrowRight:index+1,ArrowUp:index-1,
          ArrowLeft:index-1,Home:0,End:buttons.length-1}[e.key];
        if(typeof next!=='number') return;
        e.preventDefault();
        buttons[(next+buttons.length)%buttons.length].focus();
      };
    }
    buttons.forEach((b,i)=>bind(b,buttons,i));
    globalThis.CogShelf?.mount(root,bind);
    window.addEventListener('pointerdown',()=>{swallow=false;},true);
    window.addEventListener('pointermove',move,true);
    window.addEventListener('pointerup',guard(end),true);
    window.addEventListener('pointercancel',e=>{if(gesture?.id===e.pointerId) cancel();},true);
    window.addEventListener('blur',cancel);
    window.addEventListener('keydown',event=>{
      if(!gesture) return;
      if(event.key==='Escape') cancel();
      event.preventDefault();
      event.stopImmediatePropagation();
    },true);
    // A captured pointer may still produce a click after a drop or cancellation.
    window.addEventListener('click',event=>{
      if(swallow&&event.detail){
        swallow=false;
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    },true);
    update();
  }
  return {init,update,placed,get placing(){return !!gesture;}};
})();
