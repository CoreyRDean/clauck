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
    const step=state();
    const heading=step==='pending'?'Waiting for a proposal':
      step==='review'?'Review your first revision':
      action?'Add a step before you '+action:'Start a graph';
    if(box.dataset.step===step&&box.dataset.heading===heading&&box.dataset.mode===mode) return;
    box.dataset.step=step;
    box.dataset.heading=heading;
    box.dataset.mode=mode;
    const hint=step==='pending'?'Check progress in Revisions.':
      step==='review'?'Check the changes, then choose Apply revision or Discard.':
      local?`In Local mode, select the example and press Return for an offline preview. <button type="button" id="firstExample" title="Fill in the example">${esc(example)}</button>`:
        'Submitting a request uses Codex. Choose Local for an offline preview.';
    box.innerHTML=`<div>
      <h2 id="firstHeading" tabindex="-1">${esc(heading)}</h2>
      <p>${hint}</p>
      <div class="firstActions">
        ${step==='start'?`
          <button type="button" id="firstDescribe" class="primary">${icon('keys',18)}Describe a workflow</button>
          <button type="button" id="firstInput" class="raised">${icon('input',18)}Add a text input</button>`:
          `<button type="button" id="firstReview" class="raised">${icon('list',18)}${step==='review'?'Review revision':'Show progress'}</button>`}
      </div>
    </div>`;
    function bind(id,fn){
      const control=$(id);
      click(id,()=>{
        if(!control.isConnected||!blank()||$('modal').open||step!==state()) return;
        if(step==='start'&&(preparingBuilder||mode!==$('mode').value)) return;
        if(id!=='firstInput') globalThis.BuilderDock?.open();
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
      bind('firstDescribe',()=>editor.focus());
      bind('firstInput',()=>newNode('input'));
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
    render(action);
    $('firstHeading').focus();
    return true;
  }
  return {render,guide};
})();
