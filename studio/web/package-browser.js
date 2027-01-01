'use strict';
// Shared offline catalog view. The caller supplies a reviewed inventory, never a URL to fetch.
window.ClauckShelf=(()=>{
  const e=value=>String(value).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
  const byVersion=(a,b)=>{
    const left=a.identity.version.split('.'),right=b.identity.version.split('.');
    for(let i=0;i<3;i++) if(+left[i]!==+right[i]) return +right[i]-left[i];
    return 0;
  };
  const kind=r=>r.identity.kind==='cog'?'Cog':'Cycle';
  const id=r=>JSON.stringify([r.identity.source,r.identity.namespace,r.identity.kind,r.identity.name]);
  const member=r=>r.document.members[r.digest];
  const usesModel=r=>r.instances.some(x=>x.needs.model);
  const mark=r=>usesModel(r)?'Needs setup':'Local only';
  const icon=r=>'<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">'+
    (kind(r)==='Cycle'?'<path d="m12 2 9 5v10l-9 5-9-5V7Z M3 7l9 5 9-5 M12 12v10"/>':
    '<path d="M11 3Q10 11 3 12q7 1 8 9 1-8 8-9-7-1-8-9Z M19 2v6 M16 5h6"/>')+'</svg>';
  const describe=r=>({
    'clean-label':'Trim spaces from one label. Keep the spelling and capitalization.',
    'garden-labels':'Clean two plant labels independently and return both in one result.',
    'garden-heading':'Draft a short heading from a garden note using a pinned writing skill.',
    'garden-headings':'Use the same writing Cog on two garden notes. Keep both headings in one result.'
  })[r.identity.name]||'Review the pinned contents before use.';
  const list=values=>values.map(v=>e(v)).join(', ')||'None';
  const info=(k,v)=>'<dt>'+e(k)+'</dt><dd>'+v+'</dd>';
  const mono=x=>'<code>'+e(x)+'</code>';
  const disclosure=(label,html)=>'<details><summary>'+e(label)+'</summary>'+html+'</details>';
  const ports=items=>items.map(x=>'<span>'+e(x.id)+' · '+e(x.type)+(x.required?' · required':'')+'</span>').join('');
  function diagram(r){
    const g=member(r).graph;
    const paths=g.nodes.filter(n=>n.kind==='input').map(start=>{
      const link=g.edges.find(edge=>edge.from===start.id);
      const end=g.nodes.find(n=>n.id===link.to);
      const child=r.document.members[member(r).locks[end.id]];
      const title=child?child.graph.name:end.label;
      return '<li><span>'+e(start.label)+'</span><span aria-hidden="true">→</span><b>'+e(title)+'</b></li>';
    }).join('');
    const last=g.nodes.find(n=>n.id===r.ports.outputs[0].id);
    if(kind(r)==='Cog'){
      const start=g.nodes.find(n=>n.kind==='input');
      return '<div class="pkgFlow"><ul aria-label="Workflow path"><li><span>'+e(start.label)+'</span></li></ul>'+
        '<div><span aria-hidden="true">→</span><strong>'+e(last.label)+'<small>'+e(last.out)+' output</small></strong></div></div>';
    }
    return '<div class="pkgFlow"><ul aria-label="Workflow paths">'+paths+'</ul><div><span aria-hidden="true">→</span>'+
      '<strong>'+e(last.label)+'<small>'+e(last.out)+' output</small></strong></div></div>';
  }
  function setup(r){
    const {instances}=r;
    const roles=instances.filter(x=>x.needs.model);
    if(!roles.length) return '<p class="pkgOK">Runs locally without an account, model or tools.</p>';
    const skills=new Map();
    for(const role of roles) for(const skill of role.needs.skills) skills.set(skill.digest,skill);
    const names=[...skills.values()].map(s=>mono(s.id)+' v'+e(s.version)).join(', ');
    return '<p class="pkgSetup"><strong>Before a run</strong> · '+roles.length+' Agent '+(roles.length===1?'step':'steps')+
      ' need'+(roles.length===1?'s':'')+' a compatible model and '+names+'. Model use can count against your allowance. '+
      (r.skill?.ready?'The exact skill is saved on this Mac. Review model access separately.':
      'The file contains a reference to the skill. Save the example in Studio to keep its instructions separately.')+'</p>'+
      (r.skill?disclosure('Read the example skill · v'+r.skill.version,
        '<pre tabindex="0">'+e(r.skill.text)+'</pre><p class="pkgKey">MIT · '+mono(r.skill.digest)+'</p>'):'');
  }
  function dependencies(r,inventory){
    const groups=new Map();
    for(const [step,pin] of Object.entries(r.dependencies)){
      const names=groups.get(pin)||[]; names.push(step); groups.set(pin,names);
    }
    return [...groups].map(([pin,steps])=>{
      const child=r.document.members[pin];
      const title=e(child.graph.name)+' · v'+e(child.identity.version);
      const button=inventory.some(x=>x.digest===pin)?'<button type="button" class="pkgLink" data-child="'+e(pin)+'">View '+title+'</button>':title;
      return '<div class="pkgUses"><span>'+e(steps.length)+' uses of this '+kind(child)+'</span>'+button+'</div>';
    }).join('');
  }
  function compare(r,versions){
    if(versions.length<2) return '';
    const other=versions.find(v=>v!==r);
    const diffs=[];
    for(const step of r.instances){
      const before=other.instances.find(v=>v.path===step.path);
      if(!before){diffs.push('Added '+e(step.path));continue;}
      for(const skill of step.needs.skills){
        const prior=before.needs.skills.find(s=>s.id===skill.id);
        if(prior?.digest!==skill.digest) diffs.push(e(step.path==='.'?'Skill':step.path)+' · '+e(skill.id)+' '+
          (prior?'v'+e(prior.version)+' → ':'')+'v'+e(skill.version)+' · '+mono(skill.digest.slice(0,12)));
      }
      for(const field of ['effects','model','tools','secrets','connections']){
        if(JSON.stringify(before.needs[field])!==JSON.stringify(step.needs[field])) diffs.push(e(step.path+' · '+field)+' changed');
      }
    }
    for(const prior of other.instances){
      if(!r.instances.some(x=>x.path===prior.path)){diffs.push('Removed '+e(prior.path));continue;}
      const now=r.instances.find(x=>x.path===prior.path);
      for(const s of prior.needs.skills) if(!now.needs.skills.some(y=>y.id===s.id))
        diffs.push('Removed '+e(s.id)+' from '+e(prior.path));
    }
    const guidance=r.skill&&other.skill&&r.skill.digest!==other.skill.digest?
      '<p>Compared version · v'+e(other.skill.version)+'</p><pre tabindex="0">'+e(other.skill.text)+'</pre>'+
      '<p>Selected · v'+e(r.skill.version)+'</p><pre tabindex="0">'+e(r.skill.text)+'</pre>':'';
    const unchanged=JSON.stringify(other.instances.map(x=>x.needs.effects))===JSON.stringify(r.instances.map(x=>x.needs.effects));
    return disclosure('Compare with v'+other.identity.version,
      '<p>From v'+e(other.identity.version)+' to the selected v'+e(r.identity.version)+'.</p><ul>'+
      diffs.map(x=>'<li>'+x+'</li>').join('')+'</ul>'+guidance+'<p>'+(unchanged?'Declared effects are the same. ':'Review the new effects. ')+
      'Keeping this version leaves copies already in use unchanged.</p>');
  }
  function facts(r){
    const needs=r.instances.map(x=>x.needs);
    const values=name=>[...new Set(needs.flatMap(n=>n[name]))];
    const rows=[
      info('Source',e(r.identity.source)),info('Namespace',e(r.identity.namespace)+' · example'),
      info('Availability','Offline example · No public listing'),info('Compatibility','Inspect in a browser. Save in the matching Studio Mac preview. Windows and Linux execution is unverified.'),info('Package',mono(r.identity.name)),info('Runtime','Studio graph format '+e(member(r).runtime.graph)),
      info('Inputs',ports(r.ports.inputs)),info('Output',ports(r.ports.outputs)),
      info('Model',r.skill?'Text and structured output · minimum context 2,048 tokens':'None'),info('Effects',list(values('effects'))),info('Original file tools',list(values('tools'))),
      info('Connections',list(values('connections').map(v=>v.slot))),
      info('Secrets',list(values('secrets').map(v=>v.name))),info('Release pin',mono(r.digest)),
      info('File SHA-256',mono(r.sha256)),info('Native graph',mono(r.receipt.pin))
    ];
    for(const [node,hash] of Object.entries(r.dependencies)) rows.push(info('Lock · '+node,mono(hash)));
    for(const x of r.instances) for(const s of x.needs.skills){
      rows.push(info('Skill · '+(x.path==='.'?s.id:x.path),e(s.origin)+' · v'+e(s.version)+' '+mono(s.digest)));
    }
    return disclosure('Requirements and exact pins','<dl>'+rows.join('')+'</dl>');
  }
  function mount(root, payload, {keep, initial, selected, download}={}){
    const all=payload.items, grouped=new Map();
    for(const r of all){
      const group=grouped.get(id(r))||[];
      group.push(r);
      grouped.set(id(r),group);
    }
    grouped.forEach(group=>group.sort(byVersion));
    const groups=[...grouped.values()].sort((a,b)=>Number(usesModel(a[0]))-Number(usesModel(b[0]))||
      kind(b[0]).localeCompare(kind(a[0]))||a[0].title.localeCompare(b[0].title));
    let filter='All', active=all.find(r=>r.digest===initial)||groups[0]?.[0], previous=null;
    const lost=(payload.unavailable||[]).map(v=>e(v.name)+' v'+e(v.version));
    root.classList.add('pkgRoot');
    root.innerHTML='<div class="pkgTop"><label><span class="pkgHidden">Find a Cog or Cycle</span>'+
      '<input class="pkgQuery" type="search" autocomplete="off" spellcheck="false" placeholder="Find a Cog or Cycle"></label>'+
      '<div role="group" aria-label="Package type" class="pkgKinds">'+['All','Cycles','Cogs'].map(label=>
        '<button type="button" data-kind="'+label+'" aria-pressed="'+(label==='All')+'">'+label+'</button>').join('')+'</div></div>'+
      (lost.length?'<p class="pkgSetup" role="status">Could not verify '+lost.join(', ')+'. Keep the local copy and check its source.</p>':'')+
      '<div class="pkgSplit"><div><p class="pkgCount" role="status"></p><div class="pkgList" aria-label="Available packages"></div></div>'+
      '<section tabindex="-1" aria-label="Selected package" class="pkgDetail"></section></div>';
    const one=selector=>root.querySelector(selector);
    const search=one('.pkgQuery'), count=one('.pkgCount'), choices=one('.pkgList'), detail=one('.pkgDetail');
    const buttons=[...root.querySelectorAll('[data-kind]')];
    const matches=r=>{
      if(filter!=='All' && filter!==kind(r)+'s') return false;
      const bag=[r.title,kind(r),r.identity.name,r.identity.version,r.identity.namespace,describe(r),mark(r),
                 ...r.instances.flatMap(x=>x.needs.skills.map(s=>s.id))].join(' ').toLowerCase();
      return search.value.trim().toLowerCase().split(/\s+/).every(word=>bag.includes(word));
    };
    function filters(){
      for(const b of buttons) b.setAttribute('aria-pressed',String(b.dataset.kind===filter));
    }
    function go(r,focus=true){
      active=r;
      render();
      if(focus){
        const target=one('.pkgHeading')||detail;
        target.focus({preventScroll:true});
        if(target.getBoundingClientRect().top<0 || target.getBoundingClientRect().bottom>innerHeight-64)
          target.scrollIntoView({block:'start'});
      }
    }
    function render(){
      filters();
      const results=groups.map(group=>group.filter(matches)).filter(group=>group.length);
      if(!active||!matches(active))active=results[0]?.[0];
      count.textContent=results.length+' matching '+(results.length===1?'package':'packages');
      choices.replaceChildren();
      for(const group of results){
        const r=group.includes(active)?active:group[0];
        const b=document.createElement('button');
        b.type='button';b.dataset.package=r.identity.name;
        b.setAttribute('aria-pressed',String(r===active));
        b.innerHTML=icon(r)+'<span><b>'+e(r.title)+'</b><small>'+kind(r)+' · v'+e(r.identity.version)+
          (r.saved?' · Saved':' · '+mark(r))+'</small></span>';
        b.onclick=()=>{previous=null;go(r);};
        choices.append(b);
      }
      if(!active){
        detail.innerHTML='<h3>No matches</h3><p>Check the package type or try a shorter name.</p>'+
            '<button type="button" class="pkgLink">Clear filters</button>';
        detail.querySelector('button').onclick=()=>{search.value='';filter='All';previous=null;render();search.focus();};
        return;
      }
      const r=active, versions=grouped.get(id(r));
      if(selected)selected(r);
      const members=Object.values(r.document.members);
      const licenses=[...new Set(members.map(c=>c.license.notice))];
      const version=versions.length>1?'<select class="pkgVersions" aria-label="Package version">'+
        versions.map(v=>'<option value="'+e(v.digest)+'"'+(r===v?' selected':'')+'>v'+e(v.identity.version)+(v.saved?' · Saved':'')+'</option>').join('')+
        '</select>':'<span>v'+e(r.identity.version)+'</span>';
      const reviewLabel=keep?r.saved?'Use saved version':'Review and save':'Review download';
      detail.innerHTML=(previous?'<button type="button" class="pkgLink" data-parent>← Back to '+e(previous.r.title)+'</button>':'')+
        '<div class="pkgLine"><span>'+kind(r)+' · '+e(r.identity.namespace)+'</span>'+version+'</div>'+
        '<h2 class="pkgHeading" tabindex="-1">'+e(r.title)+'</h2><p>'+e(describe(r))+'</p>'+
        diagram(r)+dependencies(r,all)+setup(r)+
        '<div class="pkgPrimary"><button class="pkgDo" type="button" data-review>'+reviewLabel+'</button>'+
        '<small>'+e(r.license)+' · '+e(r.bytes.toLocaleString('en-US'))+' bytes · '+e(members.length)+' '+(members.length===1?'definition':'definitions')+'</small></div>'+
        '<div data-confirm hidden></div>'+compare(r,versions)+facts(r)+
        disclosure('License · '+r.license,licenses.map(s=>'<pre tabindex="0">'+e(s)+'</pre>').join(''))+
        disclosure('Read all definitions and prompts','<pre tabindex="0">'+e(JSON.stringify(r.document,null,2))+'</pre>');
      const parent=one('[data-parent]');
      if(parent)parent.onclick=()=>{
        const p=previous;previous=null;search.value=p.query;filter=p.filter;go(p.r);
      };
      const select=one('.pkgVersions');
      if(select)select.onchange=()=>{
        active=versions.find(v=>v.digest===select.value);
        if(!matches(active))search.value='';
        render();one('.pkgVersions').focus();
      };
      for(const b of detail.querySelectorAll('[data-child]')){
        b.onclick=()=>{
          previous={query:search.value,filter,r};
          filter='All';search.value='';go(all.find(x=>x.digest===b.dataset.child));
        };
      }
      const review=one('[data-review]'), panel=one('[data-confirm]');
      review.onclick=()=>{
        review.parentNode.hidden=true;
        panel.hidden=false;
        const heading=keep?(r.saved?'Use this saved version':'Save a local copy'):'Save the package file';
        const body=keep?'Studio keeps the package and graph in this workspace. Existing pins and your current draft stay unchanged.':
          'Your browser saves a package file. Use the matching store preview in Studio to keep a graph. Older releases cannot open this format.';
        panel.innerHTML='<h3 tabindex="-1">'+heading+'</h3><p>'+body+'</p>'+
          '<p>Includes '+members.map(m=>e(m.graph.name)+' v'+e(m.identity.version)).join(', ')+
          '. Includes declared instructions and pins. Excludes account choices, skill text, grants, secrets and run history. Nothing runs.</p>'+
          '<p class="pkgKey">'+mono(r.file)+' · '+mono(r.digest)+'</p>'+
          (keep?'<label class="pkgLicense"><input type="checkbox"> I accept the '+e(r.license)+' license for this version.</label>':'')+
          '<div class="pkgPrimary">'+(keep?'<button type="button" class="pkgDo" disabled>'+(r.saved?'Use this version':'Save to Library')+'</button>':
          '<a class="pkgDo" href="'+e(download?download(r):r.file)+'" download="'+e(r.file)+'">Download package</a>')+
          '<button type="button" class="pkgLink" data-cancel>Cancel</button></div>';
        const cancel=one('[data-cancel]');
        cancel.onclick=()=>{panel.hidden=true;panel.replaceChildren();review.parentNode.hidden=false;review.focus();};
        if(keep){
          const accept=panel.querySelector('input'), save=panel.querySelector('.pkgDo');
          accept.onchange=()=>{save.disabled=!accept.checked;};
          save.onclick=async()=>{
            if(!save.isConnected||!accept.checked||active!==r||save.disabled)return;
            save.disabled=true;accept.checked=false;
            try{await keep(r);}finally{if(save.isConnected)accept.focus();}
          };
        }
        panel.querySelector('h3').focus();
      };
    }
    for(const b of buttons)b.onclick=()=>{previous=null;filter=b.dataset.kind;render();};
    search.oninput=()=>{previous=null;render();};
    render();
    return {search,select(pin){
      const r=all.find(x=>x.digest===pin);
      if(r){previous=null;search.value='';filter='All';go(r,false);}
    }};
  }
  return {mount};
})();
