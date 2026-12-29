'use strict';
// Render the two digest controls with Studio's exact-text attributes.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const read=path=>fs.readFileSync(path,'utf8');
const studio=read(process.argv[2]||__dirname+'/web/studio.js');
const controls={modal:{open:false},archiveFile:{files:[]},archiveDigest:{value:''},verifyArchive:{},error:{}};
let markup;
const env=vm.createContext({$:id=>controls[id],esc:String,button:()=>'',click(){},
  modal:(_,html)=>{markup=html;}});
const run=code=>vm.runInContext(code,env);
run(studio.slice(studio.indexOf('const exactAttributes='),studio.indexOf('const showData =')));
for(const name of ['archive','sources']) run(read(__dirname+'/web/'+name+'.js'));
function check(html,id){
  const tag=html.match(new RegExp('<input id="'+id+'"[^>]*>'))?.[0];
  assert.ok(tag,id);
  for(const attr of ['autocorrect="off"','autocapitalize="off"','spellcheck="false"','autocomplete="off"'])
    assert.ok(tag.includes(attr),tag+' / '+attr);
  return tag;
}
run('ArchiveReader.open()');
check(markup,'archiveDigest');
for(const pin of ['', 'a'.repeat(64)]){
  const html=run('Sources.controls')({id:'docs',label:'Files'},2,{docs:pin});
  const tag=check(html,'pin2');
  assert.equal(tag.includes('readonly'),!!pin);
  assert.ok(tag.includes('value="'+pin+'"'));
  assert.doesNotMatch(html.match(/<textarea id="request2"[^>]*>/)[0],/autocorrect/);
}
