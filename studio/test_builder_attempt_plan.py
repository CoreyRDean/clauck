"""Compare proposal plans to durable model starts across a repeat and a hold."""
from pathlib import Path
import tempfile
import unittest

import app
import builder
import graph
from examples import cycle, node


def source():
    child = cycle('Check label', [
        node('raw', 'Text', 'input', 0),
        node('author', 'Label', 'agent', 1, out='object', prompt='Name the color.', fields=['label']),
        node('critic', 'Check', 'review', 2, out='object', target='author',
             criteria=['Check spelling.', 'Check case.']),
        node('label', 'Extract', 'script', 3, op='field', arg='label'),
    ], [('raw', 'author'), ('author', 'critic'), ('critic', 'label')])
    return cycle('Repeat checks', [
        node('text', 'Text', 'input', 0),
        node('check', 'Check', 'repeat', 1, pin=graph.digest(child), limit=1),
    ], [('text', 'check')], [child])


class BuilderAttemptPlan(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []
        self.host = app.Studio(Path(folder.name), self.invoke)
        self.addCleanup(self.host.stop)
        self.request = self.host.request

    def invoke(self, prompt, schema, cancel):
        if schema == builder.SCHEMA:
            self.calls.append('builder')
            draft = graph.loads(prompt[len(builder.RULES):])['current']
            draft['nodes'][1]['config']['limit'] = self.count
            return dict(graph=graph.encode(draft).decode(), summary='Updated', question=''), dict(simulated=True)
        if 'pass' in schema['properties']:
            self.calls.append('review')
            return {'pass': True, 'feedback': 'OK', 'evidence': 'Amber'}, dict(simulated=True)
        self.calls.append('agent')
        return dict(label='Amber'), dict(simulated=True)

    def propose(self, count):
        self.count = count
        data = dict(graph=source(), intent=f'Repeat {count} times.', mode='codex', keep=True)
        view = self.request('build-preview', data)
        reply = self.request('build', dict(data, confirmed=True, ticket=view['ticket'], material=view['material']))
        reopened = self.request('proposal', dict(receipt=reply['receipt']))
        self.assertEqual(reopened['graph'], reply['graph'])
        self.assertEqual(self.calls, ['builder'])
        self.assertFalse(list(self.host.runs.iterdir()))
        draft = reopened['graph']
        plan = self.request('validate', dict(graph=draft))['plan']
        self.assertEqual(plan['expanded'], 2 + 4 * count)
        self.assertEqual(plan['turns'], 3 * count)
        return dict(graph=draft, grants=reply['effects'], inputs=dict(text='Amber')), plan

    def settled(self, key, status):
        with self.host.changed:
            self.assertTrue(self.host.changed.wait_for(lambda: not self.host.active, 10))
        run = self.request('read', dict(id=key, display=True))
        self.assertEqual(run['status'], status, run['events'])
        return run

    def test_hold_between_review_criteria_charges_only_remaining_attempt(self):
        data, plan = self.propose(2)
        cap = plan['turns'] - 1
        key = self.request('start', dict(data, callLimit=cap))['id']
        held = self.settled(key, 'limited')
        self.assertEqual(held['callBudget']['used'], cap)
        self.assertEqual(held['callHold']['node'], 'check:2/critic')
        self.assertEqual(self.calls, ['builder', 'agent', 'review', 'review', 'agent', 'review'])
        extension = dict(id=key, command='extend', add=1, token=held['callHold']['token'])
        self.request('action', extension)
        done = self.settled(key, 'completed')
        self.assertEqual(len(done['states']), plan['expanded'])
        self.assertEqual(done['callBudget']['used'], plan['turns'])
        self.assertEqual(done['states']['check']['output'], 'Amber')
        for call in plan['calls']:
            self.assertEqual(done['states'][call['node']]['attempts'], call['turns'])
        with self.assertRaises(ValueError):
            self.request('action', extension)
        self.assertEqual(self.calls, ['builder'] + ['agent', 'review', 'review'] * 2)

    def test_zero_repeat_skips_every_model_attempt(self):
        data, plan = self.propose(0)
        self.assertEqual(data['grants'], [])
        key = self.request('start', data)['id']
        done = self.settled(key, 'completed')
        self.assertEqual(len(done['states']), plan['expanded'])
        self.assertEqual(done['states']['check']['output'], 'Amber')
        self.assertEqual(self.calls, ['builder'])

    def test_expanded_node_limit_includes_every_repeated_child(self):
        def append_identity(draft, count):
            for index in range(count):
                previous = draft['nodes'][-1]['id']
                key = f'copy{index}'
                draft['nodes'].append(node(key, 'Copy', 'script', index + 4, op='identity', arg=''))
                draft['edges'].append({'from': previous, 'to': key, 'when': 'always',
                                       'port': 'value', 'type': 'text'})

        base = source()
        child, = base['packages'].values()
        append_identity(child, 6)
        pin = graph.digest(child)
        base['packages'] = {pin: child}
        base['nodes'][1]['config'].update(pin=pin, limit=25)
        append_identity(base, 4)
        plan = self.request('validate', dict(graph=base))['plan']
        self.assertEqual((plan['expanded'], plan['turns']), (256, 75))
        with self.assertRaisesRegex(ValueError, '256 expanded nodes'):
            self.request('build', dict(graph=base, intent='Add trim'))
        revised = self.request('build', dict(graph=base, intent='Rename this workflow to Full'))
        after = self.request('validate', dict(graph=revised['graph']))['plan']
        for field in ('expanded', 'turns', 'calls'):
            self.assertEqual(after[field], plan[field])
        self.assertEqual(self.calls, [])
        self.assertFalse(list(self.host.runs.iterdir()))
