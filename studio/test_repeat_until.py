"""Offline coverage for optional stop conditions on pinned Cycles."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import audit
import builder
import engine
from examples import cycle, node
import graph
import inspection
import packet
import rehearsal


def loop(child, rule, limit=4):
    kind = next(iter(graph.input_nodes(child).values()))['out']
    return cycle('Outer', [
        node('start', 'Start', 'input', 0, out=kind),
        node('again', 'Repeat', 'repeat', 1, out=kind, pin=graph.digest(child), limit=limit, until=rule),
        node('end', 'End', 'script', 2, out=kind, op='identity', arg=''),
    ], [('start', 'again'), ('again', 'end')], [child])


def text(goal, limit=4):
    child = cycle('More', [
        node('word', 'Word', 'input', 0),
        node('add', 'Add', 'script', 1, op='template', arg='{word}!'),
    ], [('word', 'add')])
    return loop(child, dict(op='contains', value=goal), limit)


def same(kind, rule, limit=3):
    return loop(cycle('Same', [node('x', 'Value', 'input', 0, out=kind)], []), rule, limit)


class Until(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.service = engine.Engine(self.root, None)

    def execute(self, g, start):
        rid = self.service.create(g, dict(start=start), [])
        run = self.service.advance(rid)
        self.assertEqual(engine.Engine(self.root, None).read(rid), run)
        return run

    def test_first_match_is_recorded_verified_and_rehearsed(self):
        for start, count in [('x!!', 1), ('x!', 1), ('x', 2)]:
            g = text('!!')
            run = self.execute(g, start)
            self.assertEqual(run['status'], 'completed')
            states = run['states']
            expected = start + '!' * count
            self.assertEqual(states['end']['output'], expected)
            source = f'again:{count}/add'
            self.assertEqual(states['again']['versions'], {f'pass{count}': states[source]['version']})
            trace = inspection.trace(run, engine._Plan(g))
            self.assertEqual(trace['again']['loopResult']['source'], source)
            self.assertTrue(trace['again']['loopResult']['matched'])
            for index in range(count + 1, 5):
                for suffix in ('word', 'add'):
                    state = states[f'again:{index}/{suffix}']
                    self.assertEqual((state['status'], state['attempts']), ('skipped', 0))
            data = packet.evidence(run)
            self.assertTrue(packet.verify(data, packet.sha(data)))
            preview = rehearsal.preview(g, dict(start=start), target='again')['steps'][1]
            self.assertEqual((preview['output'], preview['passNumber']), (expected, count))
            tampered = deepcopy(run)
            next(e for e in tampered['events'] if e['event'] == 'started' and e['node'] == 'again')['versions'] = {}
            with self.assertRaises(ValueError):
                audit.trace(tampered, engine._Plan(g))
            with self.assertRaises(ValueError):
                audit.trace(run, engine._Plan(text('!!!!!')))
        self.assertEqual(self.execute(text('!!!!'), 'x')['states']['end']['output'], 'x!!!!')

    def test_text_can_match_a_long_delimiter(self):
        marker = 'complete ' * 48
        run = self.execute(text(marker + '!'), marker)
        self.assertEqual(run['states']['end']['output'], marker + '!')
        self.assertEqual(run['states']['again:2/word']['attempts'], 0)

    def test_exhaustion_retains_last_value_without_publishing_it(self):
        g = text('missing')
        run = self.execute(g, 'x')
        self.assertEqual(run['status'], 'failed')
        states = run['states']
        self.assertNotIn('output', states['again'])
        self.assertIn('Inspect pass 4', states['again']['error'])
        self.assertEqual(states['end']['attempts'], 0)
        result = inspection.trace(run, engine._Plan(g))['again']['loopResult']
        self.assertFalse(result['matched'])
        self.assertEqual(states[result['source']]['output'], 'x!!!!')
        self.assertEqual(states[result['source']]['version'], result['version'])
        steps = rehearsal.preview(g, dict(start='x'))['steps']
        self.assertEqual((steps[1]['status'], steps[1]['lastResult']), ('failed', 'x!!!!'))
        self.assertEqual(steps[2]['status'], 'blocked')
        with self.assertRaises(ValueError):
            packet.evidence(run)

    def test_typed_comparisons(self):
        for kind, rule, start, status in [
            ('boolean', dict(op='equals', value=False), False, 'completed'),
            ('object', dict(op='field', field='ok', value=True), dict(ok=1), 'failed'),
            ('object', dict(op='field', field='ok', value=False), {}, 'failed'),
            ('object', dict(op='field', field='ok', value=False), dict(ok=False), 'completed'),
            ('object', dict(op='field', field='ok', value='Ready'), dict(ok='ready'), 'failed'),
            ('number', dict(op='atLeast', value=2), 2.2, 'completed'),
            ('number', dict(op='atLeast', value=3), 2, 'failed'),
        ]:
            with self.subTest(kind=kind, start=start):
                self.assertEqual(self.execute(same(kind, rule), start)['status'], status)
        for kind, rule in [('boolean', dict(op='equals', value=1)), ('text', {}),
                           ('number', dict(op='atLeast', value=True)),
                           ('number', dict(op='atLeast', value=1.5)),
                           ('number', dict(op='atLeast', value=2**53)),
                           ('text', dict(op='contains', value='  ')),
                           ('text', dict(op='contains', value='a', unknown=True)),
                           ('object', dict(op='field', field='a.b', value=True)),
                           ('array', dict(op='contains', value='a'))]:
            with self.assertRaises(ValueError):
                same(kind, rule)
        with self.assertRaises(ValueError):
            text('!', 0)

    def test_no_output_is_not_a_match_or_a_silent_success(self):
        child = cycle('Branch', [node('yes', 'Only yes', 'input', 0, out='boolean'),
                                 node('pass', 'Pass', 'script', 1, out='boolean', op='identity', arg='')],
                      [('yes', 'pass', 'yes', 'only-true')])
        g = loop(child, dict(op='equals', value=False))
        run = self.execute(g, False)
        self.assertEqual(run['status'], 'failed')
        self.assertIn('no result', run['states']['again']['error'])
        g['edges'][0]['when'] = 'only-true'
        self.assertEqual(self.execute(g, False)['states']['again']['status'], 'skipped')

    def test_program_only_reachable_on_second_pass_never_requests_consent(self):
        child = cycle('Conditional script', [
            node('word', 'Word', 'input', 0),
            node('add', 'Add', 'script', 1, op='template', arg='{word}!'),
            node('ready', 'Ready', 'script', 1, out='boolean', op='contains', arg='!'),
            node('code', 'Local', 'program', 2, language='bash', source='exit 1', stdin='@none',
                 argv=[], timeout=5, maxBytes=1024),
            node('result', 'Result', 'script', 3, op='join', arg='')],
            [('word', 'add'), ('word', 'ready'), ('ready', 'code', 'ready', 'only-true'),
             ('add', 'result'), ('code', 'result')])
        g = loop(child, dict(op='contains', value='!'))
        self.assertEqual(len(inspection.summary(g)['programs']), 4)
        run = self.execute(g, 'x')
        self.assertEqual(run['states']['again']['output'], 'x!')
        self.assertFalse(any(e['event'] == 'waiting' for e in run['events']))
        self.assertTrue(packet.evidence(run))

    def test_nested_agent_and_approval_stop_after_one_call_even_at_cap(self):
        agent = cycle('Inner', [
            node('x', 'X', 'input', 0, out='object'),
            node('ask', 'Ask', 'agent', 1, out='object', prompt='State', fields=['state']),
            node('gate', 'Gate', 'human', 2, out='object', prompt='Accept?')],
            [('x', 'ask'), ('ask', 'gate')])
        child = cycle('Wrapper', [
            node('s', 'S', 'input', 0, out='object'),
            node('nested', 'Nested', 'cycle', 1, out='object', pin=graph.digest(agent))],
            [('s', 'nested')], [agent])
        g = loop(child, dict(op='field', field='state', value='ready'))
        calls = []
        def fake(prompt, schema, cancel):
            calls.append(prompt)
            return dict(state='ready'), dict(simulated=True)
        plan = inspection.summary(g)
        self.assertEqual((plan['turns'], len(plan['gates'])), (4, 4))
        self.service.invoke = fake
        rid = self.service.create(g, dict(start={}), ['inference'], call_limit=1)
        first = self.service.advance(rid)
        gate = 'again:1/nested/gate'
        self.service.action(rid, 'approve', gate, first['states'][gate]['token'])
        run = engine.Engine(self.root, fake).advance(rid)
        self.assertEqual((run['status'], len(calls), run['callBudget']['used']), ('completed', 1, 1))
        self.assertEqual(run['states']['again:2/nested/gate']['status'], 'skipped')
        self.assertTrue(packet.evidence(run))

    def test_nested_conditional_loops_stop_independently(self):
        inner = text('!!')
        inner['name'] = 'Inner'
        g = loop(inner, dict(op='contains', value='!!!'))
        run = self.execute(g, 'a')
        states = run['states']
        self.assertEqual(states['end']['output'], 'a!!!')
        self.assertEqual(states['again:1/again:2/add']['status'], 'completed')
        self.assertEqual(states['again:2/again:2/add']['status'], 'skipped')
        self.assertEqual(states['again:3/again:1/add']['status'], 'skipped')
        self.assertTrue(packet.evidence(run))
        self.assertEqual(rehearsal.preview(g, dict(start='a'))['steps'][1]['passNumber'], 2)

    def test_builder_does_not_send_the_condition_without_shared_settings(self):
        prompt, retained, _, _ = builder._preview_input(text('private-goal'), 'Rename this graph')
        self.assertNotIn('private-goal', prompt)
        self.assertIn('again', retained)
