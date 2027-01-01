'use strict';
// Keep the existing draft, account and submission handlers. The dialog only
// groups secondary controls and returns focus before an action opens a sheet.
globalThis.BuilderComposer=(()=>{
  function place(){
    const menu=$('builderOptionsPanel');
    if(!menu.open) return;
    const edge=10,gap=6,anchor=$('builderOptions').getBoundingClientRect();
    const left=Math.min(anchor.left,window.innerWidth-menu.offsetWidth-edge);
    const above=anchor.top-gap-menu.offsetHeight;
    const top=above>=edge?above:Math.min(anchor.bottom+gap,window.innerHeight-menu.offsetHeight-edge);
    menu.style.left=Math.max(edge,left)+'px';
    menu.style.top=Math.max(edge,top)+'px';
  }
  function availability(){
    const busy=$('send').disabled||preparingBuilder;
    const empty=!$('intent').value.trim();
    $('mode').disabled=busy;
    $('reviewSend').disabled=busy||empty;
    $('reviewHint').hidden=$('reviewSend').hidden||!empty;
  }
  function sync(use,onHold,provider){
    const mode=use?'Codex':'Local';
    $('builderMode').textContent=mode;
    $('builderOptions').setAttribute('aria-label',mode+' · Smith options, drafts and settings');
    const issue=onHold||!!(use&&provider.reason);
    $('builderAlert').hidden=!issue;
    $('builderAlert').textContent=onHold?'Review hold':'Settings';
    $('providerLine').classList.toggle('builderWarning',issue||!!(use&&provider.credits));
    availability();
    place();
  }
  function init(){
    const menu=$('builderOptionsPanel'),trigger=$('builderOptions'),input=$('intent');
    // Recovery owns these controls and moves the toggle to and from this row.
    const tools=$('builderDrafts').parentElement;
    $('builderDraftActions').append($('builderDrafts'),$('requestNote'));
    $('builderAlert').before(tools);
    $('builderToggle').title='Minimize Smith';
    input.setAttribute('aria-describedby','draftInfo requestNote sendScope builderFixHint steerNote');
    if($('builderFixHint')) click('builderFixHint',()=>{
      trigger.click();
      const field=$('builderFixLimit');
      if(field&&!field.disabled){field.focus();field.select();}
    });
    click('builderAlert',providerSettings);
    trigger.onclick=()=>{
      availability();
      trigger.setAttribute('aria-expanded','true');
      menu.showModal();
      place();
    };
    function close(){
      menu.close();
      trigger.setAttribute('aria-expanded','false');
      trigger.focus({preventScroll:true});
    }
    menu.addEventListener('keydown',event=>event.stopPropagation());
    menu.addEventListener('cancel',event=>{event.preventDefault();close();});
    menu.addEventListener('click',event=>{
      if(event.target.closest('button')) close();
      else if(event.target===menu){
        const b=menu.getBoundingClientRect();
        if(event.clientX<b.left||event.clientX>b.right||event.clientY<b.top||event.clientY>b.bottom) close();
      }
    },true);
    $('mode').addEventListener('change',()=>{close();input.focus();});
    $('history').addEventListener('click',()=>{
      const panel=$('thread');
      if(panel.hidden) input.focus();
      else{panel.tabIndex=-1;panel.focus();}
    });
    // Resize only when the available line width changes, never on height
    // changes from typing. The normal input handler and dock still size edits.
    let width,queued=false;
    new ResizeObserver(()=>{
      if(queued||!input.clientWidth||width===input.clientWidth) return;
      // Resizing the text field also changes the composer measured by the canvas.
      // Finish this delivery before writing to its parent layout.
      queued=true;
      requestAnimationFrame(()=>{
        queued=false;
        if(!input.clientWidth||width===input.clientWidth) return;
        width=input.clientWidth;
        input.style.height='auto';
        if(input.value) input.style.height=input.scrollHeight+'px';
      });
    }).observe(input);
    new MutationObserver(()=>{if(menu.open){availability();place();}})
      .observe($('send'),{attributes:true,attributeFilter:['disabled']});
    window.addEventListener('resize',place);
  }
  return {init,sync};
})();
