'use strict';
const EmptyCanvas=(()=>{
  const example='Trim text, then count characters';
  const placeholder='Try “'+example+'”';
  const blank=()=>!locked&&!repair&&!graph.nodes.length&&!graph.edges.length;
  const state=()=>$('send').disabled?'pending':proposal?'review':'start';

  function render(action=''){
    let box=$('firstStep');
    const mode=$('mode').value,local=mode==='local',editor=$('intent'),empty=blank();
    // The composer can reset its hint without changing the canvas state.
    if(!empty||!local){
      if(box?.dataset.prior!==undefined&&editor.placeholder===placeholder)
        editor.placeholder=box.dataset.prior;
      if(box) delete box.dataset.prior;
    }
    if(!empty){
      box?.remove();
      return;
    }
    if(!box){
      box=document.createElement('section');
      box.id='firstStep';
      box.setAttribute('aria-labelledby','firstHeading');
      $('stage').before(box);
    }
    if(local&&editor.placeholder!==placeholder){
      box.dataset.prior=editor.placeholder;
      editor.placeholder=placeholder;
    }
    const step=state(),browse=!!$('library')&&!$('library').disabled;
    const held=!local&&$('send').hidden;
    const choices=[mode,held,browse].join('/');
    const heading=step==='pending'?'Waiting for a proposal':
      step==='review'?'Review the proposed Cogs':
      action?'Add a Cog before you '+action:'How would you like to start?';
    if(box.dataset.step===step&&box.dataset.heading===heading&&box.dataset.choices===choices) return;
    box.dataset.step=step;
    box.dataset.heading=heading;
    box.dataset.choices=choices;
    const hint=step==='pending'?'You can check progress in Revisions.':
      step==='review'?'Check the changes, then choose Apply to draft or Discard proposal.':
      held?'Codex is on hold. You can still add a Cog by hand or switch to Local in Smith.':
      local?'Start each run with a title, note or message.':
        'Add a text input by hand. Sending a request in Smith uses Codex.';
    box.innerHTML=`<div>
      <h2 id="firstHeading" tabindex="-1">${esc(heading)}</h2>
      <p>${hint}</p>
      <div class="firstActions">
        ${step==='start'?`
          <button type="button" id="firstInput" class="primary">${icon('input',18)}Add a text input</button>
          <button type="button" id="firstDescribe" class="raised">${icon('keys',18)}Describe in Smith</button>`:
          `<button type="button" id="firstReview" class="primary">${icon('list',18)}${step==='review'?'Review proposal':'Show progress'}</button>`}
      </div>
      ${step==='start'&&!local?'<div class="firstSample"><button type="button" id="firstLocal">Switch to Local for an offline example</button></div>':''}
      ${step==='start'&&local?`<div class="firstSample">
        <button type="button" id="firstExample" aria-describedby="firstPreview">Try “${esc(example)}”</button>
        <small id="firstPreview">In Local mode, press Return in Smith for an offline preview.</small>
      </div>`:''}
      ${step==='start'&&browse?'<button type="button" id="firstBrowse" aria-haspopup="dialog">Browse saved Cycles and examples</button>':''}
    </div>`;
    function bind(id,fn){
      const control=$(id);
      click(id,()=>{
        if(!control.isConnected||!blank()||$('modal').open||step!==state()) return;
        if(step==='start'&&(preparingBuilder||mode!==$('mode').value)) return;
        if(id!=='firstInput'&&id!=='firstBrowse') globalThis.BuilderDock?.open();
        fn();
      });
    }
    if(step==='start'){
      if(local) bind('firstExample',()=>{
        if(!editor.value){
          editor.value=example;
          editor.dispatchEvent(new Event('input',{bubbles:true}));
        }else if(editor.value!==example){
          notify('Clear your text before inserting the example.');
        }
        editor.focus();
      });
      else bind('firstLocal',()=>{
        if(editor.value){
          notify('Clear your request before inserting the example.');
          editor.focus();return;
        }
        const selector=$('mode');
        if(selector.disabled)return;
        selector.value='local';
        selector.onchange();
        if(selector.value==='local'&&!editor.value&&!$('modal').open){
          render();
          $('firstExample')?.click();
        }
      });
      bind('firstDescribe',()=>editor.focus());
      bind('firstInput',()=>newNode('input'));
      if(browse) bind('firstBrowse',()=>{
        const picker=$('library');
        if(picker&&!picker.disabled) picker.click();
      });
    }else{
      bind('firstReview',()=>{
        const panel=$('thread');
        panel.hidden=false;
        thread();
        panel.scrollTop=panel.scrollHeight;
        const target=step==='pending'?$('sendStatus'):panel.querySelector('summary');
        if(step==='pending'&&target) target.tabIndex=-1;
        (target||$('collapse')).focus();
      });
    }
  }

  function guide(action){
    if(!blank()) return false;
    if(globalThis.CanvasRoom?.expanded) CanvasRoom.toggle();
    render(action);
    $('firstHeading').focus();
    return true;
  }
  return {render,guide};
})();
