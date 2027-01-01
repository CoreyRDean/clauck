'use strict';
const StudioCommands=(()=>{
  const fold=value=>String(value).normalize('NFD').replace(/\p{M}/gu,'').toLowerCase();

  // Keep a location in this graph only. A previous command is never a default action.
  let place;
  function current(id){
    if(place&&(place.scope!==epoch||place.rev!==revision||id!==place.id)) place=null;
    return !!place;
  }
  function backLink(panel,id){
    if(!current(id)) return;
    const back=document.createElement('button');
    back.type='button';back.id='backToMatches';back.className='link';
    back.textContent='‹ Back to matches';
    back.title='Back to search results (⌘ K)';
    back.onclick=guard(openCommands);
    panel.prepend(back);
  }

  // Match complete phrases only. Never infer an action from a node label.
  const aliases = [
    [['new cycle'], ['new graph','blank','blank graph','blank cycle','start from scratch','new workflow']],
    [['add cog'], ['add node','add step','add a step','new step','insert step']],
    [['add loop'], ['repeat cycle','repeat a cycle','loop a cycle','add a loop']],
    [['validate','validate graph'], ['check','check graph','check for errors','find errors']],
    [['fit cycle'], ['fit graph','fit to screen','zoom to fit','show whole graph']],
    [['open inbox','decision inbox','inbox'], ['pending decisions','approvals','waiting for me','decision inbox']],
    [['runs','show runs'], ['run history','previous runs','past runs']],
    [['make a copy'], ['save as','duplicate graph','copy graph']],
    [['keyboard shortcuts'], ['hotkeys','key bindings']],
    [['open graphs','open library'], ['graphs','my cycles','saved cycles','saved cogs','my graphs','saved graphs','open graph','open a graph','find a graph']],
    [['get started'], ['help','tutorial','first steps','how to start']],
    [['arrange cycle'], ['arrange graph','tidy up','organize nodes','auto layout','line up steps']],
    [['go to smith'], ['builder','workflow builder','go to workflow builder','describe a cycle','describe a workflow','build with words','write a prompt']],
    [['schedules'], ['recurring runs','repeat schedule','scheduled runs','timers']],
    [['cycle library','package sources'], ['cycle library','reusable steps','browse cycles','saved cycles']],
    [['import markdown'], ['import md','import a markdown file']],
    [['settings'], ['preferences','provider settings']]
  ];

  function rank(text,term,node){
    if(text===term) return 0;
    if(text.startsWith(term)) return 1;
    const words=text.split(/[\s_-]+/);
    if(words.some(word=>word.startsWith(term))) return 2;
    if(text.includes(term)) return 3;
    // Initials are useful for commands. Keep looser matches for navigation only.
    if(term.length>1&&words.map(word=>word[0]).join('')===term) return 4;
    if(!node) return Infinity;
    let cursor=0, skips=0;
    for(const letter of term){
      const at=text.indexOf(letter,cursor);
      if(at<0) return Infinity;
      if(at!==cursor&&!/[\s_-]/.test(text[at-1])) skips++;
      cursor=at+letter.length;
    }
    return 5+skips;
  }

  function results(entries,query){
    const terms=fold(query).split(/\s+/).filter(Boolean);
    const phrase=terms.join(' ');
    const targets=aliases.find(([,phrases])=>phrases.includes(phrase))?.[0];
    const groups=new Map();
    for(const entry of entries){
      const node=entry.group==='Go to Cog';
      let score=0;
      if(phrase&&entry.name===phrase) score=-2;
      else if(!node&&targets){
        if(!targets.includes(entry.name)) continue;
        score=-1;
      }
      else for(const term of terms){
        score+=Math.min(rank(entry.name,term,node),rank(entry.extra,term,node)+1,rank(entry.section,term)+2);
        if(!Number.isFinite(score)) break;
      }
      if(!Number.isFinite(score)) continue;
      if(!groups.has(entry.group)) groups.set(entry.group,[]);
      groups.get(entry.group).push({entry,score});
    }
    const ordered=Array.from(groups.values());
    for(const group of ordered) group.sort((a,b)=>a.score-b.score);
    return ordered.sort((a,b)=>a[0].score-b[0].score);
  }

  // Callers supply the available actions and retain their normal validation.
  function open(source){
    if($('modal').open||document.body.inert||drag) return;
    modal('Commands',`
      <div id="commandSearch">
        ${icon('search',19)}
        <input id="commandQuery" autofocus role="combobox" autocomplete="off" spellcheck="false"
          aria-label="Find a command or Cog" aria-autocomplete="list" aria-expanded="true"
          aria-controls="commandResults" aria-describedby="commandHelp" placeholder="Find a command or Cog">
      </div>
      <div id="commandResults" role="listbox" aria-label="Matches"></div>
      <div id="commandFoot">
        <span id="commandCount" role="status"></span>
        <span aria-hidden="true">↑ ↓ Browse &nbsp; ↵ Choose &nbsp; Esc Close</span>
        <span id="commandHelp" hidden>Use the up and down arrows to browse. Press Return to choose or Escape to close.</span>
      </div>`);
    // Opening the dialog can finish a pending inspector edit on blur.
    function available(){
      const {actions=[],nodes=[],selectNode}=typeof source==='function'?source():source;
      const options=actions.filter(a=>!a.disabled&&typeof a.run==='function')
        .map(a=>({group:'Commands',...a,actionId:a.id}));
      if(typeof selectNode==='function') for(const {id,label,kind,config} of nodes){
        const type=kind==='program'?'Script · '+(config?.language==='python'?'Python':'Bash'):
          kind==='api'?'API call · '+config.method:kind==='script'?'Transform':kind;
        options.push({group:'Go to Cog',nodeId:id,label,kind,detail:type+' · '+id,
          keywords:[id,kind,type],run:()=>selectNode(id)});
      }
      return options;
    }
    const entries=available();
    const scope=epoch, rev=revision;
    for(const [index,entry] of entries.entries()){
      entry.id='commandOption'+index;
      entry.name=fold(entry.label);
      entry.section=fold(entry.group);
      entry.extra=fold([].concat(entry.keywords||[]).join(' '));
    }
    const input=$('commandQuery'),list=$('commandResults'),count=$('commandCount');
    let items=[],active=-1;
    function highlight(index){
      if(!items.length) return;
      if(active>=0) items[active].row.setAttribute('aria-selected','false');
      active=(index+items.length)%items.length;
      const {row}=items[active];
      row.setAttribute('aria-selected','true');
      input.setAttribute('aria-activedescendant',row.id);
      row.scrollIntoView({block:'nearest'});
    }
    function render(resume=false){
      items=[];
      active=-1;
      input.removeAttribute('aria-activedescendant');
      list.replaceChildren();
      for(const group of results(entries,input.value)){
        const section=document.createElement('div');
        section.setAttribute('role','group');
        section.setAttribute('aria-label',group[0].entry.group);
        section.innerHTML='<div class="commandGroup" aria-hidden="true">'+esc(group[0].entry.group)+'</div>';
        for(const {entry} of group){
          const row=document.createElement('div');
          row.id=entry.id;
          row.setAttribute('role','option');
          row.setAttribute('aria-selected','false');
          row.innerHTML=`${entry.kind?tile(entry.kind):''}
            <span class="commandLabel"><bdi>${esc(entry.label)}</bdi>
              ${entry.detail?'<small>'+esc(entry.detail)+'</small>':''}</span>
            ${entry.shortcut?'<kbd>'+esc(entry.shortcut)+'</kbd>':''}
            <span class="commandReturn" aria-hidden="true">↵</span>`;
          items.push({row,entry});
          section.append(row);
        }
        list.append(section);
      }
      list.scrollTop=0;
      count.textContent=items.length===1?'1 match':items.length+' matches';
      if(items.length){
        const prior=resume===true&&place?items.findIndex(({entry})=>entry.nodeId===place.id):-1;
        if(prior>=0) list.scrollTop=place.top;
        highlight(prior>=0?prior:0);
      }
      else list.innerHTML='<div class="commandEmpty" role="presentation">No matches. Try a shorter name or a node ID.</div>';
    }
    let dispatched=false;
    const choose=guard(item=>{
      if(dispatched||!item||!items.includes(item)||!input.isConnected||!$('modal').open||
          $('commandQuery')!==input||$('commandResults')!==list||document.body.inert||drag) return;
      dispatched=true;
      const query=input.value,top=list.scrollTop;
      closeModal();
      if(scope!==epoch||rev!==revision) throw Error('The Cycle changed. Open Commands again.');
      // Closing can restore focus and change the available actions. Use the fresh callback.
      if($('modal').open||document.body.inert||drag) return;
      const chosen=item.entry;
      const sameTarget=a=>a.nodeId===chosen.nodeId&&a.actionId===chosen.actionId&&
        a.group===chosen.group&&a.label===chosen.label;
      const matches=available().filter(sameTarget);
      if($('modal').open||document.body.inert||drag) return;
      if(scope!==epoch||rev!==revision||entries.filter(sameTarget).length!==1||
          matches.length!==1||matches[0].detail!==chosen.detail)
        throw Error('This command changed. Open Commands again.');
      place=chosen.nodeId?{id:chosen.nodeId,scope,rev,query,top}:null;
      return matches[0].run();
    });
    input.oninput=render;
    input.onkeydown=e=>{
      if(e.defaultPrevented||e.isComposing||e.keyCode===229||e.metaKey||e.ctrlKey||e.altKey||e.shiftKey) return;
      if(e.key==='ArrowDown'||e.key==='ArrowUp'){
        e.preventDefault();
        highlight(active+(e.key==='ArrowDown'?1:-1));
      }else if(e.key==='Enter'){
        e.preventDefault();
        if(!e.repeat) choose(items[active]);
      }
    };
    list.onmousedown=e=>{if(e.target.closest('[role=option]')) e.preventDefault();};
    list.onclick=e=>{
      const option=e.target.closest('[role=option]');
      if(option&&!e.defaultPrevented) choose(items.find(item=>item.row===option));
    };
    const resume=current(typeof selection==='string'?selection:null)&&entries.some(entry=>entry.nodeId===place.id);
    if(resume) input.value=place.query;
    render(resume);
    input.focus();
    if(resume) input.select();
  }
  return {open,current,backLink};
})();
