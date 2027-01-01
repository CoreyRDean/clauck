'use strict';
// Only the local validator sees this draft. Authority to send a real request
// belongs to a separate decision at run time.
globalThis.ApiEditor=(()=>{
  const methods=['GET','POST','PUT','PATCH','DELETE'];
  const validName=s=>slug.test(s)&&!['constructor','prototype','toString','hasOwnProperty'].includes(s);
  const scalar=t=>['text','boolean','number'].includes(t);
  const incoming=n=>graph.edges.filter(e=>e.to===n.id);
  const outputs=c=>[['status','number'],['ok','boolean'],...Object.entries(c.fields).map(([k,v])=>[k,v.type])];
  const tokens=s=>Array.from(s.matchAll(/\{([a-zA-Z][a-zA-Z0-9_-]{0,47})\}/g),m=>m[1]).filter(validName);
  const headerPorts=c=>Object.values(c.headers).flatMap(tokens);
  const slots=c=>[...new Set([...tokens(c.url),...headerPorts(c),...(c.body?[c.body]:[])])];
  function startProblem(c){
    if(c.mock!==true)return 'Live API calls require an input and a separate decision before sending.';
    if(c.auth!==''||c.body!=='')return 'Choose no authorization and no request body for a standalone offline sample.';
    if([c.url,...Object.values(c.headers)].some(value=>/[{}]/.test(value)))
      return 'Use a fixed URL and headers without placeholders for a standalone offline sample.';
    return '';
  }
  function nextPort(n,used,type,fallback){
    const c=n.config, names=slots(c), url=tokens(c.url), headers=headerPorts(c);
    const compatible=names.filter(p=>!used.includes(p)&&(!url.includes(p)||scalar(type))&&
      (!headers.includes(p)||type==='text'));
    return compatible.includes(fallback)?fallback:compatible[0]||unique(fallback,[...used,...names]);
  }
  function renamePort(n,before,after){
    if(!validName(after)) throw Error('Choose a different API input name.');
    const replace=s=>s.replaceAll('{'+before+'}','{'+after+'}');
    const c=n.config;
    c.url=replace(c.url);
    for(const name of Object.keys(c.headers)) c.headers[name]=replace(c.headers[name]);
    if(c.body===before) c.body=after;
  }
  function mismatches(n,c){
    const fields=new Map(outputs(c));
    return graph.edges.filter(e=>e.from===n.id).map(e=>node(e.to)).filter(step=>
      step?.kind==='script'&&step.config.op==='field'&&fields.get(step.config.arg)!==step.out);
  }
  function summary(n){
    const c=n.config, edges=incoming(n), broken=mismatches(n,c);
    const missing=slots(c).filter(p=>!edges.some(e=>e.port===p));
    const ports=edges.map(e=>esc(e.port)+' · '+esc(e.type)).join(', ');
    const result=outputs(c).map(([name,type])=>'<li><code>'+esc(name)+'</code> · '+esc(type)+'</li>').join('');
    return '<section class="apiSummary"><div class="caps">'+(c.mock?'Offline sample':'Live · approval required')+'</div>'+
      '<p><strong>'+esc(c.method)+'</strong> '+esc(c.url)+'</p>'+
      (locked?'':button('apiConfigure','Configure API call…','raised edit'))+
      '<h3>Inputs</h3>'+(ports?'<p>'+ports+'</p>':'')+
      (c.startOnRun===true?'<p>No input wires · Uses the saved sample.</p>':missing.length||!ports?'<p>Connect '+(missing.length?esc(missing.join(', ')):(!startProblem(c)&&!parents.length?'one input or choose Start on run below':'one input to start this call'))+'.</p>'+
       (locked?'':button('apiInput','Add '+(missing[0]||'text')+' input','raised edit')):'')+
      '<h3>Response</h3><ul>'+result+'</ul><small>Connect the whole object or pick one field. A field adds a visible Read one field step.</small>'+
      (broken.length?'<p class="bad">Check the field names and types on '+esc(broken.map(step=>step.label).join(', '))+'.</p>':'')+
      (locked?'<details><summary>Request settings</summary>'+showData(c)+'</details>':'')+'</section>';
  }
  function mount(n){
    click('apiConfigure',()=>open(n));
    if($('apiInput')) click('apiInput',()=>{
      if(current()!==n||locked||snapshot||n.config.startOnRun===true)return;
      const used=incoming(n).map(e=>e.port);
      const port=nextPort(n,used,'text',unique('value',used));
      edit(()=>{
        const id=unique(port,graph.nodes.map(a=>a.id));
        graph.nodes.push({id,kind:'input',label:port,out:'text',config:{},...Arrange.initial(graph,'input',n.id)});
        connect(graph,id,n.id);
        selection=n.id;
      });
      fit();
    });
  }
  function connectFrom(n,destination){
    if(locked||snapshot) return;
    const rev=revision, choices=new Map(),blocked=[],replace=new Map();
    const sources=[['','object'],...outputs(n.config)];
    for(const target of graph.nodes){
      if(destination&&target.id!==destination) continue;
      if(target.id===n.id||target.kind==='input') continue;
      let reason;
      const allowed=sources.filter(([,type])=>{
        try{connectionPlan(graph,n.id,target.id,type);return true;}
        catch(error){reason=reason||error;return false;}
      });
      if(!allowed.length&&needsText(target)){
        // A transform can change from accepting an object to requiring text.
        // Offer to replace only a single direct unconditional wire.
        const direct=graph.edges.filter(e=>e.from===n.id&&e.to===target.id);
        if(direct.length===1&&direct[0].when==='always'){
          for(const [key,type] of sources.slice(1)){
            try{
              connectionPlan(graph,n.id,target.id,type,direct[0]);
              allowed.push([key,type]);
            }catch{}
          }
          if(allowed.length) replace.set(target.id,direct[0]);
        }
      }
      if(allowed.length) choices.set(target.id,allowed);
      else blocked.push('<li>'+esc(target.label)+' · '+esc(reason.message)+'</li>');
    }
    const ids=[...choices.keys()];
    modal('Connect '+n.label,(ids.length?
      '<label>Destination<select id="dest">'+ids.map(id=>'<option value="'+esc(id)+'">'+esc(node(id).label)+' · '+esc(id)+'</option>').join('')+'</select></label>'+
      '<label>API response<select id="apiOutput"></select></label><p id="apiHint"></p>'+button('make','Connect','primary'):
      '<p>No compatible destination. Add a step that accepts the result.</p>')+
      (blocked.length?'<details'+(ids.length?'':' open')+'><summary>Unavailable destinations</summary><ul>'+blocked.join('')+'</ul></details>':''));
    if(!ids.length) return;
    const dest=$('dest'),pick=$('apiOutput');
    const hint=()=>{
      const key=pick.value;
      $('apiHint').textContent=key?(replace.has(dest.value)?'Replaces the direct wire with':'Adds')+' a Read one field step for '+key+'.'+
        (!['status','ok'].includes(key)?' A failed HTTP response may omit this field.':''):
        'Pass the whole result as an object, including status and ok.';
    };
    dest.onchange=()=>{
      const list=choices.get(dest.value)||[];
      pick.innerHTML=list.map(([k,t])=>'<option value="'+esc(k)+'">'+esc(k||'Whole result')+' · '+esc(t)+'</option>').join('');
      pick.value=list[0]?.[0]||'';
      hint();
    };
    pick.onchange=hint;
    dest.value=ids[0];
    dest.onchange();
    click('make',()=>{
      if(rev!==revision||node(n.id)!==n||locked||snapshot||!$('modal').open) throw Error('The graph changed. Open Connect again.');
      const to=dest.value, selected=choices.get(to)?.find(([k])=>k===pick.value);
      if(!selected) throw Error('Choose a compatible field and destination.');
      const [key,type]=selected;
      if(key) connectField(n,to,key,type,replace.get(to));
      else edit(()=>{connect(graph,n.id,to);selection=graph.edges.length-1;});
      closeModal();
      if(key) fit();
      $('from')?.focus();
    });
  }

  // Compact form for common fixtures. Keep the complete body in advanced
  // mode if the selected paths alone cannot reproduce it without loss.
  function parts(path){
    if(path==='') return [];
    if(!path.startsWith('/')||/~(?![01])/.test(path))
      throw Error('Use a response path like /id or /items/0/title. Leave it blank for the whole body.');
    return path.slice(1).split('/').map(s=>s.replaceAll('~1','/').replaceAll('~0','~'));
  }
  function readSample(body,path){
    for(const key of parts(path)){
      if(body===null||typeof body!=='object'||!Object.hasOwn(body,key)) return '';
      body=body[key];
    }
    return typeof body==='string'?body:JSON.stringify(body);
  }
  function parseSample(raw){
    return JSON.parse(raw,(_,v)=>{
      if(typeof v==='number'&&(!Number.isFinite(v)||Number.isInteger(v)&&!Number.isSafeInteger(v)))
        throw Error('Choose a JSON number Studio can store exactly.');
      return v;
    });
  }
  function sampleValue({name,type,sample}){
    if(type==='text') return sample;
    const raw=sample.trim()||({number:'0',boolean:'true',object:'{}',array:'[]'})[type];
    let v;
    try{v=parseSample(raw);}catch{}
    if(type==='number'?Number.isFinite(v):type==='object'?v&&typeof v==='object'&&!Array.isArray(v):
       type==='array'?Array.isArray(v):typeof v==='boolean') return v;
    throw Error('Enter a '+type+' sample for '+name+'.');
  }
  function buildSample(rows){
    if(!rows.length) return {};
    if(rows.length===1&&rows[0].path==='') return sampleValue(rows[0]);
    const group=new Map();
    for(const row of rows){
      const keys=parts(row.path);
      let parent=group;
      for(const k of keys.slice(0,-1)){
        if(!parent.has(k)) parent.set(k,new Map());
        parent=parent.get(k);
        if(!(parent instanceof Map)) throw Error('Use a complete sample body for overlapping paths.');
      }
      const last=keys.at(-1);
      if(!keys.length||parent.has(last)) throw Error('Use a complete sample body for overlapping paths.');
      parent.set(last,sampleValue(row));
    }
    function make(map){
      const entries=Array.from(map,([k,v])=>[k,v instanceof Map?make(v):v]);
      if(entries.every(([k])=>/^(0|[1-9]\d*)$/.test(k)&&Number(k)<entries.length)){
        const result=[];
        for(const [k,v] of entries) result[Number(k)]=v;
        return result;
      }
      return Object.fromEntries(entries);
    }
    return make(group);
  }
  const int=(v,label,limit=Number.MAX_SAFE_INTEGER,min=1)=>{
    if(!/^\d+$/.test(v)||Number(v)<min||Number(v)>limit)
      throw Error('Enter '+label+' as a whole number from '+min+' to '+limit+'.');
    return Number(v);
  };
  function settings(rows,headers,complete){
    const value=id=>$(id).value;
    const keys=new Set(['status','ok']),names=new Set();
    for(const row of rows){
      if(!validName(row.name)||keys.has(row.name))
        throw Error('Choose a different name for each field. Start with a letter and use up to 48 letters, digits, _ or -. The names status and ok are reserved.');
      keys.add(row.name);
      parts(row.path);
    }
    for(const [key] of headers){
      if(!key.trim()||names.has(key.toLowerCase())) throw Error('Give each header a distinct name.');
      names.add(key.toLowerCase());
    }
    const method=value('apiMethod');
    let body;
    if(complete){
      try{body=parseSample(value('apiRaw'));}
      catch{throw Error('Check the sample JSON and number ranges, or use the field samples.');}
    }else body=buildSample(rows);
    return {
      method,url:value('apiUrl'),auth:value('apiAuth'),headers:Object.fromEntries(headers),
      body:method==='GET'?'':value('apiBody'),
      fields:Object.fromEntries(rows.map(({name,path,type})=>[name,{path,type}])),
      timeout:int(value('apiTimeout'),'timeout in seconds'),maxBytes:int(value('apiMaxBytes'),'maximum reply bytes',2000000),
      mock:value('apiMode')==='sample',sample:{status:int(value('apiStatus'),'sample HTTP status',599,100),body}
    };
  }
  function open(n){
    if(locked||snapshot) return;
    const rev=revision,scope=epoch,owner=graph,c=n.config,edges=incoming(n);
    let headers=Object.entries(c.headers);
    let rows=Object.entries(c.fields).map(([name,{type,path}])=>({name,type,path,sample:readSample(c.sample.body,path)}));
    let complete=true;
    try{complete=!same(buildSample(rows),c.sample.body);}catch{}
    const ports=edges.map(e=>e.port);
    if(c.body&&!ports.includes(c.body)) ports.push(c.body);
    const input=(id,label,v)=>field(id,label,v,undefined,true);
    const choice=(id,label,list,current)=>'<label>'+label+'<select id="'+id+'">'+list.map(([v,text])=>
      '<option '+(current===v?'selected ':'')+'value="'+esc(v)+'">'+esc(text)+'</option>').join('')+'</select></label>';
    modal('Configure API call','<div id="apiEditor">'+
      '<section>'+choice('apiMode','Run mode',[['sample','Sample · offline'],['live','Live · ask before sending']],c.mock?'sample':'live')+
      '<p id="apiModeHint"></p></section>'+
      '<section><h3>Request</h3><div class="apiRequest">'+field('apiMethod','Method',c.method,methods)+
      input('apiUrl','HTTPS URL',c.url)+'</div>'+
      '<small>Use a placeholder such as {item} in the path or a query value. Keep the host fixed.</small>'+
      '<div class="row wrap apiChips">'+(edges.some(e=>scalar(e.type))?'Insert into URL '+edges.filter(e=>scalar(e.type)).map((e,i)=>
        button('apiToken'+i,'{'+e.port+'}','raised')).join(''):edges.length?'Use a text, number or boolean input for URL values.':'For Start on run, choose Sample with a fixed URL, fixed headers, no authorization and no request body.')+'</div>'+
      '<div class="apiPair">'+choice('apiAuth','Authorization',[['','None'],['bearer','Bearer token · enter at run time']],c.auth)+
      choice('apiBody','Send as JSON body',[['','No body'],...ports.map(p=>[p,p+' · '+(edges.find(e=>e.port===p)?.type||'missing')])],c.body)+'</div>'+
      '<small>Keep secrets out of the URL, headers and samples. Studio saves these values in the Cycle. GET has no request body.</small>'+
      '<div id="apiHeaders"></div>'+button('apiAddHeader','Add header')+
      '<details class="apiLimits"><summary>Timeout and reply size</summary><div class="apiPair">'+
      input('apiTimeout','Timeout in seconds',c.timeout)+input('apiMaxBytes','Maximum reply bytes',c.maxBytes)+'</div></details></section>'+
      '<section><h3>Response fields</h3><p>Every response includes <code>status</code> (number) and <code>ok</code> (boolean). Add only the fields you need.</p>'+
      '<small>Start paths with /, for example /id or /items/0/title. A blank path selects the whole body. A non-2xx reply can omit missing fields.</small>'+
      '<div id="apiFields"></div>'+button('apiAddField','Add field')+
      '<div class="apiPair">'+input('apiStatus','Sample HTTP status',c.sample.status)+
      choice('apiFormat','Sample reply body',[['fields','Build from field samples'],['json','Use complete JSON body']],complete?'json':'fields')+'</div>'+
      '<div id="apiComplete">'+field('apiRaw','Complete sample body',json(c.sample.body),6,true)+
      '<small>Switching to field samples replaces the complete body on Apply. Use JSON to keep unselected data or overlapping paths.</small></div></section>'+
      '<footer><span id="apiIssue" class="bad" role="alert"></span>'+button('apiCancel','Cancel','quiet')+
      button('apiApply','Apply changes','primary')+'</footer></div>');
    const root=$('apiEditor'),apply=$('apiApply'),issue=$('apiIssue'),dialog=$('modal');
    const current=()=>root===$('apiEditor')&&dialog.open;
    let changed=false;
    root.oninput=()=>{changed=true;};
    const events=new AbortController(), capture={capture:true,signal:events.signal};
    const discard=()=>!changed||confirm('Discard your unapplied API call edits?');
    const protect=event=>{
      if(current()&&!discard()){event.preventDefault();event.stopImmediatePropagation();}
    };
    dialog.addEventListener('cancel',protect,capture);
    $('close').addEventListener('click',protect,capture);
    dialog.addEventListener('close',()=>events.abort(),{once:true});
    const value=id=>$(id).value;
    function loadHeaders(){
      headers=headers.map((_,i)=>[value('apiHeader'+i),value('apiValue'+i)]);
    }
    function drawHeaders(){
      $('apiHeaders').innerHTML=headers.map(([key,val],i)=>'<div role="group" aria-label="Header '+(i+1)+'" class="apiHeader">'+
        input('apiHeader'+i,'Header name',key)+input('apiValue'+i,'Value or {textInput}',val)+
        button('apiDropHeader'+i,'Remove','quiet')+'</div>').join('');
      headers.forEach((_,i)=>click('apiDropHeader'+i,()=>{
        changed=true;loadHeaders();headers.splice(i,1);drawHeaders();$('apiAddHeader').focus();
      }));
    }
    function loadFields(){
      rows=rows.map((row,i)=>({name:value('apiName'+i),type:value('apiType'+i),path:value('apiPath'+i),
                              sample:complete?row.sample:value('apiSample'+i)}));
    }
    function drawFields(){
      $('apiFields').innerHTML=rows.map(({name,type,path,sample},i)=>'<div role="group" aria-label="Response field '+(i+1)+'" class="apiField'+(complete?' full':'')+'">'+
        input('apiName'+i,'Field name',name)+input('apiPath'+i,'Response path',path)+
        field('apiType'+i,'Type',type,types)+
        (complete?'':field('apiSample'+i,'Sample value',sample,1,true))+
        button('apiDropField'+i,'Remove','quiet')+'</div>').join('');
      rows.forEach((_,i)=>{
        click('apiDropField'+i,()=>{
          changed=true;loadFields();rows.splice(i,1);drawFields();$('apiAddField').focus();
        });
        if(complete) return;
        const hint=()=>$('apiSample'+i).placeholder=({number:'0',boolean:'true',array:'[]',object:'{}',text:'Example'})[value('apiType'+i)];
        $('apiType'+i).onchange=hint;
        hint();
      });
      $('apiComplete').hidden=!complete;
    }
    drawHeaders();drawFields();
    let rawDraft=complete;
    $('apiRaw').oninput=()=>{rawDraft=true;};
    $('apiFormat').onchange=()=>{
      loadFields();
      complete=value('apiFormat')==='json';
      if(!complete){
        try{
          const body=parseSample(value('apiRaw'));
          rows=rows.map(row=>({...row,sample:readSample(body,row.path)}));
        }catch{} // Keep the field draft when the complete body is unfinished.
      }else if(!rawDraft){
        try{$('apiRaw').value=json(buildSample(rows));}catch{}
      }
      drawFields();
    };
    click('apiAddHeader',()=>{
      changed=true;loadHeaders();headers.push(['','']);drawHeaders();$('apiHeader'+(headers.length-1)).focus();
    });
    click('apiAddField',()=>{
      changed=true;loadFields();rows.push({name:'',path:'',type:'text',sample:''});drawFields();$('apiName'+(rows.length-1)).focus();
    });
    const mode=()=>{
      const sample=value('apiMode')==='sample';
      $('apiModeHint').textContent=sample?'Use the sample reply below. Nothing is sent.':
        'A live call can change remote data. Review the exact request in Studio before each send. The sample reply is ignored.';
      $('apiModeHint').className=sample?'':'apiWarning';
    };
    $('apiMode').onchange=mode;
    mode();
    $('apiMethod').onchange=()=>$('apiBody').disabled=value('apiMethod')==='GET';
    $('apiMethod').onchange();
    edges.filter(e=>scalar(e.type)).forEach((e,i)=>click('apiToken'+i,()=>{
      const url=$('apiUrl');
      changed=true;url.setRangeText('{'+e.port+'}',url.selectionStart,url.selectionEnd,'end');
      url.focus();
    }));
    click('apiCancel',()=>{if(discard()) closeModal();});
    const check=()=>{
      if(rev!==revision||scope!==epoch||owner!==graph||node(n.id)!==n||n.config!==c||locked||snapshot)
        throw Error('The graph changed. Reopen the API call.');
    };
    click('apiApply',async()=>{
      if(apply.disabled||!current()) return;
      issue.textContent='';
      try{
        check();
        loadFields();loadHeaders();
        const config=settings(rows,headers,complete);
        // The author can configure the URL before wiring. Validate as text
        // until the real wire types replace these draft-only ports.
        const ports=Object.fromEntries([...slots(config).map(p=>[p,'text']),...edges.map(e=>[e.port,e.type])]);
        if(c.startOnRun===true){
          if(startProblem(config)||edges.length)throw Error('Turn off Start on run in the Inspector before adding live access or inputs.');
          config.startOnRun=true;
        }else if(!Object.keys(ports).length) ports.value='text';
        apply.disabled=true;
        root.inert=true;
        const validation=await api('api-config',{node:{...n,config},ports});
        if(!current()) return;
        check();
        if(validation?.ok!==true) throw Error('Check the API request and response fields.');
        const prior=new Set(mismatches(n,c));
        const broken=mismatches(n,config).filter(step=>!prior.has(step));
        if(broken.length&&!confirm('These steps will need a new field name or type before running. '+broken.map(step=>step.label).join(', ')+'. Apply anyway?')) return;
        edit(()=>{n.config=config;});
        closeModal();
        $('apiConfigure')?.focus();
      }catch(error){
        if(current()){
          root.inert=false;
          issue.textContent=error.message;
          issue.tabIndex=-1;
          issue.focus();
        }
      }finally{root.inert=false;apply.disabled=false;}
    });
    $('apiUrl').focus();
  }
  return {summary,mount,startProblem,nextPort,renamePort,connectFrom};
})();
