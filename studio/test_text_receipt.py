"""Text receipt checks compare two supplied values. There is no filesystem provider here."""
import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import builder
import engine
from examples import cycle, node
import graph
import inspection
import plan_inspection
import rehearsal


def receipt(text):
    raw = text.encode()
    return dict(name='Notes.txt', bytes=len(raw), bytesMatch=True,
                sha256=hashlib.sha256(raw).hexdigest(), readback=text)


def compare(reverse=False):
    wires = [('original', 'match', 'body'), ('claim', 'match', 'file')]
    return cycle('Compare a readback', [
        node('original', 'Text', 'input', 0),
        node('claim', 'Receipt', 'input', 0, 390, 'object'),
        node('match', 'Check receipt', 'check', 1, op='text_receipt', arg='Notes.txt')
    ], wires[::-1] if reverse else wires)


def branch(when='only-true', author=False):
    nodes = [node('enabled', 'Enabled', 'input', 0, out='boolean'),
             node('original', 'Create the note', 'script', 1, op='template', arg='x'),
             node('copy', 'Copy the note', 'script', 1, 400, op='template', arg='x'),
             node('claim', 'Sample receipt', 'script', 2, out='object',
                  op='fixture', arg=graph.encode(dict(x=receipt('x'))).decode()),
             node('match', 'Compare both', 'check', 3, op='text_receipt', arg='Notes.txt')]
    wires = [('enabled', 'original', 'gate', 'only-true'), ('enabled', 'copy', 'gate', when),
             ('copy', 'claim'), ('original', 'match'), ('claim', 'match')]
    if author:
        nodes.append(node('reviewer', 'Summarize', 'agent', 4, out='object', fields=['note'], prompt='Summarize.'))
        wires.append(('match', 'reviewer'))
    return cycle('Two paths', nodes, wires)


class TextReceipt(unittest.TestCase):
    def execute(self, g, **inputs):
        model = Mock(side_effect=AssertionError('Unexpected provider request'))
        with tempfile.TemporaryDirectory() as folder:
            host = engine.Engine(Path(folder)/'runs', model)
            run = host.advance(host.create(g, inputs, [], call_limit=0))
            self.assertEqual(host.read(run['id']), run)
            model.assert_not_called()
            return run

    def test_exact_utf8_in_either_order_with_literal_names(self):
        for original in ('', 'é🙂\r\n', 'e\u0301', 'x'):
            for reverse in (False, True):
                params = dict(original=original, claim=receipt(original))
                g = compare(reverse)
                run = self.execute(g, **params)
                self.assertEqual(run['status'], 'completed')
                self.assertEqual(run['states']['match']['output'], original)
                info = inspection.trace(run, engine._Plan(g))['match']
                self.assertTrue(info['verified'])
                self.assertEqual(info['textSHA256'], params['claim']['sha256'])
                self.assertEqual(info['receiptName'], 'Notes.txt')
                self.assertEqual({p['use'] for p in info['ports']}, {'used'})
                self.assertEqual(rehearsal.preview(g, params)['status'], 'completed')

    def test_every_field_is_required_and_typed(self):
        bad = [dict(name='notes.txt'), dict(bytesMatch=False), dict(bytesMatch=1),
               dict(bytesMatch='true'), dict(bytes=True), dict(bytes=1.0), dict(bytes=2),
               dict(sha256='bad'), dict(sha256=receipt('x')['sha256'].upper()),
               dict(readback='X'), dict(readback=['x']), receipt('y')]
        for change in bad+[None]:
            original = receipt('x')
            claims = [dict(original, **change)] if change else [
                {k:v for k,v in original.items() if k != missing} for missing in original]
            for claim in claims:
                with self.subTest(change=change, keys=claim.keys()):
                    g = compare()
                    inputs = dict(original='x', claim=claim)
                    run = self.execute(g, **inputs)
                    self.assertEqual(run['status'], 'failed')
                    self.assertNotIn('textSHA256', inspection.trace(run, engine._Plan(g))['match'])
                    self.assertEqual(rehearsal.preview(g, inputs)['status'], 'failed')

    def test_old_presence_rule_is_distinct(self):
        claim = dict(receipt('x'), bytesMatch=False)
        required = node('present', 'Has a result', 'check', 2, out='object', op='result', arg='')
        self.assertEqual(graph.compute(required, {'file':claim}), claim)
        self.assertRaises(ValueError, graph.compute, compare()['nodes'][-1], {'body':'x', 'file':claim})

    def test_stale_binding_never_gets_a_digest(self):
        g = compare()
        saved = self.execute(g, original='hello', claim=receipt('hello'))
        for key in ('match', 'original', 'claim'):
            run = copy.deepcopy(saved)
            run['states'][key]['version'] = '0'*64
            self.assertNotIn('textSHA256', inspection.trace(run, engine._Plan(g))['match'])

    def test_typed_inputs_names_and_wires(self):
        for name in ('', '..', '.', ' a.txt', 'x\nz', 'folder/file', 'a:b', 'x\\y'):
            g = compare()
            g['nodes'][-1]['config']['arg'] = name
            self.assertRaisesRegex(ValueError, 'file name', graph.validate, g)
        for change in ['output', 'missing', 'always', 'types']:
            g = compare()
            if change == 'output':
                g['nodes'][-1]['out'] = 'object'
            elif change == 'missing':
                g['edges'].pop()
            elif change == 'types':
                g['nodes'][1]['out'] = g['edges'][1]['type'] = 'text'
            else:
                g['edges'][1]['when'] = 'true'
            self.assertRaises(ValueError, graph.validate, g)
        g = compare()
        g['nodes'][1].update(kind='agent',config=dict(prompt='Report.',fields=['name','bytesMatch']))
        g['edges'].append(dict(g['edges'][0], to='claim'))
        self.assertRaisesRegex(ValueError, 'receipt needs', graph.validate, g, proposal=True)

    def test_missing_inputs_fail_and_an_inactive_child_stays_inactive(self):
        self.assertEqual(self.execute(branch(), enabled=True)['status'],'completed')
        for rule, enabled in [('only-true', False), ('only-false', True), ('only-false', False)]:
            g = branch(rule)
            run = self.execute(g, enabled=enabled)
            self.assertEqual(run['states']['match']['status'],'failed')
            self.assertEqual(rehearsal.preview(g, dict(enabled=enabled))['status'],'failed')
        child = branch()
        g = cycle('Parent', [node('flag','Active','input',0,out='boolean'),
                             node('nested','Nested','cycle',1,pin=graph.digest(child))],
                  [('flag','nested','gate','true')],[child])
        run = self.execute(g,flag=False)
        self.assertEqual(run['states']['nested/match']['status'],'skipped')

    def test_nonconvergent_inputs_block_before_spending(self):
        g = branch('only-false',author=True)
        self.assertRaisesRegex(ValueError, 'text and receipt together.*both true and false',
                               plan_inspection.check_start, g)
        plan_inspection.check_start(branch(author=True))

    def test_builder_scope_old_receipts_and_new_proposals(self):
        source = compare()
        def invoke(prompt, schema):
            reply = dict(graph=graph.encode(source).decode(), question='', summary='Keep both sources')
            return reply, dict(adapter='codex',outputDigest=graph.digest(reply))
        delivered = []
        request = 'Compare the file readback.'
        result = builder.propose(source,request,invoke,delivered.append,share=True)
        record, = delivered
        self.assertEqual(record['format'],19)
        reopened = builder.reopen(record)
        self.assertTrue(reopened['sameInstructions'])
        self.assertEqual(result['graph'],reopened['graph'])
        for version in (12,14,17):
            prompt = builder._preview_input(source,request,True,attachments=version)[0]
            self.assertNotIn(builder.PROOF_GUIDE, prompt)
            old = dict(record,format=version,request=graph.digest([prompt,builder.SCHEMA]))
            self.assertFalse(builder.reopen(old)['sameInstructions'])
        self.assertNotIn('verification', builder._node_guide('Write a note.', []))
        self.assertIn('verification', builder._node_guide('Check a playable game.', []))
