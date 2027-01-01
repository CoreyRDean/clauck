'use strict';
// Exercise Studio's inspector, graph edits and undo with in-memory controls.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const fields=new Map(), fixed=new Map();
const get=id=>fields.get(id)||fixed.get(id);
function control(id){
  return {id,isConnected:true,disabled:false,classList:{toggle(){}},setAttribute(){},focus(){}};
}
for(const id of ['inspectTab','runsTab','status','toast','modal']) fixed.set(id,control(id));
fixed.set('panel',{
  set innerHTML(html){
    for(const field of fields.values()) field.isConnected=false;
    fields.clear();
    for(const [tag,kind,id] of html.matchAll(/<(input|select|textarea|button|h2)\b[^>]*\bid="([^"]+)"[^>]*>/g)){
      const input=control(id);
      input.type=tag.match(/\btype="([^"]+)"/)?.[1]||kind;
      input.checked=/\schecked\b/.test(tag);
      input.disabled=/\sdisabled\b/.test(tag);
      input.value=kind==='select'?html.split(tag)[1].split('</select>')[0].match(/selected\s+value="([^"]+)"/)?.[1]:tag.match(/value="([^"]*)"/)?.[1];
      fields.set(id,input);
    }
  },
  querySelectorAll(){return [...fields.values()].filter(c=>!['button','h2'].includes(c.type));}
});
const context=vm.createContext({
  document:{body:{dataset:{}},getElementById:get},window:{addEventListener(){}},
  location:{},sessionStorage:{getItem(){}},clearTimeout,setTimeout:()=>0,
  CycleEditor:{summary:()=>'',mount(){},panel(){},track(){},reset(){},refresh(){}},
  Steps:{label:()=>'',summary:()=>'',mount(){}},Returns:{rows:()=>[],inspectorMarkup:()=>''}
});
const run=source=>vm.runInContext(source,context);
run(fs.readFileSync(process.argv[2]||__dirname+'/web/studio.js','utf8').replace(/\ninit\(\);\s*$/,''));
run(`
  render=panel=>{if(panel!==false) renderPanel();};
  queueDraftCheck=()=>{};
  graph.nodes=[{id:'sample',kind:'input',label:'Message',out:'text',config:{}}];
  selection='sample';saved=JSON.stringify(graph);renderPanel();
`);
const box=()=>get('requireValue');
function change(field,key,value){
  assert.equal(field.disabled,false);
  field[key]=value;
  field.oninput?.({target:field});
  field.onchange?.({target:field});
}
assert.equal(box()?.type,'checkbox','Text inputs need a required-value checkbox');
assert.equal(box().checked,false);
change(box(),'checked',true);
assert.equal(run('current().config.required'),true);
assert.equal(run('past.length'),1);
change(box(),'checked',false);
assert.equal(run('Object.hasOwn(current().config,"required")'),false);
run('travel(past,future)');
assert.equal(box().checked,true);
assert.equal(run('current().config.required'),true);
change(get('out'),'value','number');
assert.equal(run('current().out'),'number');
assert.equal(box(),undefined);
assert.equal(run('Object.hasOwn(current().config,"required")'),false);
run('travel(past,future)');
assert.equal(run('current().out'),'text');
assert.equal(box().checked,true);
run('locked=true;renderPanel()');
assert.equal(box().disabled,true);
assert.equal(box().checked,true);
assert.equal(run('current().config.required'),true);
console.log('Required text input inspector passed.');
