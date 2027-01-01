"""Operator replacement after a settled invalid graph. No network or provider."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import app
import decisions
import dynamic_cycle
import engine
import graph
import packet
from test_dynamic_runtime import generate, root, simple, approve


def gates():
    return dict(review=[dict(label='Scope', prompt='Does the request state the intended audience?'),
                        dict(label='Accuracy', prompt='Are the example addresses fictional?')])


class Replacement(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.calls = []
        self.raw = '{"nodes":[]}'
        self.host = app.Studio(Path(temp.name), self.invoke)
        self.addCleanup(self.host.stop)
        self.runtime = self.host.engine
        self.runtime.model_ready = lambda: True

    def invoke(self, prompt, schema, cancel=None, **options):
        self.calls.append(prompt)
        return dict(graph=self.raw), dict(simulated=True, tools=False, callDigest=graph.digest(prompt))

    def start(self, **options):
        g = root(generate(**options))
        self.key = self.runtime.create(g, {'seed':' Mint '}, graph.effects(g), call_limit=1)
        self.result = self.runtime.advance(self.key)
        self.data = dict(id=self.key, node='build', expected=len(self.result['events']),
                         reply=dict(graph=json.dumps(gates())))
        return self.result

    def save(self, **options):
        return self.host.request('dynamic-repair', dict(self.data, **options), local_log=True)

    def finish(self, proposal):
        approve(self.runtime, proposal)
        run = self.runtime.advance(self.key)
        while run['status'] == 'waiting':
            item, = decisions.pending(run)
            self.assertTrue(item['node'].startswith('build/review'))
            self.runtime.action(self.key, 'approve', item['node'], item['token'])
            run = self.runtime.advance(self.key)
        self.assertEqual(run['status'], 'completed', self.host.errors)
        self.assertEqual(run['states']['build']['output'], ' Mint ')
        self.assertEqual(run['callBudget']['used'], 1)
        self.assertEqual(len(self.calls), 1)
        packet.evidence(run)
        return run

    def test_human_review_compiles_without_a_script_and_preserves_exact_input(self):
        self.raw = json.dumps(gates())
        proposed = self.start()
        self.assertEqual(proposed['status'], 'waiting')
        self.assertIn('"review"', self.calls[0])
        self.assertNotIn('replacement', proposed['dynamic']['build'])
        self.assertEqual(proposed['dynamic']['build']['effects'], [])
        self.finish(proposed)

    def test_settled_rejection_can_be_replaced_locally_but_needs_a_separate_approval(self):
        rejected = self.start()
        self.assertIn('missing format', rejected['states']['build']['error'])
        with self.assertRaises(ValueError):
            self.host.request('dynamic-repair', self.data)
        with self.assertRaises(ValueError):
            self.save(expected=True)
        with self.assertRaises(ValueError):
            self.save(expected=self.data['expected']-1)
        with self.assertRaises(ValueError):
            self.save(reply=dict(graph='{"review":[{"label":"Missing prompt"}]}'))
        self.assertEqual(rejected, self.runtime.peek(self.key))
        confirmed = self.save()
        with self.assertRaises(ValueError):
            self.save()
        pending = engine.Engine(self.runtime.root, self.invoke).peek(self.key)
        self.assertEqual(pending['status'], 'waiting')
        self.assertEqual(pending['states']['seed'], rejected['states']['seed'])
        self.assertEqual(pending['events'][:-1], rejected['events'])
        self.assertEqual(pending['events'][-1]['event'], 'dynamic-replaced')
        self.assertFalse(pending['dynamic']['build']['approved'])
        self.assertEqual(confirmed['token'], decisions.pending(pending)[0]['token'])
        self.assertEqual(len(pending['states']), 2)
        run = self.finish(pending)
        for field, value in [('actor','model'), ('event','dynamic-proposed'), ('node','seed'),
                             ('replacement',{}), ('graph','0'*64)]:
            changed = deepcopy(run)
            next(e for e in changed['events'] if e['event']=='dynamic-replaced')[field] = value
            with self.assertRaises(ValueError):
                packet.evidence(changed)
        for op, field in [('inference','response'),('inference','request'),('error','status')]:
            changed = deepcopy(run)
            next(e for e in changed['events'] if e['event']==op)[field] = '0'*64
            with self.assertRaises(ValueError):
                packet.evidence(changed)

    def test_replacement_cannot_expand_effects_or_change_parent_types(self):
        self.start(maxSteps=2)
        for removed in [gates(), {'review': [dict(label='Edit', prompt='Change it', kind='script')]},
                        simple() | {'nodes': []}]:
            with self.assertRaises(ValueError):
                self.save(reply=dict(graph=json.dumps(removed)))
        self.assertEqual(self.runtime.peek(self.key), self.result)
        self.start(out='object')
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(self.runtime.peek(self.key), self.result)

    def test_wrong_or_unknown_result_cannot_be_replaced(self):
        self.raw = json.dumps(simple())
        current = self.start()
        approve(self.runtime, current, command='dynamic-reject')
        with self.assertRaises(ValueError):
            self.save(expected=len(self.runtime.peek(self.key)['events']))
        self.raw = None
        failed = self.start()
        self.assertEqual(failed['states']['build']['status'], 'uncertain')
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(self.runtime.peek(self.key), failed)

    def test_earlier_prompt_and_rejected_digest_are_still_checked(self):
        from unittest.mock import patch
        legacy = dynamic_cycle.prompt
        def old(node, kind, value, **kw):
            return legacy(node, kind, value, compact=False)
        with patch.object(dynamic_cycle, 'prompt', old):
            current = self.start()
        self.assertNotIn('"review"', self.calls[0])
        path = self.runtime._path(self.key)
        with self.runtime._edit(path) as stored:
            # Simulate the prior release on a synthetic run only.
            next(e for e in stored['events'] if e['node']=='build' and e['event']=='started').pop('dynamicMethod')
            engine._event(stored, 'settled', status=stored['status'])
        self.save(expected=len(current['events'])+1)
        self.finish(self.runtime.peek(self.key))

    def test_display_and_inbox_only_offer_repair_when_applicable(self):
        run = self.start()
        self.assertEqual(decisions.failures(run)[0]['reason'], 'proposal')
        result = self.host.request('read', dict(id=self.key, display=True), local_log=True)
        self.assertTrue(result['trace']['build']['planRepair']['human'])
        self.save()
        self.assertFalse(decisions.failures(self.runtime.peek(self.key)))
        result = self.host.request('read', dict(id=self.key, display=True), local_log=True)
        self.assertNotIn('planRepair', result['trace']['build'])

    def test_diagnostic_does_not_repeat_raw_untrusted_values(self):
        self.raw = 'not json: untrusted text'
        run = self.start()
        self.assertIn('invalid JSON', run['states']['build']['error'])
        self.assertNotIn('untrusted text', str(run))
        self.assertIn('output placeholder', dynamic_cycle.rejection(
            dict(graph=json.dumps(simple() | {'nodes':[dict(kind='output', config={})]}))))
