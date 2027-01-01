'use strict';
// Evaluate the real appearance controller with synthetic startup data, before mounting the dialog.
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');
const source = readFileSync(join(process.argv[2] || join(__dirname, 'web'), 'themes.js'), 'utf8');

function start(cache, enabled = []) {
  const flags = new Set(), dataset = {}, dock = [], window = {addEventListener() {},
    webkit:{messageHandlers:{studioAccent:{postMessage(value){dock.push({...value});}}}}};
  const root = {dataset, toggleAttribute(key, on) { if (on) flags.add(key); else flags.delete(key); }};
  vm.runInNewContext(source, {
    window, document: {readyState: 'loading', documentElement: root, addEventListener() {}},
    localStorage: {getItem() { return cache; }},
    matchMedia: name => ({matches: enabled.includes(name), addEventListener() {}})
  });
  return {dataset, flags, dock, restore(value) {
    window.StudioAppearance.load(value, () => assert.fail('Restoring preferences must not save them.'));
  }};
}
for (const cache of [null, '{', '{"mode":"unknown","accent":"unknown"}']) {
  assert.deepEqual(start(cache).dataset, {theme:'dark', accent:'orange'});
}
const light = start('{"mode":"Light","accent":"Cobalt"}');
assert.deepEqual(light.dataset, {theme:'light', accent:'cobalt'});
light.restore({mode:'System', accent:'Rose', motion:true, contrast:true});
assert.deepEqual(light.dataset, {theme:'light', accent:'rose'});
assert.deepEqual(light.flags, new Set(['data-reduce-motion','data-more-contrast']));
const system = start(null, ['(prefers-color-scheme: dark)', '(prefers-contrast: more)',
  '(prefers-reduced-motion: reduce)']);
system.restore({mode:'System', accent:'Iris', motion:false, contrast:false});
assert.deepEqual(system.dataset, {theme:'dark', accent:'iris'});
assert.deepEqual(system.flags, new Set(['data-reduce-motion','data-more-contrast']));
for (const mode of ['Light','Dark']) for (const accent of ['Orange','Cobalt','Lagoon','Iris','Rose']) {
  const bridge = start(null);
  assert.equal(bridge.dock.length,0);
  bridge.restore({mode,accent,motion:false,contrast:false});
  assert.deepEqual(bridge.dock.at(-1),{accent,scheme:mode});
}
assert.deepEqual(system.dock.at(-1),{accent:'Iris',scheme:'Dark'});
console.log('Studio appearance defaults and Dock palette messages passed');
