'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(__dirname+'/web/commands.js','utf8');
const {fold,results} = vm.runInNewContext(source.replace('function open(source){',
  'return {fold,results}; function open(source){')+'\nStudioCommands');
const command = (label, keywords=[], group='Graph') => ({
  label, name:fold(label), group, section:fold(group),
  keywords, extra:fold(keywords.join(' '))
});
const entries = [
  command('Run graph',['start','execute']), command('Save graph'),
  command('Make a Copy'), command('Validate'), command('Fit Cycle'),
  command('Add Cog'), command('Open Inbox', [], 'View'), command('Show runs', [], 'View'),
  command('Café total',['cafe_total','value'],'Go to Cog'),
  command('Validate graph',['verify','check'],'Go to Cog')
];
function matches(query,items=entries){
  return Array.from(results(items,query)).flatMap(group=>Array.from(group,x=>x.entry));
}
assert.equal(matches('  RUN   graph  ', [command('Graph run'),...entries])[0], entries[0]);
assert.equal(matches('cafe')[0],entries[8]);
assert.equal(matches('cafe_total')[0],entries[8]);
assert.deepEqual(matches(''),entries);
assert.deepEqual(matches('unknown phrase'),[]);
for(const [query,index] of [['new step',5],['check for errors',3],['zoom to fit',4],
  ['pending decisions',6],['run history',7],['save as',2]]){
  assert.equal(matches(query)[0],entries[index],query);
}
assert.deepEqual(matches('check for errors',[entries[9]]),[]);
assert.deepEqual(matches('rag',[entries[0]]),[]);
assert.deepEqual(matches('do not run',[entries[0]]),[]);
assert.deepEqual(matches('save as',[entries[1]]),[]);
assert.deepEqual(matches('save as run'),[]);

for(const [label,query] of [
  ['New Cycle','start from scratch'],['New Cycle','blank'],['Get started','how to start'],['Show runs','past runs'],['Open graphs','my graphs'],
  ['Cycle Library','reusable steps'],['Package sources','cycle library'],['Open Library','my graphs'],['Open Library','saved cogs'],['Schedules','scheduled runs'],['Settings','preferences'],
  ['Arrange Cycle','auto layout'],['Import Markdown','import md'],
  ['Go to Smith','describe a workflow'],['Go to Smith','Go to workflow builder'],['Go to Smith','Builder'],
  ['Arrange Cycle','Arrange graph'],['New Cycle','New graph'],['Fit Cycle','Fit graph'],['Add Cog','Add node'],['Make a copy','save as']
]){
  const target=command(label);
  const unrelated=command('Run',query.split(' '));
  assert.deepEqual(matches(query,[unrelated,target]),[target]);
  assert.deepEqual(matches(query,[unrelated]),[]);
}
assert.equal(matches('rg')[0],entries[0]);
assert.equal(matches('cftl')[0],entries[8]);
assert.deepEqual(matches('open inbox'),[entries[6]]);
assert.deepEqual(matches('help',[command('Help'),command('Get started')]).map(x=>x.label),
                 ['Help','Get started']);
