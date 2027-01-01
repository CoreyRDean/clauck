// Run with node --test tests/values.test.cjs. No browser or Studio server is needed.
'use strict';
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const {test} = require('node:test');
const vm = require('node:vm');

const filename = path.join(__dirname, '../studio/web/values.js');
const source = readFileSync(filename, 'utf8');
// Capture the private helpers in the IIFE without changing the browser API.
const end = /return\s*\{\s*mount\s*,\s*mountScalar\s*\};?\s*\}\)\(\);?\s*$/;
assert.match(source, end);
const context = {};
vm.runInNewContext(source.replace(end, `
  globalThis.helpers = {parseValue, editValue, suggestValue,
    valueProblem: root => serializeValue(root).problem,
    encodeValue: root => {
      const result = serializeValue(root);
      if (result.problem) throw Error(result.problem.message);
      return result.raw;
    }
  };
  $&
`), context, {filename});
const {parseValue, encodeValue, editValue, valueProblem, suggestValue} = context.helpers;

function checkDraft(root, expected) {
  assert.equal(valueProblem(root), null);
  const raw = encodeValue(root);
  assert.equal(raw, expected);
  assert.equal(encodeValue(parseValue(raw, root.type)), raw);
}

function checkIssue(root, field, indices) {
  const issue = valueProblem(root);
  assert.equal(issue?.field, field);
  assert.deepEqual([...issue.path], indices);
  assert.ok(issue.message.trim());
  assert.throws(() => encodeValue(root));
}

test('editing one field preserves other keys, number spellings and nested types', () => {
  const rest = '"10":9007199254740993,"2":-0,"":1.200E+02,"__proto__":[null,true,false,{},[]]';
  const root = parseValue(' { "note": "before", ' + rest + ' }\r\n', 'object');
  const note = '  "quoted" : a\\b\r\n🫐 e\u0301  ';
  editValue(root, 'value', [0], note);
  checkDraft(root, '{"note":' + JSON.stringify(note) + ',' + rest + '}');
});

test('rejects malformed or ambiguous input and wrong root types', () => {
  for (const raw of ['', '[]', 'null', '{}{}', '{"a":1,}', '{"a":[1 2]}',
    '{"a":01}', '{"a":1e9999}', '{"a":"\\ud800"}', '{"\\udfff":0}',
    '{"a":[{"x":0,"\\u0078":1}]}']) {
    assert.throws(() => parseValue(raw, 'object'), raw);
  }
  assert.throws(() => parseValue('{}', 'array'));
  checkDraft(parseValue('[{"x":1},{"x":2}]', 'array'), '[{"x":1},{"x":2}]');
});

test('nested edits identify invalid drafts, recover, and move complete items', () => {
  const root = parseValue('{"items":[{"id":1},false]}', 'object');
  const row = [0, 0];
  const cell = [...row, 1];
  editValue(root, 'add', row);
  editValue(root, 'key', cell, 'id');
  checkIssue(root, 'key', cell);
  editValue(root, 'key', cell, 'qty');
  editValue(root, 'type', cell, 'number');
  for (const value of ['-', '00', '1e9999']) {
    editValue(root, 'value', cell, value);
    checkIssue(root, 'value', cell);
  }
  editValue(root, 'value', cell, '0.50');
  editValue(root, 'down', row);
  checkDraft(root, '{"items":[false,{"id":1,"qty":0.50}]}');
  editValue(root, 'up', [0, 1]);
  editValue(root, 'remove', [0, 1]);
  checkDraft(root, '{"items":[{"id":1,"qty":0.50}]}');
  for (const action of ['up', 'down', 'add']) {
    assert.throws(() => editValue(root, action, action === 'add' ? [0, 1] : row));
  }
  checkDraft(root, '{"items":[{"id":1,"qty":0.50}]}');
});

test('paste suggestions are editable text and never reinterpret JSON', () => {
  for (const [type, sample, expected] of [
    ['object', ' code = 007\r\nactive: false\r\n__proto__=null', '{"code":"007","active":"false","__proto__":"null"}'],
    ['array', '  first  \nfalse\n001\n', '["  first  ","false","001"]']
  ]) {
    const suggestion = suggestValue(sample, type);
    assert.ok(suggestion.explanation.trim());
    const root = parseValue(suggestion.raw, type);
    checkDraft(root, expected);
    assert.throws(() => suggestValue(expected, type));
    editValue(root, 'type', [1], 'boolean');
    editValue(root, 'value', [1], 'true');
    checkDraft(root, expected.replace('"false"', 'true'));
  }
  assert.throws(() => suggestValue('code=1\n code: 2', 'object'));
  assert.throws(() => suggestValue('{"x": 1,}', 'array'));
});

test('parser and encoder agree on inclusive size, depth and item limits', () => {
  const nested = n => '['.repeat(n) + '0' + ']'.repeat(n);
  const list = n => JSON.stringify(Array(n).fill(0));
  const text = n => JSON.stringify(['x'.repeat(n - 4)]);
  for (const [build, limit] of [[text, 65536], [nested, 16], [list, 499]]) {
    const raw = build(limit);
    checkDraft(parseValue(raw, 'array'), raw);
    assert.throws(() => parseValue(build(limit + 1), 'array'));
  }
  const root = parseValue(text(65536), 'array');
  editValue(root, 'value', [0], '"'.repeat(33000));
  assert.throws(() => encodeValue(root));
  editValue(root, 'value', [0], 'short');
  checkDraft(root, '["short"]');
});
