'use strict';

globalThis.Compare = (()=>{
  const wordBreaks = typeof Intl !== 'undefined' && Intl.Segmenter
    ? new Intl.Segmenter('en', {granularity:'word'}) : null;

  function tokens(text) {
    if (typeof text !== 'string') throw new TypeError('Expected text.');
    // Keep entire non-space runs if this browser cannot identify word boundaries.
    if (!wordBreaks) return text.match(/\s+|\S+/gu) || [];
    const parts = [];
    for (const {segment} of wordBreaks.segment(text)) {
      // A digit keycap can otherwise join the words on either side.
      if (segment.includes('\u20e3')) {
        for (const item of segment.split(/([0-9#*]\ufe0f?\u20e3)/u)) { if (item) parts.push(item); }
      } else parts.push(segment);
    }
    return parts;
  }

  // Return an ordered longest common subsequence as pairs of token indices.
  function matches(left,right){
    const pairs=[];
    let start=0,a=left.length,b=right.length;
    while(start<a&&start<b&&left[start]===right[start]){
      pairs.push([start,start]);
      start++;
    }
    while(a>start&&b>start&&left[a-1]===right[b-1]){ a--; b--; }

    if(a>start&&b>start){
      // Each row stores the columns where the best match length increases.
      // One bit per cell keeps 12,000 by 12,000 tokens within 18 MB of history.
      const width=Math.ceil((b-start)/32),height=a-start;
      if(width*height>12288*384) throw RangeError('Too many tokens to compare.');
      const rows=new Uint32Array(width*height);
      // Store only nonempty words of each token mask, in column order.
      const masks=new Map();
      for(let j=0;j<b-start;j++){
        const token=right[start+j],word=j>>>5;
        if(!masks.has(token)) masks.set(token,[]);
        const mask=masks.get(token);
        if(mask[mask.length-2]!==word) mask.push(word,0);
        mask[mask.length-1]|=1<<(j&31);
      }
      const empty=[];
      for(let i=0;i<height;i++){
        const mask=masks.get(left[start+i])||empty;
        let offset=0,carry=1,borrow=0;
        // Bit-parallel LCS recurrence. Propagate the shift and subtraction
        // across unsigned 32-bit words, starting at the lowest column.
        for(let w=0;w<width;w++){
          const index=i*width+w;
          const prev=i?rows[index-width]:0;
          let bits=0;
          if(mask[offset]===w){
            bits=mask[offset+1];
            offset+=2;
          }
          const x=(prev|bits)>>>0;
          const y=((prev<<1)|carry)>>>0;
          const difference=x-y-borrow;
          rows[index]=x&~difference;
          carry=prev>>>31;
          borrow=difference<0?1:0;
        }
      }
      // Walk back through the rows. Prefer a matching diagonal on ties.
      let i=a-1,j=b-1;
      const middle=[];
      while(i>=start&&j>=start){
        if(left[i]===right[j]) middle.push([i--,j--]);
        else if(rows[(i-start)*width+((j-start)>>>5)]&(1<<((j-start)&31))) i--;
        else j--;
      }
      while(middle.length) pairs.push(middle.pop());
    }
    while(a<left.length) pairs.push([a++,b++]);
    return pairs;
  }

  function align(beforeText,afterText){
    // Match line bodies so that a changed final newline does not move an anchor.
    function lines(text){
      const result=[];
      let start=0;
      for(const end of text.matchAll(/\r\n|[\r\n\u2028\u2029]/g)){
        result.push({body:text.slice(start,end.index),end:end[0]});
        start=end.index+end[0].length;
      }
      if(start<text.length) result.push({body:text.slice(start),end:''});
      return result;
    }

    function append(parts,text,changed){
      if(!text) return;
      const last=parts[parts.length-1];
      if(last&&last.changed===changed) last.text+=text;
      else parts.push({text,changed});
    }

    function pair(left,right){
      const before=[],after=[];
      if(!left||!right){
        if(left) append(before,left.body+left.end,true);
        if(right) append(after,right.body+right.end,true);
      }else{
        if(left.body===right.body){
          append(before,left.body,false);
          append(after,right.body,false);
        }else{
          const a=tokens(left.body),b=tokens(right.body);
          let i=0,j=0;
          for(const [x,y] of matches(a,b)){
            append(before,a.slice(i,x).join(''),true);
            append(after,b.slice(j,y).join(''),true);
            append(before,a[x],false);
            append(after,b[y],false);
            i=x+1;
            j=y+1;
          }
          append(before,a.slice(i).join(''),true);
          append(after,b.slice(j).join(''),true);
        }
        const changed=left.end!==right.end;
        append(before,left.end,changed);
        append(after,right.end,changed);
      }
      return {before,after};
    }

    const left=lines(beforeText),right=lines(afterText),rows=[];
    let i=0,j=0;
    function gap(x,y){
      while(i<x||j<y) rows.push(pair(i<x?left[i++]:null,j<y?right[j++]:null));
    }
    for(const [x,y] of matches(left.map(line=>line.body),right.map(line=>line.body))){
      gap(x,y);
      rows.push(pair(left[x],right[y]));
      i=x+1;
      j=y+1;
    }
    gap(left.length,right.length);
    return rows;
  }

  function largeRows(beforeText, afterText) {
    const parts = (text, changed) => text ? [{text, changed}] : [];
    const coarse = (a, b) => [{
      before: parts(a, true), after: parts(b, true), coarse: true
    }];
    if (beforeText === afterText) {
      return [{before: parts(beforeText, false), after: parts(afterText, false)}];
    }
    if (typeof Intl === 'undefined' || !Intl.Segmenter) return coarse(beforeText, afterText);

    const n = beforeText.length, m = afterText.length, limit = Math.min(n, m);
    let start = 0, tail = 0;
    while (start < limit && beforeText.charCodeAt(start) === afterText.charCodeAt(start)) start++;
    const segmenter = new Intl.Segmenter(undefined, {granularity: 'grapheme'});
    const left = segmenter.segment(beforeText), right = segmenter.segment(afterText);
    if (!left.containing) return coarse(beforeText, afterText);

    // A combining mark in either version can extend the last shared character.
    start = Math.min(left.containing(start)?.index ?? n, right.containing(start)?.index ?? m);
    while (tail < limit - start &&
           beforeText.charCodeAt(n - tail - 1) === afterText.charCodeAt(m - tail - 1)) tail++;

    // Flag sequences can pair differently to the end of a long run. Bound the
    // number of random lookups and keep an ambiguous suffix inside the change.
    function skipPartial(segments, index) {
      const hit = segments.containing(index);
      return hit.index === index ? 0 : hit.index + hit.segment.length - index;
    }
    for (let probes = 0; tail; probes++) {
      const skip = Math.max(skipPartial(left, n - tail), skipPartial(right, m - tail));
      if (!skip) break;
      tail = probes < 3 ? tail - skip : 0;
    }
    const a = beforeText.slice(start, n - tail), b = afterText.slice(start, m - tail);
    const rows = Math.max(a.length, b.length) <= 12000 ? align(a, b) : coarse(a, b);
    for (const side of ['before', 'after']) {
      if (start) rows[0][side].unshift({text: beforeText.slice(0, start), changed: false});
      if (tail) rows[rows.length - 1][side].push({text: beforeText.slice(n - tail), changed: false});
    }
    return rows;
  }

  function mount(container,beforeText,afterText,{beforeLabel='Original',afterLabel='Revised'}={}){
    if(typeof beforeText!=='string'||typeof afterText!=='string') throw TypeError('Choose two texts to compare.');
    const labels=[beforeLabel,afterLabel];
    const classes=['compareBefore','compareAfter'];
    const raw=[{before:[{text:beforeText}],after:[{text:afterText}]}];
    const same=beforeText===afterText;
    let rows=same?raw:Math.max(beforeText.length,afterText.length)<=12000
      ?align(beforeText,afterText):largeRows(beforeText,afterText);
    // Keep the DOM bounded for text with thousands of single-character edits.
    if(rows.reduce((n,row)=>n+3+row.before.length+row.after.length,0)>6500){
      rows=[{coarse:true,before:[{text:beforeText,changed:true}],after:[{text:afterText,changed:true}]}];
    }

    function make(tag,name,text){
      const el=document.createElement(tag);
      if(name) el.className=name;
      if(text!==undefined) el.textContent=text;
      return el;
    }
    const view=make('section','comparison');
    view.setAttribute('aria-label','Text comparison');
    const bar=make('div','compareBar'),status=make('p','compareStatus');
    status.setAttribute('role','status');
    const toggle=make('button','compareToggle'),jump=make('button','compareJump');
    jump.type=toggle.type='button';
    const scroll=make('div','compareScroll');
    scroll.setAttribute('tabindex','0');
    scroll.setAttribute('role','region');
    scroll.setAttribute('aria-label',labels.join(' and '));
    const header=make('div','compareHead');
    labels.forEach((label,i)=>header.append(make('strong',classes[i],label)));
    const targets=[];
    let index=-1,originals=false;

    function cell(parts,side){
      const el=make('div',classes[side]);
      el.setAttribute('data-label',labels[side]);
      el.setAttribute('role','group');
      el.setAttribute('aria-label',labels[side]);
      el.setAttribute('dir','auto');
      let first;
      for(const {text,changed} of parts){
        if(!text) continue;
        const part=make(changed?(side?'ins':'del'):'span','',text);
        if(changed){
          if(!first) first=part;
          if(/^\s+$/u.test(text)){
            const note=/[\r\n\u2028\u2029]/.test(text)?'Line break':'Spacing';
            part.setAttribute('data-space',note);
            part.setAttribute('title',note+(side?' added':' removed'));
          }
        }
        el.append(part);
      }
      return {el,first};
    }
    function render(){
      targets.length=0;
      index=-1;
      scroll.replaceChildren(header);
      for(const row of originals?raw:rows){
        const line=make('div','compareRow');
        const left=cell(row.before,0),right=cell(row.after,1);
        line.append(left.el,right.el);
        scroll.append(line);
        if(left.first||right.first) targets.push(left.first||right.first);
      }
      scroll.scrollTop=0;
      toggle.textContent=originals?'Show changes':'Show originals';
      jump.hidden=!targets.length;
      jump.textContent=targets.length>1?'Next change':'Go to change';
      status.textContent=same?(beforeText?'The texts match.':'Both texts are empty.'):
        originals?'Original texts without highlights.':
        rows.some(row=>row.coarse)?'Large change. Highlights cover whole sections.':
        'Removed text is crossed out. Added text is underlined.';
    }
    jump.onclick=()=>{
      index=(index+1)%targets.length;
      scroll.scrollTop=Math.max(0,targets[index].offsetTop-scroll.clientHeight/3);
      status.textContent='Changed row '+(index+1)+' of '+targets.length+'.';
    };
    toggle.onclick=()=>{originals=!originals;render();};
    bar.append(status);
    if(!same) bar.append(jump,toggle);
    view.append(bar,scroll);
    render();
    container.replaceChildren(view);
  }

  return {mount};
})();
