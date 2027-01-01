'use strict';
// Positions and camera belong only to the local design. Links come from the Agent config.
globalThis.CogCanvas=(()=>{
  const limit=x=>Math.round(Math.max(-100000,Math.min(100000,x)));
  const scale=z=>Math.round(Math.max(.1,Math.min(2,z))*100)/100;
  const rowName=r=>r.kind==='tool'?CogShelf.toolNames[r.id]:r.id;
  function mount({draft,resolve,config,linked,change,commit,switchLink,add,remove,say,catalog,refresh}){
    const stage=$('cgStage'),world=$('cgWorld'),lines=$('cgWires'),center=$('cgCenter'),root=$('cogEditor');
    const layout=resolve().layout,camera=layout.view;
    const cardNodes=[];
    let gesture=null,swallow=false;
    const tools=Object.keys(CogShelf.toolNames).map(id=>({kind:'tool',id,digest:''}));
    const label=(v)=>v.kind==='tool'?'File tool':'Skill';
    function wire(x,y,a,b){
      const bend=Math.max(50,Math.abs(a-x)*.48);
      return `M ${x} ${y} C ${x+bend} ${y}, ${a-bend} ${b}, ${a} ${b}`;
    }
    function paint(){
      world.style.transform=`translate(${camera.x}px,${camera.y}px) scale(${camera.z})`;
      stage.style.backgroundPosition=camera.x+'px '+camera.y+'px';
      $('cgScale').textContent=Math.round(camera.z*100)+'%';
      for(const [el,pos] of [[center,layout.center],...cardNodes]){
        el.style.left=pos.x+'px';el.style.top=pos.y+'px';
      }
      const x=layout.center.x,y=layout.center.y+center.offsetHeight/2;
      const d=cardNodes.filter(([,r])=>linked(config().access,r))
        .map(([el,r])=>wire(r.x+el.offsetWidth,r.y+el.offsetHeight/2,x,y));
      if(gesture?.active&&gesture.type==='wire'){
        const {el,row,end}=gesture;
        d.push(wire(row.x+el.offsetWidth,row.y+el.offsetHeight/2,end.x,end.y));
      }
      lines.innerHTML=d.map(v=>'<path d="'+v+'"/>').join('');
    }
    function fit(){
      if(!stage.isConnected)return;
      const all=[[center,layout.center],...cardNodes],w=stage.clientWidth,h=stage.clientHeight;
      const left=Math.min(...all.map(([,p])=>p.x)),top=Math.min(...all.map(([,p])=>p.y));
      const width=Math.max(...all.map(([el,p])=>p.x+el.offsetWidth))-left;
      const height=Math.max(...all.map(([el,p])=>p.y+el.offsetHeight))-top;
      camera.z=scale(Math.min((w-42)/width,(h-92)/height,1));
      camera.x=limit((w-width*camera.z)/2-left*camera.z);
      camera.y=limit((h-46-height*camera.z)/2-top*camera.z);
      paint();
    }
    function reveal(row){
      const el=cardNodes.find(([,r])=>r.id===row.id)?.[0];
      if(!el)return;
      const w=stage.clientWidth,h=stage.clientHeight, z=camera.z;
      const shift=(x,space,extent)=>x<10?10-x:Math.min(0,space-extent-10-x);
      camera.x=limit(camera.x+shift(row.x*z+camera.x,w,el.offsetWidth*z));
      camera.y=limit(camera.y+shift(row.y*z+camera.y,h-45,el.offsetHeight*z));
      paint();
      el.querySelector('[data-link]').focus({preventScroll:true});
    }
    function zoom(goal,x=stage.clientWidth/2,y=stage.clientHeight/2){
      const z=scale(goal);
      camera.x=limit(x-(x-camera.x)*z/camera.z);camera.y=limit(y-(y-camera.y)*z/camera.z);
      camera.z=z;paint();
    }
    function local(event){
      const rect=stage.getBoundingClientRect();
      return {x:limit((event.clientX-rect.left-camera.x)/camera.z),y:limit((event.clientY-rect.top-camera.y)/camera.z)};
    }
    function options(){
      const index=$('cgOptions');
      index.replaceChildren();
      const skills=draft.tab==='skills';
      $('cgSkills').setAttribute('aria-pressed',String(skills));
      $('cgTools').setAttribute('aria-pressed',String(!skills));
      $('cgRefresh').hidden=!skills;
      const values=skills?(catalog()?.instructions||[]).map(({id,digest})=>({kind:'skill',id,digest})):tools;
      const query=draft.search.trim().toLowerCase();
      for(const r of values){
        if(!(r.id+' '+rowName(r)).toLowerCase().includes(query))continue;
        const placed=layout.cards.find(c=>c.id===r.id&&c.digest===r.digest);
        const el=document.createElement('button');
        el.type='button';el.className='cgOption';
        el.setAttribute('data-item',r.id);
        el.setAttribute('aria-label',(placed?'Find ':'Place ')+rowName(r)+(r.digest?' '+r.digest.slice(0,10):''));
        el.innerHTML=`<span>${esc(rowName(r))}<small>${esc(r.digest?r.digest.slice(0,10):'Originals')}${placed?' · on canvas':''}</small></span>`;
        el.onpointerdown=e=>start(e,'place',r,el);
        el.onclick=guard(()=>add(r));
        index.append(el);
      }
      if(!index.children.length)index.innerHTML='<p>'+(query?'No matching resources.':
        'No local skills found. Choose Tools for file access.')+'</p>';
    }
    function summary(){
      const {spec}=resolve();
      $('cgName').textContent=spec.step.label||'Unnamed Agent';
      const active=layout.cards.filter(r=>linked(config().access,r)).length;
      $('cgCounts').textContent=active+' connected · '+(layout.cards.length-active)+' inactive';
      $('cgSummary').textContent=spec.inputs.length+(spec.inputs.length===1?' input → ':' inputs → ')+spec.step.id+' · '+spec.step.out;
      for(const [el,r] of cardNodes){
        const missing=r.kind==='skill'&&!catalog()?.instructions?.some(item=>r.id===item.id&&r.digest===item.digest);
        const info=el.querySelector('[data-info]');
        info.textContent=missing?(catalog()?'Missing version':'Check version'):label(r);
        info.classList.toggle('cgAttention',missing);
      }
      paint();
    }
    function start(e,type,row,el){
      if(e.button!==0||!e.isPrimary||gesture||e.ctrlKey)return;
      swallow=false;
      const control=e.currentTarget;
      gesture={id:e.pointerId,control,type,row,el,sx:e.clientX,sy:e.clientY,old:copy(resolve()),ox:row.x,oy:row.y};
      control.setPointerCapture(e.pointerId);
      control.onlostpointercapture=()=>{if(gesture?.id===e.pointerId)cancel();};
      e.stopPropagation();
    }
    function move(e){
      const g=gesture;
      if(!g||g.id!==e.pointerId)return;
      const dx=e.clientX-g.sx,dy=e.clientY-g.sy;
      if(!g.active&&Math.hypot(dx,dy)<4)return;
      g.active=true;g.end=local(e);
      const hit=document.elementFromPoint(e.clientX,e.clientY);
      g.inside=stage.contains(hit)&&!hit?.closest('.cgZoom');
      g.connect=center.contains(hit);
      if(g.type==='pan'||g.type==='card'){
        const z=g.type==='pan'?1:camera.z;
        g.row.x=limit(g.ox+dx/z);g.row.y=limit(g.oy+dy/z);
      }else{
        center.classList.toggle('cgTarget',g.connect);
        if(g.type==='place'){
          if(!g.ghost){
            g.ghost=document.createElement('div');g.ghost.className='cgGhost';
            g.ghost.textContent=rowName(g.row);root.append(g.ghost);
          }
          g.ghost.style.left=(e.clientX+8)+'px';g.ghost.style.top=(e.clientY+8)+'px';
        }
      }
      paint();
    }
    function clear(){
      const g=gesture;gesture=null;
      center.classList.remove('cgTarget');
      g.ghost?.remove();
      if(g.control.hasPointerCapture(g.id))g.control.releasePointerCapture(g.id);
      if(g.active)swallow=true;
      paint();
    }
    function cancel(){
      if(!gesture)return false;
      const {type,row,ox,oy}=gesture;
      if(type==='card'||type==='pan'){row.x=ox;row.y=oy;}
      clear();return true;
    }
    function end(e){
      const g=gesture;
      if(!g||g.id!==e.pointerId)return;
      move(e);clear();
      if(!g.active)return;
      e.preventDefault();
      if(g.type==='card')commit(g.old,false);
      if(g.type==='wire'&&g.connect&&!linked(config().access,g.row))switchLink(g.row);
      if(g.type==='place'&&g.inside){
        const point=g.connect?null:{x:limit(g.end.x-91),y:limit(g.end.y-49)};
        add(g.row,point,g.connect);
      }
    }
    // Replace handlers on every render, including transitions to the review.
    root.onpointerdown=()=>{swallow=false;};
    root.onpointermove=move;root.onpointerup=guard(end);root.onpointercancel=cancel;
    root.onclick=e=>{if(swallow&&e.detail){e.preventDefault();e.stopPropagation();swallow=false;}};
    const clickGuard=event=>{
      if(!swallow||!event.detail)return;
      swallow=false;event.preventDefault();event.stopImmediatePropagation();
    };
    $('cgResources').addEventListener('click',clickGuard,true);
    stage.addEventListener('click',clickGuard,true);
    stage.onpointerdown=e=>{if(!e.target.closest('button,.cgTile,.cgZoom'))start(e,'pan',camera,stage);};
    stage.onwheel=e=>{
      e.preventDefault();
      if(e.ctrlKey||e.metaKey){
        const rect=stage.getBoundingClientRect();
        zoom(camera.z*Math.exp(-e.deltaY*.012),e.clientX-rect.left,e.clientY-rect.top);
      }else{
        camera.x=limit(camera.x-e.deltaX);camera.y=limit(camera.y-e.deltaY);paint();
      }
    };
    function movable(el,row){
      const grip=el.querySelector('.cgDrag');
      grip.tabIndex=0;
      grip.title='Move with the arrow keys or drag';
      grip.setAttribute('aria-label','Move '+(row.id?rowName(row):'Agent')+' with arrow keys');
      grip.onpointerdown=e=>start(e,'card',row,el);
      grip.onkeydown=e=>{
        const delta={ArrowUp:[0,-1],ArrowLeft:[-1,0],ArrowDown:[0,1],ArrowRight:[1,0]}[e.key];
        if(!delta)return;
        e.preventDefault();
        const unit=e.shiftKey?32:8;
        change(()=>{row.x=limit(row.x+delta[0]*unit);row.y=limit(row.y+delta[1]*unit);},false);
        paint();
      };
    }
    movable(center,layout.center);
    for(const r of layout.cards){
      const el=document.createElement('section'),active=linked(config().access,r);
      const verb=active?'Disconnect':'Connect';
      el.className='cgTile cgResource'+(active?' linked':'');
      el.dataset.resource=r.id;
      el.innerHTML=`<div class="cgDrag"><small data-info></small><strong title="${esc(r.id)}">${esc(rowName(r))}</strong></div>
        <div class="cgRow"><button type="button" data-link aria-label="${verb} ${esc(rowName(r))}" title="${verb} · ${esc(r.digest||r.id)}">${verb}</button>
        ${active?'':`<button type="button" data-drop aria-label="Remove ${esc(rowName(r))}" title="Remove inactive card">×</button>`}</div>
        <button type="button" class="cgSocket" tabindex="-1" title="Drag to the Agent or click to ${verb.toLowerCase()}" aria-label="Wire ${esc(rowName(r))}"></button>`;
      world.append(el);cardNodes.push([el,r]);movable(el,r);
      el.querySelector('[data-link]').onclick=guard(()=>{
        switchLink(r);
        const next=[...$('cgWorld').querySelectorAll('[data-resource]')].find(item=>item.dataset.resource===r.id);
        next?.querySelector('[data-link]').focus({preventScroll:true});
      });
      if(!active)el.querySelector('[data-drop]').onclick=guard(()=>remove(r));
      const socket=el.querySelector('.cgSocket');
      socket.onpointerdown=e=>start(e,'wire',r,el);
      socket.onclick=guard(()=>switchLink(r));
    }
    click('cgSelect',()=>$('cgLabel').focus());
    click('cgSkills',()=>{draft.tab='skills';options();});
    click('cgTools',()=>{draft.tab='tools';options();});
    click('cgRefresh',refresh);
    $('cgSearch').oninput=e=>{draft.search=e.target.value;options();};
    click('cgMinus',()=>zoom(camera.z/1.2));click('cgPlus',()=>zoom(camera.z*1.2));click('cgScale',()=>zoom(1));
    $('cgMinus').setAttribute('aria-label','Zoom out');$('cgPlus').setAttribute('aria-label','Zoom in');
    click('cgFit',fit);
    options();summary();
    return {options,summary,reveal,cancel,fit};
  }
  return {mount};
})();
