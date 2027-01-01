'use strict';
// Stage edits outside the graph. Only the host can commit them or authorize execution.
globalThis.LocalScriptEditor=(()=>{
  const starters={
    bash:'/bin/cat\n',
    python:'import sys\n\nsys.stdout.buffer.write(sys.stdin.buffer.read())\n'
  };
  const languages={bash:'Bash',python:'Python'};
  const types=['text','object','array','number','boolean'];
  const owns=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
  function make(language='bash'){
    if(!owns(starters,language)) throw Error('Choose Bash or Python.');
    return {config:{language,source:starters[language],stdin:'@all',argv:[],timeout:60,maxBytes:1000000},out:'text'};
  }
  function mount(container,node,ports,apply){
    const locked=typeof apply!=='function';
    const inputs=Object.keys(ports).map(k=>[k,k+' · '+ports[k]]);
    const copy=({config,out})=>({config:{...config,argv:[...config.argv]},out});
    let initial=copy(node),pending=false,replacement;
    const draft=copy(node),c=draft.config;
    const dirty=()=>JSON.stringify(initial)!==JSON.stringify(draft);
    function add(parent,tag,text,cls){
      const el=document.createElement(tag);
      if(cls) el.className=cls;
      if(text!==undefined) el.textContent=text;
      parent.append(el);
      return el;
    }
    function button(parent,label,fn,cls){
      const b=add(parent,'button',label,cls);
      b.type='button';
      b.onclick=fn;
      return b;
    }
    function select(parent,key,title,choices,value,change){
      const el=add(parent,'select');
      el.dataset.key=key;
      el.setAttribute('aria-label',title);
      if(!choices.some(([k])=>k===value)) choices=[...choices,[value,'Unavailable · '+value]];
      for(const [k,caption] of choices) add(el,'option',caption).value=k;
      el.value=value;
      el.disabled=locked;
      el.title=el.selectedOptions[0]?.textContent||'';
      el.onchange=()=>{
        el.title=el.selectedOptions[0]?.textContent||'';
        change(el.value);
        update();
      };
      return el;
    }
    function limit(parent,key,title){
      const el=add(add(parent,'label',title),'input');
      el.type='text';
      el.inputMode='numeric';
      el.dataset.key=key;
      el.value=String(c[key]);
      el.readOnly=locked;
      el.oninput=()=>{
        c[key]=/^[1-9][0-9]*$/.test(el.value)?Number(el.value):null;
        update();
      };
      return el;
    }

    container.replaceChildren();
    const root=add(container,'div',undefined,'localScriptEditor');
    const bar=add(root,'div',undefined,'lsBar');
    const language=select(bar,'language','Script language',Object.entries(languages),c.language,v=>{
      // Never replace user code when changing interpreters.
      if(c.source===starters[c.language]) source.value=c.source=starters[v];
      c.language=v;
    });
    const location=add(bar,'small');
    const source=add(root,'textarea');
    source.dataset.key='source';
    source.setAttribute('aria-label','Script source');
    for(const [k,v] of Object.entries({autocorrect:'off',autocapitalize:'off',spellcheck:'false',autocomplete:'off',wrap:'off',dir:'ltr'}))
      source.setAttribute(k,v);
    source.value=c.source;
    source.readOnly=locked;
    source.oninput=()=>{c.source=source.value;update();};
    add(root,'p','Runs as your Mac user. Code can access files, use the network and change your system. Review it before granting access.','lsWarning');

    const io=add(root,'div',undefined,'lsPair');
    const input=add(io,'div'),output=add(io,'div');
    const stdin=select(add(input,'label','Standard input · stdin'),'stdin','Standard input',
      [['@all','All inputs · JSON object'],['@none','Empty'],...inputs],c.stdin,v=>c.stdin=v);
    const inputHint=add(input,'small');
    const out=select(add(output,'label','Standard output · stdout'),'out','Standard output',
      types.map(t=>[t,t==='text'?'Text':'JSON · '+t]),draft.out,v=>draft.out=v);
    const outputHint=add(output,'small');

    const args=add(root,'div',undefined,'lsArguments');
    const argsBar=add(args,'div',undefined,'lsBar');
    add(argsBar,'strong','Arguments · argv');
    const append=button(argsBar,'+ Argument',()=>{
      c.argv.push(inputs.find(([k])=>!c.argv.includes(k))?.[0]||inputs[0][0]);
      drawArgs(c.argv.length-1);
    });
    append.hidden=locked;
    const rows=add(args,'div'),pager=add(args,'div',undefined,'lsBar'),hint=add(args,'small');
    const pageSize=10;
    let first=0,controls=[];
    function drawArgs(focus){
      rows.replaceChildren();
      if(focus!==undefined) first=Math.floor(Math.max(0,focus)/pageSize)*pageSize;
      controls=c.argv.slice(first,first+pageSize).map((name,offset)=>{
        const i=first+offset;
        const row=add(rows,'div',undefined,'lsArg');
        add(row,'span',String(i+1));
        const field=select(row,'argv-'+i,'Argument '+(i+1),inputs,name,v=>c.argv[i]=v);
        if(!locked){
          function action(symbol,title,fn,disabled=false){
            const b=button(row,symbol,fn);
            b.title=title;
            b.setAttribute('aria-label',title);
            b.disabled=disabled;
          }
          function move(j){
            [c.argv[i],c.argv[j]]=[c.argv[j],c.argv[i]];
            drawArgs(j);
          }
          action('↑','Move argument '+(i+1)+' up',()=>move(i-1),i===0);
          action('↓','Move argument '+(i+1)+' down',()=>move(i+1),i===c.argv.length-1);
          action('×','Remove argument '+(i+1),()=>{c.argv.splice(i,1);drawArgs(Math.min(i,c.argv.length-1));});
        }
        return field;
      });
      append.disabled=!inputs.length;
      pager.replaceChildren();
      if(c.argv.length>pageSize){
        add(pager,'small',(first+1)+'–'+(first+controls.length)+' of '+c.argv.length);
        button(pager,'Previous',()=>drawArgs(first-pageSize)).disabled=first===0;
        button(pager,'Next',()=>drawArgs(first+pageSize)).disabled=first+pageSize>=c.argv.length;
      }
      update();
      if(focus!==undefined) (controls[focus-first]||append).focus();
    }
    const limits=add(root,'div',undefined,'lsPair');
    const timeout=limit(limits,'timeout','Timeout · seconds');
    const maxBytes=limit(limits,'maxBytes','Output limit · bytes');
    const error=add(root,'p',undefined,'lsIssue');
    error.setAttribute('role','alert');
    const footer=add(root,'div',undefined,'lsBar lsFooter');
    footer.hidden=locked;
    const status=add(footer,'small');
    status.setAttribute('role','status');
    const reset=button(footer,'Reset',()=>{
      if(!pending&&!locked){
        replacement=mount(container,initial,ports,apply);
        replacement.focus();
      }
    });
    const save=button(footer,'Apply script',async()=>{
      if(locked||pending||replacement||!dirty()||!update()) return;
      const request=copy(draft);
      pending=root.inert=true;
      status.textContent='Applying…';
      try{
        await apply(request);
        initial=copy(draft);
        update();
        status.textContent='Applied to draft';
      }catch(e){
        status.textContent='Not applied';
        error.textContent=e.message||'Could not apply this script. Check your changes.';
      }finally{
        pending=root.inert=false;
      }
    },'primary');

    function update(){
      const bytes=new TextEncoder().encode(c.source).length;
      location.textContent='Source · '+bytes.toLocaleString()+(bytes===1?' byte':' bytes');
      inputHint.textContent=c.stdin==='@all'?'One object keyed by input name.':c.stdin==='@none'?'No data on stdin.':
        ports[c.stdin]==='text'?'Exact text, including whitespace.':'One JSON value.';
      outputHint.textContent=draft.out==='text'?'Keeps spaces and line breaks.':'One strict JSON '+draft.out+' value.';
      hint.textContent=inputs.length?
        'One value per argument. Text stays intact. Other types use JSON. '+(c.language==='bash'?'Use "$1", "$2" or "$@".':'Use sys.argv[1:] for the list.')+
        ' Other processes may see arguments. Keep secrets out.':'Connect an input to pass arguments.';
      let issue='';
      function check(el,ok,message){
        el.setAttribute('aria-invalid',String(!ok));
        if(!ok&&!issue) issue=message;
      }
      check(language,owns(starters,c.language),'Choose Bash or Python.');
      check(source,c.source.trim()&&!c.source.includes('\0')&&bytes<=2000000,
        bytes>2000000?'Reduce the script to 2,000,000 bytes or less.':'Enter a script without null characters.');
      check(stdin,['@none','@all'].includes(c.stdin)||owns(ports,c.stdin),'Choose an available input for stdin.');
      check(out,types.includes(draft.out),'Choose the output type.');
      controls.forEach((el,i)=>el.setAttribute('aria-invalid',String(!owns(ports,c.argv[first+i]))));
      const missing=c.argv.findIndex(k=>!owns(ports,k));
      if(missing>=0&&!issue) issue='Choose a connected input for argument '+(missing+1)+' or remove it.';
      check(timeout,Number.isSafeInteger(c.timeout)&&c.timeout>0,'Use a positive whole number of seconds.');
      check(maxBytes,Number.isSafeInteger(c.maxBytes)&&c.maxBytes>0&&c.maxBytes<=2000000,'Choose an output limit from 1 to 2,000,000 bytes.');
      error.textContent=issue;
      status.textContent=dirty()?'Unapplied edits':'';
      reset.disabled=!dirty();
      save.disabled=locked||!dirty()||!!issue;
      return !issue;
    }
    drawArgs();
    return {dirty:()=>replacement?replacement.dirty():dirty(),
      focus:()=>replacement?replacement.focus():source.focus()};
  }
  return {make,mount};
})();
