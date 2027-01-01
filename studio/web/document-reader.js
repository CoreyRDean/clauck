'use strict';
// No requests or executable markup. Text is always assigned with textContent.
// Keep the normal decision screen, raw data and confirmation as independent paths.
const DocumentReader=(()=>{
  const node=(tag,cls,text)=>{
    const el=document.createElement(tag);
    if(cls)el.className=cls;
    if(text!==undefined)el.textContent=text;
    return el;
  };
  function button(text,cls,action){
    const el=node('button',cls,text);
    el.type='button';
    el.onclick=action;
    return el;
  }
  const small=s=>node('span','drMeta',s);
  const kind=e=>({rule:'Requirement',test:'Test',section:'Section'})[e.kind];
  const formatted=value=>typeof value==='string'?value:JSON.stringify(value,null,2);
  function original(text,label){
    const pre=node('pre','drOriginal',text);
    pre.tabIndex=0;
    pre.setAttribute('aria-label',label);
    return pre;
  }
  function detail(summary,content){
    const el=node('details');
    el.append(node('summary','',summary),content);
    return el;
  }
  // Deliberately small Markdown subset. Links, images, HTML and unknown
  // syntax stay literal. Do not interpret commands, embedded URLs or diagrams.
  function inline(el,line){
    const tokens=/\*\*([^*\n]+)\*\*|`([^`\n]+)`/g;
    let last=0;
    for(const match of line.matchAll(tokens)){
      el.append(line.slice(last,match.index),node(match[1]?'strong':'code','',match[1]||match[2]));
      last=match.index+match[0].length;
    }
    el.append(line.slice(last));
    return el;
  }
  function prose(text){
    const book=node('div','drProse');
    const lines=text.split(/\r\n|\r|\n/);
    const cells=line=>{
      const row=line.trim();
      return row.startsWith('|')&&row.endsWith('|')&&!row.includes('\\|')?
        row.slice(1,-1).split('|').map(cell=>cell.trim()):null;
    };
    const marker=line=>/^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
    let list,block;
    for(let i=0;i<lines.length;i++){
      const line=lines[i];
      const start=marker(line);
      if(start||/^(?:    |\t)/.test(line)){
        const code=[];
        if(start){
          const end=m=>m&&m[1].startsWith(start[1])&&!m[2].trim();
          while(++i<lines.length&&!end(marker(lines[i])))code.push(lines[i]);
          if(i>=lines.length)code.unshift(line);
          else if(start[2].trim())book.append(small(start[2].trim()));
        }else{
          code.push(line);
          while(/^(?:    |\t)/.test(lines[i+1]||''))code.push(lines[++i]);
        }
        book.append(original(code.join('\n'),'Fixed-width example'));
        list=block=null;
        continue;
      }
      const heading=/^ {0,3}(#{1,6})[ \t]+(.+)$/.exec(line);
      if(heading){
        book.append(inline(node('h3','drHeading'),heading[2]));
        list=block=null;
        continue;
      }
      const titles=cells(line),rule=titles&&cells(lines[i+1]||'');
      if(rule&&titles.length===rule.length&&rule.every(c=>/^:?-{3,}:?$/.test(c))){
        const wrap=node('div','drTable');
        wrap.tabIndex=0;
        wrap.setAttribute('role','region');
        wrap.setAttribute('aria-label','Table · '+titles.join(', ').slice(0,100));
        const table=node('table'),head=table.createTHead().insertRow();
        for(const s of titles){
          const th=inline(node('th'),s);
          th.scope='col';
          head.append(th);
        }
        i++;
        const body=table.createTBody();
        for(;;){
          const row=cells(lines[i+1]||'');
          if(!row||row.length!==titles.length)break;
          const tr=body.insertRow();
          row.forEach(c=>inline(tr.insertCell(),c));
          i++;
        }
        wrap.append(table);
        book.append(wrap);
        list=block=null;
        continue;
      }
      const item=/^ {0,3}([-*+]|\d{1,9}[.)])\s+(.+)$/.exec(line);
      if(item){
        const ordered=item[1].length>1,tag=ordered?'ol':'ul';
        if(list?.localName!==tag){list=node(tag);book.append(list);}
        const li=inline(node('li'),item[2]);
        if(ordered)li.value=parseInt(item[1],10);
        list.append(li);
        block=null;
      }else{
        list=null;
        if(!line.trim()){block=null;continue;}
        const quote=/^ {0,3}> ?/.exec(line),tag=quote?'blockquote':'p';
        if(block?.localName!==tag){block=node(tag);book.append(block);}
        else block.append('\n');
        inline(block,line.slice(quote?.[0].length||0));
      }
    }
    if(!book.childElementCount)book.append(small(text.length?'Whitespace only':'Empty text'));
    return book;
  }
  function recordView(value){
    if(typeof value==='string')return prose(value);
    if(!value||typeof value!=='object'||Array.isArray(value))return original(formatted(value),'Record');
    const fields=node('dl','drFields');
    for(const [key,v] of Object.entries(value)){
      const dt=node('dt','',key.replace(/([a-z])([A-Z])/g,'$1 $2').replace(/_/g,' ')||'Unnamed field');
      const dd=node('dd');
      dd.append(typeof v==='string'?prose(v):original(formatted(v),'Field value'));
      fields.append(dt,dd);
    }
    return fields.childElementCount?fields:original('{}','Empty object');
  }
  // Keep only a position in this window. Never cache a candidate, draft,
  // token, search term or link to another occurrence in the saved document.
  const places=new Map();
  function offer(host,info){
    try{
      if(!DocumentIndex.suitable(info.value))return;
      const resume=()=>info.key&&places.has(info.key)?'Resume reading':'Read document';
      const status=node('span','drMeta');
      status.setAttribute('role','status');
      const trigger=button(resume(),'drOpen',()=>{
        status.textContent='';
        try{
          open(info,trigger,()=>{
            trigger.textContent=resume();
            if(trigger.isConnected)trigger.focus({preventScroll:true});
          });
        }catch(_){
          status.textContent='Reader unavailable. The original is still here.';
          trigger.focus();
        }
      });
      host.prepend(trigger,status);
    }catch(_){/* The original screen remains usable. */}
  }
  function open(info,trigger,back){
    const {value,previous,key,checks=[]}=info;
    const {entries,removed}=DocumentIndex.create(value,previous?.value);
    const saved=key&&places.get(key);
    // Earlier-only rows are inspectable through Changes. They never become
    // part of the current candidate or an actionable revision location.
    const history=removed.map((e,i)=>({...e,index:entries.length+i,change:'absent',historical:true}));
    const all=entries.concat(history);
    const changes=all.filter(e=>e.change&&(e.change!=='same'||e.moved));
    const tests=entries.filter(e=>e.kind==='test');
    const rules=entries.filter(e=>e.kind==='rule');
    const failed=checks.filter(c=>!c.pass);
    const gaps=entries.filter(e=>e.kind!=='section'&&
      (!e.links.length||e.unresolved.length||e.ambiguous||e.invalidId));
    const dialog=node('dialog','docReader');
    dialog.setAttribute('aria-label','Document reader');
    const root=node('div','drFrame');
    const head=node('header','drTop'),caption=node('div','drCaption');
    let entry=all[saved?.index]||entries[0],mode=saved?.mode||'read';
    let observer,closed=false;
    const remember=()=>{
      if(!key)return;
      places.delete(key);
      places.set(key,{index:entry.index,mode,scroll:page.scrollTop});
      if(places.size>100)places.delete(places.keys().next().value);
    };
    function close(){
      if(closed)return;
      closed=true;
      observer?.disconnect();
      remember();
      dialog.close();
      dialog.remove();
      back();
    }
    const done=button(info.exit||'Close reader','drBack',close);
    caption.append(node('h2','',info.title),small(info.stamp));
    head.append(caption,done);
    const nav=node('div','drOutline');
    nav.setAttribute('role','navigation');
    nav.setAttribute('aria-label','Document contents');
    const search=node('input','drSearch');
    search.setAttribute('aria-keyshortcuts','Meta+F Control+F');
    search.type='search';search.placeholder='Find a rule, test or phrase';
    search.setAttribute('aria-label','Find in this document');
    const category=node('select');
    category.setAttribute('aria-label','Filter sections');
    const sets=[['Contents',entries]];
    if(previous)sets.push(['Changes',changes]);
    if(rules.length)sets.push(['Requirements',rules]);
    if(tests.length)sets.push(['Tests',tests]);
    if(gaps.length)sets.push(['Missing or unclear links',gaps]);
    sets.forEach(([name,values],i)=>{
      const option=node('option','',name+' · '+values.length);
      option.value=String(i);category.append(option);
    });
    const count=small('');
    count.setAttribute('role','status');
    const outline=node('div','drItems');
    const tools=node('div','drTools'),tabs=node('div','drModes');
    const find=button('Contents','drFind',()=>{
      nav.hidden=!nav.hidden;
      find.setAttribute('aria-expanded',String(!nav.hidden));
      if(!nav.hidden)search.focus();
      else heading.focus();
    });
    const narrow=window.matchMedia('(max-width: 760px)');
    const layout=()=>{
      const collapse=nav.contains(document.activeElement)&&narrow.matches;
      const expand=document.activeElement===find&&!narrow.matches;
      nav.hidden=narrow.matches;
      find.hidden=!narrow.matches;
      if(collapse)find.focus();
      if(expand)search.focus();
      find.setAttribute('aria-expanded',String(!nav.hidden));
    };
    const page=node('div','drPage');
    page.tabIndex=0;page.setAttribute('role','region');page.setAttribute('aria-label','Current passage');
    const article=node('article','drArticle');
    const heading=node('h3','drTitle');
    heading.tabIndex=-1;
    const aside=node('aside','drMargin');
    aside.setAttribute('aria-label','Links and evidence');
    const error=node('p','drCaution');
    error.hidden=true;
    error.setAttribute('role','alert');
    const body=node('div','drBody');
    const controls=node('div','drNav');
    const before=button('Previous','',()=>go(entry.index-1));
    const after=button('Next','',()=>go(entry.index+1));
    const position=small('');
    position.setAttribute('aria-live','polite');
    controls.append(before,position,after);
    const modeButtons={};
    for(const [type,label] of [['read','Read'],['raw','Original'],...(previous?[['diff','Compare']]:[])]){
      const item=button(label,'',()=>{mode=type;show(true);});
      modeButtons[type]=item;tabs.append(item);
    }
    const hint=node('p','drHint');
    const flag=info.feedback?button(info.sameTarget?'Flag for revision…':'Describe revision…','drFlag',()=>{
      if(entry.historical)return;
      if(!valid())return stale();
      // Only a generated, positional locator enters an editable draft.
      // No document content, field name, private note or decision is copied.
      const field=entry.locator?entry.locator+', ':'';
      const offset=mode==='diff'&&entry.first?.current?entry.first.offset:0;
      const place=entry.line?'line '+(entry.line+offset):entry.position!==undefined?'item '+(entry.position+1):'section '+(entry.index+1);
      const location=field+place;
      const next='Please check '+location+' of the candidate '+info.digest.slice(0,12)+'. ';
      const issue=info.sameTarget&&info.prepare(next);
      if(issue){error.textContent=issue;error.hidden=false;return;}
      close();
      info.feedback();
    }):null;
    function valid(){return trigger.isConnected&&(!info.current||info.current());}
    function stale(){
      if(flag)flag.disabled=true;
      error.textContent='The request changed or expired. Return to the decision to review the current version.';
      error.hidden=false;
    }
    function track(){
      observer?.disconnect();
      if(!info.current)return;
      if(!valid())return stale();
      observer=new MutationObserver(()=>{if(!valid())stale();});
      const staleLabel=document.getElementById('stale');
      if(staleLabel)observer.observe(staleLabel,{attributes:true,attributeFilter:['hidden']});
      const content=document.getElementById('content');
      if(content)observer.observe(content,{childList:true});
    }
    function showIndex(){
      const term=search.value.toLowerCase().trim();
      const pool=sets[Number(category.value)][1];
      const data=pool.filter(e=>!term||
        e.title.toLowerCase().includes(term)||e.raw.toLowerCase().includes(term));
      const items=document.createDocumentFragment();
      count.textContent=data.length?data.length+' of '+(category.value==='1'&&previous?pool:entries).length+' sections':'No matching sections';
      // Restore near the active passage even when it is thousands of headings
      // into a document. Both directions can expand without dropping results.
      const size=80;
      let start=term?0:Math.floor(Math.max(0,data.indexOf(entry))/size)*size;
      let end=Math.min(data.length,start+size);
      function batch(a,b){
        const rows=document.createDocumentFragment();
        for(let i=a;i<b;i++){
          const item=data[i];
          const row=button('','drItem',()=>go(item.index,true));
          row.dataset.entry=String(item.index);
          if(item.index===entry.index)row.setAttribute('aria-current','location');
          row.append(node('bdi','',item.title),small(change(item)||kind(item)));
          rows.append(row);
        }
        return rows;
      }
      if(start){
        const earlier=button('Show earlier','drEarlier',()=>{
          const next=Math.max(0,start-size);
          const rows=batch(next,start),last=rows.lastChild;
          earlier.after(rows);
          start=next;
          if(!start)earlier.remove();
          last.focus();
        });
        items.append(earlier);
      }
      items.append(batch(start,end));
      if(end<data.length){
        const more=button('Show more','drMore',()=>{
          const next=Math.min(data.length,end+size);
          const rows=batch(end,next),top=rows.firstChild;
          more.before(rows);
          end=next;
          if(end===data.length)more.remove();
          top.focus();
        });
        items.append(more);
      }
      if(!data.length)items.append(node('p','','Try a different term or filter.'));
      outline.replaceChildren(items);
    }
    function change(item){
      return ({added:'Added',changed:'Changed',unclear:'Compare manually',absent:'No current match'})[item.change]||(item.moved?'Moved':'');
    }
    function reset(){
      category.value=entry.historical?'1':'0';search.value='';showIndex();
    }
    function go(index,fromIndex=false){
      if(!all[index])return;
      entry=all[index];
      if(!fromIndex)reset();
      else{
        outline.querySelector('[aria-current]')?.removeAttribute('aria-current');
        outline.querySelector('[data-entry="'+index+'"]')?.setAttribute('aria-current','location');
      }
      if(narrow.matches)layout();
      show(true);
      const active=outline.querySelector('[aria-current]');
      if(active&&!nav.hidden){
        const box=active.getBoundingClientRect(),list=outline.getBoundingClientRect();
        if(box.top<list.top||box.bottom>list.bottom)outline.scrollTop+=box.top-list.top;
      }
    }
    function firstChange(){
      const block=node('div','drDelta'),delta=entry.first;
      block.append(node('h4','','First differing line'));
      function line(label,raw,start){
        const number=raw&&start?' · Line '+(start+delta.offset):'';
        const ending=raw.endsWith('\r\n')?'CRLF':raw.endsWith('\n')?'LF':raw.endsWith('\r')?'CR':'No line break';
        block.append(small(label+number+(raw?' · '+ending:'')));
        if(raw){
          const part=original(raw.replace(/(?:\r\n|\r|\n)$/,''),label+' line');
          if(!part.textContent)part.append(small('Empty line'));
          block.append(part);
        }else block.append(node('p','drHint','End of passage'));
      }
      line('Earlier',delta.earlier,entry.beforeLine);
      line('Current',delta.current,entry.line);
      block.append(node('p','drHint','Review both passages below for other changes.'));
      return block;
    }
    function compare(){
      const pair=node('div','drCompare');
      if(entry.change==='changed'){
        if(entry.first)pair.append(firstChange());
        pair.append(node('h4','','Earlier draft'),original(entry.before,'Earlier passage'));
      }else{
        pair.append(node('p','drHint',entry.change==='same'?
          entry.moved?'Same contents, different position.':'Same contents as the earlier draft.':
          entry.change==='added'?'No matching earlier passage.':'The reference is ambiguous. Compare the originals.'));
      }
      pair.append(node('h4','','Current draft'),original(entry.raw,'Current passage'));
      if(history.length)pair.append(button('No current match · '+history.length,'drLink',()=>go(history[0].index)));
      const prior=previous.occurrence?' · Event '+previous.occurrence:'';
      const full=node('details');
      const caption=info.file?'Full earlier file':'Full earlier candidate';
      full.append(node('summary','',caption+prior+' · '+previous.digest.slice(0,12)));
      full.ontoggle=()=>{if(full.open&&full.childElementCount===1)
        full.append(original(formatted(previous.value),caption));};
      pair.append(full);
      return pair;
    }
    function context(){
      const margin=document.createDocumentFragment();
      if(info.feedback){
        margin.append(node('h4','','Revision target'),node('p','',info.target));
        if(!info.sameTarget)margin.append(node('p','drGap',
          'This result differs from the draft the Cog will revise. Describe the change in your own words. No line number will be copied.'));
      }
      const heading=entry.kind==='test'?'Linked requirements':entry.kind==='rule'?'Linked tests':'In this document';
      if(entry.kind!=='section'){
        margin.append(node('h4','',heading+' · '+entry.links.length));
        if(!entry.links.length)margin.append(node('p','drGap','No explicit link in this document.'));
        if(entry.ambiguous||entry.invalidId)margin.append(node('p','drGap','Check this identifier. It is missing a clear, unique definition.'));
        for(const ref of entry.unresolved)
          margin.append(node('p','drGap',(ref.id||'Reference')+' · '+ref.reason+' link'));
        for(const index of entry.links){
          const e=entries[index],link=button('','drLink',()=>go(index));
          link.append(node('bdi','',e.title),small(change(e)||kind(e)));
          margin.append(link);
        }
        if(entry.relatedChanges?.length)margin.append(node('p','drGap',entry.kind==='test'?
          'A linked requirement changed or needs comparison. Check the expected outcome again.':
          'A linked test changed or needs comparison. Check that it still covers this requirement.'));
        margin.append(node('h4','','Execution evidence'));
        margin.append(node('p','drHint',entry.kind==='test'&&entry.reported?
          'The document reports a result. No independent execution record is linked here.':
          'These are declared links. No independent execution record is linked here.'));
      }else{
        margin.append(node('h4','',heading));
        margin.append(node('p','drHint',rules.length||tests.length?
          rules.length+' requirements · '+tests.length+' tests':'No structured requirement or test references detected.'));
        if(gaps.length)margin.append(node('p','drGap',gaps.length+' sections with missing or unclear links.'));
      }
      if(info.decision){
        const citations=DocumentIndex.citations(entry.raw,info.comparisons,info.decision.inputs);
        if(citations.length)margin.append(node('h4','','Source references'));
        for(const ref of citations){
          if(ref.index===null){
            margin.append(node('p','drGap',ref.source+' · No unique citation for this input version.'));
            continue;
          }
          const row=info.comparisons[ref.index];
          margin.append(button((row.passage?'Compare passage':'Inspect missing source')+' · '+ref.source,'drCite',()=>{
            if(!valid())return stale();
            close();info.inspect(ref.index);
          }));
        }
      }
      if(checks.length){
        const records=node('div');
        for(const c of checks){
          const row=node('div');
          row.append(small('Cog '+c.node+' · '+c.version),node('p','',c.evidence),node('p','',c.feedback));
          records.append(detail((c.pass?'Passed':'Failed')+' · '+c.criterion,row));
        }
        margin.append(detail('Upstream reviews · '+checks.length,records),
          node('p','drHint','Reviewers assessed their own inputs. These checks cannot establish that a test ran.'));
      }
      if(info.originals?.length){
        const sources=node('div');
        info.originals.forEach(s=>{
          const name=s.label+' · '+s.digest.slice(0,12);
          const row=node('details');
          row.append(node('summary','',name));
          row.ontoggle=()=>{if(row.open&&row.childElementCount===1)
            row.append(original(formatted(s.value),'Source · '+s.label));};
          sources.append(row);
        });
        const inputs=detail('Source inputs · '+info.originals.length,sources);
        inputs.className='drSources';
        margin.append(inputs);
      }
      if(info.decision){
        const d=info.decision,scope=node('div');
        scope.append(node('p','',d.prompt),
          node('p','','Approval applies to this whole candidate. Rejecting ends the entire run.'));
        if(d.downstream?.length){
          scope.append(node('h4','','Next'));
          for(const item of d.downstream)scope.append(node('p','',item.label));
        }
        if(d.calls)scope.append(node('p','drGap',d.calls===1?
          'One later step may send data to the model.':d.calls+' later steps may send data to the model.'));
        const identity=node('div');
        identity.append(small('Current · Event '+d.event),original(formatted({candidate:info.digest,inputs:d.inputs}),'Current identity'));
        if(previous)identity.append(small('Earlier'+(previous.occurrence?' · Event '+previous.occurrence:'')),
          original(formatted({candidate:previous.digest,inputs:previous.versions}),'Earlier identity'));
        scope.append(detail('Recorded versions',identity));
        const decision=detail('Decision · Event '+d.event,scope);
        decision.className='drScope';
        margin.append(decision);
      }
      aside.replaceChildren(margin);
    }
    function earlier(){
      const stamp=(info.file?'Earlier file in candidate · ':'Earlier draft · ')+previous.digest.slice(0,12);
      article.replaceChildren(node('p','drGap',stamp+' · No current match'),heading,
        original(entry.raw,'Earlier passage'));
      aside.replaceChildren(node('p','drHint','This passage was removed or renamed. Compare it with the current document.'),
        button('Return to current draft','drLink',()=>{mode='read';go(0);}));
    }
    function show(focus){
      if(!Object.hasOwn(modeButtons,mode))mode='read';
      tabs.hidden=!!entry.historical;
      if(flag)flag.hidden=!!entry.historical;
      heading.textContent=entry.title;
      if(entry.historical)earlier();
      else try{
        for(const [key,el] of Object.entries(modeButtons))el.setAttribute('aria-pressed',String(mode===key));
        const place=[kind(entry),entry.field,entry.line?'Line '+entry.line:'',change(entry)].filter(Boolean);
        hint.textContent=place.join(' · ');
        const contents=mode==='raw'?original(entry.raw,entry.document?'Original text':'Value as JSON'):
          mode==='diff'?compare():entry.document?prose(entry.raw):recordView(entry.record);
        if(mode==='read'&&entry.document&&entry.depth&&contents.firstElementChild?.classList.contains('drHeading')){
          // Reuse the complete heading, including inline emphasis. The shortened
          // outline label must never replace the full first line.
          heading.replaceChildren(...contents.firstElementChild.childNodes);
          contents.firstElementChild.remove();
        }
        article.replaceChildren(hint,heading);
        if(mode==='raw')article.append(small(entry.document?
          new TextEncoder().encode(entry.raw).length+' bytes · UTF-8 · '+(entry.raw.match(/\r\n/g)||[]).length+' CRLF pairs':
          'JSON formatted for reading'));
        article.append(contents);
        if(value!==entry.raw){
          const full=node('details');
          full.append(node('summary','',typeof value==='string'?'Full original text':'Full candidate as JSON'));
          full.ontoggle=()=>{if(full.open&&full.childElementCount===1)
            full.append(original(formatted(value),'Full source'));};
          article.append(full);
        }
        context();
      }catch(_){
        article.replaceChildren(heading,original(entry.raw,'Original passage'));
        aside.replaceChildren(node('p','drCaution','Formatting unavailable. Review the original and all conditions in Studio.'));
      }
      before.disabled=entry.index===0;
      after.disabled=entry.index+1===(entry.historical?all:entries).length;
      position.textContent=entry.historical?'Earlier · '+(entry.index-entries.length+1)+' of '+history.length:
        (entry.index+1)+' of '+entries.length;
      page.scrollTop=0;
      if(focus)heading.focus({preventScroll:true});
    }
    search.oninput=showIndex;
    search.onkeydown=event=>{
      if(event.key==='Enter'&&!event.isComposing){
        event.preventDefault();
        outline.querySelector('.drItem')?.click();
      }
    };
    category.onchange=showIndex;
    nav.append(category,search,count,outline);
    tools.append(find,tabs);
    if(flag)tools.append(flag);
    page.append(article,aside);
    body.append(tools);
    if(failed.length)body.append(node('p','drCaution',failed.length+
      (failed.length===1?' failed review check.':' failed review checks.')+' Review the findings before deciding.'));
    body.append(error,page,controls);
    root.append(head,nav,body);dialog.append(root);
    dialog.oncancel=event=>{event.preventDefault();close();};
    dialog.onkeydown=event=>{
      event.stopPropagation();
      if(!event.isComposing&&(event.metaKey||event.ctrlKey)&&
          !event.altKey&&!event.shiftKey&&event.key.toLowerCase()==='f'){
        event.preventDefault();
        if(nav.hidden)find.click();
        search.focus();search.select();
        return;
      }
      if(event.key==='Escape'&&!event.isComposing){
        event.preventDefault();
        if(narrow.matches&&!nav.hidden){layout();find.focus();}
        else close();
      }
    };
    dialog.onclose=close;
    layout();
    reset();
    show(false);
    document.body.append(dialog);
    try{
      dialog.showModal();
      narrow.addEventListener('change',layout);
      dialog.addEventListener('close',()=>narrow.removeEventListener('change',layout),{once:true});
      track();
      page.scrollTop=saved?.scroll||0;
      (page.scrollTop?page:heading).focus({preventScroll:true});
      const active=outline.querySelector('[aria-current]');
      if(active&&!nav.hidden)outline.scrollTop+=active.getBoundingClientRect().top-outline.getBoundingClientRect().top;
    }catch(error){
      closed=true;
      narrow.removeEventListener('change',layout);
      observer?.disconnect();
      dialog.remove();
      throw error;
    }
  }
  return {offer};
})();
