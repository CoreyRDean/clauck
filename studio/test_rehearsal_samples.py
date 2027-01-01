"""Rehearsals must distinguish simulated results from actual decisions."""
import unittest
from unittest.mock import patch

from examples import cycle, node
import rehearsal


def workflow():
    contract = dict(version=1, schema=dict(type='object', additionalProperties=False,
                    properties={'ready': {'type': 'boolean'}}, required=['ready']))
    return cycle('Sample routing', [
        node('topic', 'Topic', 'input', 0),
        node('judge', 'Classify', 'agent', 1, out='object', prompt='Is it ready?',
             fields=['ready'], contract=contract),
        node('route', 'Ready?', 'script', 2, out='boolean', op='field', arg='ready'),
        node('draft', 'Draft', 'agent', 3, out='object', prompt='Suggest a title.', fields=['title']),
        node('hold', 'Hold', 'script', 3, out='boolean', op='identity', arg=''),
        node('result', 'Collect', 'script', 4, out='object', op='collect', arg=''),
        node('critic', 'Review', 'review', 4, out='object', target='draft', criteria=['Clear title']),
        node('gate', 'Approve', 'human', 4, out='object', prompt='Use this title?'),
    ], [('topic', 'judge'), ('judge', 'route'), ('route', 'draft', 'write', 'true'),
        ('route', 'hold', 'wait', 'false'), ('draft', 'result'), ('hold', 'result'),
        ('draft', 'critic'), ('draft', 'gate')])


class RehearsalSamples(unittest.TestCase):
    def setUp(self):
        self.graph = workflow()
        self.inputs = {'topic': 'Garden'}
        self.samples = {'judge': {'ready': True}, 'draft': {'title': 'Seeds'}}
        for name in ('engine.Engine.__init__', 'codex_adapter.invoke', 'subprocess.Popen'):
            guard = patch(name, side_effect=AssertionError('Unexpected execution via ' + name))
            guard.start()
            self.addCleanup(guard.stop)

    def steps(self, **kwargs):
        result = rehearsal.preview(self.graph, self.inputs, **kwargs)
        return {step['id']: step for step in result['steps']}

    def test_sample_contracts_and_recovery(self):
        for key, value in [('judge', {'ready': 1}), ('judge', {'ready': 'true'}),
                           ('judge', {'ready': True, 'extra': 0}), ('judge', {}),
                           ('draft', {'title': 2}), ('draft', {'wrong': 'Seeds'}),
                           ('unknown', {}), ('topic', 'Text'), ('route', True),
                           ('critic', {'pass': True}), ('gate', {'approved': True})]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.steps(samples={**self.samples, key: value})
        steps = self.steps(samples=self.samples)
        self.assertEqual(steps['result']['output'], {'draft': {'title': 'Seeds'}})
        self.assertEqual(steps['topic']['status'], 'completed')
        self.assertFalse(steps['topic']['simulated'])
        for key in ('judge', 'route', 'draft', 'result'):
            self.assertEqual(steps[key]['status'], 'simulated')
            self.assertTrue(steps[key]['simulated'])
        self.assertEqual(steps['hold']['status'], 'skipped')
        self.assertTrue(steps['hold']['simulated'])

    def test_inactive_sample_cannot_supply_an_output(self):
        self.samples['judge']['ready'] = False
        steps = self.steps(samples=self.samples)
        for key in ('draft', 'critic', 'gate'):
            self.assertEqual(steps[key]['status'], 'skipped')
            self.assertTrue(steps[key]['simulated'])
            self.assertNotIn('output', steps[key])
        self.assertEqual(steps['result']['output'], {'hold': False})
        self.assertEqual(steps['result']['status'], 'simulated')

    def test_samples_never_approve_or_review(self):
        steps = self.steps(samples=self.samples)
        for key in ('gate', 'critic'):
            self.assertEqual(steps[key]['status'], 'blocked')
            self.assertTrue(steps[key]['reason'])
            self.assertNotIn('output', steps[key])
        self.assertEqual(self.steps()['judge']['status'], 'blocked')
        self.assertEqual(self.steps(samples={'judge': {'ready': True}})['draft']['status'], 'blocked')

    def test_inactive_agent_does_not_mark_real_results_as_simulated(self):
        g = cycle('Optional title', [
            node('write', 'Write?', 'input', 0, out='boolean'),
            node('draft', 'Draft', 'agent', 1, out='object', prompt='Write.', fields=['title']),
            node('record', 'Record', 'script', 2, out='object', op='collect', arg=''),
        ], [('write', 'draft', 'enabled', 'true'), ('write', 'record'), ('draft', 'record')])
        result = rehearsal.preview(g, {'write': False}, samples={'draft': {'title': 'Unused'}})
        self.assertEqual(result['status'], 'completed')
        self.assertFalse(result['simulated'])
        steps = {step['id']: step for step in result['steps']}
        self.assertEqual(steps['draft']['status'], 'skipped')
        self.assertEqual(steps['record']['output'], {'write': False})
        self.assertFalse(steps['record']['simulated'])
