'use strict';
// Advice has no read capability. Only the explicit per-run choices below can put work on hold.
globalThis.SourcePlan = (() => {
  const list = a => a.length ? a.map(esc).join(' · ') : 'None';
  function readiness(r, {open=false,design=false,setup=false}={}) {
    const issues=r.findings||[], gaps=issues.filter(x=>x.level==='gap');
    const unmet=r.requirements?.some(x=>x.missing&&x.route==='active');
    const label=unmet?'Review required tools':gaps.length ? gaps.length+(gaps.length===1?' gap':' gaps') :
      issues.length ? issues.length+' to check' : 'No known route gaps';
    const allowed=r.policy||{};
    return '<details class="evReadiness" '+(open?'open':'')+'><summary>Evidence readiness · '+esc(label)+'</summary>'+
      '<dl class="evFacts"><dt>Working files</dt><dd>'+(design?'At launch':allowed.files?'Run folder':'Off')+'</dd>'+
      '<dt>Originals</dt><dd>'+(design?'Select at launch':r.originals?'Collection selected':'None selected')+'</dd>'+
      '<dt>Possible readers</dt><dd>'+list(r.readers)+'</dd><dt>Window tools</dt><dd>'+list(r.workers)+'</dd>'+
      '<dt>Public search</dt><dd>'+(design?'Approve a topic or exact terms in Run':r.research?
        'Up to '+esc(r.research.limit)+' searches each per attempt · '+list(r.research.agents):
        allowed.web?esc(r.terms||0)+(setup?' reviewed searches':' approved terms'):'Off')+'</dd>'+
      (r.destinations?.length?'<dt>Output folder</dt><dd>'+list(r.destinations)+
        ' · Script input. If you also need it as a source, name it in your request. Review each Script before it runs.</dd>':'')+
      '<dt>URL or Git</dt><dd>Review separately in Evidence</dd>'+
      (r.budget?'<dt>Model attempts</dt><dd>'+esc(r.budget.maximum-r.budget.used)+' left of '+esc(r.budget.maximum)+'</dd>':'')+
      (allowed.calls?'<dt>Per attempt</dt><dd>'+esc(allowed.calls)+' tool calls · '+esc(allowed.kib)+' KiB</dd>':'')+
      (r.conditional.length?'<dt>Conditional</dt><dd>'+list(r.conditional)+'</dd>':'')+
      (r.blocked.length?'<dt>Skipped paths</dt><dd>'+list(r.blocked)+'</dd>':'')+'</dl>'+
      (issues.map(i=>'<div class="evFinding '+(i.level==='gap'?'evGap':'')+'">'+
        (i.node?'<strong>'+esc(i.node)+'</strong> · ':'')+esc(i.message)+'<small>'+esc(i.fix)+'</small></div>').join('')||
        '<p>These checks describe possible routes. Check what actually ran in Evidence.</p>')+'</details>';
  }
  function requests(result, prefix) {
    const upcoming=(result.targets||result.readiness?.targets||[]).filter(x=>x.status==='ready'&&x.downstream);
    if(!result.suggestions.length && !result.hidden) return '';
    const opt=upcoming.map(a=>'<option value="'+esc(a.key)+'">'+esc(a.label)+' · '+esc(a.key)+'</option>').join('');
    return '<div id="'+prefix+'" class="evRequests"><strong>Possible sources</strong>'+
      '<small>Nothing has opened. Confirm a destination to hold just that branch. Other work can continue.</small>'+
      (result.hidden?'<p>'+esc(result.hidden)+' hidden or ambiguous. Add a clean address in Evidence.</p>':'')+
      result.suggestions.map(row=>'<div class="evRequest" data-origin="'+esc(row.origin)+'">'+
        '<bdi>'+esc(row.locator)+'</bdi><small>'+esc([row.kind==='repo'?'Repository':row.kind,row.ref||row.choices?.join(' or '),
          row.excluded.length?'Exclude '+row.excluded.join(', '):'',row.risk].filter(Boolean).join(' · '))+'</small>'+
        (opt?'<div class="evPair"><label>Destination<select class="evTarget">'+opt+'</select></label>'+
          '<label>Until reviewed<select class="evReserve"><option value="requested">Hold for source review</option>'+
          '<option value="deferred">Defer and keep on hold</option><option value="declined">Decline and keep on hold</option>'+
          '<option value="">Mention only · no hold</option></select></label></div>':
          '<small>No upcoming Agent on this path. Open Evidence to correct an earlier step before accepting.</small>')+
        '</div>').join('')+'</div>';
  }
  function decisions(prefix) {
    const keys=Array.from($(prefix)?.querySelectorAll('.evRequest')||[]).flatMap(row=>{
      const stage=row.querySelector('.evReserve')?.value;
      return stage?[{origin:row.dataset.origin,stage,target:row.querySelector('.evTarget').value}]:[];
    });
    return keys.length?{sourceRequests:keys}:{};
  }
  async function checkBuilder(el,graph) {
    if(!el||!graph)return;
    try{
      const result=await api('source-desk',{verb:'preflight',graph,inputs:{},grants:null,policy:null,
        budget:null,reference:false,terms:null});
      if(el.isConnected&&result.readiness) el.innerHTML=readiness(result.readiness,{design:true});
    }catch{ if(el.isConnected)el.textContent='Could not check evidence routes. Review access in Run.'; }
  }
  function research(r){
    const missing=r.missingResearch||[];
    if(!missing.length)return '';
    const workers=new Set(r.workers);
    const names=new Map((r.targets||[]).map(t=>[t.key,t.label]));
    const needs=k=>r.researchNeeds?.[k]||'either';
    const web=missing.some(k=>workers.has(k)&&needs(k)!=='original')&&$('workWeb');
    const docs=missing.some(k=>needs(k)!=='web');
    const list=missing.map(k=>'<li>'+esc(names.get(k)||k)+' · '+esc(k)+
      ' · '+({both:'Search and originals',original:'Originals',web:'Public search',either:'Evidence source'}[needs(k)])+
      (workers.has(k)?'':' · Outside run defaults')+'</li>').join('');
    return '<section class="toolReadiness" id="researchGap" tabindex="-1">'+
      '<strong>Check the evidence for '+missing.length+(missing.length===1?' Agent':' Agents')+'</strong>'+
      '<p>These steps may need more than the built-in tools can reach. Check supplied passages and any connected tools.</p>'+
      '<ul>'+list+'</ul>'+
      (web?'<p>'+(r.research?'Check which Agents can search for the approved topic.':
        $('workWeb').checked?'No confirmed public searches.':'Public search is off.')+
        ' Exa can find excerpts. Check the original separately.</p>'+
        '<button type="button" class="raised" id="reviewAgentSearch">Review Agent search</button>'+
        '<button type="button" id="reviewTerms">Review public searches</button>':'')+
      (missing.some(k=>!workers.has(k))?'<p>Review explicit tool selections in the editor or pass evidence from an earlier step.</p>':'')+
      (docs?'<p>Working files stay in the run folder. For originals, supply the text or connect a reader to Local references.</p>':'')+
      (docs&&r.selectable?.length&&!r.originals?'<button type="button" class="raised" id="reviewOriginals">Review document inputs</button>':'')+
      '<small>Advisory · You can start with supplied material. The same reviews still apply.</small></section>';
  }
  function mount(el,read,present=()=>{},status=()=>{}) {
    let last='',ready='',timer=0,pending=null,generation=0,shown='',retry=false;
    let count=0,shownNeeds='',gap=null,noActiveReaders=false;
    const focus=field=>{field?.focus();field?.scrollIntoView({block:'center'});};
    const warning='Studio could not recheck the sources. Your choices are still here. Review the inputs and try again.';
    function failed(){
      present(false);
      gap=null;count=0;
      retry=true;
      ready='';
      if(!el.querySelector('.evCheckError'))
        el.insertAdjacentHTML('afterbegin','<p class="evCheckError" role="alert">'+warning+'</p>');
    }
    const update=(immediate=false)=>{
      if(!el||!el.isConnected)return;
      let values;
      try{ values=read(); }catch{
        generation++;last='';pending=null;clearTimeout(timer);failed();return;
      }
      const key=JSON.stringify(values);
      if(key===last&&(!immediate||ready===key||pending)) return pending;
      present(null);
      gap=null;count=0;
      last=key; pending=null;ready='';const turn=++generation;
      clearTimeout(timer);
      const check=async()=>{
        try{
          const result=await api('source-desk',{verb:'preflight',...values});
          if(turn!==generation||!el.isConnected)return;
          const scope=(!result.suggestions.length&&!result.hidden)?'':JSON.stringify([
            result.suggestions,result.hidden,result.readiness.targets.filter(a=>a.status==='ready'&&a.downstream).map(a=>[a.key,a.label])]);
          const prior=new Map(Array.from(el.querySelectorAll('.evRequest')).map(row=>[row.dataset.origin,
            {target:row.querySelector('.evTarget')?.value,stage:row.querySelector('.evReserve')?.value}]));
          const open=el.querySelector('.evReadiness')?.open;
          count=result.readiness.missingResearch?.length||0;
          shownNeeds=count?JSON.stringify(result.readiness.researchNeeds||result.readiness.missingResearch):'';
          gap=globalThis.AgentNeeds?.active(result.readiness.requirements);
          noActiveReaders=result.readiness.noActiveReaders===true;
          const expanded=[...el.querySelectorAll('.jobNeeds')].map(d=>d.open);
          el.innerHTML=(globalThis.AgentNeeds?.readiness(result.readiness)||'')+requests(result,'evStart')+research(result.readiness)+readiness(result.readiness,{open:open??false,setup:true});
          el.querySelectorAll('.jobNeeds').forEach((d,i)=>{if(expanded[i])d.open=true;});
          const go=$('reviewTerms'),docs=$('reviewOriginals');
          if(go)go.onclick=()=>focus($('workWeb').checked?$('workTerms'):$('workWeb'));
          const topic=$('reviewAgentSearch');
          if(topic)topic.onclick=()=>{
            if(!$('workWeb').checked)return focus($('workWeb'));
            if(!$('workAuto').checked)return focus($('workAuto'));
            if(!result.readiness.research)return focus($('workTopic'));
            $('workAgents').open=true;focus($('workSelected'));
          };
          if(docs)docs.onclick=()=>focus($('runBody').querySelector('[id^="modeInput"]'));
          for(const row of el.querySelectorAll('.evRequest')){
            const old=prior.get(row.dataset.origin);
            if(!old||!row.querySelector('select'))continue;
            const select=row.querySelector('.evTarget');
            if([...select.options].some(o=>o.value===old.target)){
              select.value=old.target;
              row.querySelector('.evReserve').value=old.stage;
            }
          }
          ready=key;shown=scope;retry=false;
          present(result.readiness.passages||false);
        }catch{
          if(turn===generation&&el.isConnected)failed();
        }finally{if(turn===generation){pending=null;status();}}
      };
      if(immediate)return pending=check();
      timer=setTimeout(()=>{if(el.isConnected)pending=check();},140);
    };
    return {update,required:()=>gap,readersSkipped:()=>!!ready&&ready===last&&noActiveReaders,advisory:()=>count?count+(count===1?' Agent may':' Agents may')+
      ' need evidence. You can start with supplied material.':'',focus:()=>focus($('researchGap')),async confirm(){
      const previous=shown,previousNeeds=shownNeeds,failedBefore=retry;
      await update(true);
      if(!ready||!el.isConnected||ready!==JSON.stringify(read()))throw Error(warning);
      if(gap){gap.focus();throw Error(gap.message);}
      if(shown!==previous||failedBefore&&shown){
        ($('evStart')||el).scrollIntoView({block:'center'});
        throw Error(shown?'Review the possible sources before starting.':
          'The previous source requests no longer match. Check the inputs before starting.');
      }
      if(shownNeeds&&shownNeeds!==previousNeeds&&read().budget?.maximum!==0){
        focus($('researchGap'));
        throw Error('The evidence paths changed. Review the gaps or start again with supplied material.');
      }
      return decisions('evStart');
    }};
  }
  async function response(ticket, values) {
    if(!hasSource(values))return '';
    const res=await api('source-desk',{verb:'hints',id:ticket.id,node:ticket.node,values});
    return requests(res,'evResponse');
  }
  const hasSource=values=>/(?:https?:\/\/|(?:^|[\s=(\["'\x60])~?\/[^\s/])/i.test(
    typeof values==='string'?values:JSON.stringify(values));
  const checked=new WeakMap();
  // A revision is a separate disclosure. Never pass approval notes to hints.
  async function revision(panel, ticket, values){
    if(!panel||!hasSource(values))return {};
    if(checked.get(panel)===values&&panel.firstChild)return decisions('evRevision');
    const result=await api('source-desk',{verb:'hints',id:ticket.id,node:ticket.node,values,revision:true});
    if(!panel.isConnected)return null;
    panel.innerHTML=requests(result,'evRevision');
    if(!panel.firstChild)return {};
    checked.set(panel,values);
    panel.insertAdjacentHTML('afterbegin','<p role="status"><strong>Review sources before sending.</strong> No revision has been sent. Your instructions, including any address, will go to the author.</p>');
    panel.scrollIntoView({block:'center'});
    return null;
  }
  return {readiness,requests,decisions,checkBuilder,mount,response,revision};
})();
