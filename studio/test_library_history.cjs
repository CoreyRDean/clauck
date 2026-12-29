'use strict';
// Exercise the same index, comparison and native option rendering as the picker.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(__dirname+'/web/library.js','utf8');
const library=[],savedPins=[],sources=[];
const picker=vm.runInNewContext(source.replace('return {show,duplicate,','return {index,historyFor,provenance,show,duplicate,')+
  '\nGraphLibrary',{library,savedPins,pinned:n=>['cycle','repeat'].includes(n.kind),esc:String});
const time=Date.UTC(2026,1,20,10,3,4);
function add(id,ms,childID,criterion,version='1.0.0',name='Saved'){
  const pin=childID.repeat(64);
  const child={name:'private child',version:'1.0.0',edges:[],packages:{},
    nodes:[{kind:'review',id:'hidden',label:'private label',config:{criteria:[criterion],target:'private target'}}]};
  const g={name,version,nodes:[{kind:'cycle',id:'part',label:'private name',config:{pin}}],
    edges:[],packages:{[pin]:child}};
  library.push(g);
  savedPins.push(id.repeat(64));
  sources.push({pin:savedPins.at(-1),origin:'saved',modified:ms});
  return g;
}
// Deliberately mixed order, version and case. The nearest earlier matching
// version is the first save even with other versions in the same second.
add('2',time+12,'b','private second');
add('1',time+10,'a','private first');
add('3',time+12,'c','private tied');
add('4',time+11,'d','private other','2.0.0');
add('5',null,'e','private no time');
add('6',time+12,'f','private case','1.0.0','SAVED');
const repeated=add('7',time+15,'c','private tied');
repeated.nodes[0].kind='repeat';
repeated.nodes[0].config.limit=3;
const next=add('8',time+16,'b','private second');
next.nodes[0].kind='repeat';
next.nodes[0].config.limit=4;
picker.receive(sources);
const entries=picker.index(''),history=picker.historyFor(entries);
const item=id=>entries.find(e=>e.pin===id.repeat(64));
const show=(id,group=[item(id)])=>picker.provenance(item(id),group,history);
for(const id of ['2','3']){
  const html=show(id);
  assert.match(html,/Pinned Cycle changed.*Review criteria/i);
  assert.match(html,/Compared with v1\.0\.0/);
  assert.ok(html.includes(new Date(time+12).toISOString()));
  assert.ok(html.includes(new Date(time+10).toISOString()));
  assert.ok(html.includes('1'.repeat(64))&&html.includes(id.repeat(64)));
  assert.doesNotMatch(html,/private|hidden|[a-f]{12}/i);
  assert.ok(!html.includes((id==='2'?'3':'2').repeat(64)));
}
assert.equal(history(item('6')),null);
assert.equal(history(item('5')),null);
assert.equal(history(item('1')),null);
assert.doesNotMatch(show('5'),/Modified|1970|snapshotChange/);
const options=show('2',[item('2'),item('1')]).split('</select>')[0];
assert.match(options,/option value="0" selected>v1\.0\.0 · Pinned Cycle changed/);
assert.match(options,/option value="1" >v1\.0\.0/);
assert.doesNotMatch(options,/private|hidden|[a-f]{12}/i);
assert.match(show('8'),/Pinned Cycle changed.*Review criteria.*Step settings changed/i);
console.log('Saved snapshot comparisons and privacy checks passed');
