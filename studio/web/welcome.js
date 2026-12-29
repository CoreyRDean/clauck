'use strict';
// The host supplies navigation only. Bind example to the bundled Clean text
// graph and importFile to the JSON preview. Neither action should start a run.
const StudioWelcome=(()=>{
  function show({example,blank,describe,library,importFile,resume,hasDraft,currentName}={}){
    if($('modal').open) return false;
    function draftState(){
      // Only the host can confirm that switching Cycles is safe.
      try{
        if($('intent').value) return true;
        const state=hasDraft?.();
        return typeof state==='boolean'?state:null;
      }catch{
        return null;
      }
    }
    const state=draftState();
    const draft=state!==false;
    const actions=[];
    function action(id,fn,glyph,label,detail='',switches=false){
      if(typeof fn!=='function'||(switches&&draft)) return '';
      actions.push({id,fn,switches});
      return `<button type="button" id="${id}" class="welcomeAction">
        ${icon(glyph,18)}<span>${esc(label)}${detail?`<small>${esc(detail)}</small>`:''}</span>
      </button>`;
    }
    const back=action('welcomeResume',typeof resume==='function'?resume:()=>{},'graph',state?'Resume draft':'Return to editor',currentName);
    const preview=!draft&&typeof example==='function'?`
      <div class="welcomeSample">
        <div class="welcomeFlow">
          <span>${tile('input')}Raw text</span>
          <span>${tile('script')}Trim whitespace</span>
          <span>${tile('check')}Require a title</span>
        </div>
        <div class="welcomeCaption">
          <span>Offline example</span>
          ${action('welcomeExample',example,'folder','Open Clean text','',true)}
        </div>
        <p>Open Clean text and choose <strong>Run</strong>. Enter a title with extra spaces,
          then choose <strong>Start run</strong>. This example removes spaces at both ends
          without using a model.</p>
      </div>`:'';
    modal(draft?'Continue in Studio':'Welcome to Clauck Studio',`
      <div class="welcome">
        ${draft?back:preview}
        ${action('welcomeBlank',blank,'plus','Start a blank Cycle','Choose Add node to create your first step.',true)}
        ${action('welcomeDescribe',describe,'keys','Describe a change','Write a request in the builder. Review it before you send it.')}
        ${action('welcomeLibrary',library,'search','Search graphs','Find a saved graph or example by name or step.',true)}
        ${action('welcomeImport',importFile,'input','Import a graph','Review a JSON file before you apply it.',true)}
        ${state===null?'<p>Studio could not check for a draft. Return to the editor to review your work.</p>':
          draft?'<p>Finish your draft before you switch graphs or import a file.</p>':back}
      </div>`);
    for(const {id,fn,switches} of actions){
      const control=$(id);
      click(id,()=>{
        if(!control.isConnected||$(id)!==control||!$('modal').open) return;
        if(switches&&draftState()!==false){
          notify('Close this window and check your draft before switching Cycles.');
          return;
        }
        closeModal();
        return fn();
      });
    }
    $('content').querySelector('.welcomeAction').focus();
    return true;
  }
  return {show};
})();
