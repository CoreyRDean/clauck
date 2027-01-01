'use strict';
// A Halt closes this run at the root. It never authorizes cancellation of another run.
globalThis.HaltUI=(()=>{
  const title=mode=>mode==='hard'?'Hard':'Soft';
  const warning='A Halt in this Cycle can stop the entire parent run, including other branches.';
  const impact='Hard requests cancellation of active steps. Sent requests can still finish. Stopping does not undo earlier changes.';
  function contains(g){
    return g?.nodes.some(n=>n.kind==='halt'||(n.kind==='dynamic'&&n.config.allowHalt)||(pinned(n)&&n.config.limit!==0&&contains(g.packages[n.config.pin])));
  }
  function notice(g){
    return contains(g)?'<p class="haltNotice"><strong>Whole run</strong> · '+warning+' Review this permission before starting.</p>':'';
  }
  function editor(n){
    const wire=graph.edges.find(e=>e.to===n.id);
    return '<section class="haltEditor">'+
      '<p class="haltNotice"><strong>Stops the whole run</strong> · Even in a nested Cycle, this ends the parent run and all its branches. A skipped Halt has no effect.</p>'+
      '<label>Stop mode<select id="haltMode">'+
      '<option value="soft" '+(n.config.mode==='soft'?'selected':'')+'>Soft · Finish active steps</option>'+
      '<option value="hard" '+(n.config.mode==='hard'?'selected':'')+'>Hard · Stop now</option></select></label>'+
      '<p>Soft blocks new work and lets active steps finish. '+impact+'</p>'+
      field('haltReason','Reason · up to 400 characters',n.config.reason,3)+
      (wire?'<label>When to halt<select id="haltWhen">'+
        (wire.type==='boolean'?[['always','Whenever a value arrives'],['true','On true'],['false','On false'],
          ['only-true','Only on true'],['only-false','Only on false']]:[['always','Whenever a value arrives']])
        .map(([k,v])=>'<option value="'+k+'" '+(wire.when===k?'selected':'')+'>'+v+'</option>').join('')+
        '</select></label><p>From '+esc(wire.from)+'. This step has no output.</p>':
        '<p>Connect one input to trigger this Halt. Use a Boolean wire to choose a condition.</p>')+'</section>';
  }
  function bindEditor(n){
    if(locked)return;
    bind('haltMode',v=>{n.config.mode=v;},true);
    bind('haltReason',v=>{
      if(!/[^\p{White_Space}\u001c-\u001f]/u.test(v)||Array.from(v).length>400)
        throw Error('Describe why this run should stop in 1 to 400 characters.');
      n.config.reason=v;
    });
    const wire=graph.edges.find(e=>e.to===n.id);
    if(wire) bind('haltWhen',v=>{wire.when=v;},true);
  }
  function plan(items){
    if(!items?.length)return '';
    return '<div class="haltNotice"><strong>Stops the whole run</strong>'+
      '<p>Any Halt reached here or inside a child Cycle stops new work across all branches. Skipped Halts do nothing. Soft lets active steps finish. '+impact+'</p>'+
      '<details><summary>Review '+items.length+' Halt '+(items.length===1?'step':'steps')+'</summary><ul>'+
      items.map(h=>'<li><strong>'+esc(h.node)+' · '+title(h.mode)+'</strong><small>'+esc(h.reason)+'</small></li>').join('')+
      '</ul></details></div>';
  }
  function canStop(r){
    return r?.status==='halted'&&r.halt?.mode==='soft'&&r.halt.pending.length>0&&
      !r.needsRecovery&&!r.needsBaseline&&Number.isSafeInteger(r.halt.seq);
  }
  function banner(r){
    if(r.status!=='halted')return '';
    const h=r.halt;
    if(!h)return '<p role="alert">Run halted. Refresh to check the stop details.</p>';
    const pending=h.pending.length,hard=h.mode==='hard';
    const count=(n,s)=>n+' '+s+(n===1?'':'s');
    return '<section class="haltNotice" aria-label="Halt details"><strong>'+title(h.mode)+' Halt · '+esc(h.node)+'</strong>'+
      '<p class="haltReason">'+esc(h.reason)+'</p>'+
      '<p role="status">New work stopped across the entire run. '+
      (hard?'Stop requested. ':'')+
      (pending?count(pending,'step')+(pending===1?' is':' are')+(hard?' still pending.':' finishing.'):'No steps are still finishing in Studio.')+'</p>'+
      (h.unresolved.length?'<p class="bad" role="alert">'+count(h.unresolved.length,'unconfirmed outcome')+' · '+esc(h.unresolved.join(', '))+'. Check external effects before repeating work.</p>':'')+
      '<details id="haltRecord"><summary>Stop record · event '+esc(h.seq)+'</summary>'+
      [['Active at Halt',h.active],['Still pending',h.pending],['Acknowledged',h.acknowledged],['Unresolved',h.unresolved]]
        .map(([name,keys])=>'<p>'+name+' · '+esc(keys.join(', ')||'None')+'</p>').join('')+'</details>'+
      '<p>Earlier effects remain. Future scheduled runs are unchanged.</p>'+
      (canStop(r)?button('haltHard','Stop now · Hard…','raised'):'')+'</section>';
  }
  function bindRun(r){
    if(!canStop(r)||!$('haltHard'))return;
    const control=$('haltHard'),id=r.id,expected=r.halt.seq;
    const current=()=>!acting&&run===r&&$('haltHard')===control&&canStop(r)&&r.halt.seq===expected;
    click('haltHard',async()=>{
      if(!current()||!confirm('Escalate to a Hard stop for this run?\n\n'+impact+'\n\nRun '+id+' · '+r.halt.pending.length+' pending'))return;
      if(!current())return;
      acting=true;control.disabled=true;
      clearTimeout(polling);readSequence++;
      try{
        await api('action',{id,command:'halt-hard',expected});
        if(run?.id===id)await refreshRun();
      }catch(error){
        if(run?.id===id)schedule(true);
        throw error;
      }finally{acting=false;control.disabled=false;}
    });
  }
  return {editor,bindEditor,notice,plan,banner,bindRun};
})();
