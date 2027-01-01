'use strict';
// This window owns the choices. A graph, its prompts and a prior run never supply them.
globalThis.AgentTools=(()=>{
  const defaults={files:true,web:true,calls:64,kib:128};
  const allowsRun=access=>!access||access.runTools===true;
  function agents(g,out=[],prefix=''){
    for(const n of g?.nodes||[]){
      if(n.kind==='agent'&&allowsRun(n.config.access)) out.push({...n,key:prefix+(n.id||'')});
      if(['cycle','repeat'].includes(n.kind)&&(n.config.limit??1)>0)
        agents(g.packages?.[n.config.pin],out,prefix+n.id+(n.kind==='repeat'?' (all passes)':'')+'/');
    }
    return out;
  }
  const available=g=>agents(g).length>0;
  const focuses={general:'General research',studies:'Academic studies',primary:'Primary sources',
    practice:'Practical examples',challenge:'Counterevidence'};
  const keyFor=n=>n.key.replaceAll(' (all passes)/','/');
  // Keep suggestions aligned with evidence_readiness.supplied_only. This is
  // advice. A person can still choose another focus and approve the topic.
  const limitedTask=/\b(?:private|confidential|offline|(?:local|internal|supplied|provided|attached|upstream)[ -]only|only (?:use |consult |rely on )?(?:the )?(?:supplied|given|provided|attached|existing|local|upstream)|(?:do not|never|don.t) (?:find|collect|gather|seek|look up|research)|(?:supplied|provided|attached|upstream) [\p{L}\p{N}_ -]{0,36} only|(?:no|without|avoid|never|do not|don.t) (?:use |search |access )?(?:any |the )?(?:external|public|outside|online|web|internet|search|tools?))\b/iu;
  function suppliedOnly(text=''){
    let task=(text||'').replace(
      /\b(?:omit|exclude|(?:never|do not) (?:include|send|share|use)) (?:any )?private\b/gi,'');
    // An instruction to keep a named source out of an explicit web search
    // applies to that source. Keep any separate restriction on the task.
    if(/\b(?:search (?:the )?(?:internet|web|online)|search_web|look up online)\b/i.test(task))
      task=task.replace(/\b[\p{L}\p{N}_-]*(?:memos?|notes?|files?|documents?|attachments?|inputs?) (?:stays?|remains?) (?:private|confidential)\b/giu,'');
    return limitedTask.test(task);
  }
  const restricted=n=>suppliedOnly(n.config.prompt);
  function suggested(n,single){
    if(restricted(n))return '';
    const name=n.label||n.id||'';
    const finder=/\b(?:research(?:er| specialist| agent)|search|scout|investigator|fact[- ]checker|analyst)\b/i.test(name)&&
      !/\b(?:summar\w+|editor|proposal|triage|allocat\w+|coordinator|strategist|writer|review\w*|plan\w*)\b/i.test(name);
    const needs=n.config.needs;
    const required=needs?.choose_searches==='required'||needs?.search_web==='required';
    if(!required&&!single&&!finder&&!/\b(?:search_web|search (?:the )?web|web search|online research|search online)\b/i.test(n.config.prompt||''))return '';
    if(/counter|contrary|blind[ -]spot|skeptic/i.test(name))return 'challenge';
    if(/academic|scholar|scientific|studies/i.test(name))return 'studies';
    if(/primary|official|data\b/i.test(name))return 'primary';
    if(/industry|practical|real[ -]world/i.test(name))return 'practice';
    return 'general';
  }
  function choices(graph,saved){
    const rows=agents(graph);
    return rows.map(n=>{
      const key=keyFor(n),chosen=saved?(Object.hasOwn(saved,key)?saved[key]:''):suggested(n,rows.length===1);
      const opts=Object.entries({'':'No web search',...focuses}).map(([v,label])=>
        '<option value="'+v+'"'+(v===chosen?' selected':'')+'>'+label+'</option>').join('');
      return '<label><span>'+esc(n.label||n.id||'Agent')+'<small>'+esc(n.key)+
        (n.config.access?.runTools?' · With pinned guidance':'')+(restricted(n)?' · Check search scope':'')+'</small></span>'+
        '<select data-research-key="'+esc(key)+'"'+(restricted(n)?' data-limited="1" data-agent-label="'+esc(n.label||'')+'"':'')+'>'+opts+'</select></label>';
    }).join('');
  }
  function topicSource(g){
    const rows=g.nodes.filter(n=>n.kind==='input').map((n,i)=>n.out==='text'?
      '<option value="'+i+'">'+esc(n.label||n.id)+'</option>':'').join('');
    return rows?'<div class="workCopy"><select id="workFrom" aria-label="Starting text to copy">'+rows+'</select>'+
      button('workUseTopic','Use starting text','raised')+'</div><small id="workCopyStatus" role="status"></small>':'';
  }
  function recipients(graph){
    const rows=agents(graph);
    return '<details class="workRecipients"><summary>Who gets run tools · '+rows.length+
      '</summary><p>Working files and exact searches apply to these Agents, including retries. When Agents choose searches, only the selected Agents get web access. Agents with pinned guidance appear here only if you included run tools. Review steps are separate.</p>'+
      '<ul>'+rows.map(n=>'<li>'+esc(n.label||n.id||'Agent')+' · '+esc(n.key)+(n.config.access?.runTools?' · With pinned guidance':'')+'</li>').join('')+'</ul></details>';
  }
  function sheet(graph,policy=defaults,terms=[],research=null){
    const box=(id,on,label,hint)=>'<label class="runGrant"><input type="checkbox" id="'+id+'"'+
        (on?' checked':'')+'><span><strong>'+label+'</strong><small>'+hint+'</small></span></label>';
    const attrs=' autocomplete="off" autocapitalize="off" spellcheck="false"';
    return '<section class="runSection workTools"><h3>Agent tools</h3>'+
      box('workFiles',policy.files,'Working files','Agents can list, search, read and write text files in a private folder for this run. Select originals separately for read-only access.')+
      box('workWeb',policy.web,'Search the web with Exa','Exa receives public search terms and returns excerpts. Turn off for private work.')+
      '<div id="workPublic"'+(policy.web?'':' hidden')+'>'+
      box('workAuto',!!research,'Let Agents choose searches','Approve one public topic. Selected Agents can follow leads and refine searches on their own.')+
      '<div id="workResearch"'+(research?'':' hidden')+'>'+
      '<label>Public topic<textarea id="workTopic" rows="2"'+attrs+' placeholder="How do shade trees cool city streets?">'+
      esc(research?.topic||'')+'</textarea></label>'+topicSource(graph)+
      '<small>Use a short public question. Remove private details, links and instructions. Copying text here does not send it.</small>'+
      '<details id="workAgents"><summary id="workSelected">Choose Agents and focus</summary>'+
      '<small>Review the suggested roles. Agents set to No web search can still use other approved tools.</small>'+
      '<div id="workRoles">'+choices(graph,research?.agents)+'</div></details>'+
      '<small id="workNames"></small>'+
      '<label class="workLimit"><span>Searches per Agent per attempt</span>'+
      '<input id="workLimit" type="number" min="1" step="1" value="'+(research?.limit??Math.max(1,Math.min(4,policy.calls-1)))+'"></label>'+
      '<small>Each retry or repeat gets a fresh limit. One tool call opens the assignment. Search ends before the Agent sees the private task, files or notes.</small>'+
      '</div>'+
      '<label><span id="workTermsLabel">Public searches for this run</span>'+
      '<textarea id="workTerms" rows="2"'+attrs+' placeholder="One exact search per line">'+esc(terms.join('\n'))+'</textarea></label>'+
      '<small id="workTermsHint">Exact searches only. No terms means no searches.</small>'+
      '<small>One per line, up to 256 characters. Use letters, numbers, spaces and hyphens. Leave out private details, links, file names and instructions.</small>'+
      '<div id="workBoundaries" hidden><p id="workFlags" role="status"></p>'+
      '<button type="button" class="raised" id="workExclude" hidden>Exclude flagged Agents</button></div>'+
      '<div id="workConfirm" hidden><label class="runGrant"><input type="checkbox" id="workReviewed">'+
      '<span id="workConsent">I approve sharing exactly these searches with Exa for this run.</span></label></div></div>'+
      '<p id="workScope" role="status"></p>'+
      '<div id="workDefaults">'+recipients(graph)+'</div>'+
      '<details id="workBudget"><summary>Tool budget per attempt</summary><div class="row wrap">'+
      '<label>Calls<input id="workCalls" type="number" min="1" step="1" value="'+policy.calls+'"></label>'+
      '<label>Reply size in KiB<input id="workKiB" type="number" min="1" step="1" value="'+policy.kib+'"></label></div>'+
      '<small>Includes selected source tools. Larger budgets can take longer and use more allowance. Provider limits still apply.</small></details>'+
      '<small>Only the Agents listed above can get these tools. Access ends when Studio closes. Working files stay on this Mac.</small></section>';
  }
  const roles=()=>Array.from($('workRoles')?.querySelectorAll('select')||[]);
  const activeResearch=()=>!!($('workWeb')?.checked&&$('workAuto')?.checked);
  const selected=()=>Object.fromEntries(roles().filter(el=>el.value).map(el=>[el.dataset.researchKey,el.value]));
  function controls(){
    return [...['workFiles','workWeb','workAuto','workTopic','workFrom','workUseTopic','workLimit','workTerms',
      'workReviewed','workCalls','workKiB','workExclude'].map(id=>$(id)).filter(Boolean),...roles()];
  }
  function lines(){
    return $('workWeb').checked?$('workTerms').value.split(/\r?\n/).filter(line=>line!==''):[];
  }
  const approvals=new WeakMap();
  function binding(){
    return JSON.stringify([$('workTerms').value,activeResearch()?
      [$('workTopic').value,$('workLimit').value,selected(),$('workCalls').value,$('workKiB').value]:null]);
  }
  function reviewed(){
    const field=$('workReviewed');
    return field.checked&&approvals.get(field)===binding();
  }
  function reviewedCount(){
    return reviewed()&&!problem(()=>true)?lines().length:0;
  }
  // The readiness check needs only the recipients and cap. Keep suggested text local.
  function reviewedResearch(){
    if(!activeResearch()||!reviewed()||problem(()=>true))return null;
    return {agents:Object.keys(selected()),limit:Number($('workLimit').value)};
  }
  function value(){
    const terms=lines(),auto=activeResearch(),confirmed=(!auto&&!terms.length)||reviewed();
    const work={confirmed,terms,policy:{files:$('workFiles').checked,web:$('workWeb').checked,
      calls:Number($('workCalls').value),kib:Number($('workKiB').value)}};
    if(auto)work.research={topic:$('workTopic').value.trim(),limit:Number($('workLimit').value),
      agents:selected(),approved:confirmed};
    return work;
  }
  // Run form choices are transient. They describe this configuration only.
  // Use the same review checks as Start. Never copy topics, inputs or tickets.
  function runChoices(){
    const auto=activeResearch(),draft=auto?selected():{},terms=lines().length;
    const mode=!$('workWeb').checked?'off':auto?'topic':terms?'exact':'empty';
    const ready=(auto||terms>0)&&reviewed()&&!problem(()=>true);
    return {mode,files:$('workFiles').checked,reviewed:!!ready,terms,
      limit:auto?Number($('workLimit').value):0,
      agents:new Map(Object.entries(draft).map(([key,v])=>[key,focuses[v]]))};
  }
  function searchControl(key){
    if(!$('workWeb').checked)return $('workWeb');
    const auto=activeResearch();
    if(!auto&&!lines().length)return $('workAuto');
    const entry=auto&&roles().find(el=>el.dataset.researchKey===key);
    if(entry&&!entry.value)return entry;
    const issue=problem((message,target)=>({target}));
    return issue?.target||entry||$('workTerms');
  }
  function showRecipients(auto){
    const block=$('workBoundaries');
    if(!block)return;
    const flagged=roles().filter(r=>r.dataset.limited==='1');
    const picked=flagged.filter(r=>r.value);
    block.hidden=!flagged.length;
    if(block.hidden)return;
    const conflict=!auto||picked.length>0;
    $('workExclude').hidden=!auto||!picked.length;
    const listed=auto&&picked.length?picked:flagged;
    const names=listed.map(({dataset:r})=>r.agentLabel&&r.agentLabel!==r.researchKey?
      r.agentLabel+' ('+r.researchKey+')':r.researchKey).join(', ');
    const status=$('workFlags');
    status.className=conflict?'workConflict':'muted';
    const reason=(listed.length===1?'This task':'These tasks')+' may be private or limited to supplied material. ';
    status.textContent=reason+(auto?
      (picked.length?'Included in public research · ':'Left out of public research · ')+names+
        (picked.length?'. Review the selection before approving.':'. You can change the selection above.'):
      'Exact searches apply to all Agents using run tools, including '+names+
        '. To choose recipients, review a public topic instead.');
  }
  function show(){
    const enabled=$('workWeb').checked,auto=activeResearch();
    $('workPublic').hidden=!enabled;
    if(enabled)showRecipients(auto);
    $('workConfirm').hidden=!auto&&!lines().length;
    if($('workResearch')){
      $('workResearch').hidden=!auto;
      $('workTermsLabel').textContent=auto?'Suggested searches (optional)':'Public searches for this run';
      $('workTerms').placeholder=auto?'Leave blank for Agents to choose':'One exact search per line';
      $('workTermsHint').textContent=auto?'Agents can use other terms and pursue new leads.':
        'Exact searches only. No terms means no searches. Agents can repeat approved searches within the budget.';
      $('workConsent').textContent=auto?
        'Allow these Agents to send their own searches to Exa for this topic without asking again. Studio saves successful search terms in the local run history.':
        'I approve sharing exactly these searches with Exa for this run.';
    }
    const scope=$('workScope');
    if(auto){
      const picked=roles().filter(el=>el.value),count=picked.length,allowed=reviewedResearch();
      $('workSelected').textContent='Choose Agents and focus · '+count+' of '+roles().length;
      $('workNames').textContent=count?picked.map(el=>el.dataset.researchKey+' · '+focuses[el.value]).join('  /  '):'No Agents selected yet.';
      scope.className=allowed?'':'workConflict';
      scope.textContent=allowed?count+(count===1?' Agent':' Agents')+' · Up to '+allowed.limit+
        ' searches each per attempt. Studio checks the topic before use.':
        'Review the topic, Agents and limit, then allow public search.';
    }else if(scope){
      const count=reviewedCount();
      scope.className=!count&&lines().length?'workConflict':'';
      scope.textContent=!enabled?'Public search is off.':count?
        count+' exact '+(count===1?'search':'searches')+' reviewed. Studio will check the terms before use.':
        lines().length?'No searches ready. Check the terms and confirm sharing.':
        '0 approved searches. Leave blank to keep public search inactive.';
    }
  }
  function changed(fn,run=null){
    const check=$('workReviewed');
    function invalidate(){
      check.checked=false;
      approvals.delete(check);
    }
    function bind(field){
      if(field.id==='workUseTopic'||field.id==='workFrom'||field.id==='workExclude')return;
      const change=()=>{
        if(field===check&&check.checked)approvals.set(check,binding());
        else if(activeResearch()||['workWeb','workAuto','workTerms','workReviewed'].includes(field.id))invalidate();
        if(field.id==='workTopic'&&$('workCopyStatus'))$('workCopyStatus').textContent='';
        show();
        fn();
      };
      if(field.type==='checkbox'||field.tagName==='SELECT')field.onchange=change;
      else field.oninput=change;
    }
    for(const field of controls())bind(field);
    const exclude=$('workExclude');
    if(exclude)exclude.onclick=()=>{
      if(exclude.disabled||!activeResearch()||exclude!==$('workExclude'))return;
      const targets=roles().filter(r=>r.dataset.limited==='1'&&r.value);
      if(!targets.length||targets.some(r=>r.disabled))return;
      for(const field of targets)field.value='';
      invalidate();
      show();
      $('workAgents').open=true;
      targets[0].focus();
      fn();
    };
    const use=$('workUseTopic');
    if(use)use.onclick=()=>{
      if(!activeResearch()||use.disabled)return;
      const index=Number($('workFrom').value),input=run?.graph.nodes.filter(n=>n.kind==='input')[index];
      const raw=run?input?.out==='text'&&run.inputs?.[input.id]:$('value'+index)?.value;
      const field=$('workTopic'),status=$('workCopyStatus');
      if(typeof raw!=='string'||!raw.trim()||Array.from(raw.trim()).length>512||/[\r\n]/.test(raw.trim())){
        status.textContent='Choose a short, single-line text input or type a public question above.';
      }else{
        field.value=raw.trim();
        field.oninput();
        status.textContent='Copied for review. Later input edits will not change this public topic.';
      }
      field.focus();
    };
    show();
    return graph=>{
      // A prompt or inheritance edit changes the grant even when the Agent ID survives.
      invalidate();
      if($('workRoles')){
        $('workRoles').innerHTML=choices(graph,selected());
        roles().forEach(bind);
        $('workDefaults').innerHTML=recipients(graph);
      }
      show();
    };
  }
  function problem(point){
    const auto=activeResearch(),terms=lines();
    if(auto){
      const topic=$('workTopic').value.trim(),limit=Number($('workLimit').value);
      if(!topic||Array.from(topic).length>512||/[\r\n]/.test(topic))
        return point('Enter one short public question up to 512 characters, or turn off Agent searches.',$('workTopic'));
      if(!/^[\p{L}\p{N} ,?‘’'"“”()!%&–—:+.\-]+$/u.test(topic)||/\.(?!\s|$|\d)|\.\./.test(topic)||!/[\p{L}]/u.test(topic))
        return point('Use a public question in plain text. Remove links, addresses and file names.',$('workTopic'));
      if(!Object.keys(selected()).length){
        const issue=point('Choose at least one Agent to search the web.',$('workSelected'));
        return {...issue,focus(){ $('workAgents').open=true; (roles()[0]||$('workSelected')).focus(); }};
      }
      if(!Number.isSafeInteger(limit)||limit<1||limit>=Number($('workCalls').value))
        return point('Choose a positive search limit below the tool call budget. One call opens the assignment.',$('workLimit'));
    }
    if(terms.some(t=>Array.from(t).length>256||!/^[\p{L}\p{N}]+(?:[ -][\p{L}\p{N}]+)*$/u.test(t)||!/\p{L}/u.test(t)))
      return point('Public searches · Use only letters and numbers separated by single spaces or hyphens. Up to 256 characters per line.',$('workTerms'));
    if(new Set(terms).size!==terms.length) return point('Remove duplicate public searches.',$('workTerms'));
    if((auto||terms.length)&&!reviewed())
      return point(auto?'Review the topic, Agents and limit. Allow their public searches or turn the option off.':
        'Review the exact public searches, then confirm sharing them with Exa or clear the list.',$('workReviewed'));
    for(const [id,label] of [['workCalls','Tool calls'],['workKiB','Tool reply size in KiB']]){
      const el=$(id),v=Number(el.value);
      if(!Number.isSafeInteger(v)||v<1){
        const issue=point(label+' · Enter a positive whole number up to '+Number.MAX_SAFE_INTEGER.toLocaleString()+'.',el);
        return {...issue,focus(){ $('workBudget').open=true; el.focus(); }};
      }
    }
    return null;
  }
  const mutable=r=>!['completed','cancelled','rejected','halted','running'].includes(r.status)&&
    !r.workerActive&&!r.queuedWork&&!r.needsBaseline&&!r.needsRecovery;
  const operation=r=>({read_file:'Read file',write_file:'Write file',list_files:'List files',search_files:'Search files',
    search_web:r.search==='blocked'?'Search blocked locally':r.search==='unconfirmed'?'Search result unconfirmed':
      r.publicQuery?'Exa · '+r.publicQuery:'Exa tool request',open_task:'Private assignment prepared'})[r.tool]||'Agent tool';
  const operations=r=>r.events.filter(e=>e.event==='work-tool'&&e.record&&e.record.tool!=='open_task');
  function log(r){
    const calls=operations(r);
    function report(label,rows){
      const success=rows.filter(e=>e.record.ok&&e.record.bytes>0).length;
      return label+' · '+rows.length+' attempted, '+success+' succeeded, '+(rows.length-success)+' failed';
    }
    return calls.length?'Tool requests (including local denials) · '+[report('Working files',calls.filter(e=>e.record.tool!=='search_web')),
      report('Web tool',calls.filter(e=>e.record.tool==='search_web'))].join(' · '):'';
  }
  function originalCount(events){
    return events.flatMap(e=>e.sourceCalls||[]).filter(c=>c.tool==='read_source'&&!c.failed&&
      c.results?.some(row=>row.end>row.start)).length;
  }
  function history(events){
    const calls=events.filter(e=>e.event==='work-tool'&&e.record).map(e=>e.record);
    const count=name=>calls.filter(r=>r.tool===name&&r.ok&&r.bytes>0).length;
    const number=(n,s)=>n+' '+s+(n===1?'':s==='web search'?'es':'s');
    const items=[number(count('list_files'),'folder listing'),number(count('read_file'),'working file read'),
      number(originalCount(events),'original read'),number(count('search_web'),'web search')];
    if(count('open_task'))items.push('Web closed before private assignment');
    if(count('search_files'))items.push(number(count('search_files'),'folder search'));
    if(count('write_file'))items.push(number(count('write_file'),'file write'));
    const failed=calls.filter(r=>!r.ok||!r.bytes).length;
    if(failed)items.push(failed+' failed or denied'+(calls.some(c=>c.tool==='search_web'&&(!c.ok||!c.bytes))?' (includes web)':''));
    const originals=events.flatMap(e=>e.sourceCalls||[]);
    const misses=originals.filter(c=>c.failed).length;
    if(misses)items.push(number(misses,'failed source request'));
    if(events.some(e=>e.sourceUnavailable||e.workUnavailable))items.push('Some records unavailable');
    return items.join(' · ');
  }
  function atStart(start){
    if(!start||start.webEnabled==null)return 'No built-in web setting recorded';
    const folder=typeof start.folderEnabled==='boolean'?' · Working folder '+(start.folderEnabled?'on':'off'):'';
    if(!start.webEnabled)return 'Web off'+folder;
    if(start.agentSearchLimit)return 'Agent can choose up to '+start.agentSearchLimit+' searches'+folder;
    const n=start.publicSearchCount;
    return (Number.isSafeInteger(n)?n+' exact '+(n===1?'search':'searches')+' approved':'Web on · approved count unknown')+folder;
  }
  function attempt(r,key){
    const number=r.states?.[key]?.attempts;
    if(!number)return '';
    const events=r.events.filter(e=>e.node===key&&e.attempt===number);
    const start=events.find(e=>e.event==='started');
    if(!start||(!Object.hasOwn(start,'webEnabled')&&!events.some(e=>e.record||e.sourceCalls||e.sourceUnavailable)))return '';
    return '<p class="sourceCount">At start · '+esc(atStart(start))+'</p><p class="sourceCount">Recorded replies · '+esc(history(events))+'</p>';
  }
  function scope(r){
    if(r.publicResearch&&r.workTools?.web){
      const n=Object.keys(r.publicResearch.agents).length;
      return (r.workTools.files?'Working folder on':'Working folder off')+' · '+n+(n===1?' Agent':' Agents')+
        ' can choose up to '+r.publicResearch.limit+' searches each per attempt';
    }
    const n=r.publicTerms?.length||0;
    return (r.workTools?.files?'Working folder on':'Working folder off')+' · '+
      (r.workTools?.web?(n?n+' public '+(n===1?'search':'searches')+' approved':'Exa on · no searches approved'):'Web off');
  }
  function banner(r){
    if(!r.grants?.includes('inference')||!available(r.graph)) return '';
    const report=log(r);
    if(!mutable(r)&&!r.workTools&&!report)return '';
    return '<div class="workBanner">'+button('openWorkTools',mutable(r)?'Agent tools…':'Agent activity…','quiet')+
      (mutable(r)?'<small>Next attempts · '+esc(scope(r))+'</small>':'')+
      (report?'<details><summary>Recorded replies · '+esc(history(r.events))+'</summary><small>'+esc(report)+'</small></details>':'')+'</div>';
  }
  function attempts(r){
    const rows=new Map();
    for(const e of r.events){
      if(!e.node||!e.attempt)continue;
      const key=e.node+'#'+e.attempt;
      if(!rows.has(key))rows.set(key,[]);
      rows.get(key).push(e);
    }
    const groups=[];
    for(const events of rows.values()){
      const start=events.find(e=>e.event==='started');
      if(!start||(!Object.hasOwn(start,'webEnabled')&&!events.some(e=>e.record||e.sourceCalls||e.workUnavailable||e.sourceUnavailable)))continue;
      const key=start.node,step=globalThis.ResourcePlan?.target(r.graph,key.replace(/:\d+\//g,'/'));
      const title=(step?.n.label||key)+(step?' · '+key:'')+' · Attempt '+start.attempt;
      const queries=events.flatMap(e=>e.record?.publicQuery||[]);
      const denials=events.filter(e=>e.record?.search==='blocked').length;
      const unconfirmed=events.filter(e=>e.record?.search==='unconfirmed').length;
      const info=(queries.length?'<ol>'+queries.map(q=>'<li>'+esc(q)+'</li>').join('')+'</ol>':'')+
        (denials?'<small>'+denials+' blocked locally. No search sent.</small>':'')+
        (unconfirmed?'<small>'+unconfirmed+' without a confirmed result.</small>':'');
      groups.push('<li><strong>'+esc(title)+'</strong><small>'+esc(atStart(start))+
        '</small><small>'+esc(history(events))+'</small>'+info+'</li>');
    }
    return groups.length?'<details class="workAttempts"><summary>Tool history by step · '+groups.length+
      '</summary><p>Counts cover recorded replies. Listing a folder does not read its files. A web reply can contain several excerpts. Check original passages in Evidence.</p><ol>'+
      groups.join('')+'</ol></details>':'';
  }
  function editor(r){
    return sheet(r.graph,r.workTools||{...defaults,files:false,web:false},r.publicTerms||[],r.publicResearch);
  }
  async function save(id,seq,expected){
    if(run?.id!==id||run.events.at(-1).seq!==seq||!mutable(run)||acting)
      throw Error('The run changed. Reopen Agent tools for the latest step.');
    const issue=problem((message,el)=>({message,focus:()=>el.focus()}));
    if(issue){issue.focus();throw Error(issue.message);}
    const workTools=value();
    const response=await api('work-tools',{id,seq,workTools,expected:expected??null});
    return {workTools:response.policy,publicTerms:workTools.terms,publicResearch:workTools.research,workRevision:response.revision};
  }
  // Research grants use authored paths. A repeat covers each pass of this
  // occurrence, never a sibling with the same label or the same child pin.
  const pathFor=key=>key.replace(/:\d+\//g,'/');
  function planFor(r,key){
    const path=pathFor(key),target=globalThis.ResourcePlan?.target(r.graph,path);
    if(!target)return null;
    const node=target.n,access=node.config.access;
    const eligible=allowsRun(access)&&mutable(r)&&agents(r.graph).some(n=>keyFor(n)===path);
    const policy=r.workTools,topic=r.publicResearch;
    const opted=!!topic?.agents&&Object.hasOwn(topic.agents,path);
    const terms=r.publicTerms?.length||0;
    const enabled=!!policy?.web&&(topic?opted:terms>0);
    let web;
    if(!allowsRun(access))web='This Agent has an explicit selection. Run defaults cannot add working files or Exa.';
    else if(!policy?.web)web='Web search is off for this Agent.';
    else if(topic&&!opted)web='This Agent is outside the approved search group.';
    else if(topic)web='Can choose up to '+topic.limit+' searches per attempt · '+focuses[topic.agents[path]]+'.';
    else if(terms)web=terms+' public '+(terms===1?'search':'searches')+' approved · exact terms only.';
    else web='Exa on · no searches approved for this Agent.';
    const notes=[];
    if(allowsRun(access))notes.push('Working folder '+(policy?.files?'on':'off')+'.');
    if(allowsRun(access)&&enabled&&restricted(node))notes.push('The task may forbid search. Check the instructions before revising.');
    if(access&&r.accessConnected===false)notes.push('Review and reconnect Agent resources before continuing.');
    if(access?.instructions?.length){
      const count=access.instructions.length;
      notes.push(count+' pinned instruction '+(count===1?'set.':'sets.')+' Check the output for compliance.');
    }
    if(access?.mcp?.length)notes.push('Check connected tools separately. These counts cover built-in tools.');
    const tools=access?.tools;
    if(tools&&!tools.includes('read_source')){
      notes.push(tools.includes('search_sources')?'Originals · excerpts only. Supply an exact passage if needed.':
        'No direct reader. Use a supplied passage or edit the Agent in a new run.');
    }else if(!r.reference)notes.push('No originals selected. Supply a passage or choose originals in a new run.');
    else if(tools&&!tools.includes('list_sources'))notes.push('Check that the reader has the exact file ID.');
    else notes.push('Originals selected. Check the version and the passage before relying on it.');
    if(path!==key)notes.push('Search settings apply to all passes of this Agent.');
    return {path,node,eligible,web,notes,setup:eligible&&!enabled&&!restricted(node)&&(!terms||!!topic)};
  }
  function nextPlan(plan){
    return 'Next attempt · <bdi>'+esc(plan.web)+'</bdi><small>'+esc(plan.notes.join(' '))+'</small>';
  }
  function review(r,p){
    if(!p.denied||p.checkDetail||!p.reviews?.some(c=>!c.pass)||!r.grants?.includes('inference'))return '';
    const plan=planFor(r,p.target);
    if(!plan)return '';
    const details=attempt(r,p.target);
    // Wording can determine prominence, never whether the tools are reachable.
    const evidence=p.reviews.some(c=>!c.pass&&/\b(?:doi|dois|citations?|studies|references?|research|verified|sources?|documents?|publications?|evidence|files?|search|inspected|counterevidence)\b/i.test(c.criterion+' '+c.feedback));
    return '<details class="toolReadiness" id="fixToolReview"'+(evidence?' open':'')+'>'+
      '<summary>Tools for '+esc(p.author)+' · <bdi>'+esc(p.target)+'</bdi></summary>'+
      '<div id="fixToolSummary">'+nextPlan(plan)+'</div>'+
      (details||'<small>No built-in working file or web activity recorded for this attempt.</small>')+
      '<small>Folder listings contain no file text. Web results are excerpts. Check Inputs for supplied evidence.</small>'+
      (plan.eligible?'<div class="fixToolsRow">'+
        '<button type="button" class="raised" id="fixSearchSetup"'+(plan.setup?'':' hidden')+'>Set up search for this Agent</button>'+
        button('fixToolsOpen','Review tools for this run','quiet')+'</div>'+
        '<div id="fixToolEditor" hidden></div><div id="fixToolStatus" role="status"></div>':'')+
      '</details>';
  }
  function bindReview(r,{active,busy,onChange,onToggle,target}){
    const trigger=$('fixToolsOpen');
    if(!trigger)return;
    let current=r,returnTo=trigger;
    const setup=$('fixSearchSetup'),box=$('fixToolEditor'),status=$('fixToolStatus'),seq=r.events.at(-1).seq;
    const editing=()=>!box.hidden;
    function close(){
      box.hidden=true;box.replaceChildren();trigger.hidden=false;
      const plan=planFor(current,target);
      setup.hidden=!plan?.setup;
      onToggle();
      (returnTo.hidden?trigger:returnTo).focus();
    }
    setup.onclick=()=>open(true);
    trigger.onclick=()=>open(false);
    function open(focused){
      if(!active()||editing()||box.closest('[inert]'))return;
      const plan=planFor(current,target);
      if(!plan?.eligible||(focused&&!plan.setup))return;
      status.textContent='';
      returnTo=focused?setup:trigger;
      box.innerHTML=editor(current)+'<p>These settings apply to future attempts in this run. Saving does not revise the draft or repeat a call.</p>'+
        '<div class="row wrap">'+button('fixToolsSave','Save tools for this run','raised')+
        button('fixToolsCancel','Cancel tool changes','quiet')+'</div>';
      if(focused){
        const field=roles().find(el=>el.dataset.researchKey===plan.path);
        if(!field){box.replaceChildren();status.textContent='The Agent changed. Reopen this review.';return;}
        // Add one recipient to the existing topic or start with this Agent alone.
        // Never turn exact terms into suggestions or copy a private task.
        if(!current.publicResearch)for(const el of roles())el.value='';
        field.value=suggested(plan.node,true)||'general';
        $('workWeb').checked=true;
        $('workAuto').checked=true;
        $('workAgents').open=true;
        box.insertAdjacentHTML('afterbegin','<p class="fixSearchDraft">For review · '+
          (current.publicResearch?'Added this Agent to the existing topic. Other selections are unchanged.':
          'Only this Agent is selected. Enter a public question. Search terms are optional.')+
          ' Nothing is saved or sent.</p>');
      }
      trigger.hidden=true;setup.hidden=true;box.hidden=false;
      changed(()=>{status.textContent='';onChange();},current);
      onToggle();
      $('fixToolsCancel').onclick=()=>{status.textContent='';close();sync(run);};
      $('fixToolsSave').onclick=async()=>{
        if(!active()||!editing()||box.closest('[inert]'))return;
        const issue=problem((message,el)=>({message,focus:()=>el.focus()}));
        if(issue){status.textContent=issue.message;issue.focus();return;}
        busy(true);
        let saved=false;
        try{
          const updated=await save(r.id,seq,current.workRevision);
          saved=true;
          current={...r,...updated};
          if(run?.id===r.id)await refreshRun();
          if(!active())return;
          $('fixToolSummary').innerHTML=nextPlan(planFor(current,target));
          status.textContent='Tools saved. Nothing started. Review your note before sending.';
          onChange();
        }catch(error){
          if(!saved&&active()&&run?.id===r.id){
            try{await refreshRun();}catch{/* Preserve the form and the original error. */}
          }
          if(active())status.textContent=saved?'Tools saved. Refresh the run to check the current settings.':
            differs(run)?'The saved settings changed. Cancel tool changes to see them. Your revision note will stay here.':error.message;
        }finally{
          if(active()){busy(false);if(saved){close();sync(run);}}
        }
      };
      const field=focused?$('workTopic'):$('workWeb').checked?$('workTerms'):$('workWeb');
      field.focus();
      if(focused)box.scrollIntoView({block:'start'});
    }
    function differs(latest){
      return latest?.id===r.id&&latest.events.at(-1).seq===seq&&
        (latest.workRevision??null)!==(current.workRevision??null);
    }
    function sync(latest){
      if(!active()||editing()||!differs(latest))return false;
      const plan=planFor(latest,target);
      if(!plan?.eligible)return false;
      current=latest;
      $('fixToolReview').open=true;
      $('fixToolSummary').innerHTML=nextPlan(plan);
      setup.hidden=!plan.setup;
      status.textContent='The tool settings changed. Review the new settings here. Your note is still in place.';
      onChange();
      return true;
    }
    return {editing,revision:()=>current.workRevision??null,sync,focus(){
      $('fixToolReview').open=true;
      $('fixToolsSave').focus();
      $('fixToolsSave').scrollIntoView({block:'center'});
    }};
  }
  function bind(r){
    if($('openWorkTools')) click('openWorkTools',()=>open(r));
  }
  async function open(r){
    if($('modal').open||r!==run||acting) return;
    const {id}=r, seq=r.events.at(-1).seq;
    const calls=operations(r);
    const canChange=mutable(r);
    const rows=calls.map(e=>'<li>'+esc(e.node)+' · '+esc(operation(e.record))+' · '+
      (e.record.ok&&e.record.bytes>0?e.record.bytes+' bytes':e.record.search==='blocked'?'No search sent.':
       e.record.search==='unconfirmed'?'No confirmed reply. Check the connection and budget.':e.record.tool==='search_web'?
       'Failed or denied. Check the approved terms and connection before trying again.':'Failed. Check the file, version and reply budget.')+'</li>').join('');
    modal('Agent tools · '+r.graph.name,'<div id="workView">'+attempts(r)+
      (canChange?editor(r)+
        '<div class="row wrap">'+button('saveWorkTools','Save for this run','primary')+
        '<small>Changes apply to future attempts. Nothing starts now.</small></div>':
        (r.status==='running'||r.workerActive||r.queuedWork?'<p>Pause this run to change access.</p>':''))+
      (rows?'<details><summary>'+esc(log(r))+'</summary><small>Attempts count tool requests, including local denials. A failed request does not establish whether Exa received it.</small><ol>'+rows+'</ol></details>':'')+
      '<h3>Working files</h3><small id="workFolder"></small><div id="workList" role="status">Checking files…</div>'+
      '<pre id="workPreview" tabindex="0" hidden></pre></div>');
    const root=$('workView'),list=$('workList'),preview=$('workPreview');
    const active=()=>root===$('workView')&&$('modal').open;
    if(canChange) changed(()=>{},r);
    if(canChange) click('saveWorkTools',async()=>{
      const submit=$('saveWorkTools');
      if(!active()||submit.disabled) return;
      const issue=problem((message,el)=>({message,focus:()=>el.focus()}));
      if(issue){issue.focus();throw Error(issue.message);}
      const fields=[submit,...controls()];
      fields.forEach(el=>el.disabled=true);
      try{
        await save(id,seq,r.workRevision);
        if(active()){closeModal();notify('Agent tools saved for this run.');}
        if(run?.id===id) await refreshRun();
      }finally{fields.forEach(el=>el.disabled=false);}
    });
    try{
      const data=await api('work-files',{id});
      if(!active()) return;
      $('workFolder').textContent=data.folder;
      list.textContent=data.files.length?'':'No working files yet.';
      let ticket=0;
      for(const file of data.files){
        const entry=document.createElement('button');
        entry.type='button';
        entry.textContent=file.path+' · '+file.bytes+' bytes';
        entry.onclick=async()=>{
          const index=++ticket;
          preview.hidden=false;
          preview.textContent='Reading…';
          try{
            const doc=await api('work-files',{id,path:file.path});
            if(active()&&ticket===index) preview.textContent=doc.text;
          }catch(error){if(active()&&ticket===index) preview.textContent=error.message;}
        };
        list.append(entry);
      }
    }catch(error){if(active()) list.textContent=error.message;}
  }
  return {allowsRun,suppliedOnly,available,runChoices,searchControl,sheet,correctionSheet:editor,controls,changed,problem,value,banner,bind,operation,reviewedCount,reviewedResearch,atStart,attempt,attempts,review,bindReview};
})();
