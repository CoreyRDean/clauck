'use strict';
// Exercise the public view without a browser, a server or a live run.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const file=process.argv[2]||__dirname+'/web/runs.js';
const entities={'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'};
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>entities[c]);
const upstream={status:'completed',version:'v1'};
const run={id:'synthetic',inputs:{},states:{source:upstream},trace:{source:{verified:true}}};
const view=vm.runInNewContext(fs.readFileSync(file,'utf8')+'\nRunInspector.view',
  {run,runNode:'step',esc,json:JSON.stringify});
const output=(value,verified=true)=>view({status:'completed',output:value,version:'v2'},{verified});
const supplied=value=>{
  run.inputs.step=value;
  return view({status:'ready'},{supplied:true,ports:[]});
};
function port(value,use='used',version='v1'){
  upstream.output=value;
  return view({status:'ready'},{ports:[{source:'source',port:'value',condition:'always',version,use}]});
}
function pre(html,cls){
  const match=html.match(new RegExp('<pre\\b[^>]*class="'+cls+'"[^>]*>([^<]*)</pre>'));
  assert.ok(match,'Missing text-only pre.'+cls);
  return match[1].replace(/&(amp|lt|gt|quot|#39);/g,s=>Object.keys(entities).find(c=>entities[c]===s));
}
function check(html,value,expected){
  assert.equal(html.match(/class="traceValue"/g)?.length,1,'One exact block per value');
  const preview=pre(html,'traceWhitespace');
  const details=html.match(/<details\b[^>]*class="traceExact"[^>]*>([\s\S]*?)<\/details>/);
  assert.ok(details,'Missing exact text disclosure');
  assert.doesNotMatch(details[0],/<details\b[^>]*\bopen\b/);
  assert.match(details[1],/<summary\b[^>]*>[^<]+<\/summary>/);
  const exact=pre(details[1],'traceValue');
  assert.doesNotMatch(exact,/[\u0000-\u001f\u0085\u00a0\u200b\u2028\u202e\u2060\ufeff]/u);
  assert.equal(JSON.parse(exact),value);
  if(expected!==undefined) assert.equal(preview,expected);
  return preview;
}
const mixed='  x\ty\r\nz  ';
for(const render of [supplied,port,output]){
  check(render(mixed),mixed,'··x⇥y␍↵z··');
  for(const value of [' one','one ','a  b','\t','\n','\r',' ']) check(render(value),value);
}
for(const use of ['prior','next']) check(port(mixed,use),mixed);
for(const code of ['001F','0085','00A0','200B','2028','202E','2060','FEFF']){
  const value='a'+String.fromCodePoint(parseInt(code,16))+'b';
  check(output(value),value,'a⟨U+'+code+'⟩b');
}
const markers='·⇥↵␍⟨U+00A0⟩';
const literal=markers+'\\t\\u00A0\r\n</pre><b> &lt; " & '+String.fromCodePoint(0x1f331);
const html=output(literal);
assert.doesNotMatch(html,/<b>|<\/pre><b>/);
assert.ok(check(html,literal).startsWith('⟨U+00B7⟩⟨U+21E5⟩⟨U+21B5⟩⟨U+240D⟩⟨U+27E8⟩U+00A0⟨U+27E9⟩'));
// Each preview boundary would cut an emoji in half without surrogate handling.
const boundary='a'.repeat(40)+'🌱'+'a'.repeat(59)+'\t'+'b'.repeat(98)+'🌱'+'c'.repeat(110);
const clipped=check(output(boundary),boundary);
assert.match(clipped,/^…a+⇥b+…$/);
assert.ok(clipped.length<=162);
const trailing='x'.repeat(200)+' ';
assert.match(check(output(trailing),trailing),/^…x+·$/);
for(const value of [markers,'ordinary text','',null,false,0,2.5,{key:mixed},[mixed],undefined]){
  const rendered=output(value);
  assert.doesNotMatch(rendered,/traceWhitespace|traceExact/);
  if(value===undefined) assert.match(rendered,/missing/);
  else if(value!==null&&typeof value==='object') assert.match(rendered,/traceEvidence/);
  else assert.equal(pre(rendered,'traceValue'),typeof value==='string'?value:JSON.stringify(value));
}
const hidden='  hidden-output  ';
for(const rendered of [port(hidden,'used','different'),port(hidden,'waiting'),output(hidden,false)])
  assert.doesNotMatch(rendered,/hidden-output|traceExact|traceWhitespace/);
run.trace.source.verified=false;
assert.doesNotMatch(port(hidden),/hidden-output|traceExact|traceWhitespace/);
run.trace.source.verified=true;
check(port(mixed),mixed);
// The shell restores expanded details by ID. Two ports can carry identical text.
run.inputs.step=mixed;
function disclosures(version){
  upstream.version=version;
  const ports=['first','second'].map(port=>({port,source:'source',condition:'always',version,use:'used'}));
  const html=view({status:'ready'},{supplied:true,ports});
  const ids=[...html.matchAll(/<(?:details|summary)\b[^>]*\bid="([^"]+)"/g)].map(m=>m[1]);
  assert.equal(ids.length,6);
  assert.equal(new Set(ids).size,6);
  return ids;
}
const ids=disclosures('v1');
assert.deepEqual(disclosures('v1'),ids);
const updated=disclosures('v2');
assert.deepEqual(updated.slice(0,2),ids.slice(0,2));
for(const id of updated.slice(2)) assert.ok(!ids.includes(id));
console.log('Whitespace previews, exact text, verification boundaries and ordinary values passed.');
