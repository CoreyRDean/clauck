"""Exercise nested package boundaries with synthetic builder replies."""
from copy import deepcopy
import unittest

import builder
from examples import cycle, node
import graph


class NestedCases(unittest.TestCase):
    def setUp(self):
        leaf = cycle('Normalize', [
            node('raw', 'Raw', 'input', 0),
            node('clean', 'Clean', 'script', 1, op='trim', arg=''),
        ], [('raw', 'clean')])
        self.inner = graph.digest(leaf)
        child = cycle('Labels', [
            node('entry', 'Entry', 'input', 0),
            node('title', 'Title', 'cycle', 1, pin=self.inner),
            node('lower', 'Lower', 'script', 1, op='lower', arg=''),
            node('size', 'Length', 'script', 1, out='number', op='count', arg=''),
        ], [('entry', key) for key in ('title', 'lower', 'size')], [leaf])
        self.old = graph.digest(child)
        self.child = dict(deepcopy(child), version='2.0.0')
        self.new = graph.digest(self.child)
        self.source = cycle('Comparison', [
            node('text', 'Text', 'input', 0),
            node('left', 'Left', 'cycle', 1, out='object', pin=self.old),
            node('right', 'Right', 'cycle', 1, out='object', pin=self.old),
        ], [('text', 'left'), ('text', 'right')], [child])
        for side, outlet, kind in [('left', 'title', 'text'), ('right', 'size', 'number')]:
            gate = 'check_' + side
            self.source['nodes'].append(node(gate, gate, 'human', 2, out=kind, prompt='Approve?'))
            self.source['edges'].append({'from': side, 'to': gate, 'port': 'value',
                                         'type': kind, 'when': 'always', 'outlet': outlet})
        graph.validate(self.source)
        self.calls, self.records = [], []

    def propose(self, edit):
        def invoke(prompt, schema):
            body = graph.loads(prompt[len(builder.RULES):])
            self.calls.append(body)
            self.assertEqual(set(body['catalog']), {self.old, self.new})
            draft = body['current']
            self.assertEqual(draft['packages'], {})
            draft['nodes'][1]['config']['pin'] = self.new
            edit(draft)
            reply = dict(graph=graph.encode(draft).decode(), question='', summary='Updated')
            return reply, dict(simulated=True)
        return builder.propose(self.source, 'Update only the left pin. Keep all named outputs.',
                               invoke, self.records.append, update=dict(id='left', child=self.child))

    def test_nested_packages_and_typed_exits_survive_reopen(self):
        before = deepcopy(self.source)
        result = self.propose(lambda draft: None)
        expected = deepcopy(before)
        expected['packages'][self.new] = self.child
        expected['nodes'][1]['config']['pin'] = self.new
        self.assertEqual(result['graph'], expected)
        self.assertEqual(builder.reopen(self.records[0])['graph'], expected)
        self.assertEqual(self.source, before)
        self.assertEqual((len(self.calls), len(self.records)), (1, 1))

    def test_invalid_outlet_and_pin_edits_leave_no_receipt(self):
        for count, (edit, error) in enumerate([
            (lambda d: d['edges'][2].update(outlet='size'), 'wire type'),
            (lambda d: d['edges'][2].update(outlet='clean'), 'missing output'),
            (lambda d: d['nodes'][2]['config'].update(pin=self.inner), 'Unknown package'),
            (lambda d: d['nodes'][2]['config'].update(pin=self.new), 'other pinned'),
            (lambda d: d['packages'].update({self.new: self.child}), 'package definitions'),
        ], 1):
            with self.subTest(error=error):
                with self.assertRaisesRegex(builder.InvalidProposal, error):
                    self.propose(edit)
                self.assertEqual((len(self.calls), len(self.records)), (count, 0))

    def test_nested_source_drift_before_and_during_proposal(self):
        leaf = self.source['packages'][self.old]['packages'][self.inner]
        def drift(_):
            leaf['nodes'][1]['config']['op'] = 'upper'
        with self.assertRaisesRegex(ValueError, 'graph changed'):
            self.propose(drift)
        self.assertEqual((len(self.calls), len(self.records)), (1, 0))
        with self.assertRaises(ValueError):
            self.propose(lambda draft: None)
        self.assertEqual((len(self.calls), len(self.records)), (1, 0))

    def test_renamed_exit_repair_and_nested_receipt_drift(self):
        self.child['nodes'][1]['id'] = 'heading'
        self.child['edges'][0]['to'] = 'heading'
        self.new = graph.digest(self.child)
        with self.assertRaisesRegex(builder.InvalidProposal, 'missing output'):
            self.propose(lambda draft: None)
        self.assertEqual((len(self.calls), len(self.records)), (1, 0))
        result = self.propose(lambda d: d['edges'][2].update(outlet='heading'))
        record, = self.records
        self.assertEqual(builder.reopen(record)['graph'], result['graph'])
        changed = deepcopy(record)
        changed['update']['child']['packages'][self.inner]['nodes'][1]['label'] = 'Changed'
        with self.assertRaisesRegex(ValueError, 'original request changed'):
            builder.reopen(changed)
        self.assertEqual((len(self.calls), len(self.records)), (2, 1))

    def test_existing_compatible_approval_outlet_cannot_be_swapped(self):
        with self.assertRaisesRegex(builder.InvalidProposal, 'approval'):
            self.propose(lambda draft: draft['edges'][2].update(outlet='lower'))
        self.assertEqual((len(self.calls), len(self.records)), (1, 0))

    def test_single_input_alias_can_become_canonical(self):
        self.source['nodes'].append(node('gate', 'Review', 'human', 1, prompt='Continue?'))
        self.source['edges'][0]['from'] = 'gate'
        self.source['edges'].append({'from':'text', 'to':'gate', 'port':'value', 'type':'text', 'when':'always'})
        graph.validate(self.source)
        result = self.propose(lambda draft: draft['edges'][0].update(port='entry'))
        self.assertEqual(result['graph']['edges'][0]['port'], 'entry')

    def test_distinct_same_type_approval_destinations_cannot_swap(self):
        child = cycle('Two notes', [node('topic', 'Topic', 'input', 0),
                                    node('body', 'Body', 'input', 0, 400)], [])
        self.old = graph.digest(child)
        self.child = dict(child, version='2.0.0')
        self.new = graph.digest(self.child)
        self.source = cycle('Select', [
            node('raw', 'Raw', 'input', 0), node('left', 'Pair', 'cycle', 2, out='object', pin=self.old),
            node('gate', 'Review', 'human', 1, prompt='Accept body?')],
            [('raw','gate'), ('raw','left','topic'), ('gate','left','body')], [child])

        def swap(draft):
            draft['edges'][1]['port'] = 'body'
            draft['edges'][2]['port'] = 'topic'

        with self.assertRaisesRegex(builder.InvalidProposal, 'approval'):
            self.propose(swap)
        self.assertEqual((len(self.calls), len(self.records)), (1, 0))
