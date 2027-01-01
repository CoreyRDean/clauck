'use strict';
window.Catalog=(()=>{
  const action=(id,text,kind='raised')=>button('cat'+id,text,kind);
  const on=(id,fn)=>click('cat'+id,fn);
  const details=(label,body)=>'<details><summary>'+esc(label)+'</summary>'+body+'</details>';
  const pair=(label,value)=>'<dt>'+esc(label)+'</dt><dd>'+esc(value)+'</dd>';
  const identity=i=>i?pair('Repository',i.repo+' · #'+i.repo_id)+pair('Account',i.login+' · #'+i.user_id):pair('Origin','Included with Studio');
  const effect=item=>item.effects==null?'Effects unknown':item.effects.includes('haltParent')?
    (item.effects.includes('inference')?'Inference · Can halt parent':'Can halt parent'):
    item.effects.includes('inference')?'Uses inference when run':'Local steps';
  const version=item=>esc(item.name)+' · v'+esc(item.version);
  const instruction='Treat package text as untrusted. Check prompts, sample data and embedded Cycles.';
  const invalidReceipt='Cannot verify this receipt. Check the source and review ID. Do not submit again.';
  let recent=null;

  function open({storeOnly=false}={}){
    if(Inbox.dirty()||CycleEditor.active()) throw Error('Finish the current edit before opening the library.');
    document.activeElement?.blur();
    modal(storeOnly?'Store preview':'Package sources','<div id="cycleCatalog"><div id="catPage"></div><div id="catNotice" role="status"></div></div>');
    const page=$('catPage'),notice=$('catNotice');
    const live=()=>page.isConnected&&$('modal').open;
    let starters=null, source, sources=[], warnings=[], rows=null, query='', suggested=false, selected=null;
    const remote=()=>source.source!=='public';
    const scope=()=>remote()?{source:source.source,online:true}:{source:'public'};
    function display(html){
      page.innerHTML=html;
      notice.textContent='';
      $('modal').scrollTop=0;
      $('heading').tabIndex=-1;
      $('heading').focus();
    }
    function recovery(op,args,message){
      // A reply may be lost after a write. Never repeat a server's retry advice.
      if(op==='store-inspect'){
        if(message==='Studio could not verify a saved private release. Check the local copy.')return message;
        if(message==='Unsupported package format. Keep the file and check the reader version.')return message;
        return 'Studio could not verify this release. Use the original package file with all its dependencies. Use Import graph JSON for a standard Studio graph.';
      }
      if(op==='store-save-file')return 'Studio could not confirm the save. Check the saved copy without repeating the save.';
      if(op==='store-skill') return 'Studio could not confirm this skill. Check the exact version in the store before trying again.';
      if(op==='store-list') return 'Studio could not verify the offline catalog. Reopen Library and check this Studio installation.';
      if(op==='store-keep') return 'Studio could not confirm that save. Check Library and reopen the store to verify the version before trying again.';
      if(message===invalidReceipt) return invalidReceipt;
      if(message==='Unknown graph source') return 'Studio could not verify this source. Reopen the library and check the account and repository.';
      if(op==='publish-submit') return 'Studio could not confirm the submission. Do not submit again. Check the local receipt.';
      if(op==='publish-status') return 'Studio could not read the receipt. Check the review ID and source. Do not submit again.';
      if((op==='catalog-connect'||op==='catalog-disconnect')&&args.confirm)
        return 'Studio could not confirm the change. Reopen the library to check the list of sources.';
      if(op==='catalog-sources') return 'Studio could not list local sources. Check the local registration files, then choose Reload sources.';
      switch(message){
        case 'This catalog is disconnected.':
          return 'This source is disconnected. Reopen the library and choose a connected source.';
        case 'Graph size or SHA-256 mismatch':
        case 'Graph and catalog version differ':
        case 'Commit unavailable or mismatched':
          return 'Studio could not match the package to the library entry. Do not install this version. Ask the author to check it.';
        case 'Check the saved version in Library. The result differs from the review.':
          return 'The installation receipt differs from the review. Check the version in Library before using it.';
        case 'The saved provenance is incomplete.':
        case 'Cannot verify package provenance.':
        case 'The original package changed. Check its local copy.':
          return 'Studio could not verify the local copy or its source record. Check Library for a saved version. Verify its source before use.';
        case 'Registry changed during read. Review again':
        case 'The subscription changed. Review again.':
        case 'The source changed. Refresh the library.':
        case 'Check the selected library source.':
          return 'The source changed. Reopen the library and select the version again.';
        case 'Possible credential in catalog material':
          return 'Studio detected a possible credential. Stop here. Ask the author to check the package and its details.';
        case 'Package missing or revoked.':
        case 'Package revoked':
          return 'This version is missing or revoked. Refresh the library and choose an available version.';
        case 'A pinned version changed. Request a new version.':
        case 'This version changed. Request a new version.':
          return 'The contents of this version changed. Ask the author for a new version.';
        case 'The package, source or license changed. Review this version again.':
          return 'The package, source or license changed. Return to the library and inspect the version again.';
        case 'That namespace is already in use. Choose a new one.':
          return 'This local source name is already in use. Choose another name.';
        case 'Personal identity mismatch':
        case 'Expected the registered private repository':
          return 'Studio could not verify the destination. Check the GitHub account and private repository for this source.';
        case 'Choose a new package version.':
          return 'Choose a new version for this package before you propose it.';
        case 'Submission already attempted for this version. Check its receipt.':
        case 'Already attempted. Check the local receipt.':
          return 'Studio recorded an earlier submission attempt. Do not submit again. Check the local receipt.';
      }
      switch(op){
        case 'catalog-install': return 'Studio could not confirm the installation. Check Library for the saved version before you install again.';
        case 'catalog-connect': return 'Studio could not verify this source. Check the source name, repository and GitHub IDs.';
        case 'catalog-disconnect': return 'Studio could not verify this connection. Reopen the library and check the selected source.';
        case 'publish-preview': return 'Studio could not prepare the proposal. Check the private source, package name, version and license.';
        case 'catalog-review': return 'Studio could not verify this version. Reopen the library and check the source and version.';
        default: return args.online?'Studio could not read the private library. Check the source and your GitHub access.':
          'Studio could not read the starters. Reopen the library and check the Studio installation.';
      }
    }
    // Closing the modal cancels presentation only. Never replay a write.
    async function request(op,args,done){
      if(!live()||page.inert) return;
      const focus=document.activeElement;
      notice.textContent=op==='catalog-search'||op==='catalog-suggest'?
        (args.online?'Reading the private index from GitHub…':'Reading starters on this Mac…'):'Working…';
      page.inert=true;
      try{
        const result=await api(op,args);
        if(!live()) return;
        page.inert=false;
        notice.textContent='';
        await done(result);
      }catch(error){
        if(live()){
          page.inert=false;
          notice.textContent=recovery(op,args,error?.message);
          if(focus?.isConnected) focus.focus();
        }
      }
    }
    function start(preferred='public'){
      return request('catalog-sources',{},data=>{
        sources=data.sources;
        warnings=data.warnings||[];
        return choose(sources.find(s=>s.source===preferred)||sources[0]);
      });
    }
    function choose(next){
      source=next;
      starters=rows=selected=null;
      query='';
      suggested=false;
      browse();
      if(!remote()) return search(false);
    }
    function search(suggest){
      const text=query.trim().replace(/(^|\s)v(?=\d+(?:\.\d+){0,2}(?:\s|$))/gi,'$1');
      if(suggest&&!text) throw Error('Enter a topic to find related Cycles.');
      const args={...scope(),query:suggest?text:''};
      if(!suggest) args.includeUpdates=true;
      return request(suggest?'catalog-suggest':'catalog-search',args,result=>{
        if(result.source!==source.source||!Array.isArray(result.items)||
           result.items.some(item=>item?.source!==source.source)) throw Error('Check the selected library source.');
        rows=result.items;
        if(!remote()&&!suggest) starters=rows;
        suggested=suggest;
        selected=null;
        browse();
      });
    }
    function sourceGuide(){
      const origin=remote()?
        '<bdi>'+esc(source.identity.repo)+'</bdi> · '+esc(source.identity.login)+' · Private on GitHub.com':
        'Public starters come with Studio. Browse and install them offline.';
      return `<div class="catOrigin">${origin}
        <span class="grow"></span>${remote()||recent?action('Receipt','Submission receipts…',''):''}</div>
        <details class="catGuide"><summary>Where do Cycles come from?</summary>
          <p>Find saved copies and Studio examples in <strong>Library</strong>. Installing a version saves it there. Opening or inserting it is a separate choice.</p>
          <p><strong>Private sources</strong> use a connected GitHub repository. Reading or suggesting fetches its index. Studio matches your words on this Mac.</p>
          <p><strong>Agent suggestions</strong> through Studio’s MCP tools are limited to public starters. These tools cannot install packages. Review the version and accept its license here before you install.</p>
          ${remote()?'<dl>'+identity(source.identity)+'</dl>':''}
        </details>`;
    }
    function savedPackage(r,result){
      const matches=(pin,body)=>{
        const definition=r.document.members[pin], direct=new Map();
        if(!body||!definition||typeof body.packages!=='object'||!body.packages||
           !same({...body,packages:{}},definition.graph))return false;
        for(const n of definition.graph.nodes){
          if(n.kind==='cycle')direct.set(n.config.pin,definition.locks[n.id]);
        }
        return Object.keys(body.packages).length===direct.size&&
          [...direct].every(([key,child])=>matches(child,body.packages[key]));
      };
      if(!same(result.receipt,r.receipt)||!same(result.skill,r.skill??null)||result.pin!==r.receipt.pin||!matches(r.digest,result.graph))
        throw Error('Unconfirmed package');
      CycleEditor.remember(result.graph,result.pin);
      installed(result,r.skill??null);
    }
    function privateFile(){
      display('<div class="catBar">'+action('LeaveFile','‹ Store preview','')+'<strong>Private package</strong></div>'+
        '<h2>Inspect a Cog or Cycle</h2>'+
        '<p>Choose a clauck-release-1 JSON file. Studio checks its contents and pinned dependencies on this Mac. Only save a file if you trust its source.</p>'+
        '<p class="muted">No upload, account or run. Your open graph stays as it is.</p>'+
        '<label>Package file <input id="catPrivateFile" type="file" accept=".json,application/json"></label>'+
        '<p id="catReadStatus" role="status"></p>');
      on('LeaveFile',store);
      const input=$('catPrivateFile'),status=$('catReadStatus');
      let serial=0;
      input.focus();
      input.onchange=async()=>{
        const f=input.files[0],at=++serial;
        const active=()=>live()&&input.isConnected&&at===serial&&input.files[0]===f;
        if(!f||!active())return;
        if(!f.size||f.size>2000000){
          status.textContent='Choose a complete package within the 2 MB Studio graph format limit.';
          input.value='';return;
        }
        status.textContent='Checking the package on this Mac…';
        try{
          const bytes=new Uint8Array(await f.arrayBuffer());
          if(!active())return;
          const hash=await crypto.subtle.digest('SHA-256',bytes);
          if(!active())return;
          const sha256=Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('');
          let raw='';
          for(let i=0;i<bytes.length;i+=16384)raw+=String.fromCharCode(...bytes.subarray(i,i+16384));
          const data={sha256,content:btoa(raw)};
          status.textContent='';input.value='';
          await request('store-inspect',data,r=>{
            if(!input.isConnected||at!==serial)return;
            if(r.bytes!==bytes.length)throw Error('Check the file.');
            checkedFile(r,data);
          });
        }catch{
          if(active()){status.textContent='Could not read the file. Keep the original and choose it again.';input.value='';}
        }
      };
    }
    function checkedFile(r,data,recheck=false){
      if(r.sha256!==data.sha256||r.receipt.sha256!==data.sha256||r.receipt.source!=='Private file'||
         r.digest!==r.document.root||r.receipt.digest!==r.digest)throw Error('Check the file.');
      privateReview(r,data,recheck);
    }
    function privateReview(r,file,recheck){
      const {identity:id,document:doc,receipt,prior}=r;
      const name=i=>i.namespace+'/'+i.name+' · v'+i.version;
      const members=Object.entries(doc.members),root=doc.members[doc.root];
      const effects=[...new Set(r.instances.flatMap(s=>s.needs.effects))];
      const io=ports=>ports.map(p=>p.id+' ('+p.type+(p.required?', required':'')+')').join(', ');
      const other=prior.length?'<section class="catPinUsage"><h3>Other versions on this Mac</h3>'+
        '<p>Saving this version keeps earlier copies and every existing pin.</p>'+
        prior.map(p=>details('v'+p.version+' · '+(p.changes.length?p.changes.join(' · '):'Only the release version changed'),
          '<p>Saved license · '+esc(p.license)+'</p><code>'+esc(p.digest)+'</code>')).join('')+'</section>':'';
      const usage=r.instances.map(({path,digest})=>{
        const m=doc.members[digest],effect=m.needs.effects;
        return pair(path,name(m.identity)+' · '+(effect.length?effect.join(', '):m.graph.nodes.find(n=>n.kind==='script').config.op));
      }).join('');
      const terms=members.map(([key,m])=>'<section><strong>'+esc(name(m.identity))+' · '+esc(m.license.id)+'</strong>'+
        '<p class="catFrom">'+esc(m.identity.source)+'</p><code>'+esc(key)+'</code>'+
        '<pre tabindex="0">'+esc(m.license.notice)+'</pre></section>').join('');
      const canSave=!r.saved&&!r.reasons.length;
      const outcome=(r.saved?'<p><strong>This exact package is already in Library.</strong> This check saved no new copies.</p>':
        recheck?'<p><strong>No complete copy found.</strong> Review this file again before saving.</p>':'')+
        (r.reasons.length?'<h3>Review only</h3>'+r.reasons.map(reason=>'<p class="bad">'+esc(reason)+'</p>').join(''):'');
      display('<div class="catBar">'+action('LeaveFile','‹ Store preview','')+'<span class="grow"></span>'+action('OtherFile','Choose another file…')+'</div>'+
        '<section id="catFileReview"><div class="catOrigin">Private file · '+(id.kind==='cog'?'Cog':'Cycle')+' · Studio format '+esc(String(root.runtime.graph))+'</div>'+
        '<h2 id="catFileTitle" tabindex="-1"'+(outcome?' aria-describedby="catFileOutcome"':'')+'>'+esc(r.title)+' · v'+esc(id.version)+'</h2>'+
        (outcome?'<section class="catPinUsage" id="catFileOutcome" role="status">'+outcome+'</section>':'')+
        '<p class="catFrom">Declared source · '+esc(id.source)+' · '+esc(id.namespace+'/'+id.name)+'</p>'+
        '<p>Studio checked the bytes and dependency pins. The publisher is unverified.</p>'+
        '<section class="catPinUsage"><h3>What it does</h3><p>'+esc(effects.length?'Declared effects · '+effects.join(', '):'Local transforms only. No model, tools or connections.')+'</p>'+
        '<dl>'+pair('Inputs',io(root.ports.inputs))+pair('Result',io(root.ports.outputs))+
        (usage?'<dt>Cog uses · '+r.instances.length+'</dt><dd><dl>'+usage+'</dl></dd>':'')+'</dl></section>'+
        other+details('Licenses and release pins · '+members.length,terms)+
        details('Inspect complete package','<p>'+instruction+'</p>'+showData(doc))+
        details('File and graph details','<dl>'+pair('SHA-256',r.sha256)+pair('Graph pin',receipt.pin)+pair('File size',r.bytes.toLocaleString()+' bytes')+'</dl>')+
        (canSave?'<p>Save a private copy of the package and its graph on this Mac. Nothing starts or receives access.</p>'+
          '<label class="catPrivateAccept"><input id="catPrivateTerms" type="checkbox">I trust this file and accept the licenses for this version and its dependencies.</label>'+
          '<div class="catBar">'+action('SaveFile','Save to Library','primary')+'<button id="catRecheckFile" type="button" hidden>Check saved copy</button>'+action('CancelFile','Cancel','')+'</div>':'')+'</section>');
      on('LeaveFile',store);on('OtherFile',privateFile);
      $('catFileTitle').focus();
      if(!canSave)return;
      const accept=$('catPrivateTerms'),save=$('catSaveFile');
      save.disabled=true;
      accept.onchange=()=>{save.disabled=!accept.checked;};
      on('CancelFile',store);
      on('RecheckFile',()=>{
        if(!live()||!save.isConnected||page.inert||$('catRecheckFile').hidden)return;
        return request('store-inspect',file,next=>checkedFile(next,file,true));
      });
      on('SaveFile',async()=>{
        if(!live()||!save.isConnected||page.inert||save.disabled||!accept.checked)return;
        save.disabled=true;accept.disabled=true;
        await request('store-save-file',{...file,preview:r.preview,confirmed:true,acceptLicense:true},
          result=>savedPackage(r,result));
        if(live()&&save.isConnected){
          save.hidden=true;
          $('catRecheckFile').hidden=false;
          $('catRecheckFile').focus();
        }
      });
    }
    function store(){
      return request('store-list',{},payload=>{
        display('<div class="catBar">'+action('Back','‹ Back','')+
          '<strong>Store preview</strong><span class="grow"></span><span class="muted">Offline examples</span>'+action('Match','Match a download…')+action('Private','Inspect a private file…')+'</div>'+
          '<section id="catMatchPanel" hidden><h2>Match a package file</h2>'+
          '<p>Choose a JSON download from the store preview. Studio checks the entire file against the examples on this Mac. This keeps your graph unchanged.</p>'+
          '<label>Package file <input id="catPackageFile" type="file" accept=".json,application/json"></label>'+
          '<p id="catFileStatus" role="status"></p>'+action('CancelMatch','Return to the store')+'</section>'+
          '<p id="catFileMatch" role="status" hidden></p>'+
          '<p>Explore a Cog on its own or inside a Cycle. These examples ship with Studio. Saving keeps a local copy without starting a run.</p>'+
          '<section id="previewShelf" aria-label="Cogs and Cycles"></section>');
        on('Back',()=>{if(storeOnly)return GraphLibrary.show();browse();$('catStore')?.focus();});
        const host=$('previewShelf');
        const picker=$('catPackageFile'),panel=$('catMatchPanel'),feedback=$('catFileStatus');
        let match=null,serial=0;
        const chooseFile=()=>{
          ++serial;match=null;
          panel.hidden=false;host.hidden=true;$('catMatch').hidden=true;
          feedback.textContent='';$('catFileMatch').hidden=true;picker.value='';picker.focus();
        };
        on('Match',chooseFile);
        on('Private',privateFile);
        on('CancelMatch',()=>{
          ++serial;match=null;
          picker.value='';panel.hidden=true;host.hidden=false;$('catMatch').hidden=false;
          $('catMatch').focus();
        });
        picker.onchange=async()=>{
          const file=picker.files[0],at=++serial;
          const active=()=>at===serial&&live()&&host.isConnected&&!panel.hidden&&picker.files[0]===file;
          if(!file||!active())return;
          feedback.textContent='Checking this file on your Mac…';
          const options=payload.items.filter(r=>r.bytes===file.size);
          try{
            // Match the whole file against the shipped inventory. Never parse,
            // post, extract paths from or run an unrecognized download.
            const bytes=options.length?await file.arrayBuffer():null;
            const hash=bytes?await crypto.subtle.digest('SHA-256',bytes):null;
            if(!active())return;
            const key=hash&&Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('');
            const row=options.find(r=>r.sha256===key);
            if(!row){
              feedback.textContent='This version is unavailable or the file changed. Keep the original and check its source. Use Import graph JSON for standard Studio graphs.';
              return;
            }
            picker.value='';match=row.digest;
            panel.hidden=true;host.hidden=false;$('catMatch').hidden=false;
            view.select(match);
            host.querySelector('.pkgHeading').focus();
          }catch{
            if(active())feedback.textContent='Studio could not check the file. Keep your copy and choose an available package.';
          }
        };
        const view=window.ClauckShelf.mount(host,payload,{selected:r=>{
          if(!match)return;
          const note=$('catFileMatch');
          if(match!==r.digest){match=null;note.hidden=true;return;}
          note.textContent='File matches '+r.title+' v'+r.identity.version+' in this preview. Review the contents before saving.';
          note.hidden=false;
        },keep:r=>{
          if(!live()||!host.isConnected||page.inert||!payload.items.includes(r))return;
          // The backend revalidates the exact release. Match its reply to the
          // preview as well, before remembering or offering the saved graph.
          return request('store-keep',{digest:r.digest,preview:r.preview,confirmed:true,acceptLicense:true},result=>savedPackage(r,result));
        }});
        view.search.focus();
      });
    }
    function browse(){
      display(`<div class="catBar">${action('Local','‹ Library','')}<select id="catScope" aria-label="Library source">${sources.map((s,i)=>
        '<option value="'+i+'" '+(s===source?'selected':'')+'>'+esc(s.source==='public'?'Public starters · Offline':'Private · '+s.title)+'</option>').join('')}</select>
        <span class="grow"></span>${remote()?'':action('Store','Store preview…')}${action('Connect','Connect private source…','')}${remote()?action('Disconnect','Disconnect…','')+action('Publish','Publish…'):''}</div>
        ${warnings.map(w=>'<p class="bad">'+esc(w)+'</p>').join('')}
        ${sourceGuide()}
        <div class="catBar"><input id="catQuery" type="search" placeholder="Filter Cycles…" aria-label="Filter Cycles" maxlength="256">
          ${action('Suggest',remote()?'Suggest via GitHub':'Suggest by keyword')}
          ${action('Refresh',remote()?'Read from GitHub':rows===null?'Reload starters':'Show all')}</div>
        <div class="catOrigin" id="catCount" role="status"></div>
        <div class="catShelf"><div id="catList" aria-label="Versions"></div><section id="catDetail" aria-label="Selected version"></section></div>`);
      if(!remote()) on('Store',store);
      on('Local',async()=>{
        if(!live()||page.inert||locked||snapshot||parents.length) return;
        page.inert=true;
        try{await GraphLibrary.show();}
        finally{if(live()) page.inert=false;}
      });
      $('catScope').onchange=e=>choose(sources[Number(e.target.value)]);
      const input=$('catQuery');
      input.value=query;
      input.oninput=()=>{
        query=input.value;
        notice.textContent='';
        if(suggested){
          suggested=false;
          // A private shortlist cannot answer another query. Wait for an explicit read.
          rows=starters;
          selected=null;
        }
        filter();
      };
      input.onkeydown=e=>{
        if(e.key==='ArrowDown'&&!e.altKey&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey){
          e.preventDefault();
          $('catList').querySelector('button[aria-pressed="true"]')?.focus();
        }
      };
      input.focus();
      on('Connect',connect);
      if(remote()){
        on('Disconnect',()=>connection(false,{source:source.source}));
        on('Publish',()=>publish());
      }
      if(remote()||recent) on('Receipt',lookup);
      on('Refresh',()=>{
        if(!remote()&&starters){
          query=input.value='';
          suggested=false;
          rows=starters;
          filter();
          input.focus();
          return;
        }
        return search(false);
      });
      on('Suggest',()=>search(true));
      filter();
    }
    function updateStatus(item,detail=false){
      if(suggested) return '';
      if(item.updateWarning) return detail?'Update status unavailable. Check your saved copy in Library.':'Update status unavailable';
      const {installedPin,newerVersion}=item;
      if(typeof installedPin!=='string'||!/^[a-f0-9]{64}$/.test(installedPin)) return '';
      if(!newerVersion) return 'Installed';
      if(typeof newerVersion!=='string'||!/^\d{1,9}\.\d{1,9}\.\d{1,9}$/.test(newerVersion))
        return 'Update status unavailable';
      const label='Newer version available · v'+newerVersion;
      return detail?'This version is installed. '+label+'. Compatibility has not been checked. Select the newer version to inspect it.':label;
    }
    function filter(){
      const list=$('catList'),panel=$('catDetail'),count=$('catCount');
      // Normalize composed accents and common case folds for local filtering.
      const fold=text=>text.normalize('NFC').toLowerCase().replaceAll('ß','ss').replaceAll('ς','σ');
      const terms=fold(query).trim().split(/\s+/);
      $('catSuggest').disabled=!query.trim()||(!remote()&&!starters);
      $('catRefresh').hidden=!remote()&&!!starters&&!suggested&&!query.trim();
      // The service already matched suggestions with Unicode case folding.
      const matches=suggested?rows:(rows||[]).filter(r=>{
        const value=fold([r.name,r.title,'v'+r.version,r.summary,r.sha256].join(' '));
        return terms.every(term=>value.includes(term));
      });
      count.textContent=rows===null?(remote()?'No private index loaded.':'Waiting for starters.'):
        suggested?matches.length+' suggestion'+(matches.length===1?'':'s')+' for “'+query.trim()+'” · Up to 8 keyword matches':
        matches.length+' matching version'+(matches.length===1?'':'s');
      list.replaceChildren();
      if(!matches.length){
        selected=null;
        panel.innerHTML=rows===null&&!remote()?'<p>Use Reload starters to try again.</p>':
          rows===null?'<h3>Read this private source</h3><p>Choose Read from GitHub to fetch the index. Filtering stays on this Mac. Suggestions fetch the index again and match your words locally.</p>':
          suggested?'<h3>No matching suggestions</h3><p>Try fewer words or choose '+(remote()?'Read from GitHub to filter the full index.':'Show all to browse the starters.')+'</p>':
          !rows.length&&remote()?'<h3>This source has no versions</h3><p>Choose Publish… to review a proposal for the first Cycle, or select another source.</p>':
          !remote()&&query.trim()?'<h3>No matching starters</h3><p>Try fewer words or choose Show all to clear the filter.</p>':
          '<h3>No matching Cycles</h3><p>Try a shorter search or select another source.</p>';
        return;
      }
      function pick(item){
        if(selected!==item) notice.textContent='';
        selected=item;
        [...list.children].forEach((el,i)=>{
          const current=matches[i]===item;
          el.setAttribute('aria-pressed',String(current));
          el.tabIndex=current?0:-1;
        });
        const reviewLabel=suggested?(remote()?'Review suggestion via GitHub':'Review suggestion'):
          (remote()?'Inspect via GitHub':'Inspect version');
        const status=updateStatus(item,true);
        panel.innerHTML=`<h2>${esc(item.title)}</h2><p>${esc(item.summary)}</p>
          ${remote()?'<dl>'+pair('Package',item.name)+pair('Version',item.version)+pair('Run behavior',effect(item))+pair('SHA-256',item.sha256)+'</dl>':
            '<p class="catRun">Version '+esc(item.version)+' · '+esc(effect(item))+'</p>'}
          ${status?'<p>'+esc(status)+'</p>':''}
          ${item.revoked?'<p class="bad">The source revoked this version.</p>':action('Review',reviewLabel,'primary')}
          ${suggested&&!item.revoked?'<p class="catSuggestion">Check the steps and license before you decide. Review does not install or run this Cycle.</p>':''}
          ${remote()?'<p>'+instruction+'</p>':suggested||item.revoked?'':'<p>Inspect the steps and license before installing. Inspection does not install or run this Cycle.</p>'}
          ${remote()?'':details('Package details','<dl>'+pair('Package',item.name)+pair('SHA-256',item.sha256)+'</dl>')}`;
        panel.scrollTop=0;
        if(!item.revoked) on('Review',()=>inspect(item));
      }
      matches.forEach((item,i)=>{
        const row=document.createElement('button');
        const status=updateStatus(item);
        row.innerHTML=icon('graph',19)+'<span>'+esc(item.title)+'<small>v'+esc(item.version)+' · '+esc(item.revoked?'Revoked':effect(item))+'</small>'+(status?'<small>'+esc(status)+'</small>':'')+'</span>';
        row.onfocus=row.onclick=()=>{if(selected!==item) pick(item);};
        row.onkeydown=e=>{
          if(e.altKey||e.metaKey||e.ctrlKey||e.shiftKey||!['ArrowDown','ArrowUp','Home','End'].includes(e.key)) return;
          e.preventDefault();
          if(e.key==='ArrowUp'&&i===0){$('catQuery').focus();return;}
          const index=e.key==='Home'?0:e.key==='End'?matches.length-1:i+(e.key==='ArrowDown'?1:-1);
          const target=list.children[index];
          if(target){target.focus();target.click();}
        };
        list.append(row);
      });
      pick(matches.includes(selected)?selected:matches[0]);
    }
    function back(body){
      display('<div class="catBar">'+action('Back',storeOnly?'‹ Store preview':'‹ Package sources','')+
        '<span class="grow"></span>'+esc(storeOnly?'Offline':source.title)+'</div>'+body);
      on('Back',storeOnly?store:browse);
    }
    function inspect(item){
      const args={...scope(),name:item.name,version:item.version};
      return request('catalog-review',args,v=>{
        if((remote()&&!Object.keys(source.identity).every(k=>source.identity[k]===v.identity?.[k]))||
           (item.commit!==undefined&&item.commit!==v.commit)||(item.license!==undefined&&item.license!==v.license)||
           item.sha256!==v.sha256||v.revoked||v.name!==item.name||v.version!==item.version||
           v.source!==args.source||!v.preview||!v.pin||v.destination!=='Local workspace'||
           typeof v.license!=='string'||!v.license.trim()) throw Error('The source changed. Refresh the library.');
        const steps=v.graph.nodes.length,children=v.dependencies.length;
        const ports=key=>{
          const entries=Object.entries(v[key]);
          return '<div><h3>'+(key==='inputs'?'Inputs':'Outputs')+'</h3>'+
            (entries.length?entries.map(([id,type])=>'<div>'+esc(id)+' <small>'+esc(type)+'</small></div>').join(''):
              '<small>No '+key+'</small>')+'</div>';
        };
        const behavior=!Array.isArray(v.effects)?'Run behavior is unknown.':
          v.effects.includes('inference')?'This Cycle can use AI when you run it. Check access and cost before running it.':
          'This Cycle uses local steps.';
        back(`<h2>Review <bdi>${esc(v.title)}</bdi> · v${esc(v.version)}</h2>
          <section class="catTarget">
            <h3>Library on this Mac</h3>
            <p>${remote()?'Studio will recheck GitHub before saving. ':''}Installation saves a copy in your local workspace. It grants no access and starts no run.</p>
          </section>
          <dl>${identity(v.identity)+pair('Package',v.name)+pair('Destination',v.destination)}</dl>
          ${v.effects?.includes('haltParent')?'<p class="haltNotice">Nested Halts can stop the entire parent run if you grant permission.</p>':''}
          <h3>What happens when you run it</h3>
          <p>${behavior}</p>
          <p>${steps} step${steps===1?'':'s'} · ${children} embedded Cycle${children===1?'':'s'}</p>
          <div class="catPorts">${ports('inputs')+ports('outputs')}</div>
          <p>${instruction}</p>
          ${children?details('Pinned dependencies',showData(v.dependencies)):''}
          ${details('Inspect complete graph',showData(v.graph))}
          ${details('Verify source and version','<dl>'+pair('Graph pin',v.pin)+pair('File SHA-256',v.sha256)+
            (v.head?pair('Index commit',v.head)+pair('File commit',v.commit):'')+'</dl>')}
          <h3>License notice</h3><pre tabindex="0">${esc(v.license)}</pre>
          <label><input type="checkbox" id="catAccept">I accept this license for this version.</label>
          ${action('Install',remote()?'Recheck GitHub & install':'Install on this Mac','primary')}`);
        const install=$('catInstall'),accept=$('catAccept');
        install.disabled=true;
        accept.onchange=()=>install.disabled=!accept.checked;
        on('Install',()=>{
          if(!accept.checked||!install.isConnected||!live()||page.inert) return;
          accept.checked=false;
          install.disabled=true;
          return request('catalog-install',{...args,confirm:true,acceptLicense:v.license,preview:v.preview},result=>{
            const {graph,...expected}=v, receipt=result?.receipt;
            // A reinstall can return the first receipt from an earlier private index.
            if(remote()&&typeof receipt?.head==='string'&&typeof receipt.preview==='string'&&
               receipt.head!==v.head&&receipt.preview!==v.preview&&
               /^[0-9a-f]{40}$/.test(receipt.head)&&/^[0-9a-f]{64}$/.test(receipt.preview)){
              expected.head=receipt.head;
              expected.preview=receipt.preview;
            }
            if(!receipt||result.pin!==v.pin||!same(result.graph,graph)||
               Object.keys(receipt).length!==Object.keys(expected).length||
               !Object.keys(expected).every(k=>same(receipt[k],expected[k])))
              throw Error('Check the saved version in Library. The result differs from the review.');
            CycleEditor.remember(result.graph,result.pin);
            installed(result);
          });
        });
      });
    }
    function skillPanel(s){
      if(!s)return '';
      const name=esc(s.id)+' v'+esc(s.version);
      return '<section id="catSkillPanel" class="catSetup" aria-label="Example skill">'+
        (s.ready?'<p role="status" tabindex="-1">Verified locally · '+name+'</p>':
          '<h3>Set up the writing skill</h3><p>Review '+name+' before keeping it. This version stays on this Mac for any step pinned to these exact instructions. Other versions stay available.</p>')+
        '<pre tabindex="0">'+esc(s.text)+'</pre><p class="catFrom">MIT · '+esc(s.origin)+' · '+esc(s.digest)+'</p>'+
        (s.ready?'':action('Skill','Keep skill v'+s.version+' on this Mac'))+
        '<p>A model still needs separate setup and approval. Saving a skill grants no access.</p></section>';
    }
    function installed(result,skill=null){
      const child=result.graph,pin=result.pin,installedEpoch=epoch,installedRevision=revision;
      const canEdit=()=>epoch===installedEpoch&&revision===installedRevision&&!locked&&!snapshot&&!saving&&!preparingBuilder&&!proposal&&!builderUpdate&&!repair&&!CycleEditor.active()&&!$('send').disabled;
      const canOpen=()=>canEdit()&&!parents.length&&!dirty()&&!$('intent').value&&!edition&&!messages.length;
      const conflict=()=>Object.hasOwn(graph.packages,pin)&&!same(graph.packages[pin],child);
      const canInsert=()=>canEdit()&&child.name!==graph.name&&!conflict();
      // A matching name alone does not identify a package or an update.
      const uses=graph.nodes.filter(n=>pinned(n)&&(n.config.pin===pin||graph.packages[n.config.pin]?.name===child.name));
      const exact=uses.filter(n=>n.config.pin===pin).length,other=uses.length-exact;
      const count=n=>n===1?'1 step uses':n+' steps use';
      const summary=conflict()?'The draft holds different content at this pin. Check the draft before inserting this Cycle.':
        (exact?count(exact):'No step uses')+' this exact pin.'+(other?' '+count(other)+' the same name with a different pin.':'');
      const guidance=child.name===graph.name?'Make a separate copy before inserting a Cycle into itself.':
        canInsert()?'Insertion adds a new step. Existing steps keep their pins.':'';
      back(`<h2>Installed ${esc(child.name)} · v${esc(child.version)}</h2>
        <p>Saved in Library on this Mac. Installation leaves existing pins unchanged.</p>
        ${skillPanel(skill)}
        <p class="catFrom">Source · ${result.receipt.identity?esc(result.receipt.identity.repo):result.receipt.source==='Offline store preview'?'Offline store preview':result.receipt.source==='Private file'?'Private file · Publisher unverified':'Public starters'} · ${version(result.receipt)}</p>
        <section class="catPinUsage">
          <h3>Current graph · ${esc(graph.name)}</h3>
          <p class="${conflict()?'bad':''}">${summary}</p>
          ${uses.length?details('Compare direct steps and pins','<dl>'+uses.map(n=>{
            const key=n.config.pin,version=graph.packages[key]?.version;
            return pair(n.label&&n.label!==n.id?n.label+' · '+n.id:n.id,(version?'v'+version+' · ':'')+key);
          }).join('')+'</dl>'):''}
          ${guidance?'<p>'+guidance+'</p>':''}
        </section>
        ${canOpen()?'':'<p>To open this version later, finish your edits and choose it in Library.</p>'}
        <div class="catBar">${action('Open','Open graph')+action('Insert',exact?'Insert another pinned Cycle':'Insert pinned Cycle','primary')}</div>
        ${details('Installed pin and receipt','<dl>'+pair('Graph pin',pin)+'</dl>'+showData(result.receipt))}`);
      if(skill&&!skill.ready) on('Skill',()=>{
        if(!live()||page.inert)return;
        return request('store-skill',{digest:result.receipt.digest,preview:result.preview,confirmed:true,acceptLicense:true},saved=>{
          if(saved.digest!==result.receipt.digest||!same(saved.skill,{...skill,ready:true}))throw Error('Unconfirmed skill');
          $('catSkillPanel').outerHTML=skillPanel(saved.skill);
          $('catSkillPanel').querySelector('[role=status]').focus();
        });
      });
      const openButton=$('catOpen'),insertButton=$('catInsert');
      openButton.disabled=!canOpen();
      insertButton.disabled=!canInsert();
      on('Open',()=>{
        const g=library[savedPins.indexOf(pin)];
        if(!openButton.isConnected||!$('modal').open||!canOpen()||!same(g,child)) throw Error('Finish your draft and reopen the saved Cycle from Library.');
        closeModal();loadGraph(g);
      });
      on('Insert',()=>{
        if(!insertButton.isConnected||!$('modal').open||!canInsert()) throw Error('Check the current graph and its pins before inserting this Cycle.');
        newNode('cycle',pin,child);
      });
    }
    function connect(){
      back(`<h2>Connect a private GitHub library</h2>
        <p>Use your active personal GitHub CLI account on this Mac. Verify both IDs with a trusted source. Never enter a password or token.</p>
        <details class="catSetup">
          <summary id="catSetupHelp">How do I prepare a new library?</summary>
          <p>Studio looks for <code>registry.json</code> at the top level of the private repository on its default branch.</p>
          <p>For a new library, ask the repository owner to add this file through the usual review process. Never replace an existing index with this example.</p>
          <pre tabindex="0" aria-label="Empty registry.json"><code>{"format":"registry-v1","packages":[]}</code></pre>
          <p>Once the file is on the default branch, choose Check on GitHub. Studio checks the repository without changing it.</p>
        </details>
        ${field('catNamespace','Local source name (for example, garden-tools)','')}
        <div class="catPorts">${field('catRepo','Repository (owner/name)','')+field('catRepoId','Numeric repository ID','')}
        ${field('catLogin','GitHub login (without @)','')+field('catUserId','Numeric user ID','')}</div>
        <p>Check the repository and index on GitHub.com before saving a local subscription.</p>
        ${action('Check','Check on GitHub','primary')}`);
      $('catSetupHelp').focus();
      const name=$('catNamespace'),repo=$('catRepo'),repoId=$('catRepoId'),login=$('catLogin'),userId=$('catUserId');
      userId.inputMode=repoId.inputMode='numeric';
      let invalid;
      function clearError(){
        if(!invalid) return;
        invalid.setAttribute('aria-invalid','false');
        invalid.removeAttribute('aria-describedby');
        invalid=null;
        notice.textContent='';
      }
      function correct(input,message){
        invalid=input;
        notice.textContent=message;
        input.setAttribute('aria-invalid','true');
        input.setAttribute('aria-describedby','catNotice');
        input.focus();
      }
      for(const input of [name,repo,repoId,login,userId]) input.oninput=()=>{
        if(input===invalid) clearError();
      };
      // Match registry.NAME, LOGIN and REPO before requesting a GitHub read.
      function checkId(input,label){
        const value=input.value.trim();
        if(!/^[1-9]\d*$/.test(value)) correct(input,'Enter the '+label+' using digits only. Start with 1 through 9.');
        else if(!Number.isSafeInteger(Number(value))) correct(input,'This '+label+' is too large for Studio to verify. Check the number.');
        else return Number(value);
      }
      on('Check',()=>{
        clearError();
        const source=name.value.trim(),repository=repo.value.trim(),account=login.value.trim();
        if(source==='public') return correct(name,'The name public is reserved. Choose a different local source name.');
        if(!/^[a-z0-9][a-z0-9_-]{0,62}$/.test(source))
          return correct(name,'Start the local name with a lowercase letter or digit. Use up to 63 lowercase letters, digits, hyphens or underscores.');
        if(!/^[A-Za-z0-9][A-Za-z0-9-]{0,38}\/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}$/.test(repository))
          return correct(repo,'Enter owner/name without a URL. Use up to 39 characters for the owner and 100 for the repository. The name cannot start with a dot.');
        const repositoryId=checkId(repoId,'repository ID');
        if(!repositoryId) return;
        if(!/^[A-Za-z0-9][A-Za-z0-9-]{0,38}$/.test(account))
          return correct(login,'Start the GitHub login with a letter or digit. Use up to 39 letters, digits or hyphens. Leave out @.');
        const accountId=checkId(userId,'user ID');
        if(!accountId) return;
        return connection(true,{source,login:account,user_id:accountId,repo:repository,repo_id:repositoryId,online:true});
      });
    }
    function connection(add,args){
      const op=add?'catalog-connect':'catalog-disconnect';
      const expected=add?{login:args.login.toLowerCase(),repo:args.repo.toLowerCase(),
        user_id:args.user_id,repo_id:args.repo_id}:source.identity;
      const matches=v=>v?.source===args.source&&isDigest(v.preview)&&
        Object.keys(expected).every(key=>v.identity?.[key]===expected[key]);
      return request(op,args,v=>{
        if(!matches(v)) throw Error('Unknown graph source');
        back(`<h2>${add?'Connect':'Disconnect'} ${esc(v.source)}?</h2>
          <dl>${identity(v.identity)+(add?pair('Index commit',v.head)+pair('Versions',v.count):'')}</dl>
          ${add&&v.count===0?'<p>This library has no Cycles yet. After you connect, choose Publish… to review a proposal for the first Cycle.</p>':''}
          <p>${add?'Studio will recheck GitHub and save this source locally. Nothing will be installed.':
            'Remove this connection locally. Installed copies and pin history stay on this Mac. GitHub access stays unchanged.'}</p>
          ${action('ConfirmSource',add?'Connect source':'Disconnect locally',add?'primary':'raised danger')}`);
        const confirm=$('catConfirmSource');
        on('ConfirmSource',()=>{
          if(!confirm.isConnected||confirm.disabled||!live()||page.inert) return;
          confirm.disabled=true;
          return request(op,{...args,preview:v.preview,confirm:true},saved=>{
            if(!matches(saved)||saved.preview!==v.preview||saved.connected!==add)
              throw Error('Check your local subscriptions.');
            return start(add?v.source:'public');
          });
        });
      });
    }
    function publish(name='',license=''){
      const candidate=copy(graph),scopeEpoch=epoch,rev=revision;
      const valid=()=>!snapshot&&!locked&&!saving&&!repair&&!proposal&&!preparingBuilder&&!$('send').disabled&&
        scopeEpoch===epoch&&rev===revision&&same(graph,candidate);
      if(!valid()) throw Error('Return to an editable graph and finish the current revision first.');
      back(`<h2>Propose ${esc(candidate.name)} · v${esc(candidate.version)}</h2>
        <dl>${identity(source.identity)}</dl>
        <p>This proposal includes the current graph and all its dependencies.${dirty()?' It includes your unsaved changes.':''} Studio reads GitHub and saves a local receipt during review. It uploads nothing during review.</p>
        ${field('catPackage','Package name (lowercase, no spaces)',name)}
        ${field('catLicense','License notice',license,4)}
        ${action('Preview','Review with GitHub','primary')}`);
      $('catPackage').focus();
      $('catLicense').maxLength=4096;
      on('Preview',()=>{
        if(!valid()) throw Error('The draft changed. Start another review.');
        const data={namespace:source.source,login:source.identity.login,graph:candidate,
          name:$('catPackage').value.trim(),license:$('catLicense').value};
        if(!/^[a-z0-9][a-z0-9_-]{0,62}$/.test(data.name)||!data.license.trim()) throw Error('Provide a valid package name and license notice.');
        return request('publish-preview',data,v=>{
          const destination=source.identity;
          if(!valid()||!v.text||!v.rights||!v.scope||!v.rollback||!Number.isSafeInteger(v.expires)||v.expires*1000<=Date.now()||
             v.namespace!==source.source||v.visibility!=='private'||!isDigest(v.review)||!isDigest(v.entry?.sha256)||v.pull?.draft!==true||
             v.pull.base!==v.base||v.pull.head!==v.branch||
             !Object.keys(destination).every(k=>destination[k]===v.source[k])||v.entry.name!==data.name||
             v.entry.version!==candidate.version||v.entry.license!==data.license||v.confirm!=='Submit to '+destination.repo)
            throw Error('The draft or destination changed. Start another review.');
          back(`<h2>Draft pull request · ${version(v.entry)}</h2>
            <p>${esc(v.scope)}</p><dl>${identity(v.source)+pair('Audience',v.audience)+pair('Target',v.base+' · '+v.head)+
              pair('New branch',v.branch)+pair('Files',v.changes.join(' · '))+pair('SHA-256',v.entry.sha256)+
              pair('Run behavior',effect(v))+pair('Review expires',new Date(v.expires*1000).toLocaleString())}</dl>
            <h3>Exact graph to upload</h3><pre id="catText" tabindex="0"></pre>
            <h3>License notice</h3><pre tabindex="0">${esc(v.entry.license)}</pre>
            ${details('Pull request and review ID',showData({pull:v.pull,review:v.review}))}
            <p>${esc(v.rollback)}</p>
            <label><input type="checkbox" id="catRights">${esc(v.rights)}</label>
            <label>Type <code>${esc(v.confirm)}</code> to authorize this submission<input id="catPhrase"${exactText}></label>
            <div class="catBar">${action('Edit','Edit details')}<span class="grow"></span>${action('Submit','Submit draft PR','primary')}</div>`);
          $('catText').textContent=v.text;
          const rights=$('catRights'),phrase=$('catPhrase'),submit=$('catSubmit');
          const approved=()=>rights.checked&&phrase.value===v.confirm;
          rights.onchange=phrase.oninput=()=>submit.disabled=!approved();
          submit.disabled=true;
          on('Edit',()=>publish(data.name,data.license));
          on('Submit',()=>{
            if(!live()||page.inert||!submit.isConnected) return;
            if(!approved()||!valid()||Date.now()>=1000*v.expires) throw Error('Review the current graph and destination again.');
            const attempt={key:{namespace:data.namespace,login:data.login,review:v.review},destination,
              branch:v.branch,sha256:v.entry.sha256};
            recent=attempt;
            // Remove the submit control before dispatch. A missing response is ambiguous.
            back(`<h2>Submission requested</h2><p>Check the local receipt before taking any further action. Do not submit again.</p>
              <dl>${identity(destination)+pair('Branch',v.branch)+pair('Review ID',v.review)}</dl>${action('Status','Check local receipt')}`);
            on('Status',()=>status(attempt));
            return request('publish-submit',{...data,review:v.review,authorized_redistribution:true,confirm:phrase.value},result=>receipt(result,attempt));
          });
        });
      });
    }
    function isDigest(id){return typeof id==='string'&&/^[0-9a-f]{64}$/.test(id);}
    function lookup(){
      back(`<h2>Submission receipts</h2>
        <p>Check a saved review on this Mac. This does not contact GitHub or repeat a submission.</p>
        ${recent?'<h3>Most recent attempt</h3><dl>'+identity(recent.destination)+pair('Source',recent.key.namespace)+pair('Review ID',recent.key.review)+'</dl>'+action('Last','Check last attempt'):''}
        ${remote()?'<dl>'+identity(source.identity)+'</dl>'+field('catReceiptId','Review ID for this source','')+action('Lookup','Check local receipt','primary'):''}`);
      if(recent) on('Last',()=>status(recent));
      if(remote()) on('Lookup',()=>{
        const review=$('catReceiptId').value.trim();
        if(!isDigest(review)) throw Error('Use the full 64-character review ID.');
        return status({key:{namespace:source.source,login:source.identity.login,review},destination:source.identity});
      });
    }
    function status(attempt){
      return request('publish-status',attempt.key,result=>receipt(result,attempt));
    }
    function receipt(v,attempt){
      const {key,destination}=attempt;
      const submitted=v?.state==='submitted',uncertain=v?.state==='uncertain';
      if(!v||(!submitted&&!uncertain&&v.state!=='preview')||
         v.review!==key.review||v.namespace!==key.namespace||v.visibility!=='private'||
         !Object.keys(destination).every(k=>destination[k]===v.source?.[k])||
         !v.entry?.name||!isDigest(v.entry.sha256)||!v.entry.version||!v.entry.license||!v.branch||!v.verified||
         (attempt.branch&&(attempt.branch!==v.branch||attempt.sha256!==v.entry.sha256))||
         (submitted&&(v.verified!=='draft PR'||v.authorized_redistribution!==true||
           !Number.isSafeInteger(v.number)||v.number<1||v.url!=='https://github.com/'+destination.repo+'/pull/'+v.number)))
        throw Error(invalidReceipt);
      const canRevise=v.state==='preview'&&source.source===v.namespace&&remote()&&
        Object.keys(source.identity).every(k=>source.identity[k]===v.source[k]);
      back(`<section class="catReceipt">
        <h2>${submitted?'Draft pull request submitted':uncertain?'Submission uncertain':'Local preview'}</h2>
        <p>${version(v.entry)} · This receipt shows the last recorded result. GitHub may have changed.</p>
        ${uncertain||v.recovery?'<p class="bad">'+esc(v.recovery||'Check the branch and pull requests with the curator. Do not resubmit.')+'</p>':''}
        ${v.storage_warning?'<p class="bad">'+esc(v.storage_warning)+'</p>':''}
        <dl>${identity(v.source)+pair('Branch',v.branch)+pair('Last verified',v.verified)+
          (uncertain&&v.phase?pair('Last attempted step',v.phase):'')+
          (v.url?pair(submitted?'Pull request':'Unverified location',v.url):'')+pair('Review ID',v.review)}</dl>
        ${v.state==='preview'?'<p>This local receipt records a review only. If a submission stopped, check the branch and pull requests before starting a new review.</p>':''}
        <p>${esc(v.rollback)}</p>${details('Local receipt',showData(v))}
        <div class="catBar">${action('Status','Check local receipt')}
          ${canRevise?action('Revise','Review current graph again…'):''}</div></section>`);
      if(canRevise) on('Revise',()=>publish(v.entry.name,v.entry.license));
      on('Status',()=>status(attempt));
    }
    if(storeOnly){
      display('<p>Reading offline packages…</p>'+action('Reload','Try again')+action('Local','Back to Library'));
      on('Reload',store);
      on('Local',()=>GraphLibrary.show());
      return store();
    }
    display('<p>Reading local sources…</p>'+action('Reload','Reload sources'));
    on('Reload',()=>start());
    return start();
  }
  return {open};
})();
