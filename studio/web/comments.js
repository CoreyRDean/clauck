'use strict';
// Private threads live alongside an exact graph version, never in its portable definition.
globalThis.CanvasComments=(()=>{
  let scope, panel, pins, timer;
  const drafts=new Map();
  const key=a=>JSON.stringify(a.kind==='node'?['node',a.id]:
    ['edge',a.from,a.to,a.port,a.outlet,a.type,a.when]);
  const label=a=>a.kind==='node'?(node(a.id)?.label||a.id):
    (node(a.from)?.label||a.from)+' → '+(node(a.to)?.label||a.to)+' · '+a.port;
  const editable=()=>!locked&&!snapshot;
  const current=s=>s&&s===scope&&editable()&&s.epoch===epoch&&s.rev===revision&&s.source===graph;
  const matches=s=>current(s)&&!drag&&same(s.graph,graph);
  const at=a=>scope.data.threads.filter(t=>key(t.anchor)===key(a));
  function element(a){
    const target=a.kind==='node'?'[data-node="'+a.id+'"]':
      '[data-edge="'+graph.edges.findIndex(e=>key(e)===key(a))+'"]';
    return $(outline?'outline':'stage').querySelector(target);
  }
  function position(){
    if(!outline&&pins) for(const pin of pins.children){
      const a=pin.anchor;
      const n=a.kind==='node'?node(a.id):null;
      const wire=n?null:element(a)?.querySelector('text');
      if(!n&&!wire) continue;
      const x=n?n.x+198:Number(wire.getAttribute('x'));
      const y=n?n.y:Number(wire.getAttribute('y'));
      pin.style.left=(view.x+x*view.z)+'px';
      pin.style.top=(view.y+y*view.z-(wire?16:0))+'px';
    }
    if(!panel) return;
    const {box,anchor}=panel;
    const rect=element(anchor)?.getBoundingClientRect();
    if(!rect) return close(false);
    const left=rect.right+12+box.offsetWidth<=innerWidth-8?rect.right+12:rect.left-box.offsetWidth-12;
    box.style.left=Math.max(8,Math.min(innerWidth-box.offsetWidth-8,left))+'px';
    box.style.top=Math.max(8,Math.min(innerHeight-box.offsetHeight-8,rect.top-12))+'px';
  }
  function markers(){
    pins?.remove();
    pins=null;
    if(outline) for(const el of $('outline').querySelectorAll('[data-notes]')) delete el.dataset.notes;
    if(!scope?.data?.threads.length) return;
    pins=document.createElement('div');
    pins.className='commentPins';
    const seen=new Set();
    for(const {anchor} of scope.data.threads){
      const id=key(anchor);
      if(seen.has(id)) continue;
      seen.add(id);
      const threads=at(anchor),count=threads.filter(t=>!t.resolved).length;
      const hint=(count?count+' open':'Resolved')+' · Comments on '+label(anchor);
      if(outline){
        const row=element(anchor);
        if(row) row.dataset.notes=count?String(count):'✓';
        continue;
      }
      const pin=document.createElement('button');
      pin.type='button';
      pin.anchor=anchor;
      pin.title=hint;
      pin.setAttribute('aria-label',hint);
      pin.className=count?'':'resolved';
      pin.innerHTML=count?(count>1?String(count):icon('comment',15)):icon('check',16);
      pin.onpointerdown=e=>e.stopPropagation();
      pin.onkeydown=e=>e.stopPropagation();
      pin.onclick=guard(()=>open(anchor,pin,true));
      pins.append(pin);
    }
    if(!outline) $('stage').append(pins);
    position();
  }
  function sync(){
    paths.comment='M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-5 4v-4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM7 9h10M7 13h6';
    if(editable()) for(const wire of $(outline?'outline':'wires').querySelectorAll('[data-edge]')){
      wire.setAttribute('aria-keyshortcuts','Shift+F10');
      wire.setAttribute('aria-haspopup','menu');
      if(!outline){
        wire.setAttribute('tabindex','0');
        wire.setAttribute('aria-label',wire.querySelector('title').textContent);
      }
    }
    if(current(scope)){
      if(scope.outline!==outline){scope.outline=outline;close(false);}
      if(outline) markers();
      return;
    }
    clearTimeout(timer);
    close(false);
    scope=null;
    markers();
    if(!editable()||!graph.nodes.length) return;
    const s=scope={source:graph,rev:revision,epoch,outline};
    // Coalesce keystrokes while the inspector is changing an unsaved graph.
    timer=setTimeout(()=>load(s).catch(()=>{}),230);
  }
  async function load(s){
    if(!current(s)||s.busy) return;
    if(s.loading) return s.loading;
    s.graph=copy(graph);
    s.loading=api('comments-load',{graph:s.graph}).then(data=>{
      if(!current(s)||!same(s.graph,graph)) return;
      s.data=data;
      markers();
      return data;
    }).finally(()=>s.loading=null);
    return s.loading;
  }
  async function change(s,delta){
    if(!matches(s)||s.busy||s.loading) return false;
    s.busy=true;
    try{
      const data=await api('comments-change',{graph:s.graph,version:s.data.version,...delta});
      if(!current(s)||data.pin!==s.data.pin) return false;
      s.data=data;
      markers();
      return true;
    }finally{s.busy=false;}
  }
  function close(restore=true){
    if(!panel) return;
    const {box,anchor,events,origin}=panel;
    panel=null;
    events.abort();
    box.remove();
    if(restore) (origin.isConnected?origin:element(anchor))?.focus({preventScroll:true});
  }
  async function open(anchor,origin,existing=false){
    if(!editable()||drag||CycleEditor.active()||!finishInspectorEdit()) return;
    if(!current(scope)) sync();
    const s=scope;
    if(!s||s.busy) return notify('Finish saving the comment first.');
    clearTimeout(timer);
    close(false);
    const box=document.createElement('section'),events=new AbortController();
    const p=panel={anchor,box,events,origin};
    box.id='canvasComment';
    box.setAttribute('role','dialog');
    box.setAttribute('aria-label','Comments on '+label(anchor));
    box.tabIndex=-1;
    box.textContent='Loading comments…';
    document.body.append(box);
    position();
    box.focus({preventScroll:true});
    const outside=e=>{if(!box.contains(e.target)) close(false);};
    window.addEventListener('pointerdown',outside,{capture:true,signal:events.signal});
    window.addEventListener('resize',position,{signal:events.signal});
    $('outline').addEventListener('scroll',position,{signal:events.signal});
    box.onkeydown=e=>{
      e.stopPropagation();
      if(e.isComposing) return;
      if(e.key==='Escape'){e.preventDefault();close();return;}
      if(e.key==='Tab'){
        const focus=box.querySelectorAll('button:enabled,textarea:enabled,select:enabled');
        const first=focus[0],last=focus[focus.length-1];
        if(document.activeElement===(e.shiftKey?first:last)||!first){
          e.preventDefault();(e.shiftKey?last:first)?.focus();
        }
      }
    };
    try{
      const data=await load(s);
      if(panel!==p) return;
      if(!data||!matches(s)) return close(false);
      const all=at(anchor);
      render(p,existing===true?(all.find(t=>!t.resolved)||all[0])?.id:existing||'');
    }catch(error){if(panel===p){close();notify(error.message);}}
  }

  function render(p,id){
    if(p!==panel) return;
    const s=scope,{anchor,box}=p,{pin,version}=s.data;
    const all=at(anchor),thread=all.find(t=>t.id===id);
    p.thread=thread?.id;
    const draft=JSON.stringify([pin,key(anchor),p.thread]);
    const resolved=thread?.resolved;
    const select=all.length?'<select aria-label="Choose a thread"><option value="">New comment</option>'+
      all.map((t,i)=>'<option value="'+esc(t.id)+'" '+(t===thread?'selected':'')+'>'+
        (t.resolved?'Resolved':'Thread')+' '+(i+1)+' · '+esc(t.messages[0].text.slice(0,36))+'</option>').join('')+'</select>':'';
    const actions=thread?'<div class="row commentTools"><button data-op="'+(resolved?'reopen':'resolve')+'">'+
      icon(resolved?'undo':'check',15)+(resolved?'Reopen':'Resolve')+'</button>'+
      '<button data-op="delete">Remove thread</button></div>':'';
    const messages=(thread?.messages||[]).map((m,i)=>
      '<article><small>'+esc(new Date(m.at).toLocaleString([], {month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}))+
      '</small><p dir="auto">'+esc(m.text)+'</p>'+
      (!resolved&&globalThis.draftCommentChange?'<div class="row" data-message="'+i+'">'+
        '<button data-op="question">'+icon('spark',14)+'Ask Smith</button>'+
        '<button data-op="change">Propose change</button></div>':'')+'</article>').join('');
    box.innerHTML='<div class="row"><strong class="grow cut" title="'+esc(label(anchor))+'">'+
      esc(label(anchor))+'</strong><button data-op="close" aria-label="Close comments">'+icon('close')+'</button></div>'+
      '<small>Private to this graph version</small>'+select+actions+
      (messages?'<div class="commentHistory">'+messages+'</div>':'')+
      (messages&&!resolved&&globalThis.draftCommentChange?'<small>Smith opens a draft with the chosen message. Review before sending.</small>':'')+
      (!resolved?'<textarea maxlength="4000" rows="2" aria-label="'+(thread?'Reply':'Add comment')+
        '" placeholder="'+(thread?'Write a reply…':'Add a comment…')+'"></textarea>'+
        '<div class="row commentSubmit"><small class="grow">Local only</small><button class="primary" data-op="post">'+
        (thread?'Reply':'Comment')+'</button></div>':'')+
      '<div class="commentError" role="alert"></div>';
    const get=q=>box.querySelector(q),input=get('textarea'),choice=get('select'),history=get('.commentHistory');
    const valid=()=>matches(s)&&s.data.pin===pin&&s.data.version===version;
    if(choice) choice.onchange=()=>render(p,choice.value);
    if(input){
      input.value=drafts.get(draft)||'';
      input.oninput=()=>{
        if(input.value) drafts.set(draft,input.value);else drafts.delete(draft);
        get('[data-op=post]').disabled=!input.value.trim();
      };
      input.oninput();
      input.onkeydown=e=>{
        if(!e.isComposing&&(e.ctrlKey||e.metaKey)&&e.key==='Enter'){
          e.preventDefault();
          if(!e.repeat) get('[data-op=post]').click();
        }
      };
    }
    box.onclick=guard(async e=>{
      const btn=e.target.closest('button'),op=btn?.dataset.op;
      if(!op||p!==panel) return;
      if(op==='close') return close();
      if(op==='reload') return open(anchor,p.origin,p.thread);
      if(s.busy||p.pending) return;
      if(!valid()){
        get('.commentError').textContent='The graph changed. Reopen this comment to check the latest version.';
        return;
      }
      if(op==='delete'&&!btn.dataset.confirm){
        btn.dataset.confirm='yes';
        btn.textContent='Confirm removal';
        return;
      }
      p.pending=true;
      box.setAttribute('aria-busy','true');
      if(input) input.readOnly=true;
      if(choice) choice.disabled=true;
      try{
        if(op==='question'||op==='change'){
          const message=thread.messages[Number(btn.parentElement.dataset.message)];
          const ok=await globalThis.draftCommentChange({mode:op,text:message.text,anchor:copy(anchor),
            label:label(anchor),pin,version,thread:thread.id,current:valid});
          if(ok&&panel===p) close(false);
          return;
        }
        const delta=op==='post'?(thread?{action:'reply',thread:id,text:input.value}:
          {action:'add',anchor,text:input.value}):{action:op,thread:id};
        if(!await change(s,delta)) return;
        if(op==='post'||op==='delete') drafts.delete(draft);
        if(panel!==p) return;
        if(op==='delete'&&!at(anchor).length) return close();
        render(p,thread&&op!=='delete'?id:at(anchor).slice(-1)[0].id);
      }catch(error){
        if(panel!==p) return notify(error.message);
        const alert=get('.commentError');
        alert.innerHTML=esc(error.message)+' <button data-op="reload">Reload comments</button>';
        position();
      }finally{
        p.pending=false;
        box.removeAttribute('aria-busy');
        if(input) input.readOnly=false;
        if(choice) choice.disabled=false;
      }
    });
    position();
    if(history) history.scrollTop=history.scrollHeight;
    (input||get('[data-op=reopen]')||choice)?.focus({preventScroll:true});
  }

  async function reply({pin,version,thread,text}){
    const s=scope;
    if(!s?.data||!matches(s)||s.data.pin!==pin||s.data.version!==version||
       !s.data.threads.some(t=>t.id===thread&&!t.resolved)||typeof text!=='string'||
       !text.trim()||Array.from(text).length>3990) return false;
    try{
      if(!await change(s,{action:'reply',thread,text:'[Smith] '+text})) return false;
      if(panel&&!panel.pending) render(panel,panel.thread);
      return true;
    }catch{return false;}
  }
  return {sync,position,open,label,reply};
})();
