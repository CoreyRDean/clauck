'use strict';
// Only the caller loads data, changes pins or opens other surfaces.
window.StudioDashboardView=(()=>{
  // Suggestion bindings can include decision tickets. Keep these keys out of markup.
  const bindings=new WeakMap();
  const keyOf=el=>bindings.get(el)??el.dataset.dashboardKey;
  const controls=host=>Array.from(host.querySelectorAll('[data-dashboard-action]'));
  const matches=(el,action,key)=>el.dataset.dashboardAction===action&&keyOf(el)===key;
  const scroller=host=>host.closest('#content')||host;
  function reveal(host,el){
    if(!el||el.disabled||!host.isConnected)return false;
    el.focus({preventScroll:true});
    if(host.ownerDocument.activeElement!==el)return false;
    const area=scroller(host),frame=area.getBoundingClientRect(),rect=el.getBoundingClientRect();
    if(rect.top<frame.top+6)area.scrollTop+=rect.top-frame.top-6;
    else if(rect.bottom>frame.bottom-6)area.scrollTop+=rect.bottom-frame.bottom+6;
    return true;
  }
  function restore(host,action,key=''){
    return reveal(host,controls(host).find(el=>matches(el,action,key)));
  }
  function render(host,model,onAction){
    const doc=host.ownerDocument,prior=doc.activeElement,area=scroller(host),scroll=area.scrollTop;
    const previous=controls(host),focused=previous.includes(prior);
    const expanded=new Set(previous.filter(el=>el.tagName==='SUMMARY'&&el.parentElement.open)
      .map(el=>el.dataset.dashboardKey));
    const {pins,suggestions,warning,busy=false,canPin,showSuggestions=true}=model;
    const make=(tag,cls,text)=>{
      const el=doc.createElement(tag);
      if(cls)el.className=cls;
      if(text!=null)el.textContent=text;
      return el;
    };
    const view=make('div','studioDashboard');
    view.setAttribute('aria-busy',String(busy));
    function identify(el,action,key){
      el.dataset.dashboardAction=action;
      if(action==='open')bindings.set(el,key);
      else el.dataset.dashboardKey=key;
    }
    function button(action,key,text,label,style,disabled=false){
      const el=make('button',style,text);
      el.type='button';
      identify(el,action,key);
      if(label){
        el.setAttribute('aria-label',label);
        el.title=label;
      }
      if(disabled||busy){
        // Keep the active control focused through a pending write or list boundary.
        if(focused&&matches(prior,action,key))el.setAttribute('aria-disabled','true');
        else el.disabled=true;
      }
      el.onkeydown=e=>{
        if((e.key==='Enter'||e.key===' ')&&(e.repeat||e.isComposing))e.preventDefault();
      };
      el.onclick=event=>{
        if(disabled||busy||!host.isConnected||view.parentElement!==host)return;
        // Safari can leave clicked buttons unfocused. Anchor only an explicit edit.
        if(event?.isTrusted&&doc.activeElement!==el&&['up','down','remove','hide','show'].includes(action)){
          el.focus({preventScroll:true});
          if(!host.isConnected||view.parentElement!==host)return;
        }
        onAction(action,key);
      };
      return el;
    }
    function section(title,id,action){
      const block=make('section','dashboardSection');
      const row=make('div','dashboardHead');
      const heading=make('h3','',title);
      heading.id=id;
      heading.tabIndex=-1;
      block.setAttribute('aria-labelledby',id);
      row.append(heading,action);
      block.append(row);
      view.append(block);
      return block;
    }
    if(warning){
      const note=make('p','dashboardWarning',warning);
      note.setAttribute('role','status');
      view.append(note);
    }
    const add=button('add','','Pin a Cycle',null,'primary',!canPin);
    add.id='dashboardAdd';
    const saved=section('Pinned by you','dashboardPinsTitle',add);
    const hint=make('p','dashboardHint',pins.length?
      'Review inputs and access before running. Unpinning keeps the saved version in Library.':
      model.empty||(canPin?'Choose a saved Cycle to keep its exact version here.':'Save a Cycle in Library to pin it here.'));
    hint.id='dashboardPinHint';
    saved.append(hint);
    if(!canPin)add.setAttribute('aria-describedby',hint.id);
    const list=make('ol','dashboardList');
    list.setAttribute('role','list');
    if(pins.length)saved.append(list);
    const prefixes=new Set(),collisions=new Set();
    for(const {pin} of pins){
      const prefix=pin.slice(0,10);
      if(prefixes.has(prefix))collisions.add(prefix);
      prefixes.add(prefix);
    }
    pins.forEach(({pin,name,version,unavailable},index)=>{
      const row=make('li','dashboardRow');
      const info=make('div','dashboardInfo'),actions=make('div','dashboardActions');
      const short=pin.slice(0,10),identity=collisions.has(short)?pin:short;
      const title=name||'Saved Cycle';
      const ver=version?'v'+version:'';
      const subject=[title,ver,identity].filter(Boolean).join(' · ');
      const details=make('details','dashboardID');
      const summary=make('summary');
      identify(summary,'identity',pin);
      summary.setAttribute('aria-label','Snapshot ID for '+subject);
      summary.append(make('bdi','',ver?ver+' · ':''),make('code','',identity));
      details.open=expanded.has(pin);
      details.append(summary,make('code','dashboardDigest',pin));
      info.append(make('bdi','dashboardName',title),details);
      if(unavailable)info.append(make('p','dashboardUnavailable',unavailable));
      const order=make('div','dashboardOrder');
      const position=subject+' · Position '+(index+1)+' of '+pins.length;
      order.append(button('up',pin,'↑','Move up · '+position,'',index===0),
        button('down',pin,'↓','Move down · '+position,'',index===pins.length-1));
      actions.append(button('review',pin,'Review run','Review run · '+subject,'raised',!!unavailable),
        order,button('remove',pin,'Unpin','Unpin · '+subject,'quiet'));
      row.append(info,actions);
      list.append(row);
    });
    if(!showSuggestions||suggestions.length){
      const toggle=button(showSuggestions?'hide':'show','',showSuggestions?'Hide suggestions':'Show suggestions',null,'quiet');
      toggle.id='dashboardSuggestionsToggle';
      toggle.setAttribute('aria-expanded',String(showSuggestions));
      const sectionEl=section('Suggestions','dashboardSuggestionsTitle',toggle);
      sectionEl.append(make('p','dashboardHint',showSuggestions?
        'For this visit only. Suggestions don’t change your pins.':'Hidden for this visit.'));
      const items=make('ul','dashboardList');
      items.setAttribute('role','list');
      items.id='dashboardSuggestionList';
      items.hidden=!showSuggestions;
      toggle.setAttribute('aria-controls',items.id);
      sectionEl.append(items);
      if(showSuggestions)for(const {key,title,detail,actionLabel} of suggestions){
        const row=make('li','dashboardRow');
        const info=make('div','dashboardInfo');
        info.append(make('bdi','dashboardName',title),make('p','dashboardDetail',detail));
        row.append(info,button('open',key,actionLabel,actionLabel+' · '+title+' · '+detail,'raised'));
        items.append(row);
      }
    }
    host.replaceChildren(view);
    area.scrollTop=scroll;
    if(!focused)return;
    const action=prior.dataset.dashboardAction,key=keyOf(prior);
    if(restore(host,action,key))return;
    if(prior.id==='dashboardSuggestionsToggle'&&restore(host,showSuggestions?'hide':'show'))return;
    // When an item disappears, use the next item in its section, then the previous.
    const nearby=group=>{
      const old=previous.filter(el=>el.dataset.dashboardAction===group);
      const index=old.findIndex(el=>keyOf(el)===key);
      const fresh=controls(host).filter(el=>el.dataset.dashboardAction===group);
      return fresh[Math.min(index,fresh.length-1)];
    };
    if(action==='open'){
      if(reveal(host,nearby('open'))||restore(host,'hide')||restore(host,'show'))return;
    }else if(reveal(host,nearby('identity')))return;
    if(!reveal(host,add))reveal(host,saved.querySelector('h3'));
  }
  return {render,restore};
})();
