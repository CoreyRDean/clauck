'use strict';
// Render only the current, server-expanded request. Never include a credential in a draft.
const ApiReview=(()=>{
  function show(view,visible,bytes){
    const r=view.request, bearer=r.auth==='bearer';
    if(r.mock!==false||!['','bearer'].includes(r.auth)||typeof view.bodyJSON!=='string')
      throw Error('Refresh the run to see the current request.');
    const endpoint=new URL(r.url);
    const fields=Object.entries(view.fields);
    modal('Review API call','<div id="scriptReview"><div id="scriptBody">'+
      '<strong id="apiDestination"></strong><small id="apiOrigin"></small>'+
      '<p class="scriptWarning">Sending this request shares the data below with the service.'+
      (r.method==='GET'?'':' It can change data or trigger work.')+' Studio will ask again for each attempt.</p>'+
      '<h4>Request URL</h4><pre tabindex="0" id="apiAddress" dir="ltr"></pre>'+
      '<h4>Headers</h4><pre tabindex="0" id="apiHeadersReview" dir="ltr"></pre>'+
      (view.bodyJSON?'<h4>JSON body · '+bytes(view.bodyJSON).toLocaleString()+' bytes</h4>'+
        '<pre tabindex="0" id="apiPayload" dir="ltr"></pre>':'<small>No request body</small>')+
      '<details><summary>Saved response fields · '+(fields.length+2)+'</summary><pre tabindex="0" id="apiMapping" dir="ltr"></pre></details>'+
      '<small>Timeout · '+r.timeout+' s &nbsp; Reply · up to '+r.maxBytes.toLocaleString()+
      ' bytes. No redirects. Control characters appear as Unicode escapes.</small>'+
      '<details><summary>Input versions</summary><pre tabindex="0" id="apiVersions" dir="ltr"></pre></details>'+
      '</div><div class="scriptFoot">'+(bearer?
        '<label for="apiSecret">Bearer token for this call</label>'+
        '<input type="password" id="apiSecret" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" placeholder="Token without the Bearer prefix">':'')+
      '<p id="scriptNotice" role="status">'+(bearer?'Studio does not save this token. ':'')+
        'Preview valid for five minutes. The run can continue after a response.</p>'+
      '<div class="row wrap">'+button('scriptLater','Back to run','quiet')+
      button('apiRefresh','Refresh preview','quiet')+
      '<span class="grow"></span>'+button('apiSend','Send once','primary')+'</div></div></div>');
    $('apiDestination').textContent=r.method+'  '+endpoint.host;
    $('apiOrigin').textContent=visible(view.label)+' · '+visible(view.node)+' · Attempt '+view.attempt+' · '+view.id.slice(0,8);
    $('apiAddress').textContent=visible(r.url);
    const headers=Object.entries(r.headers).map(([k,v])=>k+': '+visible(v));
    if(bearer) headers.push('Authorization: Bearer [entered below]');
    $('apiHeadersReview').textContent=headers.join('\n')||'No additional headers';
    if(view.bodyJSON) $('apiPayload').textContent=visible(view.bodyJSON);
    $('apiMapping').textContent=['status · number','ok · boolean',...fields.map(([name,f])=>
      visible(name)+' · '+f.type+'  ←  '+(f.path?visible(f.path):'whole JSON response'))].join('\n');
    $('apiVersions').textContent=view.graph+'\n'+visible(JSON.stringify(view.versions,null,2));
    if(bearer){
      const input=$('apiSecret'),send=$('apiSend');
      send.disabled=true;
      input.oninput=()=>{send.disabled=!input.value;};
      $('modal').addEventListener('close',()=>{input.value='';},{once:true});
    }
  }
  function takeSecret(input){
    if(!input) return {};
    if(!/^[A-Za-z0-9._~+/-]+=*$/.test(input.value)){
      input.focus();
      throw Error('Enter the token without spaces or the Bearer prefix.');
    }
    const secret=input.value;
    input.value='';
    input.disabled=true;
    return {secret};
  }
  return {show,takeSecret};
})();
