// node studio/test_run_exports.cjs [candidate studio.js]
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');

// Keep the real renderer, button helper and HTML escaping. Skip Studio startup.
const code=fs.readFileSync(process.argv[2]||__dirname+'/web/studio.js','utf8');
assert.match(code,/\ninit\(\);\s*$/);
const render=vm.runInNewContext(code.replace(/\ninit\(\);\s*$/, `
  run={status:'waiting'};
  (value=>value===undefined?exportControls():exportControls(value))`),{
  location:{},sessionStorage:{getItem(){}},document:{body:{dataset:{}}},window:{},GraphLibrary:{}
});
const ids=html=>Array.from(html.matchAll(/<button\b[^>]*\bid="([^"]+)"/g),match=>match[1]);
const first='1234567890ab'+'f'.repeat(20),second='abcdef123456'+'0'.repeat(20);
const bundles=[
  {node:'A<&',bytes:100,gate:'First "check"',sha256:'1'.repeat(64)},
  {node:'B',bytes:'2<3',gate:"Second's gate",sha256:'<digest>'}
];
const warning='Check <receipt> & "copy".';
for(const status of ['ready','running','waiting','limited','paused','failed','cancelled','rejected',undefined]){
  assert.equal(render({status,approvedBundles:bundles,deliveryWarning:warning,deliveryIds:[first]}),'',status);
}

function completed(record,expected){
  const html=render({status:'completed',...record}).trim();
  assert.match(html,/<h3 id="runEvidenceHeading">Private evidence<\/h3>/);
  const group=html.match(/<div class="runExports" role="group" aria-labelledby="runEvidenceHeading">([\s\S]*)<\/div>$/);
  assert.ok(group,'Missing labelled export controls');
  assert.deepEqual(ids(group[1]),expected.filter(id=>!id.startsWith('approvedBundle')));
  const row=group[1].match(/<div\b[^>]*class="[^"]*\brunExportButtons\b[^"]*"[^>]*>([\s\S]*?)<\/div>/);
  assert.ok(row,'Missing export action row');
  assert.deepEqual(ids(row[1]),['deliver','proof']);
  assert.deepEqual(ids(html),expected);
  assert.equal(render(),'','Explicit fixtures must leave the waiting run unchanged.');
  assert.match(html,/Save verified copy/);
  assert.match(html,/Download ZIP/);
  return html;
}
const base=['deliver','proof'];
const plain=completed({},base);
assert.doesNotMatch(plain,/Reviewed archive|Recheck copy|class="bad"/);
assert.equal(completed({approvedBundles:[],deliveryIds:[],deliveryWarning:''},base),plain);
const warn=completed({deliveryWarning:warning},base);
assert.match(warn,/class="bad">Check &lt;receipt&gt; &amp; &quot;copy&quot;\./);
const one=completed({deliveryIds:[first]},[...base,'checkReceipt0']);
assert.match(one,/Recheck copy · 1234567890ab</);
assert.ok(!one.includes(first));
const odd=completed({deliveryIds:['<&"copy']},[...base,'checkReceipt0']);
assert.match(odd,/Recheck copy · &lt;&amp;&quot;copy</);
const full=completed({approvedBundles:bundles,deliveryWarning:warning,deliveryIds:[first,second]},
  ['approvedBundle0','approvedBundle1',...base,'checkReceipt0','checkReceipt1']);
assert.equal(full.match(/Download reviewed ZIP/g)?.length,2);
for(const text of ['A&lt;&amp;','100 bytes','First &quot;check&quot;','1'.repeat(64),
  '2&lt;3 bytes','Second&#39;s gate','&lt;digest&gt;','Check &lt;receipt&gt;',
  'Recheck copy · 1234567890ab<','Recheck copy · abcdef123456<']){
  assert.ok(full.includes(text),text);
}
assert.doesNotMatch(full,/<receipt>|<digest>|A<&|2<3/);
assert.equal(completed({},base),plain);
console.log('Run export controls passed.');
