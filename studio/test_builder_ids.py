"""Only synthetic model replies. Never load a provider, account, or saved graph."""
from copy import deepcopy
import unittest

import builder
import graph
from examples import node, cycle


def rename(draft, old, new):
    for n in draft['nodes']:
        if n['id'] == old:
            n['id'] = new
        if n['config'].get('target') == old:
            n['config']['target'] = new
    for e in draft['edges']:
        for key in ('from', 'to'):
            if e[key] == old:
                e[key] = new


class BuilderIDs(unittest.TestCase):
    def setUp(self):
        self.source = cycle('Workshop', [node('source', 'Source', 'input', 0)], [])
        self.intent = 'Make a prototype and review it.'
        self.draft = cycle('Workshop', [
            self.source['nodes'][0],
            node('author', 'prototype', 'agent', 1, out='object', fields=['text'], prompt='Write prototype'),
            node('judge', 'Review', 'review', 2, out='object', target='author', criteria=['prototype']),
            node('read', 'Read', 'script', 3, target='author', op='field', arg='text'),
            node('check', 'Check', 'check', 4, target='author', op='contains', arg='prototype'),
            node('gate', 'Gate', 'human', 5, target='author', prompt='Accept prototype?')
        ], [('source','author'), ('author','judge'), ('judge','read'), ('read','check'), ('check','gate')])
        rename(self.draft, 'author', 'prototype')
        self.calls, self.saved = [], []

    def send(self, question='', **options):
        reply = dict(graph=graph.encode(self.draft).decode(), summary='Original summary', question=question)
        original = deepcopy((self.source, reply))

        def invoke(prompt, schema):
            self.calls.append(prompt)
            return reply, dict(adapter='codex', outputDigest=graph.digest(reply))

        def keep(record):
            self.saved.append(record)
            return graph.digest(record)

        try:
            return builder.propose(self.source, self.intent, invoke, keep, **options)
        finally:
            self.assertEqual((self.source, reply), original)

    def test_reserved_agent_rewrites_references_only_and_replays_exact_reply(self):
        expected = deepcopy(self.draft)
        rename(expected, 'prototype', 'prototype_step')
        result = self.send()
        self.assertEqual(result['graph'], graph.validate(expected))
        self.assertIn('prototype → prototype_step', result['summary'])
        self.assertIn('Original summary', result['summary'])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.saved), 1)
        receipt = self.saved[0]
        self.assertEqual(graph.loads(receipt['reply']['graph']), self.draft)
        self.assertEqual(receipt['response'], result['provenance']['outputDigest'])
        replay = builder.reopen(receipt)
        self.assertEqual(replay['graph'], expected)
        self.assertEqual(replay['summary'], result['summary'])
        self.assertEqual(len(self.calls), 1)
        with self.assertRaisesRegex(ValueError, 'Invalid or duplicate node ID prototype'):
            graph.validate(self.draft)

    def test_all_reserved_names(self):
        self.source = dict(self.source, nodes=[])
        rename(self.draft, 'source', 'constructor')
        rename(self.draft, 'judge', 'toString')
        rename(self.draft, 'read', 'hasOwnProperty')
        expected = deepcopy(self.draft)
        for key in ('constructor', 'prototype', 'toString', 'hasOwnProperty'):
            rename(expected, key, key + '_step')
        result = self.send()
        self.assertEqual(result['graph'], graph.validate(expected))
        self.assertEqual(result['summary'].count(' → '), 4)

    def test_collision_with_authored_and_proposed_names(self):
        self.source = cycle('Workshop', [node('prototype_step', 'Source', 'input', 0)], [])
        rename(self.draft, 'judge', 'prototype_step_2')
        expected = deepcopy(self.draft)
        rename(expected, 'prototype', 'prototype_step_3')
        self.assertEqual(self.send()['graph'], graph.validate(expected))
        self.assertEqual(builder.reopen(self.saved[0])['graph'], expected)

    def test_package_and_outlet_have_separate_namespaces(self):
        child = cycle('Part', [
            node('entry', 'Entry', 'input', 0),
            node('prototype_step', 'prototype', 'script', 1, op='trim', arg='')
        ], [('entry', 'prototype_step')])
        pin = graph.digest(child)
        self.source = cycle('Workshop', [
            node('source', 'Source', 'input', 0),
            node('part', 'Part', 'cycle', 1, pin=pin),
            node('last', 'Final', 'script', 2, op='upper', arg='')
        ], [('source','part','entry'), ('part','last')], [child])
        self.source['edges'][1]['outlet'] = 'prototype_step'
        graph.validate(self.source)
        self.draft = dict(deepcopy(self.source), packages={})
        self.draft['nodes'].append(node('prototype', 'prototype', 'script', 3, op='trim', arg=''))
        self.draft['edges'].append(dict(type='text', port='item', when='always',
                                        **{'from':'last', 'to':'prototype'}))
        expected = dict(deepcopy(self.draft), packages={pin: child})
        rename(expected, 'prototype', 'prototype_step')
        self.assertEqual(self.send(share=True)['graph'], graph.validate(expected))

    def reject(self, reason, **options):
        before = len(self.calls)
        with self.assertRaisesRegex(builder.InvalidProposal, reason):
            self.send(**options)
        self.assertEqual(len(self.calls), before + 1)
        self.assertEqual(self.saved, [])

    def test_ambiguous_duplicate_ids_are_never_guessed(self):
        for index in (0, 1):
            self.draft['nodes'].append(deepcopy(self.draft['nodes'][index]))
            self.reject('Duplicate node ID')
            self.draft['nodes'].pop()

    def test_dangling_alias_cannot_become_a_reference(self):
        self.draft['edges'][1]['from'] = 'prototype_step'
        self.reject('Unknown endpoint')
        self.draft['edges'][1]['from'] = 'prototype'
        self.draft['nodes'][-1]['config']['target'] = 'prototype_step'
        self.reject('upstream agent')

    def test_other_invalid_ids_and_wires_still_fail(self):
        self.reject('clarification cannot', question='Proceed?')
        rename(self.draft, 'prototype', '__proto__')
        self.reject('Invalid or duplicate node ID')
        rename(self.draft, '__proto__', 'prototype')
        self.draft['edges'][0]['port'] = 'prototype'
        self.reject('reserved port name')
        self.draft['edges'][1] = None
        self.reject('list of wires')

    def test_single_review_default_port_is_value_only(self):
        self.draft['edges'][1]['port'] = 'prototype'
        result = self.send()
        self.assertEqual(result['graph']['edges'][1]['port'], 'prototype_step')
        self.assertIn('default input port on judge', result['summary'])

    def test_semantic_ports_never_change(self):
        self.draft['edges'][1]['port'] = 'prototype'
        for kind, config in [('script', dict(op=op, arg='prototype'))
                             for op in ('program','documents','bundle','template','collect')] + [
                                 ('agent', dict(fields=['field'], prompt='prototype')),
                                 ('human', dict(prompt='prototype', form={}))]:
            with self.subTest(kind=kind, config=config):
                self.draft['nodes'][2].update(kind=kind, config=config)
                self.reject('reserved port name prototype')

    def test_redacted_package_default_port_uses_the_exact_single_entry(self):
        child = cycle('Part', [node('entry','Entry','input',0),
                               node('copy','Copy','script',1,op='identity',arg='')],
                      [('entry','copy')])
        pin = graph.digest(child)
        self.source = cycle('Workshop', [
            node('source','Source','input',0),
            node('part','Part','cycle',2,pin=pin),
        ], [('source','part','entry')], [child])
        self.draft = dict(deepcopy(self.source), packages={})
        self.draft['nodes'].append(node('prototype','prototype','script',1,op='trim',arg=''))
        self.draft['edges'] = [
            {'from':'source','to':'prototype','type':'text','port':'data','when':'always'},
            {'from':'prototype','to':'part','type':'text','port':'prototype','when':'always'}]
        result = self.send()
        self.assertEqual(result['graph']['edges'][1]['port'], 'entry')
        self.assertEqual(result['graph']['packages'], {pin:child})
        self.assertIn('prototype → entry', result['summary'])

    def test_nested_model_reply_keeps_redacted_configuration_and_parent_references(self):
        child = cycle('Child', [
            node('start', 'Start', 'input', 0),
            node('finish', 'Finish', 'script', 2, op='template', arg='private prototype {item}'),
        ], [('start','finish','item')])
        pin = graph.digest(child)
        self.source = cycle('Workshop', [
            node('prototype_step','Root source','input',0),
            node('part','Part','cycle',1,pin=pin),
            node('output','Output','script',2,op='trim',arg='')
        ], [('prototype_step','part','start'), ('part','output')], [child])
        self.source['edges'][1]['outlet'] = 'finish'
        self.draft = deepcopy(child)
        hidden = child['nodes'][1]['config']
        self.draft['nodes'][1]['config'] = {'retainedConfig':graph.digest(hidden)}
        self.draft['nodes'].append(node('prototype','Prototype','script',1,op='trim',arg=''))
        self.draft['edges'] = [
            {'from':'start','to':'prototype','type':'text','port':'start','when':'always'},
            {'from':'prototype','to':'finish','type':'text','port':'item','when':'always'}]
        result = self.send(path=['part'])
        self.assertNotIn('private prototype', self.calls[0])
        self.assertEqual(result['graph']['edges'], self.source['edges'])
        new_pin = result['graph']['nodes'][1]['config']['pin']
        fork = result['graph']['packages'][new_pin]
        self.assertNotEqual(new_pin, pin)
        self.assertEqual(graph.digest(fork), new_pin)
        self.assertEqual(fork['nodes'][1]['config'], hidden)
        self.assertEqual(fork['edges'][1]['from'], 'prototype_step')
        self.assertEqual(builder.reopen(self.saved[0])['graph'], result['graph'])

    def test_no_guess_for_multiple_inputs_even_for_value_only_operators(self):
        self.draft['edges'][1]['port'] = 'prototype'
        self.draft['edges'].append(dict(self.draft['edges'][1], port='context'))
        self.reject('reserved port name prototype')
