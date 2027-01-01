'use strict';
// A plan here is a verified output of the dependencies operation. A document
// that happens to contain a "tasks" property cannot choose the UI or run code.
const Roadmap=(()=>{
  function mount(parent,plans,context,gateNote){
    const box=document.createElement('section');
    box.className='roadmap';
    box.setAttribute('aria-label','Proposed work');
    parent.append(box);
    box.innerHTML=`<label ${plans.length===1?'hidden':''}>Analysis<select class="planChoice">${plans.map((p,i)=>
      '<option value="'+i+'">'+esc(p.label)+' · '+esc(p.node)+'</option>').join('')}</select></label>
      <div class="taskView"></div>
      ${gateNote?'':'<label>Private feedback · export before closing<textarea class="planNote" rows="3" maxlength="4000"></textarea></label>'}
      <div class="row wrap noteBar"><button class="addRef raised">Reference task in note</button>
      <button class="exportNote raised">Export feedback</button>
      <small role="status"></small></div>`;
    const find=s=>box.querySelector(s), note=gateNote||find('.planNote');
    const panel=find('.taskView'), selector=find('.planChoice');
    let plan, selected;
    const report=find('.noteBar small');
    find('.addRef').onclick=()=>{
      const marker=`[${plan.node} · ${plan.version.slice(0,12)} · ${selected}] `;
      const next=note.value+(note.value?'\n':'')+marker;
      if(next.length>4000){report.textContent='Shorten the note before adding another reference.';return;}
      if(gateNote) $('notes').open=true;
      note.value=next;
      note.dispatchEvent(new Event('input',{bubbles:true}));
      note.focus();
      note.setSelectionRange(next.length,next.length);
    };
    find('.exportNote').onclick=guard(()=>{
      if(!note.value.trim()){
        report.textContent='Add feedback before exporting.';
        if(gateNote) $('notes').open=true;
        note.focus();
        return;
      }
      const referenced=[];
      for(const p of plans.filter(item=>!item.omitted)){
        const ids=p.tasks.map(t=>t.id).filter(id=>note.value.includes('['+p.node+' · '+p.version.slice(0,12)+' · '+id+']'));
        if(ids.length) referenced.push({node:p.node,version:p.version,source:p.projection.source,ids});
      }
      const count=referenced.reduce((n,p)=>n+p.ids.length,0);
      if(!confirm('Save the entire private note, run and revision details with '+count+' task references as local JSON? This will not send feedback or make a decision.')) return;
      const data={format:1,purpose:'feedback only',...context,plans:referenced,note:note.value};
      const link=document.createElement('a');
      link.href=URL.createObjectURL(new Blob([json(data)],{type:'application/json'}));
      link.download='feedback-'+context.graph.slice(0,12)+'.json';
      link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),1000);
    });
    selector.onchange=()=>{
      plan=plans[selector.selectedIndex];
      find('.addRef').disabled=!!plan.omitted;
      if(plan.omitted){
        panel.textContent='This projection exceeds the extra display budget. Check the run journal for the original tasks.';
        return;
      }
      const p=plan.projection,s=p.simulation;
      const byId=new Map(plan.tasks.map(t=>[t.id,t]));
      const slots=new Map(p.schedule.map(t=>[t.id,t]));
      const unlocks=id=>plan.tasks.filter(t=>t.needs.includes(id)).map(t=>t.id);
      const refs=ids=>ids.length?ids.map(id=>`<button data-jump="${esc(id)}">${esc(id)}</button>`).join(''):'None';
      const words=ids=>esc(ids.join(', ')||'None');
      selected=p.criticalPath[0];
      panel.innerHTML=`<div class="row wrap planBar">
        <div class="seg"><button class="mapMode" aria-pressed="true">Map</button><button class="listMode" aria-pressed="false">List</button></div>
        <span class="grow">${p.tasks} tasks · ${p.total} points of work · ${p.scheduledSpan} point span</span>
        <button class="holdMode" aria-pressed="false">Hold ${esc(s.held)}</button></div>
        <p class="holdResult" role="status" hidden></p>
        <div class="taskSpace" aria-label="Task dependencies" role="group"></div>
        <section class="taskDetails" aria-label="Selected task"></section>
        <details class="assumptions"><summary>How the schedule was calculated</summary>
          <p>Dependency minimum · ${p.lowerBound} relative points. Longest path · ${esc(p.criticalPath.join(' → '))}.</p>
          <p>Initially ready · ${words(p.initiallyReady)}. Ready after ${esc(s.held)} finishes · ${words(s.readyAfterConfirmedCompletion)}.</p>
          <p>Delaying ${esc(s.held)} by one point changes the projected span from ${p.scheduledSpan} to ${s.spanWithOnePointDelay}.</p>
          <p>${esc(p.limits)}</p>
          <p>Rejected test cases · ${words(p.rejected)}.</p>
          <p class="mono">${esc(plan.node)} · ${esc(plan.version)}</p></details>`;
      const space=find('.taskSpace'),details=find('.taskDetails');
      let map=true,hold=false;
      const status=id=>hold&&s.affected.includes(id)?(id===s.held?'Held':'Blocked'):p.criticalPath.includes(id)?'Longest path':'';
      function select(id,focus=false){
        selected=id;
        const task=byId.get(id),slot=slots.get(id);
        for(const btn of space.querySelectorAll('button[data-task]')){
          const match=btn.dataset.task===id;
          btn.setAttribute('aria-pressed',String(match));
          if(match&&focus) btn.focus();
        }
        for(const wire of space.querySelectorAll('path')) wire.classList.toggle('traced',[wire.dataset.a,wire.dataset.b].includes(id));
        details.innerHTML=`<div class="row wrap"><strong class="currentTask" aria-live="polite">${esc(id)} · ${esc(task.output)}</strong>
          <span>${esc(task.owner)} · ${task.points} pt · ${slot.start}–${slot.end}${status(id)?' · '+esc(status(id)):''}</span></div>
          <div class="row wrap depends">Needs ${refs(task.needs)}<span>Unlocks</span> ${refs(unlocks(id))}</div>
          <dl>${[['Done when',task.done],['Requirements',task.requirements.join(', ')],['Tests',task.tests.join(', ')],
            ['Risk',task.risk],['Rollback',task.rollback]].map(([k,v])=>'<dt>'+k+'</dt><dd>'+esc(v)+'</dd>').join('')}</dl>`;
        for(const b of details.querySelectorAll('button')) b.onclick=()=>select(b.dataset.jump,true);
      }
      function draw(){
        const buttons=[],wires=[],levels=new Map(),counts=[],coords=new Map();
        for(const {id} of p.schedule){
          const level=1+Math.max(-1,...byId.get(id).needs.map(k=>levels.get(k)));
          levels.set(id,level);
          counts[level]=(counts[level]||0)+1;
        }
        // Separate up to twenty spanning edges. Dense plans keep a
        // bounded viewport and the list always names every prerequisite.
        const railCount=plan.tasks.reduce((sum,t)=>sum+t.needs.filter(
          prev=>levels.get(t.id)-levels.get(prev)>1).length,0);
        const top=Math.min(20,railCount)*6;
        const width=counts.length*198-14,height=Math.max(...counts)*82+24+top;
        let rail=0;
        // Keep each column close to the vertical order of its prerequisites.
        const order=new Map(),lanes=[];
        for(let level=0;level<counts.length;level++){
          const rank=({id})=>{
            const needs=byId.get(id).needs;
            return needs.length?needs.reduce((sum,k)=>sum+order.get(k),0)/needs.length:0;
          };
          const column=p.schedule.filter(t=>levels.get(t.id)===level).sort((a,b)=>rank(a)-rank(b));
          column.forEach(({id},i)=>order.set(id,(i+.5)/column.length));
          lanes.push(...column);
        }
        const used=[];
        for(const {id} of map?lanes:p.schedule){
          const task=byId.get(id), level=levels.get(id), row=used[level]||0;
          used[level]=row+1;
          const x=12+198*level, y=top+16+row*82+(Math.max(...counts)-counts[level])*41;
          coords.set(id,{x,y});
          if(map) for(const prev of task.needs){
            const from=coords.get(prev), a=from.x+158, b=from.y+32, end=y+32;
            const path=x-a<60?`M${a} ${b} C${a+22} ${b} ${x-22} ${end} ${x} ${end}`:
              `M${a} ${b} H${a+16} V${7+6*(rail++%20)} H${x-16} V${end} H${x}`;
            wires.push(`<path d="${path}" data-a="${esc(prev)}" data-b="${esc(id)}"/>`);
          }
          const label=status(id);
          const desc=map?task.output:task.output+' · Needs '+(task.needs.join(', ')||'none');
          buttons.push(`<button data-task="${esc(id)}" class="${hold&&s.affected.includes(id)?'blockedTask':''}"
            ${map?'style="left:'+x+'px;top:'+y+'px"':''} aria-label="${esc(id+' · '+task.output+' · '+task.owner+' · '+task.points+' points · Needs '+(task.needs.join(', ')||'none')+' · '+label)}">
            <span class="row"><strong class="cut">${esc(id)}</strong><small>${esc(label||task.points+' pt')}</small></span>
            <span class="taskOutput">${esc(desc)}</span></button>`);
        }
        space.innerHTML=map?`<div class="taskMap" style="width:${width}px;height:${height}px">
          <svg aria-hidden="true" width="${width}" height="${height}" fill="none">${wires.join('')}</svg>${buttons.join('')}</div>`:
          '<div class="taskList">'+buttons.join('')+'</div>';
        for(const b of space.querySelectorAll('button')) b.onclick=()=>select(b.dataset.task);
        find('.mapMode').setAttribute('aria-pressed',String(map));
        find('.listMode').setAttribute('aria-pressed',String(!map));
        find('.holdMode').setAttribute('aria-pressed',String(hold));
        const msg=find('.holdResult');
        msg.hidden=!hold;
        msg.textContent=hold?'Simulation only · '+s.affected.length+' affected. Still ready · '+(s.readyWithHold.join(', ')||'none')+'. The original schedule stays visible.':'';
        select(selected);
        const current=space.querySelector('[aria-pressed=true]');
        space.scrollTop=Math.max(current.offsetTop-70,0);
        space.scrollLeft=Math.max(current.offsetLeft-120,0);
      }
      find('.mapMode').onclick=()=>{map=true;draw();};
      find('.listMode').onclick=()=>{map=false;draw();};
      find('.holdMode').onclick=()=>{hold=!hold;draw();};
      draw();
    };
    selector.onchange();
  }
  return {mount};
})();
